"""Whether this node still has room to store messages, said while it does.

NATS refuses every new message, an alert as much as a reading, once its disk is full or its streams reach
``max_file_store``. So each node looks at both and calls itself low before that: at less than ``space.min_free`` on the
disk, or at 80% of ``space.max_store``. ``/healthz`` says it here, and the site's heartbeat carries it to the hub, which
stores ``relay.<hub>.space.low`` for whoever opens a case about it (``sites.py``).

NATS counts a stream's bytes before the disk compresses them, so the two are judged apart.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import time
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .client import Relay
    from .config import SpaceConfig

log = logging.getLogger("relay.space")

STORE_SHARE = 0.8  # of max_store
MARGIN = 0.1  # how much better it has to get before it is no longer low, so it doesn't come and go at the limit
FRESH_S = 5.0  # /healthz needs no token, so asking often must cost nothing


@dataclass(frozen=True, slots=True)
class Room:
    """What is left, and which of ``disk`` and ``store`` is low."""

    free: int | None  # on the disk; None when it couldn't be read
    min_free: int
    used: int | None  # by every stream, as NATS counts
    max_store: int | None
    low: tuple[str, ...] = ()
    unsure: tuple[str, ...] = ()  # not known since this node started

    @property
    def summary(self) -> str:
        """Follows the site's name, or stands alone."""
        said = []
        if "disk" in self.low and self.free is not None:
            said.append(f"has {_gb(self.free)} of disk left (warns under {_gb(self.min_free)})")
        if "store" in self.low and self.used is not None and self.max_store:
            said.append(f"has used {_gb(self.used)} of the {_gb(self.max_store)} its messages may take")
        return "is running out of room: " + " and ".join(said) if said else "has room for its messages"

    def view(self) -> dict[str, Any] | None:
        """For the heartbeat. None while nothing is known to be low and something isn't known to be fine: the hub then
        keeps what it was told before this node restarted."""
        if self.unsure and not self.low:
            return None
        return {k: v for k, v in asdict(self).items() if k != "unsure"} | {"low": list(self.low), "summary": self.summary}


def _gb(n: int) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e8 else f"{n / 1e6:.0f} MB"


def judge(cfg: SpaceConfig, free: int | None, used: int | None, was: Room | None = None) -> Room:
    """What is low now. A number that couldn't be read leaves its part as it ``was``, and so does one inside the margin.
    A node that has just started has no ``was``: then such a part is ``unsure``, which is not that it is fine."""
    low, unsure = [], []

    def part(name: str, bad: bool, good: bool) -> None:
        if bad or (not good and was and name in was.low):
            low.append(name)
        elif not good and (was is None or name in was.unsure):
            unsure.append(name)

    if cfg.min_free:
        part("disk", free is not None and free < cfg.min_free, free is not None and free >= cfg.min_free * (1 + MARGIN))
    if top := cfg.max_store:
        part("store", used is not None and used >= top * STORE_SHARE,
             used is not None and used < top * STORE_SHARE * (1 - MARGIN))  # fmt: skip
    if was:  # the last number read, so that what is still low can still say how low
        free, used = was.free if free is None else free, was.used if used is None else used
    return Room(free, cfg.min_free, used, cfg.max_store, tuple(low), tuple(unsure))


class SpaceWatch:
    def __init__(self, relay: Relay, cfg: SpaceConfig) -> None:
        self.relay = relay
        self.cfg = cfg
        self.room: Room | None = None
        self._looked = float("-inf")
        self._lock = asyncio.Lock()

    async def look(self) -> Room:
        """The room there is, read again when the last look is more than a few seconds old."""
        async with self._lock:
            if self.room is None or time.monotonic() - self._looked >= FRESH_S:
                self.room = judge(self.cfg, self._free(), await self._used(), self.room)
                self._looked = time.monotonic()
            return self.room

    def _free(self) -> int | None:
        try:
            return shutil.disk_usage(self.cfg.path).free
        except OSError as e:
            log.warning("can't read the free space at %s: %s", self.cfg.path, e)
            return None

    async def _used(self) -> int | None:
        if not self.cfg.max_store:
            return None
        try:
            async with asyncio.timeout(1):  # whoever reads /healthz won't wait much longer
                return (await self.relay.js.account_info()).storage
        except Exception as e:
            log.warning("can't read how much NATS stores: %s", e)
            return None
