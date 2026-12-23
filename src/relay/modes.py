"""Operating modes: what a site is doing now (home, away; normal, shutdown), said as state for the pieces that care.

The mode lives in the control layer, such as a Home Assistant ``input_select``, and arrives as one of the readings that
Relay already carries. The hub's config names which reading it is, per site::

    modes:
      lake: {ref: input_select.house_mode}

and the hub publishes, stored in ``RELAY_RELAY``::

    relay.<hub>.mode.changed    {site, mode, was, since, modes, ref}

The names are the source's own: Relay knows none of them, and passes on the list that the source chooses from
(``modes``) so a reader can tell a misspelled name from a mode that isn't on. The message answers the one that carried the
reading, whose id is its causation.

``mode`` is null when the source no longer has the reading. A reading of quality ``bad`` changes nothing, since a Home
Assistant that restarts says ``unavailable`` for a minute and the house is as empty as before. A mode that stays is said again
once a day when its reading is, so it outlives the stream's retention.

Each site's mode is kept in the bucket ``RELAY_MODES``. What follows from a mode is for others to decide.
"""

from __future__ import annotations

import contextlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from nats.js.errors import KeyNotFoundError
from nats.js.kv import KeyValue

from .envelope import Envelope, utcnow
from .state import bucket, get_all, lookup

if TYPE_CHECKING:
    from .client import Relay
    from .config import Config, StateRoute

log = logging.getLogger("relay.modes")

CHANGED = "relay.mode.changed"
MODES_BUCKET = "RELAY_MODES"
SAY_AGAIN = timedelta(days=1)


@dataclass(frozen=True, slots=True)
class SiteMode:
    """One site's operating mode, as its source last said it."""

    site: str
    mode: str | None
    since: datetime
    heard: datetime  # the source's time of the last reading
    said: datetime  # when it was last published
    ref: str
    modes: tuple[str, ...] = ()

    def encode(self) -> bytes:
        times = {k: getattr(self, k).astimezone(UTC).isoformat() for k in ("since", "heard", "said")}
        return json.dumps({"site": self.site, "mode": self.mode, "ref": self.ref, "modes": list(self.modes)} | times).encode()

    @classmethod
    def decode(cls, raw: bytes) -> SiteMode:
        d = json.loads(raw)
        times = {k: datetime.fromisoformat(d[k]) for k in ("since", "heard", "said")}
        return cls(site=d["site"], mode=d["mode"], ref=d["ref"], modes=tuple(d["modes"]), **times)

    def view(self) -> dict[str, Any]:
        return {
            "site": self.site,
            "mode": self.mode,
            "since": self.since.astimezone(UTC).isoformat(),
            "modes": list(self.modes),
            "ref": self.ref,
        }


class ModeKeeper:
    """Runs inside a hub's ``relay serve``: hears the readings that are modes, and says when one changes."""

    def __init__(self, relay: Relay, cfg: Config) -> None:
        self.relay = relay
        self.cfg = cfg
        self._kv: KeyValue | None = None

    async def _bucket(self) -> KeyValue:
        if self._kv is None:
            self._kv = await bucket(self.relay, MODES_BUCKET, "Relay: each site's operating mode")
        return self._kv

    async def kept(self, site: str) -> SiteMode | None:
        """What the site's configured reading last said; one kept from another reading isn't it."""
        with contextlib.suppress(KeyNotFoundError):
            e = await (await self._bucket()).get(site)
            if e.value:
                st = SiteMode.decode(e.value)
                want = self.cfg.modes.get(site)
                return st if want is not None and want.ref == st.ref else None
        return None

    async def all(self) -> list[dict[str, Any]]:
        """Every site's mode that is configured and has been heard."""
        if not self.cfg.modes:
            return []
        rows = [SiteMode.decode(v) for v in await get_all(await self._bucket(), "*")]
        return [
            m.view()
            for m in sorted(rows, key=lambda m: m.site)
            if (c := self.cfg.modes.get(m.site)) is not None and c.ref == m.ref
        ]

    async def heard(self, env: Envelope, route: StateRoute, now: datetime | None = None) -> bool:
        """Take a reading that may be a site's mode. True when that was published."""
        site, data = env.source.site, env.data if isinstance(env.data, dict) else {}
        want = self.cfg.modes.get(site)
        if want is None or lookup(data, route.ref) != want.ref:
            return False
        value = lookup(data, route.value)
        if value is not None and lookup(data, route.quality) == "bad":
            return False
        mode = None if value is None else str(value)
        old, now = await self.kept(site), now or utcnow()
        if old is not None and env.time < old.heard:
            return False  # a late replay
        given = lookup(data, want.options)
        modes = tuple(str(m) for m in given) if isinstance(given, list) else old.modes if old else ()
        same = old is not None and old.mode == mode
        if old is not None and same and old.modes == modes and now - old.said < SAY_AGAIN:
            return False
        st = SiteMode(site, mode, old.since if old and same else env.time, env.time, now, want.ref, modes)
        await self.relay.publish(
            CHANGED,
            st.view() | {"was": old.mode if old else None},
            entities=env.entities,
            correlation=env.correlation or env.id,
            causation=env.id,
        )
        await (await self._bucket()).put(site, st.encode())  # after it is published: a failure here says it twice, not never
        if not same:
            log.info("site %s is in mode %s", site, mode)
        return True
