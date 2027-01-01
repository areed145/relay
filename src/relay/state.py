"""Last values: what each entity is now, and whether each source is alive, kept in NATS KV.

Three buckets per node, all fed from what Relay already carries:

``RELAY_STATE``
    Each entity's live state as a set of *components*, one per kind of fact (temperature, door, power), keyed
    ``<site>.<entity>.<component>``. The entity is its Lattice id when the message names one, otherwise the source's
    own name for it (a Home Assistant ``entity_id``). Each component keeps its value, its source, the source's time, a
    quality and when it expires. Two sources can contribute their own components to one Lattice id.

``RELAY_SOURCES``
    Each source's liveness, keyed ``<site>.<service>``: online or offline, since when, and its last heartbeat.
    A source whose heartbeats stop reads as offline after two intervals, the way an MQTT last will or a Sparkplug
    death certificate would say it.

``RELAY_SITES`` (at the hub)
    Each site's liveness, keyed ``<site>``: online, quiet or unknown, since when, and its last heartbeat. Written by
    :class:`relay.sites.SiteKeeper`.

Quality follows OPC UA and SCADA practice: ``good``, ``uncertain`` or ``bad``. A source says ``bad`` itself (Home
Assistant's ``unavailable``); Relay downgrades ``good`` to ``uncertain`` once a value is older than its expected
interval, its source is offline or its site is quiet. A component past its expiry drops out of the entity and is listed as stale.

Keeping the last value is buffering, so it is Relay's; deciding what a value means is not.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from nats.js import api as js_api
from nats.js.errors import BucketNotFoundError, KeyNotFoundError
from nats.js.kv import KeyValue

from .durables import follow
from .envelope import Envelope, utcnow
from .subjects import matches

if TYPE_CHECKING:
    from .client import Relay
    from .config import Config, StateRoute
    from .modes import ModeKeeper

log = logging.getLogger("relay.state")

STATE_BUCKET = "RELAY_STATE"
SOURCES_BUCKET = "RELAY_SOURCES"
SITES_BUCKET = "RELAY_SITES"
QUALITIES = ("good", "uncertain", "bad")
_KEY_SAFE = re.compile(r"[^-/_=a-zA-Z0-9]")


def key_token(text: str) -> str:
    """One KV key token: dots become ``/`` (``sensor.freezer`` -> ``sensor/freezer``), anything else unsafe ``_``."""
    return _KEY_SAFE.sub("_", text.replace(".", "/")) or "_"


def lookup(data: Any, path: str | None) -> Any:
    """``new_state.state`` -> ``data["new_state"]["state"]``; a missing step is ``None``."""
    if not path:
        return None
    node = data
    for part in path.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(part)
    return node


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat()


def _said(t: Any) -> datetime | None:
    """A time from a source's payload; None when it isn't one. Without an offset it is UTC."""
    try:
        at = datetime.fromisoformat(t)
    except (TypeError, ValueError):
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _parse(t: str | None) -> datetime | None:
    return datetime.fromisoformat(t) if t else None


@dataclass(frozen=True, slots=True)
class Component:
    """One fact about one entity, as the last message said it."""

    site: str
    entity: str
    component: str
    value: Any
    source: str
    time: datetime
    quality: str
    stale_after: float
    expires: datetime
    ref: str | None = None
    entities: tuple[str, ...] = ()
    attributes: dict[str, Any] | None = None
    message: str | None = None
    changed: datetime | None = None  # when the value became this, if the source says: ``time`` moves when it is only said again

    @property
    def key(self) -> str:
        return f"{self.site}.{key_token(self.entity)}.{key_token(self.component)}"

    def encode(self) -> bytes:
        return json.dumps(
            {
                "site": self.site,
                "entity": self.entity,
                "component": self.component,
                "value": self.value,
                "source": self.source,
                "time": _iso(self.time),
                "quality": self.quality,
                "stale_after": self.stale_after,
                "expires": _iso(self.expires),
                "ref": self.ref,
                "entities": list(self.entities),
                "attributes": self.attributes,
                "message": self.message,
                "changed": _iso(self.changed) if self.changed else None,
            },
            default=str,
        ).encode()

    @classmethod
    def decode(cls, raw: bytes) -> Component:
        d = json.loads(raw)
        return cls(
            site=d["site"],
            entity=d["entity"],
            component=d["component"],
            value=d.get("value"),
            source=d["source"],
            time=datetime.fromisoformat(d["time"]),
            quality=d.get("quality", "good"),
            stale_after=float(d.get("stale_after", 0)),
            expires=datetime.fromisoformat(d["expires"]),
            ref=d.get("ref"),
            entities=tuple(d.get("entities") or ()),
            attributes=d.get("attributes"),
            message=d.get("message"),
            changed=_parse(d.get("changed")),
        )

    def view(self, now: datetime, source_online: bool | None = None, site_quiet: bool = False) -> dict[str, Any]:
        """As a reader sees it now: quality downgraded for age, a dead source or a quiet site, and its age in seconds."""
        age = (now - self.time).total_seconds()
        quality, why = self.quality, None
        if quality == "good" and self.stale_after and age > self.stale_after:
            quality, why = "uncertain", f"older than its expected interval of {self.stale_after:.0f}s"
        if quality == "good" and site_quiet:
            quality, why = "uncertain", f"site {self.site} is quiet"
        if quality == "good" and source_online is False:
            quality, why = "uncertain", f"source {self.source} is offline"
        out: dict[str, Any] = {
            "value": self.value,
            "quality": quality,
            "source": self.source,
            "time": _iso(self.time),
            "age_s": round(age, 1),
            "expires": _iso(self.expires),
        }
        if self.changed:
            out["changed"] = _iso(self.changed)
        if why:
            out["why"] = why
        if self.ref:
            out["ref"] = self.ref
        if self.attributes:
            out["attributes"] = self.attributes
        if self.message:
            out["message"] = self.message
        return out


def components_from(env: Envelope, route: StateRoute, now: datetime | None = None) -> list[Component]:
    """The components one message sets, by the route's paths into its payload. Empty when it sets none."""
    data = env.data if isinstance(env.data, dict) else {}
    ref = lookup(data, route.ref)
    value = lookup(data, route.value)
    if value is None and ref is None:
        return []
    component = str(lookup(data, route.component) or route.default_component)
    quality = lookup(data, route.quality) or "good"
    if quality not in QUALITIES:
        quality = "uncertain"
    attributes = lookup(data, route.attributes) if route.attributes else None
    limits = route.limits(component)
    expires = env.time + timedelta(seconds=limits[1])
    if expires < (now or utcnow()):
        return []  # already expired on arrival: a late replay must not look current
    ids = env.entities or ([str(ref)] if ref is not None else [])
    return [
        Component(
            site=env.source.site,
            entity=e,
            component=component,
            value=value,
            source=env.source.service,
            time=env.time,
            quality=str(quality),
            stale_after=limits[0],
            expires=expires,
            ref=str(ref) if ref is not None else None,
            entities=tuple(env.entities),
            attributes=attributes if isinstance(attributes, dict) else None,
            message=env.id,
            changed=_said(lookup(data, route.changed)),
        )
        for e in ids
    ]


@dataclass(frozen=True, slots=True)
class SourceStatus:
    site: str
    source: str
    status: str  # online or offline
    since: datetime
    last_seen: datetime
    interval: float
    reason: str | None = None

    @property
    def key(self) -> str:
        return f"{self.site}.{key_token(self.source)}"

    def encode(self) -> bytes:
        return json.dumps(
            {
                "site": self.site,
                "source": self.source,
                "status": self.status,
                "since": _iso(self.since),
                "last_seen": _iso(self.last_seen),
                "interval": self.interval,
                "reason": self.reason,
            }
        ).encode()

    @classmethod
    def decode(cls, raw: bytes) -> SourceStatus:
        d = json.loads(raw)
        return cls(
            site=d["site"],
            source=d["source"],
            status=d["status"],
            since=datetime.fromisoformat(d["since"]),
            last_seen=datetime.fromisoformat(d["last_seen"]),
            interval=float(d["interval"]),
            reason=d.get("reason"),
        )

    def online_at(self, now: datetime) -> bool:
        """Online, and heard from within two heartbeats."""
        return self.status == "online" and (now - self.last_seen).total_seconds() <= 2 * self.interval

    def view(self, now: datetime) -> dict[str, Any]:
        online = self.online_at(now)
        reason = self.reason
        if self.status == "online" and not online:
            reason = f"no heartbeat for {(now - self.last_seen).total_seconds():.0f}s"
        return {
            "site": self.site,
            "source": self.source,
            "status": "online" if online else "offline",
            "since": _iso(self.since if online or self.status == "offline" else self.last_seen),
            "last_seen": _iso(self.last_seen),
            "interval_s": self.interval,
            "reason": reason,
        }


@dataclass(frozen=True, slots=True)
class SiteStatus:
    """Whether a site's Relay is being heard at the hub."""

    site: str
    status: str  # online, quiet, or unknown (never heard)
    since: datetime
    last_seen: datetime | None
    interval: float
    grace: int
    event: str | None = None  # the relay.site.quiet message, while quiet
    space: str | None = None  # what the site last said of its room, while that is low
    space_event: str | None = None  # the relay.space.low message, while low
    space_low: tuple[str, ...] = ()  # which parts it said that of: disk, store
    namespace: str | None = None  # the project it says it is part of; one that doesn't say is part of the hub's own
    exercise: bool = False  # it says that it isn't real

    def encode(self) -> bytes:
        return json.dumps(
            {
                "site": self.site,
                "status": self.status,
                "since": _iso(self.since),
                "last_seen": _iso(self.last_seen) if self.last_seen else None,
                "interval": self.interval,
                "grace": self.grace,
                "event": self.event,
                "space": self.space,
                "space_event": self.space_event,
                "space_low": list(self.space_low),
                "namespace": self.namespace,
                "exercise": self.exercise,
            }
        ).encode()

    @classmethod
    def decode(cls, raw: bytes) -> SiteStatus:
        d = json.loads(raw)
        return cls(
            site=d["site"],
            status=d["status"],
            since=datetime.fromisoformat(d["since"]),
            last_seen=_parse(d.get("last_seen")),
            interval=float(d["interval"]),
            grace=int(d["grace"]),
            event=d.get("event"),
            space=d.get("space"),
            space_event=d.get("space_event"),
            space_low=tuple(d.get("space_low") or ()),
            namespace=d.get("namespace"),
            exercise=bool(d.get("exercise")),
        )

    @property
    def patience(self) -> float:
        """Seconds without a heartbeat before the site is quiet: ``grace`` heartbeats, and a quarter for jitter."""
        return (self.grace + 0.25) * self.interval

    def view(self, now: datetime) -> dict[str, Any]:
        """As a reader sees it now. An ``online`` that nobody has refreshed (the hub's own Relay stopped) isn't."""
        gap = (now - self.last_seen).total_seconds() if self.last_seen else None
        status, since, reason = self.status, self.since, None
        if status == "online" and gap is not None and gap > self.patience:
            status, since = "quiet", self.last_seen or self.since
        if status == "quiet" and gap is not None:
            reason = f"no heartbeat for {gap:.0f}s"
        elif status == "unknown":
            reason = "never heard from"
        return {
            "site": self.site,
            "status": status,
            "since": _iso(since),
            "last_seen": _iso(self.last_seen) if self.last_seen else None,
            "interval_s": self.interval,
            "grace": self.grace,
            "reason": reason,
            "low_space": self.space,
            "namespace": self.namespace,
            "exercise": self.exercise,
        }


async def bucket(relay: Relay, name: str, description: str) -> KeyValue:
    try:
        return await relay.js.key_value(name)
    except BucketNotFoundError:
        return await relay.js.create_key_value(
            js_api.KeyValueConfig(bucket=name, description=description, history=1, storage=js_api.StorageType.FILE)
        )


async def _keys(kv: KeyValue, pattern: str) -> list[str]:
    """The keys of a bucket that match, as they are at one moment.

    nats-py's ``KeyValue.keys`` watches the bucket instead. A key that is replaced while it does can be in neither what it
    lists nor what it hears of, and a caller that gives up leaves the watcher behind."""
    js, prefix = kv._js, kv._pre
    keys: list[str] = []
    while True:  # the server gives 100,000 at a time
        ask = json.dumps({"subjects_filter": prefix + pattern, "offset": len(keys)}).encode()
        info = await js._api_request(f"{js._prefix}.STREAM.INFO.{kv._stream}", ask, timeout=js._timeout)
        got = info["state"].get("subjects") or {}
        keys += (subject[len(prefix) :] for subject in got)
        if not got or len(keys) >= info.get("total", 0):
            return keys


AT_ONCE = 64  # values asked for together: one by one, a busy hub's 3,500 take a second and a half


async def get_all(kv: KeyValue, pattern: str, at: Callable[[str], bool] | None = None) -> list[bytes]:
    """The values of a bucket's keys that match, and with ``at`` only those of the sites it is true for."""

    async def one(key: str) -> bytes | None:
        with contextlib.suppress(KeyNotFoundError):
            return (await kv.get(key)).value
        return None

    keys = [k for k in await _keys(kv, pattern) if at is None or at(k.split(".", 1)[0])]
    out: list[bytes | None] = []
    for i in range(0, len(keys), AT_ONCE):
        out += await asyncio.gather(*(one(k) for k in keys[i : i + AT_ONCE]))
    return [v for v in out if v]


class StateView:
    """Reads and writes the buckets. The writer is ``StateKeeper``; anyone with a connection can read."""

    def __init__(self, relay: Relay) -> None:
        self.relay = relay
        self._state: KeyValue | None = None
        self._sources: KeyValue | None = None
        self._sites: KeyValue | None = None

    async def state_bucket(self) -> KeyValue:
        if self._state is None:
            self._state = await bucket(self.relay, STATE_BUCKET, "Relay: last value of each entity's components")
        return self._state

    async def sources_bucket(self) -> KeyValue:
        if self._sources is None:
            self._sources = await bucket(self.relay, SOURCES_BUCKET, "Relay: liveness of each source")
        return self._sources

    async def sites_bucket(self) -> KeyValue:
        if self._sites is None:
            self._sites = await bucket(self.relay, SITES_BUCKET, "Relay: liveness of each site, as the hub hears it")
        return self._sites

    # -- writing ---------------------------------------------------------------------------------------------
    async def put(self, c: Component) -> bool:
        """Keep ``c`` unless what is stored is newer (messages can arrive out of order after a link drop)."""
        kv = await self.state_bucket()
        with contextlib.suppress(KeyNotFoundError):
            old = await kv.get(c.key)
            if old.value and Component.decode(old.value).time > c.time:
                return False
        await kv.put(c.key, c.encode())
        return True

    async def set_source(
        self, site: str, source: str, status: str, *, interval: float, reason: str | None = None
    ) -> SourceStatus:
        kv = await self.sources_bucket()
        now = utcnow()
        key = f"{site}.{key_token(source)}"
        since = now
        with contextlib.suppress(KeyNotFoundError):
            entry = await kv.get(key)
            if entry.value:
                old = SourceStatus.decode(entry.value)
                if old.status == status and old.online_at(now) == (status == "online"):
                    since = old.since
        st = SourceStatus(site, source, status, since, now, interval, reason)
        await kv.put(key, st.encode())
        return st

    # -- reading ---------------------------------------------------------------------------------------------
    async def sources(self, site: str | None = None) -> list[dict[str, Any]]:
        now = utcnow()
        rows = [SourceStatus.decode(v) for v in await get_all(await self.sources_bucket(), f"{site or '*'}.*")]
        return sorted((s.view(now) for s in rows), key=lambda s: (s["site"], s["source"]))

    async def site_statuses(self) -> dict[str, SiteStatus]:
        rows = [SiteStatus.decode(v) for v in await get_all(await self.sites_bucket(), "*")]
        return {s.site: s for s in rows}

    async def sites(self) -> list[dict[str, Any]]:
        """Each site's liveness as the hub hears it. Empty at a leaf, which hears nobody else."""
        now = utcnow()
        return [s.view(now) for _, s in sorted((await self.site_statuses()).items())]

    async def _quiet(self) -> set[str]:
        return {s["site"] for s in await self.sites() if s["status"] == "quiet"}

    async def _online(self) -> dict[tuple[str, str], bool]:
        now = utcnow()
        rows = [SourceStatus.decode(v) for v in await get_all(await self.sources_bucket(), "*.*")]
        return {(s.site, s.source): s.online_at(now) for s in rows}

    async def components(self, site: str | None = None, at: Callable[[str], bool] | None = None) -> list[Component]:
        return [Component.decode(v) for v in await get_all(await self.state_bucket(), f"{site or '*'}.*.*", at)]

    async def entity(self, entity: str, site: str | None = None) -> list[dict[str, Any]]:
        """One entity's live components and its stale ones, per site. Found by Lattice id or by the source's ref."""
        kv = await self.state_bucket()
        rows = [Component.decode(v) for v in await get_all(kv, f"{site or '*'}.{key_token(entity)}.*")]
        if not rows:  # a ref whose messages carried Lattice ids: find it by the ref they recorded
            rows = [c for c in await self.components(site) if c.ref == entity]
        return self._group(rows, await self._online(), await self._quiet())

    async def entities(self, site: str | None = None, at: Callable[[str], bool] | None = None) -> list[dict[str, Any]]:
        """Every entity at ``site``, or at each site that ``at`` is true for. What is at another isn't read."""
        return self._group(await self.components(site, at), await self._online(), await self._quiet())

    @staticmethod
    def _group(rows: list[Component], online: dict[tuple[str, str], bool], quiet: set[str]) -> list[dict[str, Any]]:
        now = utcnow()
        out: dict[tuple[str, str], dict[str, Any]] = {}
        for c in sorted(rows, key=lambda c: (c.site, c.entity, c.component)):
            e = out.setdefault(
                (c.site, c.entity), {"site": c.site, "entity": c.entity, "refs": [], "components": {}, "stale": {}}
            )
            if c.ref and c.ref not in e["refs"]:
                e["refs"].append(c.ref)
            v = c.view(now, online.get((c.site, c.source)), c.site in quiet)
            (e["stale"] if now > c.expires else e["components"])[c.component] = v
        return list(out.values())


class StateKeeper:
    """Runs inside ``relay serve``: keeps ``RELAY_STATE`` current from the configured routes."""

    def __init__(self, relay: Relay, cfg: Config, view: StateView | None = None, modes: ModeKeeper | None = None) -> None:
        self.relay = relay
        self.cfg = cfg
        self.view = view or StateView(relay)
        self.modes = modes
        self.tasks: list[asyncio.Task[None]] = []

    async def start(self) -> None:
        durable = f"relay-state-{self.cfg.site}"
        patterns = [r.match for r in self.cfg.state.routes]
        before = [f"{durable}-{i}" for i in range(len(patterns))]
        self.tasks += await follow(self.relay, durable, patterns, self._handle, history=True, before=before)

    async def _handle(self, env: Envelope) -> None:
        for route in self.cfg.state.routes:
            if matches(route.match, str(env.subject)):
                for c in components_from(env, route):
                    await self.view.put(c)
                if self.modes is not None:
                    await self.modes.heard(env, route)
