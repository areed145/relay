"""Site liveness: every node says it is there, and the hub notices when one stops.

Each ``relay serve`` publishes ``relay.<site>.site.heartbeat`` (live, not stored) every ``liveness.interval``, with the
interval it keeps, so the hub's patience follows the site's own pace. The hub listens for them, keeps each site's
status in ``RELAY_SITES``, and publishes, stored in ``RELAY_RELAY``::

    relay.<hub>.site.quiet    ``grace`` heartbeats in a row were missed: {site, last_seen, interval_s, grace}
    relay.<hub>.site.back     a quiet site's heartbeat was heard again: {site, last_seen, quiet_s}

The heartbeat also carries what the site finds of its own room (``space.py``), and the hub publishes, stored beside those::

    relay.<hub>.space.low     the site's disk or store is nearly full: {site, summary, low, free, min_free, used, max_store}
    relay.<hub>.space.ok      it has room again: {site, summary, ...}, answering the ``low`` as ``back`` does ``quiet``

and which project the site is part of, its ``namespace``, and whether that is an ``exercise`` (``by_project.py``).

A heartbeat is not stored, so a site whose store is already full can still say so.

``back`` carries the ``quiet`` message's id as its correlation and causation, so whatever was opened on one is closed
by the other. Relay says only that it can't hear the site; whether that is a dead link or a dead house, and who should
look, is for others.

The hub judges a site only while it is listening itself: after a restart, or when its own connection to NATS returns,
every site gets its full patience again. A configured site that has never been heard is ``unknown``, not quiet, so
adding a site to the config before it is installed raises nothing.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Any

from nats.js.errors import KeyNotFoundError

from .config import Role
from .envelope import Envelope, utcnow
from .space import SpaceWatch
from .state import SiteStatus, StateView

if TYPE_CHECKING:
    from .client import Relay
    from .config import Config
    from .pieces import PieceKeeper

log = logging.getLogger("relay.sites")

HEARTBEAT = "relay.site.heartbeat"
QUIET = "relay.site.quiet"
BACK = "relay.site.back"
LOW = "relay.space.low"
OK = "relay.space.ok"


class SiteKeeper:
    """Runs inside ``relay serve``: sends this site's heartbeat and, at a hub, keeps every site's status."""

    def __init__(
        self,
        relay: Relay,
        cfg: Config,
        view: StateView | None = None,
        space: SpaceWatch | None = None,
        pieces: PieceKeeper | None = None,
    ) -> None:
        self.relay = relay
        self.cfg = cfg
        self.view = view or StateView(relay)
        self.space = space or SpaceWatch(relay, cfg.space)
        self.pieces = pieces  # what the heartbeats say of the watches on pieces goes through it
        self.interval, _ = cfg.liveness.limits(cfg.site)
        self.sites: dict[str, SiteStatus] = {}
        self.listening: datetime | None = None  # since when the hub has been able to hear; None while it can't
        self.tasks: list[asyncio.Task[None]] = []
        self._unkept: set[str] = set()  # sites whose last put failed: a quiet one sends no heartbeat to try it again
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        if self.cfg.topology.role is Role.HUB:
            await self._load()
            # Each by name: a link that may speak only for its own site never hears that the hub wants every site's.
            for site in ["*", *self.sites]:
                heard = self.heard if site != "*" else self._stranger
                await self.relay.subscribe(f"relay.{site}.{HEARTBEAT.split('.', 1)[1]}", heard)
            self.tasks.append(asyncio.create_task(self._watch(), name="site-watch"))
        self.tasks.append(asyncio.create_task(self._beat(), name="site-heartbeat"))

    async def _load(self) -> None:
        """Pick up where the last run left off; forget sites no longer configured."""
        kept = await self.view.site_statuses()
        kv = await self.view.sites_bucket()
        for gone in kept.keys() - set(self.cfg.topology.sites):
            with contextlib.suppress(KeyNotFoundError):
                await kv.delete(gone)
        for site in self.cfg.topology.sites:
            interval, grace = self.cfg.liveness.limits(site)
            old = kept.get(site) or SiteStatus(site, "unknown", utcnow(), None, interval, grace)
            await self._keep(replace(old, grace=grace))

    async def _keep(self, st: SiteStatus) -> None:
        self.sites[st.site] = st  # first, so an event just published isn't said again when the bucket refuses this
        self._unkept.add(st.site)
        await (await self.view.sites_bucket()).put(st.site, st.encode())
        self._unkept.discard(st.site)

    # -- this site's heartbeat -------------------------------------------------------------------------------
    async def _beat(self) -> None:
        while True:
            if self.relay.connected:  # a heartbeat queued while cut off would be a lie when it arrives
                try:
                    room = await self.space.look()
                    said = {"interval_s": self.interval, "space": room.view(), "exercise": self.cfg.exercise}
                    said |= {"namespace": self.cfg.namespace} if self.cfg.namespace else {}
                    said |= self.pieces.beat() if self.pieces else {}
                    await self.relay.publish(HEARTBEAT, said, durable=False)
                except Exception as e:  # a missed heartbeat must never stop the node
                    log.warning("heartbeat not sent: %s", e)
            await asyncio.sleep(self.interval)

    # -- the hub's watch -------------------------------------------------------------------------------------
    async def _stranger(self, env: Envelope) -> None:
        if env.source.site not in self.sites:
            log.warning("heartbeat from %r, which is not one of this deployment's sites", env.source.site)

    async def heard(self, env: Envelope) -> None:
        """The heartbeat of one of the deployment's sites arrived."""
        site, now = env.source.site, utcnow()
        async with self._lock:
            old = self.sites[site]
            data = env.data if isinstance(env.data, dict) else {}
            pace = data.get("interval_s")
            interval = float(pace) if isinstance(pace, int | float) and pace > 0 else old.interval
            st = replace(old, status="online", last_seen=now, interval=interval, event=None)
            said = data.get("namespace")
            st = replace(st, namespace=said if isinstance(said, str) and said else None, exercise=data.get("exercise") is True)
            if old.status != "online":
                st = replace(st, since=now)
            if old.status == "quiet":
                gap = (now - old.last_seen).total_seconds() if old.last_seen else None
                await self.relay.publish(
                    BACK,
                    {"site": site, "last_seen": old.last_seen.isoformat() if old.last_seen else None, "quiet_s": gap},
                    correlation=old.event,
                    causation=old.event,
                )
                log.info("site %s is back after %.0fs", site, gap or 0)
            await self._keep(st)
            if isinstance(data.get("space"), dict):  # a Relay older than this says nothing of its room
                await self._room(st, data["space"])
            if self.pieces:
                await self.pieces.heard_from(site, data)

    async def _room(self, st: SiteStatus, space: dict[str, Any]) -> None:
        """Say once that a site is running out of room, and once that it isn't. A publish that fails is tried again at
        the next heartbeat."""
        unsure = set(space.get("unsure") or ())  # it restarted and can't tell: what it said before still holds
        low = tuple(sorted({*(space.get("low") or ()), *(p for p in st.space_low if p in unsure)}))
        data = {"site": st.site, **{k: v for k, v in space.items() if k != "unsure"},
                "summary": f"{st.site} {space.get('summary')}"}  # fmt: skip
        if low:
            event, said = st.space_event, data["summary"] if space.get("low") else st.space
            if event is None:
                event = (await self.relay.publish(LOW, data)).id
                log.warning("%s", said)
            if (event, said, low) != (st.space_event, st.space, st.space_low):
                await self._keep(replace(st, space=said, space_event=event, space_low=low))
        elif st.space_event is not None:
            await self.relay.publish(OK, data, correlation=st.space_event, causation=st.space_event)
            await self._keep(replace(st, space=None, space_event=None, space_low=()))
            log.info("%s", data["summary"])

    async def check(self, now: datetime | None = None) -> list[str]:
        """Call quiet every site whose heartbeats stopped; returns them. A publish that fails is tried again."""
        now = now or utcnow()
        if not self.relay.connected:
            self.listening = None
            return []
        if self.listening is None:
            self.listening = now
        out = []
        async with self._lock:
            for st in list(self.sites.values()):
                if st.status != "online" or st.last_seen is None or st.site == self.cfg.site:
                    continue
                if (now - max(st.last_seen, self.listening)).total_seconds() <= st.patience:
                    continue
                env = await self.relay.publish(
                    QUIET,
                    {"site": st.site, "last_seen": st.last_seen.isoformat(), "interval_s": st.interval, "grace": st.grace},
                )
                if self.pieces:
                    await self.pieces.lost(st.site)
                await self._keep(replace(st, status="quiet", since=now, event=env.id))
                log.warning("site %s is quiet: last heard %s", st.site, st.last_seen.isoformat())
                out.append(st.site)
            for site in list(self._unkept):
                await self._keep(self.sites[site])
        return out

    async def _watch(self) -> None:
        while True:
            try:
                await self.check()
            except Exception as e:
                log.warning("site check failed, will retry: %s", e)
            await asyncio.sleep(min([1.0, *(s.interval / 4 for s in self.sites.values())]))
