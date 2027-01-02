"""The service functions behind the HTTP API, the MCP server and the console, in one place.

``RelayService`` owns a node's connection, registry and guard. The FastAPI routes and the MCP tools are thin
wrappers over its methods, so an agent and a person see the same operations.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from nats.errors import Error as NatsError
from nats.errors import NoRespondersError
from nats.errors import TimeoutError as NatsTimeout
from nats.js import api as js_api
from nats.js.errors import NotFoundError, ServiceUnavailableError

from .by_project import ByProject
from .client import Reject, Relay, RelayError, _decode, shown
from .config import Config, Role, parse_duration
from .envelope import Envelope, Source, made_at
from .joins import Door, Joins
from .modes import ModeKeeper
from .pieces import PieceKeeper
from .reach import READ, Teller
from .registry import Registry
from .sites import SiteKeeper
from .space import SpaceWatch
from .state import StateKeeper, StateView
from .store import open_store
from .subjects import Kind, Subject, SubjectError, check_pattern
from .topology import apply as apply_streams
from .topology import dlq_stream, domain_stream, plan, site_stream

if TYPE_CHECKING:
    from .bridges.notify import NotifyBridge
    from .reach import Reach

log = logging.getLogger("relay.service")

# How many messages are read in each domain to find a chain: from when it began, and the newest. NATS can't pick messages
# by a header, and reading 5000 takes about 0.2 s, so these keep the whole answer within the 3 s Conn waits.
CHAIN_SCAN, CHAIN_NEWEST = 5000, 1000
CHAIN_WAIT_S = 10.0
HISTORY_MIN = 60  # minutes of messages per second that a node remembers


def _row(e: Envelope) -> dict[str, Any]:
    return e.model_dump(mode="json", by_alias=True) | {"subject": str(e.subject)}


@dataclass
class Traffic:
    """Who publishes what: counts and recent rate per (source, kind), from everything the guard reads."""

    counts: Counter[tuple[str, str]] = field(default_factory=Counter)
    rejected: Counter[tuple[str, str]] = field(default_factory=Counter)
    last_seen: dict[tuple[str, str], str] = field(default_factory=dict)
    recent: deque[float] = field(default_factory=lambda: deque(maxlen=10_000))
    started: float = field(default_factory=time.monotonic)
    minutes: deque[tuple[int, Counter[str]]] = field(default_factory=lambda: deque(maxlen=HISTORY_MIN + 1))
    # ^ each minute since the start, whatever happens to the clock on the wall, with how many came from each source

    def see(self, env: Envelope, ok: bool) -> None:
        key = (str(env.source), env.kind)
        self.counts[key] += 1
        if not ok:
            self.rejected[key] += 1
        self.last_seen[key] = env.time.isoformat()
        self.recent.append(time.monotonic())
        minute = int((time.monotonic() - self.started) // 60)
        if not self.minutes or minute > self.minutes[-1][0]:
            self.minutes.append((minute, Counter()))
        self.minutes[-1][1][str(env.source)] += 1

    def history(self) -> dict[str, Any]:
        """Each source's messages per second in each whole minute of the last hour, the busiest source first. Null is what
        it doesn't know: before the node started, and its first minute, when it reads what came while it was away. Kept in
        memory only, so it starts again with the node."""
        ran = time.monotonic() - self.started
        end, whole = int(ran // 60), 1
        begin = end - HISTORY_MIN
        seen = {m: by for m, by in self.minutes if max(begin, whole) <= m < end}
        total: Counter[str] = Counter()
        for by in seen.values():
            total.update(by)
        none: Counter[str] = Counter()
        return {
            "step_s": 60,
            "until": datetime.fromtimestamp(round(time.time() - ran % 60), UTC).isoformat(),
            "minutes": HISTORY_MIN,
            "counted": min(max(end - whole, 0), HISTORY_MIN),
            "sources": [
                {
                    "source": s,
                    "per_s": [round(seen.get(m, none)[s] / 60, 3) if m >= whole else None for m in range(begin, end)],
                }
                for s, _ in total.most_common()
            ],
        }

    def rate(self, window: float = 60.0) -> float:
        cutoff = time.monotonic() - window
        return sum(1 for t in self.recent if t >= cutoff) / window

    def table(self) -> list[dict[str, Any]]:
        return [
            {"source": s, "kind": k, "count": n, "rejected": self.rejected.get((s, k), 0), "last": self.last_seen.get((s, k))}
            for (s, k), n in self.counts.most_common()
        ]


class RelayService:
    def __init__(self, cfg: Config, registry: Registry | None = None) -> None:
        self.cfg = cfg
        self.registry = registry or Registry(open_store(cfg.store), cfg.registry.mode)
        if cfg.registry.paths:
            self.registry.load_files(cfg.registry.paths)
        self.relay = Relay.from_config(cfg, self.registry)
        self.traffic = Traffic()
        self._chains = asyncio.Lock()
        self.state = StateView(self.relay)
        self.modes = ModeKeeper(self.relay, cfg)
        self.keeper = StateKeeper(self.relay, cfg, self.state, self.modes if cfg.modes else None)
        self.space = SpaceWatch(self.relay, cfg.space)
        self.pieces = PieceKeeper(self.relay, cfg, self.registry.store, lambda: self.reach().pager)
        self.joins = Joins(cfg, self.registry.store)
        self.site_keeper = SiteKeeper(self.relay, cfg, self.state, self.space, self.pieces)
        self._guard_tasks: list[asyncio.Task[None]] = []
        self.teller = Teller(self.registry.store)
        self.pager: NotifyBridge | None = None  # the running one, when this node runs it
        self._reach: Reach | None = None
        self.started = time.time()

    # -- lifecycle -------------------------------------------------------------------------------------------
    async def start(self, *, streams: bool = True, guard: bool = True) -> None:
        if streams:  # before NATS is there, since NATS may be what stopped
            await self.pieces.start()
        await self.relay.connect(wait=None)
        if streams:
            await self._streams()
        if guard:
            await self.start_guard()
        if self.cfg.state.enabled and streams:
            await self.keeper.start()
            if self.cfg.modes:
                await self.modes.start()
        if self.cfg.liveness.enabled and streams:
            await self.site_keeper.start()
        if self.cfg.joins and streams:
            await Door(self.joins).start(self.cfg.http.host, self.cfg.joins.port)
        if self.cfg.topology.role is Role.HUB and streams:
            await self.relay.serve(READ, self._tell_reach)

    async def _tell_reach(self, env: Envelope) -> dict[str, Any]:
        """At the hub: a site that delivers its own pages asks how people chose to be reached."""
        mark = env.data.get("mark") if isinstance(env.data, dict) else None
        return await self.teller.answer(mark)

    async def _streams(self) -> None:
        """Have the streams there. While NATS stores nothing this waits, as for NATS itself: a Relay that ended and was started
        again each time would forget since when, and page nobody."""
        while True:
            try:
                await apply_streams(self.relay.js, self.cfg)
                return
            except (ServiceUnavailableError, NoRespondersError, NatsTimeout) as e:
                log.warning("NATS can't store messages (%s), will retry", type(e).__name__)
            await asyncio.sleep(2)

    async def stop(self) -> None:
        for t in self._guard_tasks + self.keeper.tasks + self.modes.tasks + self.site_keeper.tasks:
            t.cancel()
        if self.joins.door:
            await self.joins.door.stop()
        await self.pieces.stop()
        self.teller.close()
        await self.relay.close()

    async def start_guard(self) -> None:
        """Check every stored message against the registry; park the ones that fail on the dead-letter stream."""
        streams = (
            [domain_stream(d) for d in sorted(self.cfg.topology.domains)]
            if self.cfg.topology.role is not Role.LEAF
            else [site_stream(self.cfg.site)]
        )
        for name in streams:
            pattern = ">" if name.startswith("RELAY_") else f"*.{self.cfg.site}.*.*"
            self._guard_tasks.append(
                await self.relay.consume(pattern, f"relay-guard-{self.cfg.site}", self._guard, stream=name, deliver="new")
            )

    async def _guard(self, env: Envelope) -> None:
        errors = self.registry.errors(env)
        if env.subject.site not in self.cfg.topology.sites:
            errors.append(f"site {env.source.site!r} is not one of this deployment's sites")
        self.traffic.see(env, not errors)
        if errors:
            raise Reject("; ".join(errors))

    # -- info ------------------------------------------------------------------------------------------------
    def info(self) -> dict[str, Any]:
        return {
            "deployment": self.cfg.deployment,
            "site": self.cfg.site,
            "role": self.cfg.topology.role.value,
            "sites": self.cfg.topology.sites,
            "domains": sorted(self.cfg.topology.domains),
            "registry_mode": self.registry.mode.value,
            "kinds": len(self.registry.kinds()),
            "nats": {"servers": shown(self.cfg.nats.servers), "connected": self.relay.connected},
            "uptime_s": round(time.time() - self.started),
            "rate_per_s": round(self.traffic.rate(), 3),
        }

    # -- registry --------------------------------------------------------------------------------------------
    def kinds(self) -> list[dict[str, Any]]:
        return [k.as_dict() for k in self.registry.kinds()]

    def kind(self, kind: str) -> dict[str, Any] | None:
        kd = self.registry.get(kind)
        return kd.as_dict() if kd else None

    def schema(self, kind: str, version: int | None = None) -> dict[str, Any] | None:
        kd = self.registry.get(kind)
        return kd.json_schema(version) if kd else None

    def register_kind(self, kind: str, version: int, schema: dict[str, Any], description: str = "") -> dict[str, Any]:
        return self.registry.register(kind, version, schema, description).as_dict()

    def validate(self, kind: str, data: Any, schema: int | None = None) -> dict[str, Any]:
        env = Envelope(
            source=Source(service="check", site=self.cfg.site),
            kind=kind,
            data=data,
            schema_version=schema or self.registry.latest(kind) or 1,
        )
        errors = self.registry.errors(env)
        return {"ok": not errors, "kind": kind, "schema": env.schema_version, "errors": errors}

    # -- how people are reached ------------------------------------------------------------------------------
    def reach(self) -> Reach:
        """How each person is reached, through the first ``notify`` bridge that delivers pages. A node that doesn't run it
        (the MCP server, the command line, a bridge on its own) reads the same config and store. One without routes
        delivers what this node says itself (``pieces.py``)."""
        from .bridges import build
        from .bridges.notify import NotifyBridge
        from .reach import Reach

        if self._reach is None or (self.pager and self._reach.pager is not self.pager):
            pager = self.pager
            for bc in self.cfg.bridges if pager is None else []:
                if bc.pages:
                    try:
                        built = build(self.relay, bc)
                    except ValueError as e:
                        raise LookupError(str(e)) from e
                    if isinstance(built, NotifyBridge):
                        built.store, pager = self.registry.store, built
                        break
            if pager is None:
                raise LookupError("this Relay delivers no pages: it has no notify bridge with a page route")
            self._reach = Reach(pager, self.registry.store, hub=self.cfg.topology.hub_site if pager.from_hub else None)
        return self._reach

    # -- messages --------------------------------------------------------------------------------------------
    async def publish(
        self,
        kind: str,
        data: Any,
        *,
        service: str = "http",
        entities: list[str] | None = None,
        correlation: str | None = None,
        causation: str | None = None,
        time: datetime | None = None,
        schema: int | None = None,
        durable: bool = True,
    ) -> Envelope:
        if Kind.parse(kind).domain == "relay":  # others act on those: a site back, a watch turned off
            raise ValueError(f"{kind}: only Relay itself says that")
        env = Envelope(
            source=Source(service=service, site=self.cfg.site),
            kind=kind,
            data=data,
            entities=entities or [],
            correlation=correlation,
            causation=causation,
            schema_version=schema or self.registry.latest(kind) or 1,
            **({"time": time} if time else {}),
        )
        return await self.relay.publish_envelope(env, durable=durable)

    async def messages(
        self,
        pattern: str = ">",
        *,
        since: datetime | None = None,
        limit: int = 100,
        last: bool = True,
        correlation: str | None = None,
        project: str | None = None,
    ) -> list[dict[str, Any]]:
        """Stored messages on ``pattern``, of one ``project`` if that is given. With ``correlation``, only one chain, whatever
        the project: the messages that carry it, and the one whose id started it (an alert, its case, its page and its
        commands). It looks through each domain's
        ``CHAIN_NEWEST``, and the ``CHAIN_SCAN`` from ``since``, or from when the chain's id was made, however old that is.

        It has everything that was asked for, or it raises ``RelayError``: a part is never given as the whole."""
        try:
            if project and not correlation:
                of = await self.by_project()
                if of.names != {project}:
                    return [_row(e) for e in await of.messages(project, pattern, since, limit, last)]
            return await self._messages(pattern, since, limit, last, correlation)
        except (NatsError, TimeoutError) as e:
            raise RelayError(f"NATS didn't answer as it should ({type(e).__name__}): ask again in a moment") from e

    async def _messages(
        self, pattern: str, since: datetime | None, limit: int, last: bool, correlation: str | None
    ) -> list[dict[str, Any]]:
        if correlation:
            check_pattern(pattern)
            asked = since is not None
            if since is None and (born := made_at(correlation)):
                since = born - timedelta(minutes=5)  # the clocks of two machines differ a little
            # one after the other, so that several at once don't all take too long; a queue nobody waits for any more ends
            async with asyncio.timeout(CHAIN_WAIT_S), self._chains:
                got = await asyncio.gather(*(self._chain(p, correlation, since, asked) for p in self.by_domain(pattern)))
            chain = sorted((e for some in got for e in some), key=lambda e: e.id)
            return [_row(e) for e in (chain[-limit:] if last else chain[:limit])]
        check_pattern(pattern)
        if pattern.split(".")[0] in ("*", ">"):
            newest = last and since is None
            got = await asyncio.gather(
                *(self.relay.replay(p, since=since, limit=limit, last=newest) for p in self.by_domain(pattern))
            )
            envs = sorted((e for some in got for e in some), key=lambda e: e.id)
            envs = envs[-limit:] if last else envs[:limit]
        else:
            envs = await self.relay.replay(pattern, since=since, limit=limit, last=last and since is None)
        return [_row(e) for e in envs]

    def by_domain(self, pattern: str) -> list[str]:
        """``pattern`` once for each domain it covers, because each has a stream of its own."""
        first, _, rest = pattern.partition(".")
        if first not in ("*", ">"):
            return [pattern]
        own = [] if self.cfg.topology.role is Role.LEAF else ["relay"]  # what the hub says about its sites
        return [f"{d}.{rest or '>'}" for d in sorted([*self.cfg.topology.domains, *own])]

    async def _chain(self, pattern: str, correlation: str, since: datetime | None, asked: bool) -> list[Envelope]:
        """One domain's part of a chain: from ``since``, then the newest if there is more than that and the caller didn't
        ask for that start. With no start to go by, it looks further back."""
        stream = await self.relay.stream_for(pattern)
        await self.relay.gathered(stream, pattern)
        found: dict[str, Envelope] = {}
        reads: list[tuple[int, dict[str, Any]]] = []
        if since is not None:
            reads.append((CHAIN_SCAN, {"deliver_policy": js_api.DeliverPolicy.BY_START_TIME, "opt_start_time": since}))
        if not asked:
            back = CHAIN_NEWEST if since is not None else CHAIN_NEWEST * 4
            newest = max(1, (await self.relay.js.stream_info(stream)).state.last_seq - back + 1)
            reads.append((back, {"deliver_policy": js_api.DeliverPolicy.BY_START_SEQUENCE, "opt_start_seq": newest}))
        for most, start in reads:
            cfg = js_api.ConsumerConfig(
                filter_subject=pattern, ack_policy=js_api.AckPolicy.NONE, inactive_threshold=30.0, **start
            )
            sub = await self.relay.js.pull_subscribe(pattern, stream=stream, config=cfg)
            left, read = 1, 0
            try:
                left = (await sub.consumer_info()).num_pending or 0
                while left and read < most:
                    msgs = await sub.fetch(min(500, left, most - read), timeout=2)
                    read, left = read + len(msgs), msgs[-1].metadata.num_pending
                    for m in msgs:
                        h = m.headers or {}
                        if "Relay-Kind" in h and correlation not in (h.get("Relay-Correlation"), h.get("Nats-Msg-Id")):
                            continue  # its headers say it is another chain's, without parsing it
                        env = _decode(m)
                        if env is not None and correlation in (env.correlation, env.id):
                            found[env.id] = env
            except NatsTimeout as e:
                raise RelayError(f"{stream} took too long to answer: ask again in a moment") from e
            finally:
                with contextlib.suppress(Exception):
                    await sub.unsubscribe()
            if not left:
                break
        return list(found.values())

    # -- streams and consumers -------------------------------------------------------------------------------
    async def streams(self) -> list[dict[str, Any]]:
        out = []
        for p in plan(self.cfg):
            try:
                si = await self.relay.js.stream_info(p.name)
            except NotFoundError:
                out.append({"name": p.name, "exists": False, "plan": p.describe()})
                continue
            st = si.state
            sources = [{"name": s.name, "lag": s.lag, "active_s": s.active} for s in (si.sources or [])]
            out.append(
                {
                    "name": p.name,
                    "exists": True,
                    "plan": p.describe(),
                    "messages": st.messages,
                    "bytes": st.bytes,
                    "max_bytes": si.config.max_bytes if (si.config.max_bytes or 0) > 0 else None,
                    "first_seq": st.first_seq,
                    "last_seq": st.last_seq,
                    "consumers": st.consumer_count,
                    "sources": sources,
                }
            )
        return out

    async def consumers(self) -> list[dict[str, Any]]:
        out = []
        for s in await self.streams():
            if not s.get("exists"):
                continue
            for ci in await self.relay.js.consumers_info(s["name"]):
                c = ci.config
                if not c.durable_name:  # replays and console reads, not consumers anyone runs
                    continue
                out.append(
                    {
                        "stream": s["name"],
                        "name": ci.name,
                        "filter": c.filter_subject,
                        "pending": ci.num_pending,
                        "ack_pending": ci.num_ack_pending,
                        "redelivered": ci.num_redelivered,
                        "waiting": ci.num_waiting,
                        "delivered_seq": ci.delivered.stream_seq if ci.delivered else None,
                    }
                )
        return sorted(out, key=lambda c: -int(c["pending"] or 0))

    async def dead_letters(self, limit: int = 50) -> list[dict[str, Any]]:
        name = dlq_stream() if self.cfg.topology.role is not Role.LEAF else dlq_stream(self.cfg.site)
        try:
            info = await self.relay.js.stream_info(name)
        except NotFoundError:
            return []
        start = max(1, info.state.last_seq - limit + 1)
        if not info.state.messages:
            return []
        sub = await self.relay.js.pull_subscribe(
            ">",
            stream=name,
            config=js_api.ConsumerConfig(
                deliver_policy=js_api.DeliverPolicy.BY_START_SEQUENCE,
                opt_start_seq=start,
                ack_policy=js_api.AckPolicy.NONE,
                inactive_threshold=30.0,
            ),
        )
        out: list[dict[str, Any]] = []
        try:
            while len(out) < limit:
                try:
                    msgs = await sub.fetch(limit - len(out), timeout=0.5)
                except NatsTimeout:
                    break
                for m in msgs:
                    h = m.headers or {}
                    out.append(
                        {
                            "seq": m.metadata.sequence.stream,
                            "subject": h.get("Relay-Dlq-Subject"),
                            "reason": h.get("Relay-Dlq-Reason"),
                            "consumer": h.get("Relay-Dlq-Consumer"),
                            "site": h.get("Relay-Dlq-Site"),
                            "id": h.get("Relay-Dlq-Id"),
                            "time": m.metadata.timestamp.isoformat() if m.metadata.timestamp else None,
                            "body": m.data.decode(errors="replace")[:4000],
                        }
                    )
                if msgs and msgs[-1].metadata.num_pending == 0:
                    break
        finally:
            with contextlib.suppress(Exception):
                await sub.unsubscribe()
        return list(reversed(out))

    # -- last values and liveness ----------------------------------------------------------------------------
    @property
    def heartbeat(self) -> float:
        return parse_duration(self.cfg.state.heartbeat).total_seconds()

    async def entity_state(self, entity: str, site: str | None = None) -> list[dict[str, Any]]:
        """One entity's live components (and stale ones), by Lattice id or by the source's own name for it."""
        return await self.state.entity(entity, site)

    async def by_project(self) -> ByProject:
        """Which project each site is part of, as it is now."""
        return await ByProject.read(self)

    async def projects(self) -> list[dict[str, Any]]:
        """The projects whose sites this node hears, its own first: with their sites, whether it is an exercise, and how many
        sites and sources of it are ``open``: not heard, or nearly out of room."""
        return await (await self.by_project()).listed()

    async def entities_state(self, site: str | None = None, project: str | None = None) -> list[dict[str, Any]]:
        of = await self.by_project() if project else None
        return await self.state.entities(site, (lambda s: of.of_site(s) == project) if of else None)

    async def sources(self, site: str | None = None, project: str | None = None) -> list[dict[str, Any]]:
        """Every source's liveness: online or offline, since when, and its last heartbeat."""
        rows = await self.state.sources(site)
        return (await self.by_project()).rows(project, rows) if project else rows

    async def sites(self, project: str | None = None) -> list[dict[str, Any]]:
        """Every site's liveness as this hub hears it: online, quiet or unknown, since when, and its last heartbeat."""
        rows = await self.state.sites()
        return (await self.by_project()).rows(project, rows) if project else rows

    def piece_rows(self) -> list[dict[str, Any]]:
        """Every watch on a piece of Ops OS: whether it is up, who is told when it stops, and what a person changed."""
        return self.pieces.rows()

    async def site_modes(self) -> list[dict[str, Any]]:
        """Each site's operating mode, as its control layer last said it. Empty when the config names none."""
        return await self.modes.all()

    async def thing_modes(self) -> list[dict[str, Any]]:
        """The operating mode of each thing that has one of its own, such as a well in workover."""
        return await self.modes.things()

    async def report_source(self, service: str, status: str, reason: str | None = None) -> dict[str, Any]:
        """Record a source going online or offline (or a heartbeat), and say so live on ``relay.<site>.source.*``."""
        st = await self.state.set_source(self.cfg.site, service, status, interval=self.heartbeat, reason=reason)
        if st.since == st.last_seen:  # a change, not a heartbeat
            with contextlib.suppress(Exception):
                await self.relay.publish(f"relay.source.{status}", {"source": service, "reason": reason}, durable=False)
        return st.view(st.last_seen)

    def subject_of(self, kind: str, site: str | None = None) -> str:
        try:
            return str(Kind.parse(kind).subject(site or self.cfg.site))
        except SubjectError:
            return str(Subject.parse(kind))
