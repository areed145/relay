"""The durable consumers behind a list of routes in the config: the pager's, the historian's and ``state.routes``.

A route's consumer is named by a number, ``<prefix>-<n>``. Going by its position alone, a changed, added or moved route
would read another one's pattern or take its place. So a route keeps the consumer that already reads its pattern, a new
pattern gets a consumer of its own, and one that no route reads anymore is emptied and removed.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import replace

from nats.errors import TimeoutError as NatsTimeout
from nats.js import api as js_api

from .client import Handler, Relay

log = logging.getLogger("relay.durables")

UNTIL = "relay-until"  # a retired consumer's metadata: the last sequence it is to handle; the new ones start after it
TRIES, ACK_WAIT = 5, 30.0  # as ``Relay.consume``


async def follow(relay: Relay, prefix: str, patterns: list[str], handler: Handler, *, history: bool) -> list[asyncio.Task[None]]:
    """Read every pattern, each through its own durable, and return the tasks that do.

    With ``history`` a new pattern is read from the start of its stream, so what an old consumer had waiting comes with
    it. Without, it starts from now, and an old consumer first hands ``handler`` what it still had waiting."""
    named = re.compile(re.escape(prefix) + r"-\d+")
    have: dict[tuple[str, str], js_api.ConsumerInfo] = {}
    for s in await relay.js.streams_info():
        if s.config.name and s.state.consumer_count:
            for c in await relay.js.consumers_info(s.config.name):
                if named.fullmatch(c.name):
                    have[s.config.name, c.name] = c
    taken = {name for _, name in have}
    last: dict[str, int] = {}
    for stream in {s for s, _ in have} | {await relay.stream_for(p) for p in patterns}:
        last[stream] = (await relay.js.stream_info(stream)).state.last_seq

    names: dict[str, str] = {}
    for p in dict.fromkeys(patterns):
        stream = await relay.stream_for(p)
        mine = next((k for k, c in have.items() if k[0] == stream and c.config.filter_subject == p and not _until(c)), None)
        if mine:
            names[p] = mine[1]
            del have[mine]
            continue
        n = 0
        while f"{prefix}-{n}" in taken:
            n += 1
        names[p] = f"{prefix}-{n}"
        taken.add(names[p])
        if not history:  # made before the old ones are retired, so a stop in between can't leave a gap
            cfg = js_api.ConsumerConfig(
                durable_name=names[p],
                filter_subject=p,
                ack_policy=js_api.AckPolicy.EXPLICIT,
                deliver_policy=js_api.DeliverPolicy.BY_START_SEQUENCE,
                opt_start_seq=last[stream] + 1,
                max_deliver=TRIES,
                ack_wait=ACK_WAIT,
            )
            await relay.js.add_consumer(stream, cfg)

    tasks = []
    for (stream, name), info in have.items():
        log.info("no route reads %s through %s anymore", info.config.filter_subject, name)
        if history or not patterns:  # with no route left, nothing it has waiting is wanted
            await relay.js.delete_consumer(stream, name)
            continue
        until = _until(info)
        if until is None:
            until = last[stream]
            meta = {k: v for k, v in (info.config.metadata or {}).items() if not k.startswith("_nats.")}
            await relay.js.add_consumer(stream, replace(info.config, metadata=meta | {UNTIL: str(until)}))
        task = asyncio.create_task(_retire(relay, stream, info, until, handler), name=f"relay-retire-{name}")
        relay._tasks.add(task)  # so closing the connection stops it first
        task.add_done_callback(relay._tasks.discard)
        tasks.append(task)
    for p, name in names.items():
        tasks.append(await relay.consume(p, name, handler, deliver="all" if history else "new"))
    return tasks


def _until(info: js_api.ConsumerInfo) -> int | None:
    v = (info.config.metadata or {}).get(UNTIL)
    return None if v is None else int(v)


async def _retire(relay: Relay, stream: str, info: js_api.ConsumerInfo, until: int, handler: Handler) -> None:
    """Handle what a consumer still has waiting up to ``until``, then remove it."""
    name, past = info.name, False
    while relay._nc is not None:  # nats-py turns a cancel into an error once it is closed, so a cancel isn't enough
        try:
            sub = await relay.js.pull_subscribe(info.config.filter_subject or ">", durable=name, stream=stream)
            try:
                while True:
                    now = await relay.js.consumer_info(stream, name)
                    if not now.num_ack_pending and (past or not now.num_pending):
                        await relay.js.delete_consumer(stream, name)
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
                            await relay._handle(msg, handler, name, TRIES)
            finally:
                await sub.unsubscribe()
        except Exception:
            log.exception("emptying %s failed; retrying", name)
            await asyncio.sleep(1)
