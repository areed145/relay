"""The Python client SDK: publish, subscribe, consume durably, request/reply and replay, all in envelopes.

```python
async with Relay("sigint", site="lake", servers=["nats://hub:4222"], registry=registry) as relay:
    await relay.publish("sigint.alert.opened", {"monitor": "m1", "score": 7.2}, entities=["ent_01..."])
    await relay.subscribe("sigint.*.alert.>", on_alert)                  # live, nothing stored
    await relay.consume("sigint.*.alert.>", "dispatch-triage", handle)    # durable: catches up after downtime
    await relay.state("sensor.freezer_temperature")                       # last value, quality and age
```

Publishing checks the payload against the registry before anything is sent, so one bad producer can't quietly break
its consumers. Durable publishes go through JetStream and are deduplicated on the envelope id.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import nats
from nats.aio.client import Client as NATS
from nats.aio.msg import Msg
from nats.aio.subscription import Subscription
from nats.errors import NoRespondersError
from nats.errors import TimeoutError as NatsTimeout
from nats.js import JetStreamContext
from nats.js import api as js_api
from nats.js.errors import NoStreamResponseError, NotFoundError

from .envelope import Envelope, Source, utcnow
from .registry import Registry
from .subjects import RPC_PREFIX, Kind, Subject, SubjectError, check_pattern, matches
from .topology import dlq_subject, domain_stream, site_stream

log = logging.getLogger("relay.client")

Handler = Callable[[Envelope], Awaitable[None]]
Responder = Callable[[Envelope], Awaitable[Any]]

MOVES = "relay-moves"  # a durable's metadata: [[the pattern it had, the stream's last sequence when it changed], ...]
GATHER_S = 5.0  # a domain's stream gets this long to take in what this site's own stream has
GRACE_S = 2.0  # what is in hand when a consumer with ``apart`` is stopped gets this long to finish


class RelayError(RuntimeError):
    pass


class Reject(Exception):
    """Raised by a ``consume`` handler for a message that will never succeed: it goes to dead letters at once."""


class RemoteError(RelayError):
    """The responder to a request raised an error."""


def _copied_from(stream: str, msg: js_api.RawStreamMsg) -> int:
    """Which message of ``stream`` this one is a copy of. NATS writes ``<stream>[:<hash>] <sequence> ...`` on each copy."""
    name, _, rest = (msg.headers or {}).get("Nats-Stream-Source", "").partition(" ")
    return int(rest.split(" ", 1)[0]) if name.split(":")[0] == stream else 0


def _old(msg: js_api.RawStreamMsg) -> bool:
    return msg.time is not None and utcnow() - msg.time > timedelta(seconds=GATHER_S / 2)


def holds_links(version: str) -> bool:
    """Whether this NATS holds what links in to it to that link's limits, all of them, rather than trust the other end."""
    major, minor, patch = (int(x) for x in re.findall(r"\d+", version)[:3])
    return (major, minor, patch) >= (2, 15, 3) or ((major, minor) == (2, 14) and patch >= 10)


def shown(servers: list[str]) -> list[str]:
    """Server addresses as they may be printed or answered: without the user, password or token one may carry."""
    return [re.sub(r"^(\w+://)?.*@", r"\1", s) for s in servers]


def _whole(server: str) -> bool:
    """Whether an address can be taken apart: one with a bare ``/`` or ``#`` in its password can't."""
    try:
        parts = urlsplit(server if "://" in server else f"nats://{server}")
        parts.port  # noqa: B018 - reading it checks it
    except ValueError:
        return False
    return "@" not in parts.path + parts.query + parts.fragment  # else the host came after the bare character


class Relay:
    def __init__(
        self,
        service: str,
        site: str,
        *,
        servers: list[str] | str = "nats://127.0.0.1:4222",
        registry: Registry | None = None,
        validate: bool = True,
        connect_options: dict[str, Any] | None = None,
    ) -> None:
        self.source = Source(service=service, site=site)
        self.servers = [servers] if isinstance(servers, str) else list(servers)
        self.registry = registry
        self.validate = validate and registry is not None
        self.connect_options = connect_options or {}
        self._nc: NATS | None = None
        self._js: JetStreamContext | None = None
        self._tasks: set[asyncio.Task[None]] = set()
        self._found: set[str] = set()  # the domains' streams that are there

    @classmethod
    def from_config(cls, cfg: Any, registry: Registry | None = None, service: str | None = None) -> Relay:
        opts = {
            k: v
            for k, v in {
                "user_credentials": cfg.nats.creds,
                "user": cfg.nats.user,
                "password": cfg.nats.password,
                "token": cfg.nats.token,
            }.items()
            if v
        }
        return cls(service or cfg.service, cfg.site, servers=cfg.nats.servers, registry=registry, connect_options=opts)

    # -- connection ------------------------------------------------------------------------------------------
    async def connect(self, wait: float | None = 10.0) -> Relay:
        """Connect, retrying for up to ``wait`` seconds (``None``: until NATS is up). Once connected, reconnects forever."""
        if self._nc is None:
            for n, server in enumerate(self.servers, 1):
                if not _whole(server):  # nats-py's own error, or the address, could show part of the password
                    raise RelayError(
                        f"NATS address {n} of {len(self.servers)} isn't valid: check its port, and in a user or password "
                        "write / as %2F, # as %23, ? as %3F, @ as %40 and a comma as %2C"
                    )
            opts: dict[str, Any] = {
                "name": str(self.source),
                "max_reconnect_attempts": -1,
                "connect_timeout": 2,
                **self.connect_options,
            }
            try:
                self._nc = await asyncio.wait_for(nats.connect(servers=self.servers, **opts), wait)
            except TimeoutError as e:
                raise RelayError(f"cannot reach NATS at {', '.join(shown(self.servers))} after {wait:.0f}s") from e
            self._js = self._nc.jetstream()
        return self

    async def close(self) -> None:
        for t in list(self._tasks):
            t.cancel()
        for t in list(self._tasks):
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        if self._nc is not None:
            with contextlib.suppress(Exception):
                await self._nc.flush(timeout=1)
            with contextlib.suppress(Exception):
                await self._nc.close()
            self._nc = None
            self._js = None

    async def __aenter__(self) -> Relay:
        return await self.connect()

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    @property
    def nc(self) -> NATS:
        if self._nc is None:
            raise RelayError("not connected: call connect() or use 'async with'")
        return self._nc

    @property
    def js(self) -> JetStreamContext:
        if self._js is None:
            raise RelayError("not connected: call connect() or use 'async with'")
        return self._js

    @property
    def connected(self) -> bool:
        return self._nc is not None and self._nc.is_connected

    # -- building and publishing -----------------------------------------------------------------------------
    def envelope(
        self,
        kind: str,
        data: Any = None,
        *,
        entities: list[str] | tuple[str, ...] = (),
        correlation: str | None = None,
        causation: str | None = None,
        time: datetime | None = None,
        schema: int | None = None,
    ) -> Envelope:
        if schema is None:
            schema = (self.registry.latest(kind) if self.registry else None) or 1
        return Envelope(
            source=self.source,
            kind=kind,
            data=data,
            entities=list(entities),
            correlation=correlation,
            causation=causation,
            time=time or utcnow(),
            schema_version=schema,
        )

    def check(self, env: Envelope) -> None:
        """Raise if this node may not publish ``env``: a site other than its own, or a payload that fails its schema."""
        if env.source.site != self.source.site:
            raise RelayError(f"{self.source} cannot publish as site {env.source.site!r}")
        if self.validate and self.registry is not None:
            self.registry.check(env)

    async def publish(self, kind: str, data: Any = None, *, durable: bool = True, **kw: Any) -> Envelope:
        """Publish one event. Durable (the default) waits for JetStream to store it; ``durable=False`` is fire and forget."""
        return await self.publish_envelope(self.envelope(kind, data, **kw), durable=durable)

    async def publish_envelope(self, env: Envelope, *, durable: bool = True, timeout: float = 5.0) -> Envelope:
        self.check(env)
        env.sent = utcnow()
        subject = str(env.subject)
        if durable:
            try:
                await self.js.publish(subject, env.encode(), headers=env.headers(), timeout=timeout)
            except (NoRespondersError, NoStreamResponseError) as e:
                raise RelayError(
                    f"no stream stores {subject}: is {env.subject.domain!r} in topology.domains, "
                    "and has 'relay streams --apply' run on this node?"
                ) from e
        else:
            await self.nc.publish(subject, env.encode(), headers=env.headers())
        return env

    # -- live subscriptions ----------------------------------------------------------------------------------
    async def subscribe(self, pattern: str, handler: Handler, *, queue: str = "") -> Subscription:
        """Live messages on ``pattern`` while connected. Nothing is stored for you; use ``consume`` for that. A request and
        its answer are between two services: ``>`` leaves them out, and ``rpc.>`` has the requests."""
        check_pattern(pattern)
        requests = pattern.startswith("rpc.")

        async def cb(msg: Msg) -> None:
            if msg.reply.startswith("$JS.ACK."):  # a stored copy on its way to some consumer's inbox, which ">" matches
                return
            if msg.subject.startswith("_INBOX.") or (msg.subject.startswith("rpc.") and not requests):
                return
            env = _decode(msg)
            if env is not None:
                try:
                    await handler(env)
                except Exception:
                    log.exception("handler failed for %s", msg.subject)

        sub = await self.nc.subscribe(pattern, queue=queue, cb=cb)
        await self.nc.flush()
        return sub

    # -- durable consumers -----------------------------------------------------------------------------------
    async def stream_for(self, pattern: str) -> str:
        """The stream to read ``pattern`` from: the domain stream on a hub, otherwise this site's own stream."""
        first = pattern.split(".", 1)[0]
        if first not in ("*", ">"):
            name = domain_stream(first)
            if name in self._found:
                return name
            try:
                await self.js.stream_info(name)
            except NotFoundError:  # asked again the next time: Relay may be about to make it
                pass
            else:
                self._found.add(name)
                return name
        return site_stream(self.source.site)

    async def consume(
        self,
        pattern: str,
        durable: str,
        handler: Handler,
        *,
        stream: str | None = None,
        deliver: str = "new",
        since: datetime | None = None,
        max_deliver: int = 5,
        ack_wait: float = 30.0,
        batch: int = 64,
        apart: Callable[[Envelope], str] | None = None,
    ) -> asyncio.Task[None]:
        """Run ``handler`` on every message on ``pattern``, at least once, under the durable consumer ``durable``.

        A consumer that was down picks up where it left off. ``deliver`` is ``new``, ``all`` or ``since``. A message
        whose handler keeps failing goes to the dead-letter stream after ``max_deliver`` tries.

        A ``durable`` that was made with another pattern on the same stream changes to this one. With ``new`` it keeps
        its place and its order: what it missed on subjects both patterns cover is still handled, and subjects only
        the new one covers start from the change. With ``all`` or ``since`` it starts again from there.

        Messages are handled one after another. With ``apart``, those it gives different names are handled side by side,
        up to ``batch`` at once, and those with the same name still in order. So a handler that waits on something slow
        holds up only what belongs with it, and the broker is told it is still working, however long it takes.
        """
        check_pattern(pattern)
        stream = stream or await self.stream_for(pattern)
        moves = await self._repoint(stream, durable, pattern, keep=deliver == "new")
        policy = {"new": js_api.DeliverPolicy.NEW, "all": js_api.DeliverPolicy.ALL, "since": js_api.DeliverPolicy.BY_START_TIME}[
            deliver
        ]
        cfg = js_api.ConsumerConfig(
            durable_name=durable,
            filter_subject=pattern,
            ack_policy=js_api.AckPolicy.EXPLICIT,
            deliver_policy=policy,
            opt_start_time=since,
            max_deliver=max_deliver,
            ack_wait=ack_wait,
        )
        sub = await self.js.pull_subscribe(pattern, durable=durable, stream=stream, config=cfg)

        working: dict[asyncio.Task[None], str] = {}  # with ``apart``: what is being handled, oldest first

        async def loop() -> None:
            try:
                while True:
                    if len(working) >= batch:
                        await asyncio.wait(working, return_when=asyncio.FIRST_COMPLETED)
                        continue
                    try:
                        msgs = await sub.fetch(batch - len(working), timeout=1.0)
                    except NatsTimeout:
                        continue
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        log.exception("fetch failed for %s; retrying", durable)
                        await asyncio.sleep(1)
                        continue
                    for msg in msgs:
                        if _before_move(msg, moves):
                            await msg.ack()
                            continue
                        if apart is None:
                            await self._handle(msg, handler, durable, max_deliver)
                            continue
                        env = _decode(msg)
                        name = apart(env) if env else ""
                        before = next((t for t, n in reversed(working.items()) if n == name), None)
                        work = self._handle_apart(msg, handler, durable, max_deliver, before, ack_wait / 3)
                        started = asyncio.create_task(work, name=f"relay-handle-{durable}")
                        working[started] = name
                        started.add_done_callback(lambda t: working.pop(t, None))
            finally:
                left = list(working)
                if left:  # one cut off after it did its work, but before it said so, would be done again
                    await asyncio.wait(left, timeout=GRACE_S)
                for t in left:
                    t.cancel()
                await asyncio.gather(*left, return_exceptions=True)
                with contextlib.suppress(Exception):
                    await sub.unsubscribe()

        task = asyncio.create_task(loop(), name=f"relay-consume-{durable}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _repoint(self, stream: str, durable: str, pattern: str, *, keep: bool) -> list[tuple[str, int]]:
        """Give an existing durable ``pattern``: NATS keeps the filter it was made with, whatever is asked for later.

        Returns the changes it is still catching up over. They are kept on the consumer, in the same call that changes
        its filter, so a restart in the middle neither loses nor repeats anything."""
        try:
            info = await self.js.consumer_info(stream, durable)
        except NotFoundError:
            return []
        done = info.ack_floor.stream_seq if info.ack_floor else 0
        meta = {k: v for k, v in (info.config.metadata or {}).items() if not k.startswith("_nats.")}
        moves = [(str(was), int(at)) for was, at in json.loads(meta.get(MOVES, "[]")) if at > done]
        was = info.config.filter_subject
        if was == pattern:
            return moves
        if not keep:
            log.info("%s changes from %s to %s, from the start", durable, was, pattern)
            await self.js.delete_consumer(stream, durable)
            return []
        log.info("%s changes from %s to %s", durable, was, pattern)
        moves.append((was or ">", (await self.js.stream_info(stream)).state.last_seq))
        cfg = replace(info.config, filter_subject=pattern, metadata=meta | {MOVES: json.dumps(moves)})
        await self.js.add_consumer(stream, cfg)
        return moves

    async def _handle_apart(
        self, msg: Msg, handler: Handler, durable: str, max_deliver: int, before: asyncio.Task[None] | None, every: float
    ) -> None:
        """Handle a message once the one ``before`` it is done, telling the broker meanwhile that it isn't forgotten."""

        async def beat() -> None:
            while True:
                await asyncio.sleep(every)
                with contextlib.suppress(Exception):  # the connection is down: the next one may get through
                    await msg.in_progress()

        beating = asyncio.create_task(beat())
        try:
            if before:
                await asyncio.wait([before])
            await self._handle(msg, handler, durable, max_deliver)
        except Exception:
            log.exception("%s couldn't answer for a message; the broker sends it again", durable)
        finally:
            beating.cancel()

    async def _handle(self, msg: Msg, handler: Handler, durable: str, max_deliver: int) -> None:
        env = _decode(msg)
        deliveries = msg.metadata.num_delivered
        if env is None:
            await self.dead_letter(msg, "not a Relay envelope, or not from the site it names", consumer=durable)
            await msg.term()
            return
        try:
            await handler(env)
        except Reject as e:
            await self.dead_letter(msg, f"rejected: {e}", consumer=durable)
            await msg.term()
            return
        except Exception as e:
            log.warning("%s failed on %s (try %d): %s", durable, env.id, deliveries, e)
            if deliveries >= max_deliver:
                await self.dead_letter(msg, f"{type(e).__name__}: {e}", consumer=durable)
                await msg.term()
            else:
                await msg.nak(delay=min(2.0**deliveries, 60.0))
            return
        await msg.ack()

    async def dead_letter(self, msg: Msg, reason: str, *, consumer: str = "") -> None:
        """Park a message that couldn't be handled, with why, on this site's dead-letter stream."""
        headers = {
            "Relay-Dlq-Reason": reason[:500],
            "Relay-Dlq-Subject": msg.subject,
            "Relay-Dlq-Consumer": consumer,
            "Relay-Dlq-Site": self.source.site,
        }
        if msg.headers and "Nats-Msg-Id" in msg.headers:
            headers["Relay-Dlq-Id"] = msg.headers["Nats-Msg-Id"]
        try:
            await self.js.publish(dlq_subject(self.source.site, msg.subject), msg.data, headers=headers)
        except NoRespondersError:
            log.error("dead letter dropped (no DLQ stream): %s %s", msg.subject, reason)

    # -- replay ----------------------------------------------------------------------------------------------
    async def replay(
        self,
        pattern: str,
        *,
        since: datetime | None = None,
        limit: int = 100,
        stream: str | None = None,
        last: bool = False,
    ) -> list[Envelope]:
        """Read stored messages on ``pattern``: from ``since``, from the start, or (``last=True``) the newest ``limit``.

        It has everything this site's stream had when it was asked, or it raises. Messages of other sites are those that
        have reached this node."""
        check_pattern(pattern)
        if stream is None:
            stream = await self.stream_for(pattern)
            await self.gathered(stream, pattern)
        if last:
            cfg = js_api.ConsumerConfig(
                deliver_policy=js_api.DeliverPolicy.BY_START_SEQUENCE,
                opt_start_seq=await self._before_newest(stream, pattern, limit),
                filter_subject=pattern,
                ack_policy=js_api.AckPolicy.NONE,
                inactive_threshold=30.0,
            )
        else:
            cfg = js_api.ConsumerConfig(
                deliver_policy=js_api.DeliverPolicy.BY_START_TIME if since else js_api.DeliverPolicy.ALL,
                opt_start_time=since,
                filter_subject=pattern,
                ack_policy=js_api.AckPolicy.NONE,
                inactive_threshold=30.0,
            )
        sub = await self.js.pull_subscribe(pattern, stream=stream, config=cfg)
        out: list[Envelope] = []
        try:
            left = (await sub.consumer_info()).num_pending or 0
            want, read = left if last else limit, 0
            while left and (read if last else len(out)) < want:
                msgs = await sub.fetch(min(256, left, want - (read if last else len(out))), timeout=GATHER_S)
                read, left = read + len(msgs), msgs[-1].metadata.num_pending
                out.extend(e for e in map(_decode, msgs) if e is not None)
        except NatsTimeout as e:
            raise RelayError(f"{stream} took too long to answer: ask again in a moment") from e
        finally:
            with contextlib.suppress(Exception):
                await sub.unsubscribe()
        return out[-limit:] if last else out

    async def _before_newest(self, stream: str, pattern: str, limit: int) -> int:
        """Where in a stream to start reading for the newest ``limit`` on ``pattern``, and not many more. A subject can be rare,
        so NATS counts what matches from further and further back, and the place is then narrowed down."""
        state = (await self.js.stream_info(stream)).state
        few, back = state.last_seq + 1, limit * 4  # from ``few`` on there are fewer than ``limit``
        while True:
            start = max(state.first_seq, state.last_seq - back + 1, 1)
            count = await self._count_from(stream, pattern, start)
            if count >= limit:
                break
            if start <= max(state.first_seq, 1):
                return start
            few, back = start, back * 8
        while count > limit * 4 and few - start > 1:
            middle = (start + few) // 2
            if (n := await self._count_from(stream, pattern, middle)) >= limit:
                start, count = middle, n
            else:
                few = middle
        return start

    async def _count_from(self, stream: str, pattern: str, start: int) -> int:
        info = await self.js.add_consumer(
            stream,
            js_api.ConsumerConfig(
                deliver_policy=js_api.DeliverPolicy.BY_START_SEQUENCE,
                opt_start_seq=start,
                filter_subject=pattern,
                ack_policy=js_api.AckPolicy.NONE,
                inactive_threshold=30.0,
            ),
        )
        with contextlib.suppress(Exception):  # else it goes by itself
            await self.js.delete_consumer(stream, info.name)
        return info.num_pending or 0

    async def gathered(self, stream: str, pattern: str) -> None:
        """Wait until a domain's stream has this site's messages up to now. It copies them from the site's own stream, which is
        what acknowledged them: at once as a rule, and a moment or more later when the stream or its server has just started."""
        domain, own = pattern.split(".", 1)[0], site_stream(self.source.site)
        if stream != domain_stream(domain):
            return
        mine = f"{domain}.{self.source.site}.>"
        try:
            newest = await self.js.get_last_msg(own, mine)
        except NotFoundError:
            return  # nothing from here, or another site's node
        copied, until = 0, asyncio.get_running_loop().time() + GATHER_S
        while newest.seq and copied < newest.seq:
            try:
                copied = _copied_from(own, await self.js.get_last_msg(stream, mine))
            except NotFoundError:
                # Not copied yet, or no longer kept there, which a site that has been quiet for long looks like. NATS tells
                # them apart: ``active`` is negative until it has begun to copy, and then ``lag`` is what is left.
                link = next((s for s in (await self.js.stream_info(stream)).sources or [] if s.name == own), None)
                if link is None or (_old(newest) and (link.active or 0) >= 0 and not link.lag):
                    return
            if copied >= newest.seq:
                return
            if asyncio.get_running_loop().time() > until:
                raise RelayError(f"{stream} doesn't have the newest messages of {own} yet: ask again in a moment")
            await asyncio.sleep(0.02)

    # -- last values ----------------------------------------------------------------------------------------
    async def state(self, entity: str | None = None, *, site: str | None = None) -> list[dict[str, Any]]:
        """What an entity is now (or every entity): live components with quality, and stale ones. Reads NATS KV."""
        from .state import StateView

        view = StateView(self)
        return await (view.entity(entity, site) if entity else view.entities(site))

    async def sources(self, *, site: str | None = None) -> list[dict[str, Any]]:
        """Each source's liveness: online or offline, since when, and its last heartbeat."""
        from .state import StateView

        return await StateView(self).sources(site)

    async def sites(self) -> list[dict[str, Any]]:
        """Each site's liveness as the hub hears it: online, quiet or unknown, since when. Empty at a leaf."""
        from .state import StateView

        return await StateView(self).sites()

    # -- request / reply -------------------------------------------------------------------------------------
    async def request(self, kind: str, data: Any = None, *, site: str | None = None, timeout: float = 5.0, **kw: Any) -> Envelope:
        """Ask the service that ``serve``s ``kind`` at ``site`` (default this site), and wait for its answer."""
        env = self.envelope(kind, data, **kw)
        self.check(env)
        env.sent = utcnow()
        subject = Kind.parse(kind).subject(site or self.source.site).rpc
        try:
            msg = await self.nc.request(subject, env.encode(), timeout=timeout, headers=env.headers())
        except NoRespondersError as e:
            raise RelayError(f"nobody serves {subject}") from e
        if msg.headers and msg.headers.get("Relay-Error"):
            raise RemoteError(msg.headers["Relay-Error"])
        return Envelope.decode(msg.data)

    async def serve(
        self, kind: str, handler: Responder, *, site: str | None = None, queue: str | None = None, at_once: bool = False
    ) -> Subscription:
        """Answer requests for ``kind``. The handler's return value is the reply's ``data``. They are answered in turn, or side by
        side with ``at_once``, for a handler that may be slow."""
        subject = Kind.parse(kind).subject(site or self.source.site).rpc

        async def cb(msg: Msg) -> None:
            env = _decode(msg)
            # Whoever asks picks where the answer goes, and this node may publish anywhere.
            if not msg.reply.startswith(("_INBOX.", "_R_.")):  # _R_: from another account, whose own inbox NATS keeps
                return
            if env is None:
                await self.nc.publish(msg.reply, b"", headers={"Relay-Error": "not a Relay envelope"})
                return
            try:
                if self.registry is not None:
                    self.registry.check(env)
                result = await handler(env)
                reply = env.reply(env.kind, result, self.source)
                reply.sent = utcnow()
                await self.nc.publish(msg.reply, reply.encode(), headers=reply.headers())
            except Exception as e:
                await self.nc.publish(msg.reply, b"", headers={"Relay-Error": f"{type(e).__name__}: {e}"[:500]})

        answering: set[asyncio.Task[None]] = set()

        async def aside(msg: Msg) -> None:
            task = asyncio.create_task(cb(msg))
            answering.add(task)
            task.add_done_callback(answering.discard)

        sub = await self.nc.subscribe(subject, queue=queue or f"{self.source.service}", cb=aside if at_once else cb)
        await self.nc.flush()
        return sub


def _before_move(msg: Msg, moves: list[tuple[str, int]]) -> bool:
    """Whether ``msg`` was stored before its consumer changed to a pattern that covers it."""
    return any(msg.metadata.sequence.stream <= at and not matches(was, msg.subject) for was, at in moves)


def _decode(msg: Msg) -> Envelope | None:
    """The envelope in ``msg``, or ``None`` for one that is no envelope, or that isn't from the site it names."""
    try:
        env = Envelope.decode(msg.data)
    except Exception:
        log.debug("skipping non-envelope message on %s", msg.subject)
        return None
    try:
        subj = Subject.parse(msg.subject)
    except SubjectError:
        return env
    asked = msg.subject.startswith(f"{RPC_PREFIX}.")  # a request names the site it is for, not the one it is from
    if subj.kind != Kind.parse(env.kind) or (subj.site != env.source.site and not asked):
        log.warning("envelope %s on %s claims %s@%s", env.id, msg.subject, env.kind, env.source.site)
    if asked:
        return env
    # NATS holds a link to its site's subjects, and writes on each copy which stream it is from. It checks neither against the
    # envelope, nor the subject of a copy.
    came = (msg.headers or {}).get("Nats-Stream-Source", "").partition(" ")[0].partition(":")[0]
    if subj.site != env.source.site or (came.startswith("SITE_") and came != site_stream(subj.site)):
        log.warning("envelope %s on %s is refused: it is not from %s", env.id, msg.subject, env.source.site)
        return None
    return env
