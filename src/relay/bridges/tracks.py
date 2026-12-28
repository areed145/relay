"""What the bridges for sensors that follow moving things share: one kind, ``tracks.scan.taken``.

A scan is one look of one sensor at everything it sees: an ADS-B receiver's list of aircraft, or one turn of a radar. It goes out
whole, as a GeoJSON picture, so Relay's last value of the sensor is what it sees now, and what has gone is gone from it. The
sensor is what a scan is about. What it sees comes and goes within minutes and has no Lattice id, and whether two sensors'
tracks are one aircraft isn't Relay's to say: each keeps the ``address`` it was given, for a reader to compare.
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from ..config import parse_duration
from ..envelope import Envelope, Source, utcnow
from . import Bridge

KIND = "tracks.scan.taken"
MOST = 4096  # tracks in one scan
Feature = dict[str, Any]


def feature(track: str, lon: float, lat: float, **known: Any) -> Feature:
    """One track. What the sensor doesn't know of it is left out."""
    said = {k: v for k, v in known.items() if v is not None}
    at = [round(lon, 6), round(lat, 6)]
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": at}, "properties": {"track": track, **said}}


def number(value: Any) -> float | None:
    """A number a source gave, or None: a word, a true or false, or something that isn't finite isn't one."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return value


class TracksBridge(Bridge):
    """A sensor whose scans go out as ``tracks.scan.taken``. It is online while they come, and offline after ``silent_after``."""

    reports_liveness = True

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        try:
            self.sensor = str(self.options.get("sensor") or self.name)
            self.silent_after = parse_duration(self.options.get("silent_after", "30s")).total_seconds()
        except ValueError as e:
            raise ValueError(f"bridge {self.name!r}: {e}") from None
        self.heard = time.monotonic()
        self.trouble = ""

    def warn(self, why: str) -> None:
        """Log a trouble once, not at every scan."""
        if why != self.trouble:
            self.trouble = why
            self.log.warning("%s", why)

    async def scan(self, at: datetime, tracks: Iterable[Feature]) -> Envelope:
        picture = {"type": "FeatureCollection", "features": list(tracks)[:MOST]}
        return Envelope(
            source=Source(service=self.service, site=self.relay.source.site),
            kind=KIND,
            time=at if at < utcnow() + timedelta(minutes=1) else utcnow(),
            data={"sensor": self.sensor, "count": len(picture["features"]), "picture": picture},
            entities=await self.resolve(self.sensor),
            schema_version=(self.relay.registry.latest(KIND) if self.relay.registry else None) or 1,
        )

    async def say(self, at: datetime, tracks: Iterable[Feature]) -> None:
        """Send a scan. One that can't go out is dropped, since the next is newer and has everything in it."""
        self.heard = time.monotonic()
        try:
            await self.relay.publish_envelope(await self.scan(at, tracks))
        except Exception as e:
            self.warn(f"a scan didn't go out: {e or type(e).__name__}")
        else:
            self.trouble = ""
        if self.status != "online":
            await self.online()

    async def silent(self, why: str) -> None:
        """Nothing new came. After a while that means the sensor is offline."""
        if time.monotonic() - self.heard > self.silent_after and self.status == "online":
            self.log.warning("%s: %s", self.sensor, why)
            await self.offline(why[:200])

    async def watch(self, why: str) -> None:
        while True:
            await asyncio.sleep(min(self.silent_after / 2, 5.0))
            await self.silent(why)
