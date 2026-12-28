"""ADS-B bridge: what an ADS-B receiver hears becomes scans at its site.

Aircraft say where they are by radio, about twice a second. A receiver's decoder (readsb, dump1090, PiAware, tar1090) keeps the
newest of each in a file it serves over HTTP, ``aircraft.json``, and this bridge reads that::

    - name: harbor-adsb
      type: adsb
      url: http://receiver.example/data/aircraft.json
      every: 5s                 # how often it looks
      sensor: ADSB              # what the receiver is called; default: the bridge's name
      older_than: 30s           # an aircraft whose position is older is left out
      silent_after: 30s         # the receiver is offline when nothing new came for so long
      entities: {lattice: "http://lattice:8095", namespace: airfield, scheme: element, ref: "harbor/{ref}"}

Each look goes out as one ``tracks.scan.taken`` (see :mod:`relay.bridges.tracks`), at the time the receiver wrote the file. A
receiver that hangs can leave its last file standing, and a web server goes on serving it. So a file whose time doesn't move
isn't sent again, and counts as silence.

An aircraft that is heard and doesn't say where it is has no place in a picture, and is left out.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx

from ..config import KEPT, parse_duration
from .tracks import Feature, TracksBridge, feature, number


def track_of(a: Any, older_than: float) -> Feature | None:
    """One entry of ``aircraft``; None when it has no position, or an old one."""
    if not isinstance(a, dict) or not isinstance(a.get("hex"), str) or not a["hex"]:
        return None
    lat, lon, seen = number(a.get("lat")), number(a.get("lon")), number(a.get("seen_pos")) or 0.0
    if lat is None or lon is None or abs(lat) > 90 or abs(lon) > 180 or seen > older_than:
        return None
    given, ground = a["hex"].lower(), a.get("alt_baro") == "ground"
    heading, height, climb = number(a.get("track")), number(a.get("alt_baro")), number(a.get("baro_rate"))
    if heading is None:
        heading = number(a.get("true_heading"))  # what one on the ground says instead
    return feature(
        given,
        lon,
        lat,
        address=None if given.startswith("~") else given,  # "~": the decoder made it up
        label=str(a.get("flight") or "").strip() or None,
        altitude_ft=height,
        on_ground=ground,
        speed_kt=number(a.get("gs")),
        heading_deg=heading,
        climb_fpm=climb,
        squawk=a["squawk"] if isinstance(a.get("squawk"), str) else None,
        seen_s=round(seen, 1),
    )


class AdsbBridge(TracksBridge):
    type = "adsb"

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        self.url = str(self.options.get("url") or "")
        if not self.url.startswith(("http://", "https://")):
            raise ValueError(
                f"bridge {self.name!r}: url must be the receiver's aircraft.json, such as http://host/data/aircraft.json"
            )
        try:
            self.every = parse_duration(self.options.get("every", "5s")).total_seconds()
            self.older_than = parse_duration(self.options.get("older_than", "30s")).total_seconds()
        except ValueError as e:
            raise ValueError(f"bridge {self.name!r}: {e}") from None
        if self.every <= 0:
            raise ValueError(f"bridge {self.name!r}: every must be more than zero")
        self.newest = 0.0  # when the receiver wrote what was sent last

    async def look(self, http: httpx.AsyncClient) -> bool:
        """Read the file once. True when there was something new in it."""
        got = await http.get(self.url)
        got.raise_for_status()
        body = got.json()
        now = number(body.get("now")) if isinstance(body, dict) else None
        if now is None or not isinstance(body.get("aircraft"), list):
            raise ValueError("that isn't an aircraft.json: it needs now and aircraft")
        if now == self.newest:
            return False
        at = datetime.fromtimestamp(now, UTC)
        await self.say(at, [t for a in body["aircraft"] if (t := track_of(a, self.older_than))])
        self.newest = now
        return True

    async def run(self) -> None:
        async with httpx.AsyncClient(timeout=max(self.every, 5.0), limits=KEPT) as http:
            while True:
                why = "the receiver's file doesn't change any more"
                try:
                    await self.look(http)
                except (httpx.HTTPError, ValueError, OverflowError, OSError) as e:
                    why = f"can't read the receiver: {e or type(e).__name__}"
                    self.warn(why)
                await self.silent(why)
                await asyncio.sleep(self.every)
