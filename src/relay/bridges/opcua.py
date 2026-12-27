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
When a tag's history can't be read after a few tries, the tag goes on live and that stretch is read when the server can.

**Late data.** A radio that comes back sends what it had stored, and the server puts it in its history without telling anyone.
When a tag is good again the bridge reads the gap, after ``settle`` and once more after ten times that.

**A value that doesn't change** isn't sent by OPC UA. ``reread_every`` says it again, as of when the server last vouched for it.
A last value that isn't what the server says, such as one that moved within its deadband, is put right then.

**Read only.** The bridge browses, reads, subscribes and reads history. Writing to a controller is control, and belongs to Helm.
Give it a sign-in that can't write: it warns when the one it has could.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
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

from nats.errors import MaxPayloadError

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
HISTORY_S = 20.0  # how long an answer from the history may take
PAGE = 500  # values in one answer from the server's history; fewer once a tag's answer took too long
TRIES = 3  # at a tag's history before the tag goes on live, and the history is read later
AGAIN_S = 1.0  # until the second of those tries; each next one waits twice as long
LATER_S = 30.0  # until a stretch of history that couldn't be read is tried again; twice as long each time, up to LATEST_S
LATEST_S = 600.0
IDLE_S = 60.0  # after the last read of history, its connection is closed
LOOK_S = 60.0  # until the first look for tags that should be there and aren't; twice as long each time, up to ``rescan``
CLOCK_AHEAD = timedelta(minutes=1)
RUNNING = 0  # OPC UA's ServerState
OVERFLOW = 0x480  # a status's bits that say the server had more values than it could keep for us

NO_HISTORY = {  # a server that says one of these won't say anything else later
    "BadHistoryOperationUnsupported", "BadHistoryOperationInvalid", "BadServiceUnsupported", "BadNotSupported",
    "BadNotImplemented", "BadUserAccessDenied", "BadNotReadable", "BadNodeIdUnknown", "BadNodeIdInvalid", "BadAttributeIdInvalid",
}  # fmt: skip

Key = tuple[datetime | None, int, str]
T = TypeVar("T")


class Lost(ConnectionError):
    """The session is over; its text says why."""


class Unread(Exception):
    """A tag's history can't be read now; its text says why."""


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
    check: bool = False  # to be compared soon with what the server says it is
    looks: int = 0  # how often in a row the server said something else
    told: float = 0.0  # when anything of it went out, by the monotonic clock
    key: Key | None = None  # the newest value that went out
    last: tuple[int, str] | None = None  # the newest value's status and value
    good: datetime | None = None  # the newest good one, while the tag isn't good
    poor: bool = False
    behind: bool = True  # something may be missing: live values wait until it is read
    lost: bool = False  # more came than could wait
    tries: int = 0  # at its history, in vain
    due: float = 0.0  # not before this is it tried again, by the monotonic clock
    page: int = PAGE
    later: Gap | None = None  # its stretch to read later, until what waits meanwhile has gone out
    refused: str = ""  # said to be bad because of this, and nothing since
    held: deque[ua.DataValue] = field(default_factory=lambda: deque(maxlen=HELD))
    recent: deque[Key] = field(default_factory=lambda: deque(maxlen=100))
    read: deque[Key] = field(default_factory=lambda: deque(maxlen=2 * HELD))  # went out from its history, and may wait here too
    spell: deque[Key] = field(default_factory=lambda: deque(maxlen=HELD))  # what went out since the newest good one


@dataclass(slots=True)
class Gap:
    """A stretch of a tag's history to read again."""

    tag: Tag
    start: datetime
    end: datetime
    due: float
    done: set[Key] = field(default_factory=set)
    made: float = field(default_factory=time.monotonic)
    wait: float = 0.0
    tries: int = 0
    at: datetime | None = None  # how far a read came that broke off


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
    text = "" if bad else json.dumps(plain(dv.Value.Value if dv.Value is not None else None))
    return code, text if len(text) <= 64 else hashlib.sha256(text.encode()).hexdigest()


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
        self.parted: dict[str, Tag] = {}  # tags the server no longer has, and how far each had been said
        self.unseen: dict[str, str] = {}  # nodes that couldn't be browsed, and why
        self.past: Client | None = None  # reads history, so that a slow answer holds up nothing live
        self.past_lock = asyncio.Lock()
        self.past_used = 0.0
        self.closing: set[asyncio.Task[None]] = set()
        self.unsaid: dict[str, tuple[Tag, str]] = {}  # tags to say as bad, which NATS hasn't taken yet
        self.trouble: set[str] = set()
        self.pace = self.rescan
        self.wake = asyncio.Event()
        self.skew = timedelta(0)  # how far the server's clock is ahead of ours
        self.blocked = 0.0  # NATS took nothing: not before this, by the monotonic clock
        self.warned: set[str] = set()

    def describe(self) -> dict[str, Any]:
        behind = sum(t.behind for t in self.tags.values())
        return super().describe() | {"tags": len(self.tags), "behind": behind, "missing": self.missing | self.unseen}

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

    async def _client(self, answer: float) -> Client:
        from asyncua import Client, ua
        from asyncua.crypto import security_policies

        client = Client(str(self.options["url"]), timeout=answer, watchdog_intervall=max(PROBE_S, answer / 2))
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
        client = await self._client(ANSWER_S)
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
                asyncio.create_task(self._fill_gaps(client)),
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
            self._drop(self.past, client)
            self.past = None
            self._drop(client)
            await asyncio.gather(*self.closing, return_exceptions=True)

    def _drop(self, used: Client | None, main: Client | None = None) -> None:
        """Close a connection, without waiting for it."""

        async def close(c: Client) -> None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(c.disconnect(), ANSWER_S)

        if used is self.past:
            self.past = None
        if used and used is not main:
            task = asyncio.create_task(close(used))
            self.closing.add(task)
            task.add_done_callback(self.closing.discard)

    async def _reader(self, main: Client) -> Client:
        """The connection that reads history. A server that allows no second one has it read over the first."""
        from asyncua import ua

        async with self.past_lock:
            if self.past is None:
                own = await self._client(HISTORY_S)
                try:
                    await own.connect()
                    self.past = own
                except (ua.UaError, OSError, TimeoutError) as e:  # some answer that there are too many, and some just close it
                    self._once("second", "no second connection to read history (%s): it is read over the first", _reason(e))
                    self._drop(own)
                    self.past = main  # until it is dropped or not used for a while
                except BaseException:
                    self._drop(own)
                    raise
            self.past_used = time.monotonic()
            return self.past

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
        self.unseen = {}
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
        if not found:  # it may have only just started; how far each tag had been said is kept for when they are there
            raise Lost("the server has none of the tags in nodes")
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
                    name = node.nodeid.to_string()
                    self._once(f"browse {name}", "could not look below %s: %s", name, result.StatusCode.name)
                    self.unseen[name] = result.StatusCode.name
                out.append((node, [r for r in result.References or [] if r.IsForward]))
        return out

    async def _attributes(self, client: Client, nodes: Sequence[Node], attribute: ua.AttributeIds) -> list[ua.DataValue]:
        return [dv for some in _chunks(nodes) for dv in await client.read_attributes(some, attribute)]

    async def _adopt(self, found: dict[str, Tag], known: dict[str, tuple[datetime, datetime]]) -> None:
        """Take the tags of a new connection, each with how far it had been said on the one before."""
        parted = self.parted
        for name, tag in found.items():
            old = self.tags.get(name) or parted.pop(name, None)
            self.unsaid.pop(name, None)
            if old is None:
                if name in known:
                    tag.until, tag.said = known.pop(name)
                    tag.floor = tag.good = tag.until
                continue
            for keep in (
                "until",
                "floor",
                "said",
                "again",
                "check",
                "told",
                "key",
                "last",
                "good",
                "poor",
                "recent",
                "spell",
                "tries",
                "due",
                "later",
                "read",
                "refused",
                "page",
            ):
                setattr(tag, keep, getattr(old, keep))
            tag.held.extend(old.held)  # what NATS never took
            tag.lost = old.lost
        gone = {n: t for n, t in self.tags.items() if n not in found}
        self.tags, self.missing = found, {}
        oldest = utcnow() - self.reach
        self.parted = {n: t for n, t in (parted | gone).items() if t.until and t.until > oldest}
        for gap in self.gaps:
            gap.tag = found.get(gap.tag.name, gap.tag)
        self.gaps = [g for g in self.gaps if g.tag.name in found or g.tag.name in self.parted]
        for name, tag in gone.items():
            self.log.warning("the server no longer has %s", name)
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
        if len(self.missing) == len(self.tags):
            raise Lost(f"the server gives none of the tags: {next(iter(self.missing.values()))}")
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
                if key_of(dv) == tag.key:
                    continue  # a new subscription starts with the present value, which may have gone out before
                before = tag.until
                if await self._say(tag, dv):
                    if status_of(dv) & OVERFLOW == OVERFLOW and before and dv.SourceTimestamp:
                        self._gap(tag, before, dv.SourceTimestamp, 0.0, set(tag.recent))
                    continue
                tag.behind = True
                self.wake.set()
            tag.lost |= len(tag.held) == HELD
            tag.held.append(dv)
        raise Lost("the subscription ended")

    async def _keep(self, client: Client, sub: Subscription) -> None:
        """What is done now and then while connected: is the server well, are there gaps to read, what is said again."""
        trouble = {*self.missing, *self.unseen, *self.parted}
        if trouble != self.trouble:
            self.trouble, self.pace = trouble, LOOK_S
        if not trouble:
            self.pace = self.rescan
        self.pace = min(self.pace, self.rescan)
        made, look = sub.subscription_id, time.monotonic() + self.pace
        while True:
            await asyncio.sleep(min(PROBE_S, self.settle or PROBE_S))
            await self._probe(client)
            if sub.subscription_id != made:
                raise Lost("the subscription had stopped")  # and was made anew, without what it missed
            for tag, status in list(self.unsaid.values()):
                await self._refused(tag, status)
            await self._again(client)
            if time.monotonic() >= look:
                self.pace = min(self.pace * 2, self.rescan)
                look = time.monotonic() + self.pace
                there = await self._discover(client)
                if self.missing or {(n, t.node) for n, t in there.items()} != {(n, t.node) for n, t in self.tags.items()}:
                    raise Changed

    async def _catch_up(self, client: Client) -> None:
        """Bring each tag that is behind up to now; the source is online once all of them are."""
        turns = asyncio.Semaphore(AT_ONCE)

        async def one(tag: Tag) -> None:
            async with turns:
                if tag.tries >= TRIES:
                    self.log.warning("could not read the history of %s yet: it goes on live", tag.name)
                    return await self._later(tag)
                # What did come went out, so the next try starts further on, and asks for less at a time
                tag.page = max(tag.page // 4, 20) if tag.tries else min(tag.page * 2, PAGE)
                tag.tries += 1
                try:
                    tag.tries = 0 if await self._bring(client, tag) else tag.tries - 1
                except Unread as e:
                    tag.due = time.monotonic() + AGAIN_S * 2 ** (tag.tries - 1)
                    self._once(f"read {tag.name}", "could not read the history of %s: %s", tag.name, _reason(e))

        while True:
            await self.wake.wait()
            self.wake.clear()
            await asyncio.sleep(max(0.0, self.blocked - time.monotonic()))
            async with asyncio.TaskGroup() as group:
                for tag in [t for t in self.tags.values() if t.behind and t.due <= time.monotonic()]:
                    group.create_task(one(tag))
            if any(t.behind for t in self.tags.values()):
                self.wake.set()
                await asyncio.sleep(0.1)
            elif self.status != "online":
                await self.online()

    async def _bring(self, client: Client, tag: Tag) -> bool:
        """What the server's history has since the last value that went out, then what came meanwhile. False when NATS is away."""
        while True:
            overflowed, tag.lost = tag.lost, False
            if tag.until and tag.history:
                start = max(tag.until, min(utcnow(), utcnow() + self.skew) - self.reach)
                try:
                    async for dv in self._history(client, tag, start, max(self._end(), start) + CLOCK_AHEAD):
                        if self._known(tag, dv) or (tag.floor and dv.SourceTimestamp and dv.SourceTimestamp <= tag.floor):
                            continue
                        if not await self._say(tag, dv):
                            tag.lost |= overflowed
                            return False
                        tag.read.append(key_of(dv))
                except Unread:
                    tag.lost |= overflowed
                    raise
                if tag.lost and tag.history:
                    continue  # more came meanwhile than could wait, and what waits is newer than what was lost
            elif overflowed:
                self.log.warning("%s: values were lost, and the server keeps no history of it", tag.name)
            if not await self._flush(tag):
                return False
            if not tag.lost:
                tag.behind = False
                return True

    def _end(self) -> datetime:
        """Now, by the server's clock or by ours: the later one, since either may be behind the devices'."""
        return max(utcnow(), utcnow() + self.skew)

    async def _flush(self, tag: Tag) -> bool:
        """Send what came while the history was read. False when NATS is away."""
        read = set(tag.read)
        while tag.held:
            dv = tag.held[0]
            if not self._known(tag, dv) and key_of(dv) not in read:
                if not await self._say(tag, dv):
                    return False
            elif len(tag.held) == 1 and _said(dv) != tag.last:
                tag.check = True  # the history was ahead of it, or it went back to what it was
            tag.held.popleft()
        tag.read.clear()
        return True

    async def _later(self, tag: Tag) -> None:
        """Go on live with a tag whose history can't be read now, and read that stretch when the server can."""
        end = self._end()
        if tag.later is None and tag.history:
            start = max(tag.until or end, end - self.reach)
            tag.later = Gap(tag, start, end, time.monotonic() + LATER_S, set(tag.recent))
            self.gaps.append(tag.later)
        elif tag.later:  # it was at this before, and NATS or the link went away
            tag.later.end = end
        tag.lost = False
        if await self._flush(tag):
            tag.behind, tag.tries, tag.later = False, 0, None

    @staticmethod
    def _known(tag: Tag, dv: ua.DataValue) -> bool:
        """Whether this very value went out a short while ago, from history or live."""
        return key_of(dv) in tag.recent

    async def _history(self, client: Client, tag: Tag, start: datetime, end: datetime) -> AsyncIterator[ua.DataValue]:
        """The raw values the server kept of a tag, oldest first. Raises ``Unread`` when they can't be read now."""
        from asyncua import ua

        details = ua.ReadRawModifiedDetails(
            IsReadModified=False, StartTime=start, EndTime=end, NumValuesPerNode=tag.page, ReturnBounds=False
        )
        more: bytes | None = None
        while tag.history:
            used: Client | None = None
            try:
                used = await self._reader(client)
                result = await used.get_node(tag.node.nodeid).history_read(details, more)
                self.past_used = time.monotonic()
            except asyncio.CancelledError:
                task = asyncio.current_task()
                if task and task.cancelling():
                    raise
                raise Unread("the connection was closed") from None  # by another tag's read, which had failed
            except (TimeoutError, OSError) as e:
                if used:
                    self._drop(used, client)
                raise Unread(_reason(e)) from e
            except ua.UaStatusCodeError as e:
                status = ua.StatusCode(e.code).name
                if status == "BadNoData":
                    return
                if status not in NO_HISTORY:
                    raise Unread(status) from e
                self._once(f"history {tag.name}", "the server gives no history of %s: %s", tag.name, status)
                tag.history = False
                return
            for dv in getattr(result.HistoryData, "DataValues", None) or []:
                yield dv
            if not result.ContinuationPoint or result.ContinuationPoint == more:
                return
            more = result.ContinuationPoint

    def _gap(self, tag: Tag, start: datetime, end: datetime, wait: float, done: set[Key]) -> None:
        """Read a stretch of history soon, and once more later: a radio may still be sending what it stored."""
        if not tag.history:
            return
        now = time.monotonic()
        fresh = [g for g in self.gaps if g.tag is tag and g.wait and now - g.made < self.settle]
        if wait and fresh:  # it comes and goes: one stretch, read as long after the end as any other
            for g in fresh:
                g.start, g.end, g.due = min(g.start, start), max(g.end, end), now + g.wait
                g.done |= done
                g.at = None
            return
        self.gaps.append(Gap(tag, start, end, now + wait, done, wait=wait))
        if wait:
            self.gaps.append(Gap(tag, start, end, now + 10 * wait, done, wait=10 * wait))

    async def _fill_gaps(self, client: Client) -> None:
        while True:
            await asyncio.sleep(min(1.0, self.settle or 1.0))
            for gap in [g for g in self.gaps if g.due <= time.monotonic()]:
                if gap.tag.name in self.tags and not gap.tag.behind:
                    await self._fill(client, gap)
            if self.past and time.monotonic() - self.past_used > IDLE_S and not any(t.behind for t in self.tags.values()):
                self._drop(self.past, client)

    async def _fill(self, client: Client, gap: Gap) -> None:
        try:
            async for dv in self._history(client, gap.tag, gap.at or gap.start, gap.end):
                key = key_of(dv)
                if dv.SourceTimestamp != gap.start and key not in gap.done:
                    if not await self._say(gap.tag, dv, live=False):
                        return  # it is still due
                    gap.done.add(key)
                gap.at = dv.SourceTimestamp
        except Unread as e:
            if gap.end > utcnow() - self.reach:
                gap.due = time.monotonic() + min(LATER_S * 2**gap.tries, LATEST_S)
                gap.tries += 1
                gap.tag.page = max(gap.tag.page // 4, 20)
                return
            self.log.warning("gave up on what %s did from %s to %s: %s", gap.tag.name, gap.start, gap.end, _reason(e))
        self.gaps.remove(gap)

    async def _again(self, client: Client) -> None:
        """Say again the values of which nothing went out for ``reread_every``, as of when the server vouches for them.
        And put right what isn't what the server says: a change that a deadband hides, or one back to what went out before."""
        from asyncua import ua

        old, long = utcnow() - (self.reread or timedelta(0)), self.reread.total_seconds() if self.reread else math.inf

        def is_due(t: Tag) -> bool:
            if t.behind or t.name in self.missing or t.key is None:
                return False
            return t.again or t.check or time.monotonic() - t.told > long

        due = [t for t in self.tags.values() if is_due(t)]
        for tag, dv in zip(due, await self._attributes(client, [t.node for t in due], ua.AttributeIds.Value), strict=True):
            if tag.behind:
                continue
            if _said(dv) != tag.last:
                tag.looks += 1
                if tag.looks > 1:  # it may have just changed, and be on its way; not twice
                    if not await self._say(tag, dv):
                        return
                    tag.again = True
                continue
            tag.looks, tag.check = 0, False
            if not tag.again and tag.said and tag.said > old and time.monotonic() - tag.told < long:
                continue
            now = utcnow()
            at = min(dv.ServerTimestamp or now, now)
            if abs(self.skew) > CLOCK_AHEAD:
                at = min((dv.ServerTimestamp or now) - self.skew, now)
            if tag.said and at <= tag.said:
                at = now  # it was read just now
                if at <= tag.said:
                    continue
            if not await self._publish(tag, dv, at):
                return
            tag.said, tag.again, tag.told = at, False, time.monotonic()

    # -- what goes out ---------------------------------------------------------------------------------------
    async def _say(self, tag: Tag, dv: ua.DataValue, live: bool = True) -> bool:
        """Send one value, and note it. False when NATS didn't take it. A ``live`` one is what the tag is now, whatever its time:
        the server's clock may have said when the device was lost, and the device says when it measured."""
        at = self._when(tag, dv)
        if not await self._publish(tag, dv, at):
            return False
        key = key_of(dv)
        for gap in self.gaps:
            if gap.tag is tag and gap.start <= (dv.SourceTimestamp or at) <= gap.end:
                gap.done.add(key)  # it is stamped within a stretch that is still to be read
        # Where to go on from is never ahead of the server's clock, or nothing would be read until then
        source = min(dv.SourceTimestamp or at, self._end())
        if not live and tag.until and source < tag.until:
            return True  # late: something newer went out before it
        tag.recent.append(key)
        tag.spell.append(key)
        newest = max(source, tag.until or source)
        if value_of(dv)[1] == "good":
            if tag.poor and tag.good:
                self._gap(tag, tag.good, newest, self.settle, {*tag.spell, *tag.recent})
            tag.good, tag.poor = source, False
            tag.spell.clear()
            tag.spell.append(key)
        else:
            tag.poor = True
        tag.until, tag.last, tag.key = newest, _said(dv), key
        tag.looks, tag.check, tag.told, tag.refused = 0, False, time.monotonic(), ""
        # What went out before may be as of a time after this, and count as the newer: then say this one again soon.
        # And one that is old when it comes, to say that it still holds
        tag.again = (tag.said is not None and at <= tag.said) or bool(self.reread and at < utcnow() - self.reread)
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
        if tag.refused == status:
            return  # it was said before, and nothing since
        now = utcnow()
        if await self._send(self._envelope(tag, None, "bad", {"status": status}, now, now, await self.resolve(tag.name))):
            self.unsaid.pop(tag.name, None)
            tag.said, tag.key, tag.last, tag.refused = now, None, None, status  # whatever it is next is news,
            tag.read.clear()
            tag.recent.clear()  # though it went out before
        else:
            self.unsaid[tag.name] = (tag, status)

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
        except MaxPayloadError:
            tag, attributes = env.data["tag"], env.data["attributes"]
            self._once(f"size {tag}", "%s is too large for a message, so it goes out without its value: leave it out", tag)
            attributes["status"] += ": too large"
            env.data |= {"value": None, "quality": "bad"}
            return await self._send(env)
        except (ValueError, TypeError) as e:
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
