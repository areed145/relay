"""Operating modes: what a site, or one thing at it, is doing now (home, away; workover), said as state for the pieces that care.

The mode lives in the control layer, such as a Home Assistant ``input_select``, and arrives as one of the readings that
Relay already carries. The hub's config names which reading it is, per site::

    modes:
      lake: {ref: input_select.house_mode}

and the hub publishes, stored in ``RELAY_RELAY``::

    relay.<hub>.mode.changed    {site, mode, was, since, said, modes, ref}

A thing can have a mode of its own (#344): a well in workover while the rest run. ``things`` says which readings are one, and each
goes out as a kind of its own, so that nobody takes a well's mode for its site's::

    modes:
      northfield: {things: [{ref: "*.mode"}]}

    relay.<hub>.entity_mode.changed    the same, and entity: the Lattice id of the thing

The names are the source's own: Relay knows none of them, and passes on the list that the source chooses from
(``modes``) so a reader can tell a misspelled name from a mode that isn't on. The message answers the one that carried the
reading, whose id is its causation.

``mode`` is null when the source no longer has the reading. A reading of quality ``bad`` changes nothing, since a Home
Assistant that restarts says ``unavailable`` for a minute and the house is as empty as before.

A mode that stays is said again each day, with a new ``said``, so it outlives the stream's retention, and whoever goes by it can
tell a mode that nobody says any more: Relay was down for days, or its config no longer names one.

When the config no longer names the reading that was a thing's mode, its mode is null, as one nobody knows: another reading may be
about to say it. A day later, if none has, that is said once with ``gone``: the thing has no mode of its own any more.

Each mode is kept in the bucket ``RELAY_MODES``, a site's under its name and a thing's under
``<site>.<entity>``. What follows from a mode is for others to decide.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING, Any

from nats.js.errors import KeyNotFoundError
from nats.js.kv import KeyValue

from .envelope import Envelope, utcnow
from .state import bucket, get_all, key_token, lookup

if TYPE_CHECKING:
    from .client import Relay
    from .config import Config, StateRoute, ThingMode

log = logging.getLogger("relay.modes")

CHANGED = "relay.mode.changed"
ENTITY_CHANGED = "relay.entity_mode.changed"
MODES_BUCKET = "RELAY_MODES"
SAY_AGAIN = timedelta(days=1)


@dataclass(frozen=True, slots=True)
class SiteMode:
    """The operating mode of one site, or of one ``entity`` at it, as its source last said it."""

    site: str
    mode: str | None
    since: datetime
    heard: datetime  # the source's time of the last reading
    said: datetime  # when it was last published
    ref: str
    modes: tuple[str, ...] = ()
    entity: str | None = None

    @property
    def key(self) -> str:
        return key_of(self.site, self.entity)

    @property
    def kind(self) -> str:
        return ENTITY_CHANGED if self.entity else CHANGED

    def encode(self) -> bytes:
        times = {k: getattr(self, k).astimezone(UTC).isoformat() for k in ("since", "heard", "said")}
        said = {"site": self.site, "mode": self.mode, "ref": self.ref, "modes": list(self.modes), "entity": self.entity}
        return json.dumps(said | times).encode()

    @classmethod
    def decode(cls, raw: bytes) -> SiteMode:
        d = json.loads(raw)
        times = {k: datetime.fromisoformat(d[k]) for k in ("since", "heard", "said")}
        return cls(site=d["site"], mode=d["mode"], ref=d["ref"], modes=tuple(d["modes"]), entity=d.get("entity"), **times)

    def view(self) -> dict[str, Any]:
        return {
            "site": self.site,
            **({"entity": self.entity} if self.entity else {}),
            "mode": self.mode,
            "since": self.since.astimezone(UTC).isoformat(),
            "said": self.said.astimezone(UTC).isoformat(),
            "modes": list(self.modes),
            "ref": self.ref,
        }


def key_of(site: str, entity: str | None = None) -> str:
    return f"{site}.{key_token(entity)}" if entity else site


class ModeKeeper:
    """Runs inside a hub's ``relay serve``: hears the readings that are modes, and says when one changes."""

    def __init__(self, relay: Relay, cfg: Config) -> None:
        self.relay = relay
        self.cfg = cfg
        self._kv: KeyValue | None = None
        self._lock = asyncio.Lock()
        self._whose: dict[tuple[str, str], tuple[datetime, set[str]]] = {}  # kept in memory: a reading comes often
        self._known = False
        self.tasks: list[asyncio.Task[None]] = []

    async def start(self) -> None:
        self.tasks.append(asyncio.create_task(self._repeat(), name="modes-repeat"))

    async def _repeat(self, every: float = 600.0) -> None:
        while True:
            try:
                await self.say_again()
            except Exception as e:
                log.warning("could not say the operating modes again, will retry: %s", e)
            await asyncio.sleep(every)

    async def say_again(self, now: datetime | None = None) -> int:
        """Say each mode that was last said a day ago. Returns how many."""
        n, now = 0, now or utcnow()
        for raw in await get_all(self.relay, MODES_BUCKET, await self._bucket(), ">"):
            key = SiteMode.decode(raw)
            async with self._lock:
                st = await self.kept(key.site, key.entity)
                about = [key.entity] if key.entity else []
                if st is not None and now - st.said >= SAY_AGAIN:
                    st = replace(st, said=now)
                    await self.relay.publish(st.kind, st.view() | {"was": st.mode}, entities=about)
                    await self._put(st)
                    n += 1
                elif st is None and key.entity:  # the config no longer says that it has a mode of its own
                    if key.mode is not None or now - key.said >= SAY_AGAIN:
                        await self._leave(key, now)
        return n

    async def _leave(self, st: SiteMode, now: datetime) -> None:
        """Say that nobody knows a thing's mode, or a day later that it has none."""
        want = self.cfg.modes.get(st.site)
        gone = st.mode is None and not (want and any(t.of == st.entity for t in want.things))
        new = replace(st, mode=None, since=st.since if st.mode is None else now, said=now)
        await self.relay.publish(
            new.kind, new.view() | {"was": st.mode} | ({"gone": True} if gone else {}), entities=[str(st.entity)]
        )
        if gone:
            await (await self._bucket()).delete(st.key)
            log.info("%s has no mode of its own any more", st.key)
        else:
            await self._put(new)

    async def _put(self, st: SiteMode) -> None:
        await (await self._bucket()).put(st.key, st.encode())

    async def _bucket(self) -> KeyValue:
        if self._kv is None:
            self._kv = await bucket(self.relay, MODES_BUCKET, "Relay: the operating mode of each site, and of things at it")
        return self._kv

    def _configured(self, st: SiteMode) -> bool:
        """Whether the reading a mode was kept from is still the one the config names; one from another reading isn't it."""
        want = self.cfg.modes.get(st.site)
        if want is None:
            return False
        return any(t.says(st.ref, st.entity) for t in want.things) if st.entity else want.ref == st.ref

    async def kept(self, site: str, entity: str | None = None) -> SiteMode | None:
        """What the configured reading last said of a site, or of one thing at it."""
        with contextlib.suppress(KeyNotFoundError):
            e = await (await self._bucket()).get(key_of(site, entity))
            if e.value:
                st = SiteMode.decode(e.value)
                return st if self._configured(st) else None
        return None

    async def all(self) -> list[dict[str, Any]]:
        """Every site's mode that is configured and has been heard."""
        return await self._listed("*")

    async def things(self) -> list[dict[str, Any]]:
        """The same of each thing that has a mode of its own."""
        return await self._listed("*.*")

    async def _listed(self, pattern: str) -> list[dict[str, Any]]:
        if not self.cfg.modes:
            return []
        rows = [SiteMode.decode(v) for v in await get_all(self.relay, MODES_BUCKET, await self._bucket(), pattern)]
        return [m.view() for m in sorted(rows, key=lambda m: (m.site, m.entity or "")) if self._configured(m)]

    async def heard(self, env: Envelope, route: StateRoute, now: datetime | None = None) -> bool:
        """Take a reading that may be the mode of a site or of a thing there. True when that was published."""
        site, data = env.source.site, env.data if isinstance(env.data, dict) else {}
        want, ref = self.cfg.modes.get(site), lookup(data, route.ref)
        if want is None or ref is None:
            return False
        said = ref == want.ref and await self._take(env, route, str(ref), None, want.options, [], now)
        whose: dict[str, ThingMode] = {}
        lines = [t for t in want.things if fnmatchcase(str(ref), t.ref)]
        for t in lines:
            if entity := t.of or next(iter(env.entities), None):
                whose.setdefault(entity, t)
            else:
                log.warning("%s at %s is a mode, but it names no thing in Lattice, so nobody knows whose", ref, site)
        if not lines:
            return said
        when = min(env.time, now or utcnow())
        at, had = (await self._read()).get((site, str(ref)), (when, set()))
        if when < at:  # an older one, late: what it names has been another's since
            whose = {e: t for e, t in whose.items() if e in had}
        for entity, t in whose.items():
            said = await self._take(env, route, str(ref), entity, t.options, t.names, now) or said
        if when >= at:
            for entity in had - set(whose):
                await self._moved(site, entity, str(ref), when, now or utcnow())
            self._whose[site, str(ref)] = when, set(whose)
        return said

    async def _read(self) -> dict[tuple[str, str], tuple[datetime, set[str]]]:
        """Whose mode each reading was when it was last heard, and when that was."""
        if not self._known:
            for raw in await get_all(self.relay, MODES_BUCKET, await self._bucket(), "*.*"):
                st = SiteMode.decode(raw)
                at, whose = self._whose.get((st.site, st.ref), (st.heard, set()))
                about = {str(st.entity)} if st.mode is not None else set()
                self._whose[st.site, st.ref] = max(at, st.heard), whose | about
            self._known = True
        return self._whose

    async def _moved(self, site: str, entity: str, ref: str, at: datetime, now: datetime) -> None:
        """A reading that names another thing than before says nothing of the first any more, whose mode nobody knows then."""
        async with self._lock:
            st = await self.kept(site, entity)
            if st is not None and st.ref == ref and st.mode is not None and st.heard <= at:
                await self._leave(replace(st, heard=min(at, now)), now)

    async def _take(
        self, env: Envelope, route: StateRoute, ref: str, entity: str | None, options: str, names: list[str], now: datetime | None
    ) -> bool:
        site, data = env.source.site, env.data
        value = lookup(data, route.value)
        if value is not None and lookup(data, route.quality) == "bad":
            return False
        mode, now = None if value is None else str(value), now or utcnow()
        at = min(env.time, now)  # one reading from a clock that is ahead must not make the next ones look old
        async with self._lock:
            old = await self.kept(site, entity)
            if old is not None and at < old.heard:
                if mode != old.mode:
                    log.info("%s was in mode %s at %s, before what it has said since", key_of(site, entity), mode, at)
                return False
            if old is not None and old.ref != ref:
                log.warning("%s has two readings that are its mode, %s and %s: the newest counts", old.key, old.ref, ref)
            given = names or lookup(data, options)
            modes = tuple(str(m) for m in given) if isinstance(given, list) else old.modes if old else ()
            if old is not None and old.mode == mode and old.modes == modes:
                await self._put(replace(old, heard=at))  # so one from before this is known to be late
                return False
            same = old is not None and old.mode == mode
            st = SiteMode(site, mode, old.since if old and same else at, at, now, ref, modes, entity)
            await self.relay.publish(
                st.kind,
                st.view() | {"was": old.mode if old else None},
                entities=[entity] if entity else env.entities,
                correlation=env.correlation or env.id,
                causation=env.id,
            )
            await self._put(st)  # after it is published: a failure here says it twice, not never
        if not same:
            log.info("%s is in mode %s", key_of(site, entity), mode)
        return True
