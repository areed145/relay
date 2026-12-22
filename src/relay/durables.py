"""The durable consumers behind a list of routes in the config: the pager's, the historian's and ``state.routes``.

Each pattern has a consumer of its own, whose metadata names the list it belongs to. A route keeps the consumer that
already reads its pattern, wherever it stands in the list. When the list changes, a new pattern gets a new consumer,
and one that no route reads anymore hands over what it had waiting and is removed.

A change is made in steps, each safe to stop after. All of them go by one place in the stream: the new consumers start
after it and the old ones stop at it.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from nats.errors import TimeoutError as NatsTimeout
from nats.js import api as js_api
from nats.js.errors import NotFoundError

from .client import Handler, Relay
from .envelope import Envelope

log = logging.getLogger("relay.durables")

OWNER = "relay-routes"  # metadata: the list of routes a consumer belongs to
ADOPTED = "relay-adopted"  # metadata: taken over from an older Relay, on a first start that isn't finished
BEGUN = "relay-begun"  # metadata: made by a change that isn't finished, which goes by this sequence; not read yet
UNTIL = "relay-until"  # metadata: no route reads it anymore, and this is the last sequence it is to handle
TRIES, ACK_WAIT = 5, 30.0  # as ``Relay.consume``


async def follow(
    relay: Relay, owner: str, patterns: list[str], handler: Handler, *, history: bool, before: Sequence[str] = (),
    apart: Callable[[Envelope], str] | None = None,
) -> list[asyncio.Task[None]]:
    """Read every pattern through a durable of its own, and return the tasks that do.

    With ``history`` a new pattern is read from the start of its stream, so what an old consumer had waiting comes with
    it. Without, it starts from now, and an old consumer first hands ``handler`` what it still had waiting.
    ``before`` are the names the patterns' consumers had when they went by position, in the same order. They are taken
    over on the first start only, each from its pattern's own stream: any other was left by a route changed or removed
    long ago, and what it has waiting is old. ``apart`` is as for ``Relay.consume``."""
    js = relay.js
    want = {p: await relay.stream_for(p) for p in patterns}
    by_position = {(want[p], name) for p, name in zip(patterns, before, strict=False)}
    taken: set[str] = set()
    old: dict[tuple[str, str], js_api.ConsumerInfo] = {}
    found: dict[tuple[str, str], js_api.ConsumerInfo] = {}
    for s in await js.streams_info():
        if s.config.name and s.state.consumer_count:
            for c in await js.consumers_info(s.config.name):
                taken.add(c.name)
                if _meta(c).get(OWNER) == owner:
                    old[s.config.name, c.name] = c
                elif (s.config.name, c.name) in by_position and OWNER not in _meta(c):
                    found[s.config.name, c.name] = c
    if all(ADOPTED in _meta(c) for c in old.values()):  # all of them, before anything else is made or changed
        for (stream, name), c in found.items():
            old[stream, name] = await _mark(relay, stream, c, {OWNER: owner, ADOPTED: "1"})

    place = {s: (await js.stream_info(s)).state.last_seq for s in {*want.values(), *(s for s, _ in old)}}
    for (stream, _), c in old.items():
        if BEGUN in _meta(c):  # a change was cut short: finish it from the place it began at
            place[stream] = int(_meta(c)[BEGUN])

    live: dict[str, tuple[str, js_api.ConsumerInfo]] = {}
    for p, stream in want.items():
        for key, c in old.items():
            if key[0] == stream and c.config.filter_subject == p and UNTIL not in _meta(c):
                live[p] = (stream, old.pop(key))
                break
        else:
            n = 0
            while f"{owner}-{n}" in taken:
                n += 1
            taken.add(f"{owner}-{n}")
            cfg = js_api.ConsumerConfig(
                durable_name=f"{owner}-{n}",
                filter_subject=p,
                ack_policy=js_api.AckPolicy.EXPLICIT,
                deliver_policy=js_api.DeliverPolicy.ALL if history else js_api.DeliverPolicy.BY_START_SEQUENCE,
                opt_start_seq=None if history else place[stream] + 1,
                max_deliver=TRIES,
                ack_wait=ACK_WAIT,
                metadata={OWNER: owner, BEGUN: str(place[stream])},
            )
            live[p] = (stream, await js.add_consumer(stream, cfg))

    retiring = []
    for (stream, name), c in old.items():
        if history or BEGUN in _meta(c):  # its messages are read again, or it was never read
            await js.delete_consumer(stream, name)
            continue
        if UNTIL not in _meta(c):
            log.info("no route reads %s through %s anymore", c.config.filter_subject, name)
            c = await _mark(relay, stream, c, {OWNER: owner, UNTIL: str(place[stream])})
        retiring.append((stream, c))
    for p, (stream, c) in live.items():
        if BEGUN in _meta(c) or ADOPTED in _meta(c):
            live[p] = (stream, await _mark(relay, stream, c, {OWNER: owner}))

    tasks = []
    for stream, c in retiring:
        task = asyncio.create_task(_retire(relay, stream, c, handler), name=f"relay-retire-{c.name}")
        relay._tasks.add(task)  # so closing the connection stops it first
        task.add_done_callback(relay._tasks.discard)
        tasks.append(task)
    for p, (_, c) in live.items():
        tasks.append(await relay.consume(p, c.name, handler, deliver="all" if history else "new", apart=apart))
    return tasks


def _meta(c: js_api.ConsumerInfo) -> dict[str, str]:
    return c.config.metadata or {}


async def _mark(relay: Relay, stream: str, c: js_api.ConsumerInfo, marks: dict[str, str]) -> js_api.ConsumerInfo:
    """Replace what a consumer's metadata says about routes, and nothing else about it."""
    kept = {k: v for k, v in _meta(c).items() if not k.startswith("_nats.") and k not in (OWNER, ADOPTED, BEGUN, UNTIL)}
    info: Any = await relay.js.add_consumer(stream, replace(c.config, metadata=kept | marks))
    return info  # type: ignore[no-any-return]


async def _retire(relay: Relay, stream: str, c: js_api.ConsumerInfo, handler: Handler) -> None:
    """Handle what a consumer still has waiting, up to its last sequence, then remove it."""
    until, past = int(_meta(c)[UNTIL]), False
    while relay._nc is not None:  # nats-py turns a cancel into an error once it is closed, so a cancel isn't enough
        try:
            # bound to the one that is there: asked for by name alone, one already removed is made again, from the start
            sub = await relay.js.pull_subscribe_bind(durable=c.name, stream=stream)
            try:
                while True:
                    now = await relay.js.consumer_info(stream, c.name)
                    if not now.num_ack_pending and (past or not now.num_pending):
                        await relay.js.delete_consumer(stream, c.name)
                        return
                    try:
                        msgs = await sub.fetch(16, timeout=1.0)
                    except NatsTimeout:
                        continue
                    for msg in msgs:
                        if msg.metadata.sequence.stream > until:  # the new consumers have it
                            past = True
                            await msg.ack()
                        else:
                            await relay._handle(msg, handler, c.name, TRIES)
            finally:
                await sub.unsubscribe()
        except NotFoundError:
            return  # removed, by us or by another process
        except Exception:
            log.exception("emptying %s failed; retrying", c.name)
            await asyncio.sleep(1)
