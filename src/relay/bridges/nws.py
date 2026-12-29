"""Weather warnings: what a weather office says is coming becomes the site's outlook.

The US National Weather Service gives its warnings, watches and advisories away as GeoJSON, in the words of the Common Alerting
Protocol, and this bridge reads that::

    - name: harbor-weather
      type: nws
      url: https://api.weather.gov/alerts/active?zone=TXC057    # a county or a forecast zone; the office sees what is asked for
      every: 5m                 # how often it looks
      source: WX                # what the message is about; default: the bridge's name
      status: actual            # ``exercise`` for a made-up site, whose warnings aren't real
      entities: {lattice: "http://lattice:8095", namespace: airfield, scheme: element, ref: "harbor/{ref}"}

Everything in force goes out whole as one ``outlook.report.issued``: when something in it changed, and every ``again`` even when
nothing did, so that the last value is never older than that while the office can be reached. A quiet outlook is a report with
nothing in it. One that nobody could read is no report, and the source is offline.

**The address says where the site is.** Whoever serves it learns that, so ask for a whole county and never for a point, and ask
the people who live there first. Only warnings with the ``status`` asked for are taken: an exercise never reads as a real one.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime
from typing import Any

import httpx

from .. import __version__
from ..config import KEPT, parse_duration
from ..envelope import Envelope, Source, utcnow
from . import Bridge

KIND = "outlook.report.issued"
MOST = 100  # periods in one report
STATUSES = ("actual", "exercise", "test")
LONG = 300  # characters of what a period says
Period = dict[str, Any]


def _time(said: Any) -> datetime | None:
    try:
        at = datetime.fromisoformat(said)
    except (TypeError, ValueError):
        return None
    return at if at.tzinfo else None


def period_of(feature: Any, status: str) -> Period | None:
    """One warning; None when it isn't of this ``status``, was taken back, or doesn't say when it is."""
    p = feature.get("properties") if isinstance(feature, dict) else None
    if not isinstance(p, dict) or str(p.get("status")).lower() != status or str(p.get("messageType")).lower() == "cancel":
        return None
    starts = _time(p.get("onset")) or _time(p.get("effective"))
    ends = _time(p.get("ends")) or _time(p.get("expires"))  # ``expires`` is of the message, and all there is without ``ends``
    if not starts or not ends or ends < starts or not p.get("id") or not p.get("event"):
        return None
    out = {"id": str(p["id"]), "what": str(p["event"])[:LONG], "from": starts.isoformat(), "until": ends.isoformat()}
    if p.get("headline"):
        out["says"] = str(p["headline"])[:LONG]
    if p.get("severity"):
        out["severity"] = str(p["severity"]).lower()
    return out


class NwsBridge(Bridge):
    type = "nws"
    reports_liveness = True

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        self.url = str(self.options.get("url") or "")
        if not self.url.startswith(("http://", "https://")):
            raise ValueError(f"bridge {self.name!r}: url must be a list of active alerts, such as https://host/alerts/active")
        self.source = str(self.options.get("source") or self.name)
        self.wanted = str(self.options.get("status", "actual")).lower()
        if self.wanted not in STATUSES:
            raise ValueError(f"bridge {self.name!r}: status is one of {', '.join(STATUSES)}")
        try:
            self.every, self.again, self.silent_after = (
                parse_duration(self.options.get(k, v)).total_seconds()
                for k, v in (("every", "5m"), ("again", "1h"), ("silent_after", "30m"))
            )
        except ValueError as e:
            raise ValueError(f"bridge {self.name!r}: {e}") from None
        if self.every <= 0:
            raise ValueError(f"bridge {self.name!r}: every must be more than zero")
        self.said: list[Period] | None = None
        self.said_at = self.heard = time.monotonic()
        self.trouble = ""

    async def look(self, http: httpx.AsyncClient) -> bool:
        """Read the warnings once. True when a report went out."""
        got = await http.get(self.url)
        got.raise_for_status()
        body = got.json()
        if not isinstance(body, dict) or not isinstance(body.get("features"), list):
            raise ValueError("that isn't a list of alerts: it needs features")
        found = [p for f in body["features"] if (p := period_of(f, self.wanted))]
        periods = sorted(found, key=lambda p: (datetime.fromisoformat(p["from"]), p["id"]))[:MOST]
        self.heard = time.monotonic()
        if periods == self.said and self.heard - self.said_at < self.again:
            return False
        await self.relay.publish_envelope(await self.report(periods))
        self.said, self.said_at = periods, self.heard
        return True

    async def report(self, periods: list[Period]) -> Envelope:
        return Envelope(
            source=Source(service=self.service, site=self.relay.source.site),
            kind=KIND,
            time=utcnow(),
            data={"source": self.source, "count": len(periods), "outlook": {"periods": periods}},
            entities=await self.resolve(self.source),
            schema_version=(self.relay.registry.latest(KIND) if self.relay.registry else None) or 1,
        )

    async def run(self) -> None:
        headers = {"User-Agent": f"ops-os-relay/{__version__}", "Accept": "application/geo+json"}
        async with httpx.AsyncClient(timeout=20.0, limits=KEPT, headers=headers) as http:
            while True:
                try:
                    await self.look(http)
                except Exception as e:  # the next look tries again, and until then the last report says how old it is
                    why = f"can't read the warnings: {e or type(e).__name__}"
                    if why != self.trouble:
                        self.trouble = why
                        self.log.warning("%s", why)
                    if time.monotonic() - self.heard > self.silent_after and self.status == "online":
                        await self.offline(why[:200])
                else:
                    self.trouble = ""
                    if self.status != "online":
                        await self.online()
                await asyncio.sleep(self.every)
