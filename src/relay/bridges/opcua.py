"""OPC UA bridge: the tags of a control system become messages at its site, with their quality and the device's own time.

Connects to an OPC UA server (a SCADA platform, a gateway or a controller that has one) and subscribes to its values::

    - name: northfield-scada
      type: opcua
      url: opc.tcp://scada.field.example:4840
      service: scada
      nodes:
        - under: "nsu=urn:field:northfield;s=Wells"     # every variable below this folder
          match: ["*.casing_p", "*.tubing_p"]           # of the tags that gives, only these; default all
        - node: "nsu=urn:field:northfield;s=GLC.header_p"
          tag: GLC.header_p                             # default: the node's own string id, else its name
          deadband: 0.5                                 # ignore changes smaller than this
      security: {policy: Basic256Sha256, certificate: /etc/relay/opcua.pem, key: /etc/relay/opcua.key}
      user: relay-read
      password_env: SCADA_PASSWORD
      entities: {lattice: "http://lattice:8095", namespace: field, scheme: scada_tag}

Each value goes out as ``scada.tag.changed``: ``tag``, ``value``, ``quality``, when it ``changed``, the ``component`` it is
(``casing_p``, the last part of the tag) and its ``attributes``, with the unit and OPC UA's own status. The envelope's time is the
source's. A value of ``bad`` quality is sent as null: OPC UA says that a client shouldn't use it, and then a reader that forgets
to look at the quality can't.

**A link that drops.** While the server can't be reached the source is offline. On each connection the bridge reads, from the
server's own history, what each tag did since the last value that went out, oldest first, and then goes on live. A tag that
the server keeps no history of starts again from its present value. Relay's last values say where to go on after a restart.

**Late data.** A radio that comes back sends what it had stored, and the server puts it in its history without telling anyone.
When a tag is good again the bridge reads the gap, after ``settle`` and once more after ten times that.

**A value that doesn't change** isn't sent by OPC UA. ``reread_every`` says it again, as of when the server last vouched for it.

**Read only.** The bridge browses, reads, subscribes and reads history. Writing to a controller is control, and belongs to Helm.
Give it a sign-in that can't write: it warns when the one it has could.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import os
import time
from collections import deque
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING, Any, TypeVar
from urllib.parse import urlsplit

from ..config import parse_duration
from ..envelope import Envelope, Source, utcnow
from ..registry import Mode
from . import Bridge
from .templating import fill

if TYPE_CHECKING:
    from asyncua import Client, Node, ua
    from asyncua.common.subscription import Subscription

KIND = "scada.tag.changed"
RETRY_S = 15.0  # after a message couldn't be published, how long until the next try
PROBE_S = 5.0  # how often the server is asked how it is
ANSWER_S = 10.0  # how long an answer may take, over a slow radio too
AT_ONCE = 8  # tags whose history is read side by side
CHUNK = 200  # nodes in one request: many servers have a limit
HELD = 1000  # values of one tag that wait while its history is read, or while NATS is away
CLOCK_AHEAD = timedelta(minutes=1)
RUNNING = 0  # OPC UA's ServerState
OVERFLOW = 0x480  # a status's bits that say the server had more values than it could keep for us

Key = tuple[datetime | None, int, str]
T = TypeVar("T")


class Lost(ConnectionError):
    """The session is over; its text says why."""


class Changed(Exception):
    """The server has other tags than when we connected."""


@dataclass(frozen=True, slots=True)
class Rule:
    """One entry of ``nodes``: a node, or every variable ``under`` one."""

    node: str
    under: bool
    match: tuple[str, ...] = ()
    tag: str | None = None
    component: str | None = None
    unit: str | None = None
    deadband: float = 0.0

    @classmethod
    def parse(cls, given: Any) -> Rule:
        if not isinstance(given, dict) or ("node" in given) == ("under" in given):
            raise ValueError(f"each of nodes has either node or under: {given!r}")
        extra = set(given) - {"node", "under", "match", "tag", "component", "unit", "deadband"}
        if extra:
            raise ValueError(f"nodes: unknown {', '.join(sorted(extra))}")
        match = given.get("match") or []
        return cls(
            node=str(given.get("node") or given.get("under")),
            under="under" in given,
            match=(match,) if isinstance(match, str) else tuple(str(m) for m in match),
            tag=given.get("tag"),
            component=given.get("component"),
            unit=given.get("unit"),
            deadband=float(given.get("deadband") or 0.0),
        )


@dataclass(slots=True)
class Tag:
    """One tag, and how far it has been said. It outlives a connection, so that the next one knows where to go on."""

    name: str
    node: Node
    component: str
    unit: str = ""
    deadband: float = 0.0
    history: bool = False  # the server keeps it
    until: datetime | None = None  # the source time of the newest value that went out
    floor: datetime | None = None  # after a restart: what went out before it, known by its time alone
    said: datetime | None = None  # the newest time that went out, of a value that was only said again too
    again: bool = False  # to be said again soon
    last: tuple[int, str] | None = None  # the newest value's status and value
    good: datetime | None = None  # the newest good one, while the tag isn't good
    poor: bool = False
    behind: bool = True  # something may be missing: live values wait until it is read
    lost: bool = False  # more came than could wait
    held: deque[ua.DataValue] = field(default_factory=lambda: deque(maxlen=HELD))
    recent: deque[Key] = field(default_factory=lambda: deque(maxlen=100))


@dataclass(slots=True)
class Gap:
    """A stretch of a tag's history to read again."""

    tag: Tag
    start: datetime
    end: datetime
    due: float
    done: set[Key] = field(default_factory=set)


def plain(value: Any) -> Any:
    """An OPC UA value as JSON can carry it."""
    if value is None or isinstance(value, bool | str):
        return value
    if isinstance(value, int):
        return int(value)  # an enumeration is its number
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, list | tuple):
        return [plain(v) for v in value]
    text = getattr(value, "Text", None)  # LocalizedText
    return text if isinstance(text, str) else str(value)


def status_of(dv: ua.DataValue) -> int:
    return dv.StatusCode.value if dv.StatusCode is not None else 0


def value_of(dv: ua.DataValue) -> tuple[Any, str, str]:
    """``(value, quality, status)``. A bad value is null, and so is one that isn't a number, such as NaN."""
    from asyncua.ua.status_codes import get_name_and_doc

    code = status_of(dv)
    quality = {0: "good", 1: "uncertain"}.get(code >> 30, "bad")
    status = get_name_and_doc(code & 0xFFFF0000)[0]
    raw = dv.Value.Value if dv.Value is not None else None
    value = plain(raw)
    if value is None and quality != "bad":
        quality, status = "bad", f"{status}: {'not a number' if isinstance(raw, float) else 'no value'}"
    return (None if quality == "bad" else value), quality, status


def key_of(dv: ua.DataValue) -> Key:
    return dv.SourceTimestamp, *_said(dv)


def _said(dv: ua.DataValue) -> tuple[int, str]:
    code = status_of(dv) & 0xFFFF0000
    bad = code >> 31  # one that is bad may have its number in the history and none live
    return code, "" if bad else json.dumps(plain(dv.Value.Value if dv.Value is not None else None))


def _chunks(items: Sequence[T]) -> list[Sequence[T]]:
    return [items[i : i + CHUNK] for i in range(0, len(items), CHUNK)]


class OpcUaBridge(Bridge):
    type = "opcua"
    reports_liveness = True

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        try:
            url = urlsplit(str(self.options.get("url", "")))
            if url.scheme != "opc.tcp" or not url.hostname:
                raise ValueError("url must look like opc.tcp://host:4840")
            if url.username or url.password:
                raise ValueError("give the sign-in as user and password_env, not in the url")
            self.rules = [Rule.parse(n) for n in self.options.get("nodes") or []]
            if not self.rules:
                raise ValueError("nodes must say what to read")
            self.reach = parse_duration(self.options.get("catch_up", "1d"))
            self.settle = parse_duration(self.options.get("settle", "1m")).total_seconds()
            every = self.options.get("reread_every", "30m")
            self.reread = parse_duration(every) if every else None
            if self.reread is not None and self.reread <= timedelta(0):
                raise ValueError("reread_every must be more than zero, or null for never")
            self.rescan = parse_duration(self.options.get("rescan", "1h")).total_seconds()
            self.sample_ms = parse_duration(self.options.get("sample", "1s")).total_seconds() * 1000
            self.queue = int(self.options.get("queue", 100))
            security = self.options.get("security") or {}
            if security and not {"policy", "certificate", "key"} <= set(security):
                raise ValueError("security needs policy, certificate and key")
        except (TypeError, ValueError) as e:
            raise ValueError(f"bridge {self.name!r}: {e}") from None
        self.tags: dict[str, Tag] = {}
        self.missing: dict[str, str] = {}  # what is configured and the server won't give, and why
        self.gaps: list[Gap] = []
        self.wake = asyncio.Event()
        self.skew = timedelta(0)  # how far the server's clock is ahead of ours
        self.blocked = 0.0  # NATS took nothing: not before this, by the monotonic clock
        self.warned: set[str] = set()

    def describe(self) -> dict[str, Any]:
        behind = sum(t.behind for t in self.tags.values())
        return super().describe() | {"tags": len(self.tags), "behind": behind, "missing": dict(self.missing)}

    def _once(self, key: str, text: str, *args: Any) -> None:
        if key not in self.warned:
            self.warned.add(key)
            self.log.warning(text, *args)

    # -- connecting ------------------------------------------------------------------------------------------
    async def run(self) -> None:
        try:
            import asyncua  # noqa: F401
        except ImportError:
            raise RuntimeError(f"bridge {self.name!r} needs the opcua extra: pip install 'relay-bus[opcua]'") from None
        logging.getLogger("asyncua").setLevel(logging.CRITICAL)  # it logs each lost link many times over; one line here says it
        password = self.options.get("password_env")
        if password and not os.environ.get(password):
            raise ValueError(f"bridge {self.name!r}: {password} isn't set in the environment")
        known, delay = await self._remembered(), 1.0
        while True:
            try:
                await self._session(known)
            except Changed:
                self.log.info("the server's tags changed; subscribing again")
                continue
            except asyncio.CancelledError:
                raise
            except Exception as e:
                why = _reason(e)
                if self.status == "online":
                    delay = 1.0
                self.log.warning("opc ua connection lost (%s); retrying in %.0fs", why, delay)
                await self.offline(f"connection lost: {why}"[:200])
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30.0)

    async def _remembered(self) -> dict[str, tuple[datetime, datetime]]:
        """Per tag, the source time of the last value that went out before a restart, and the time it was last said as
        of, from Relay's last values."""
        from ..state import StateView

        try:
            rows = await StateView(self.relay).components(self.relay.source.site)
        except Exception as e:
            self.log.warning("could not read the last values, so nothing is caught up on this start: %s", e)
            return {}
        return {c.ref: (c.changed or c.time, c.time) for c in rows if c.source == self.service and c.ref}

    async def _client(self) -> Client:
        from asyncua import Client, ua
        from asyncua.crypto import security_policies

        client = Client(str(self.options["url"]), timeout=ANSWER_S, watchdog_intervall=PROBE_S)
        client.name = client.description = "Relay"
        if uri := self.options.get("application_uri"):
            client.application_uri = str(uri)
        if security := self.options.get("security"):
            policy = getattr(security_policies, f"SecurityPolicy{security['policy']}", None)
            mode = getattr(ua.MessageSecurityMode, str(security.get("mode", "SignAndEncrypt")), None)
            if policy is None or mode is None:
                raise ValueError(f"no such security policy or mode: {security['policy']}, {security.get('mode')}")
            server = security.get("server_certificate")
            if not server:
                self._once("server", "no server_certificate in security: any server that answers at the url is believed")
            await client.set_security(policy, security["certificate"], security["key"], server_certificate=server, mode=mode)
        else:
            self._once("plain", "no security: what the control system says can be read and changed on the way")
        if user := self.options.get("user"):
            client.set_user(str(user))
            client.set_password(os.environ.get(str(self.options.get("password_env") or ""), ""))
        return client

    async def _session(self, known: dict[str, tuple[datetime, datetime]]) -> None:
        """One connection, from start to end: it never returns, and raises when it is over."""
        client = await self._client()
        try:
            await client.connect()
            await self._probe(client)
            await self._adopt(await self._discover(client), known)
            sub = await client.create_subscription(self.sample_ms)
            await self._subscribe(sub)
            self.wake.set()
            tasks = [
                asyncio.create_task(self._listen(sub)),
                asyncio.create_task(self._catch_up(client)),
                asyncio.create_task(self._keep(client, sub)),
            ]
            try:
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for t in done:
                    t.result()
            finally:
                for t in tasks:
                    t.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(client.disconnect(), ANSWER_S)

    async def _probe(self, client: Client) -> None:
        """Raise unless the server is running; and learn its clock."""
        from asyncua import ua

        asked = utcnow()
        nodes = [client.get_node(ua.NodeId(n)) for n in (ua.ObjectIds.Server_ServerStatus_State, _CURRENT_TIME)]
        state, now = await client.read_values(nodes)
        if isinstance(state, Exception):
            raise Lost(f"the server doesn't say how it is: {state}")
        if state != RUNNING:
            raise Lost(f"the server says it is {ua.ServerState(state).name}")
        if isinstance(now, datetime):
            self.skew = now - asked
            if abs(self.skew) > CLOCK_AHEAD:
                self._once("clock", "the server's clock is %.0fs off Relay's", self.skew.total_seconds())

    # -- which tags ------------------------------------------------------------------------------------------
    async def _discover(self, client: Client) -> dict[str, Tag]:
        """The tags the rules name, as the server has them now. The first rule that names a tag has it."""
        from asyncua import ua

        spaces = await client.get_namespace_array()
        found: dict[str, tuple[Rule, Node, str]] = {}
        properties: dict[Node, Node] = {}  # a variable's EngineeringUnits
        for rule in self.rules:
            node = client.get_node(node_id(rule.node, spaces))
            if not rule.under:
                name = rule.tag or _own_name(node)
                found.setdefault(name, (rule, node, ""))
                for _, refs in await self._browse(client, [node]):
                    properties.update((node, u) for u in _units(client, refs))
                continue
            level, seen = [(node, "")], {node}
            while level:
                paths, below = dict(level), []
                for parent, refs in await self._browse(client, [n for n, _ in level]):
                    properties.update((parent, u) for u in _units(client, refs))
                    for ref in refs:
                        child = client.get_node(ref.NodeId)
                        if child in seen or ref.ReferenceTypeId.Identifier == ua.ObjectIds.HasProperty:
                            continue
                        if ref.NodeClass not in (ua.NodeClass.Object, ua.NodeClass.Variable):
                            continue
                        seen.add(child)
                        above, name = paths[parent], str(ref.BrowseName.Name)
                        below.append((child, f"{above}.{name}".lstrip(".")))
                        if ref.NodeClass != ua.NodeClass.Variable:
                            continue
                        values = {"id": _own_name(child), "name": name, "parent": above.rpartition(".")[2], "path": below[-1][1]}
                        tag = fill(rule.tag, values) if rule.tag else _own_name(child, below[-1][1])
                        if not rule.match or any(fnmatchcase(tag, m) for m in rule.match):
                            found.setdefault(tag, (rule, child, name))
                level = below
        levels = await self._attributes(client, [n for _, n, _ in found.values()], ua.AttributeIds.UserAccessLevel)
        units = dict(
            zip(properties, await self._attributes(client, list(properties.values()), ua.AttributeIds.Value), strict=True)
        )
        out = {}
        for (name, (rule, node, _)), dv in zip(found.items(), levels, strict=True):
            level_bits = dv.Value.Value if dv.Value is not None and isinstance(dv.Value.Value, int) else 0
            if level_bits & 0x02:
                self._once("write", "this sign-in may write to the control system (%s, for one): give Relay one that can't", name)
            told = getattr(units[node].Value, "Value", None) if node in units else None
            unit = rule.unit or getattr(getattr(told, "DisplayName", None), "Text", None) or ""
            component = rule.component or name.replace("/", ".").rpartition(".")[2]
            out[name] = Tag(name, node, component, unit, rule.deadband, history=bool(level_bits & 0x04))
        return out

    async def _browse(self, client: Client, nodes: list[Node]) -> list[tuple[Node, list[ua.ReferenceDescription]]]:
        out = []
        for some in _chunks(nodes):
            for node, result in await client.browse_nodes(some):
                if not result.StatusCode.is_good():
                    self._once(f"browse {node}", "could not look below %s: %s", node, result.StatusCode.name)
                out.append((node, [r for r in result.References or [] if r.IsForward]))
        return out

    async def _attributes(self, client: Client, nodes: Sequence[Node], attribute: ua.AttributeIds) -> list[ua.DataValue]:
        return [dv for some in _chunks(nodes) for dv in await client.read_attributes(some, attribute)]

    async def _adopt(self, found: dict[str, Tag], known: dict[str, tuple[datetime, datetime]]) -> None:
        """Take the tags of a new connection, each with how far it had been said on the one before."""
        for name, tag in found.items():
            old = self.tags.get(name)
            if old is None:
                if name in known:
                    tag.until, tag.said = known.pop(name)
                    tag.floor = tag.good = tag.until
                continue
            for keep in ("until", "floor", "said", "again", "last", "good", "poor", "recent"):
                setattr(tag, keep, getattr(old, keep))
            tag.held.extend(old.held)  # what NATS never took
            tag.lost = old.lost
        for gap in self.gaps:
            gap.tag = found.get(gap.tag.name, gap.tag)
        gone = [t for n, t in self.tags.items() if n not in found]
        self.tags, self.missing = found, {}
        for tag in gone:
            self.log.warning("the server no longer has %s", tag.name)
            await self._refused(tag, "BadNodeIdUnknown")

    async def _subscribe(self, sub: Subscription) -> None:
        from asyncua import ua

        groups: dict[float, list[Tag]] = {}
        for tag in self.tags.values():
            groups.setdefault(tag.deadband, []).append(tag)
        for band, tags in groups.items():
            wanted = None
            if band:
                wanted = ua.DataChangeFilter(ua.DataChangeTrigger.StatusValue, int(ua.DeadbandType.Absolute), band)
            for some in _chunks(tags):
                requests = [
                    sub._make_monitored_item_request(  # the public calls take no sampling interval with a deadband
                        t.node, ua.AttributeIds.Value, wanted, self.queue, ua.MonitoringMode.Reporting, self.sample_ms
                    )
                    for t in some
                ]
                for tag, answer in zip(some, await sub.create_monitored_items(requests), strict=True):
                    if isinstance(answer, ua.StatusCode):
                        self.log.warning("the server won't give %s: %s", tag.name, answer.name)
                        self.missing[tag.name] = answer.name
                        tag.behind = False
                        await self._refused(tag, answer.name)
        self.log.info("subscribed to %d tags", len(self.tags) - len(self.missing))

    # -- what the server says --------------------------------------------------------------------------------
    async def _listen(self, sub: Subscription) -> None:
        from asyncua.common.subscription import DataChangeEvent, StatusChangeEvent

        by_node = {t.node: t for t in self.tags.values()}
        async for event in sub:
            if isinstance(event, StatusChangeEvent):
                raise Lost(f"the server ended the subscription: {event.notification.Status.name}")
            if not isinstance(event, DataChangeEvent) or (tag := by_node.get(event.node)) is None:
                continue
            dv = event.data.monitored_item.Value
            if not tag.behind:
                before = tag.until
                if await self._say(tag, dv):
                    if status_of(dv) & OVERFLOW == OVERFLOW and before and dv.SourceTimestamp:
                        self._gap(tag, before, dv.SourceTimestamp, 0.0)
                    continue
                tag.behind = True
                self.wake.set()
            tag.lost |= len(tag.held) == HELD
            tag.held.append(dv)
        raise Lost("the subscription ended")

    async def _keep(self, client: Client, sub: Subscription) -> None:
        """What is done now and then while connected: is the server well, are there gaps to read, what is said again."""
        made, look = sub.subscription_id, time.monotonic() + self.rescan
        while True:
            await asyncio.sleep(min(PROBE_S, self.settle or PROBE_S))
            await self._probe(client)
            if sub.subscription_id != made:
                raise Lost("the subscription had stopped")  # and was made anew, without what it missed
            for gap in [g for g in self.gaps if g.due <= time.monotonic()]:
                await self._fill(client, gap)
            await self._again(client)
            if time.monotonic() >= look:
                look = time.monotonic() + self.rescan
                there = await self._discover(client)
                if self.missing or {(n, t.node) for n, t in there.items()} != {(n, t.node) for n, t in self.tags.items()}:
                    raise Changed

    async def _catch_up(self, client: Client) -> None:
        """Bring each tag that is behind up to now; the source is online once all of them are."""
        turns = asyncio.Semaphore(AT_ONCE)

        async def one(tag: Tag) -> None:
            async with turns:
                await self._bring(client, tag)

        while True:
            await self.wake.wait()
            self.wake.clear()
            await asyncio.sleep(max(0.0, self.blocked - time.monotonic()))
            async with asyncio.TaskGroup() as group:
                for tag in [t for t in self.tags.values() if t.behind]:
                    group.create_task(one(tag))
            if any(t.behind for t in self.tags.values()):
                self.wake.set()
                await asyncio.sleep(0.1)
            elif self.status != "online":
                await self.online()

    async def _bring(self, client: Client, tag: Tag) -> None:
        """What the server's history has since the last value that went out, then what came meanwhile."""
        while True:
            overflowed, tag.lost = tag.lost, False
            if tag.until and tag.history:
                now = utcnow() + self.skew
                start = max(tag.until, now - self.reach)
                async for dv in self._history(client, tag, start, max(now, start) + CLOCK_AHEAD):
                    if self._known(tag, dv) or (tag.floor and dv.SourceTimestamp and dv.SourceTimestamp <= tag.floor):
                        continue
                    if not await self._say(tag, dv):
                        tag.lost |= overflowed
                        return
            elif overflowed:
                self.log.warning("%s: values were lost, and the server keeps no history of it", tag.name)
            while tag.held:
                if not self._known(tag, tag.held[0]) and not await self._say(tag, tag.held[0]):
                    return
                tag.held.popleft()
            if not tag.lost:
                tag.behind = False
                return

    @staticmethod
    def _known(tag: Tag, dv: ua.DataValue) -> bool:
        """Whether this very value went out a short while ago, from history or live."""
        return key_of(dv) in tag.recent

    async def _history(self, client: Client, tag: Tag, start: datetime, end: datetime) -> AsyncIterator[ua.DataValue]:
        """The raw values the server kept of a tag, oldest first, a page at a time."""
        from asyncua import ua

        details = ua.ReadRawModifiedDetails(
            IsReadModified=False, StartTime=start, EndTime=end, NumValuesPerNode=0, ReturnBounds=False
        )
        more: bytes | None = None
        while True:
            try:
                result = await tag.node.history_read(details, more)
            except ua.UaStatusCodeError as e:
                self.log.warning("could not read what %s did since %s: %s", tag.name, start.isoformat(), e)
                return
            for dv in getattr(result.HistoryData, "DataValues", None) or []:
                yield dv
            if not result.ContinuationPoint or result.ContinuationPoint == more:
                return
            more = result.ContinuationPoint

    def _gap(self, tag: Tag, start: datetime, end: datetime, wait: float) -> None:
        """Read a stretch of history soon, and once more later: a radio may still be sending what it stored."""
        if tag.history:
            now, done = time.monotonic(), set[Key]()
            waiting = [g for g in self.gaps if g.tag is tag and g.due > now]
            if wait and waiting:  # it comes and goes
                for g in waiting:
                    g.start, g.end = min(g.start, start), max(g.end, end)
                return
            self.gaps.append(Gap(tag, start, end, now + wait, done))
            if wait:
                self.gaps.append(Gap(tag, start, end, now + 10 * wait, done))

    async def _fill(self, client: Client, gap: Gap) -> None:
        async for dv in self._history(client, gap.tag, gap.start, gap.end):
            key = key_of(dv)
            if dv.SourceTimestamp == gap.start or key in gap.done or key in gap.tag.recent:
                continue
            if not await self._say(gap.tag, dv, live=False):
                return  # it is still due
            gap.done.add(key)
        self.gaps.remove(gap)

    async def _again(self, client: Client) -> None:
        """Say again the values that nobody has said for ``reread_every``, as of when the server vouches for them."""
        from asyncua import ua

        if self.reread is None:
            return
        old = utcnow() - self.reread
        due = [t for t in self.tags.values() if not t.behind and t.last and (t.again or t.said is None or t.said < old)]
        for tag, dv in zip(due, await self._attributes(client, [t.node for t in due], ua.AttributeIds.Value), strict=True):
            if _said(dv) != tag.last:
                continue  # it has just changed, and that is on its way
            at = min(dv.ServerTimestamp or utcnow(), utcnow())
            if tag.said and at <= tag.said:
                continue
            if not await self._publish(tag, dv, at):
                return
            tag.said, tag.again = at, False

    # -- what goes out ---------------------------------------------------------------------------------------
    async def _say(self, tag: Tag, dv: ua.DataValue, live: bool = True) -> bool:
        """Send one value, and note it. False when NATS didn't take it. A ``live`` one is what the tag is now, whatever its time:
        the server's clock may have said when the device was lost, and the device says when it measured."""
        at = self._when(tag, dv)
        if not await self._publish(tag, dv, at):
            return False
        tag.recent.append(key_of(dv))
        source = dv.SourceTimestamp or at
        if not live and tag.until and source < tag.until:
            return True  # late: something newer went out before it
        newest = max(source, tag.until or source)
        good = value_of(dv)[1] == "good"
        if good and tag.poor and tag.good:
            self._gap(tag, tag.good, newest, self.settle)
        tag.poor = not good
        if good:
            tag.good = source
        tag.until, tag.last = newest, _said(dv)
        # What went out before may be as of a time after this, and count as the newer: then say this one again soon
        tag.again = tag.said is not None and at < tag.said
        tag.said = max(at, tag.said or at)
        return True

    def _when(self, tag: Tag, dv: ua.DataValue) -> datetime:
        """The source's time. One ahead of now would outrank every later value, and one from before it was set says nothing."""
        now = utcnow()
        for at in (dv.SourceTimestamp, dv.ServerTimestamp):
            if at and at.year > 2000 and at <= now + CLOCK_AHEAD:
                return at
        if dv.SourceTimestamp:
            self._once(f"time {tag.name}", "%s has a wrong clock (%s); using Relay's time", tag.name, dv.SourceTimestamp)
        return now

    async def translate(self, tag: Tag, dv: ua.DataValue, at: datetime) -> Envelope:
        value, quality, status = value_of(dv)
        attributes: dict[str, Any] = {"status": status}
        if tag.unit:
            attributes["unit_of_measurement"] = tag.unit
        if dv.SourceTimestamp and self._when(tag, dv) != dv.SourceTimestamp:
            attributes["source_time"] = dv.SourceTimestamp.isoformat()
        return self._envelope(tag, value, quality, attributes, at, min(self._when(tag, dv), at), await self.resolve(tag.name))

    def _envelope(
        self, tag: Tag, value: Any, quality: str, attributes: dict[str, Any], at: datetime, changed: datetime, ids: list[str]
    ) -> Envelope:
        return Envelope(
            source=Source(service=self.service, site=self.relay.source.site),
            kind=KIND,
            time=at,
            entities=ids,
            data={
                "tag": tag.name,
                "value": value,
                "quality": quality,
                "component": tag.component,
                "changed": changed.isoformat(),
                "attributes": attributes,
            },
            schema_version=(self.relay.registry.latest(KIND) if self.relay.registry else None) or 1,
        )

    async def _refused(self, tag: Tag, status: str) -> None:
        """Say that a tag can't be read, so its last value doesn't go on looking current."""
        now = utcnow()
        await self._send(self._envelope(tag, None, "bad", {"status": status}, now, now, await self.resolve(tag.name)))

    async def _publish(self, tag: Tag, dv: ua.DataValue, at: datetime) -> bool:
        return await self._send(await self.translate(tag, dv, at))

    async def _send(self, env: Envelope) -> bool:
        """False when NATS didn't take it. A message refused for what it says is done with: no later try would change that."""
        if time.monotonic() < self.blocked:
            return False
        try:
            if not self.relay.connected:
                raise ConnectionError("not connected to NATS")
            registry = self.relay.registry
            if registry and registry.mode == Mode.STRICT and registry.latest(KIND) is None:
                raise LookupError(f"the kind {KIND} isn't registered here yet")  # it may be soon, so nothing is dropped
            await self.relay.publish_envelope(env)
        except ValueError as e:
            self.log.warning("dropped %s: %s", env.data["tag"], e)
        except Exception as e:
            self.log.warning("could not publish (%s); trying again in %.0fs", e or type(e).__name__, RETRY_S)
            self.blocked = time.monotonic() + RETRY_S
            return False
        return True


def _reason(e: BaseException) -> str:
    while isinstance(e, BaseExceptionGroup):  # tags are caught up side by side: the first to fail says it
        e = e.exceptions[0]
    return str(e) or type(e).__name__


_CURRENT_TIME = 2258  # Server_ServerStatus_CurrentTime


def node_id(text: str, spaces: list[str]) -> ua.NodeId:
    """``ns=2;s=GL-07.casing_p``, or with ``nsu=<uri>``, which stays right when the server numbers its namespaces anew."""
    from asyncua import ua

    if not text.startswith("nsu="):
        return ua.NodeId.from_string(text)
    wide = ua.ExpandedNodeId.from_string(text)
    if wide.NamespaceUri not in spaces:
        raise Lost(f"the server has no namespace {wide.NamespaceUri!r}")
    return ua.NodeId(wide.Identifier, spaces.index(wide.NamespaceUri))


def _own_name(node: Node, path: str = "") -> str:
    """A node's string id, the name most control systems give a tag; else its path."""
    ident = node.nodeid.Identifier
    return ident if isinstance(ident, str) else path or node.nodeid.to_string()


def _units(client: Client, refs: list[ua.ReferenceDescription]) -> list[Node]:
    return [client.get_node(r.NodeId) for r in refs if r.BrowseName.Name == "EngineeringUnits"]
