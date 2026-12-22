"""InfluxDB bridge: readings and numeric states carried on Relay go into the historian.

The historian owns what was measured and when; Relay only delivers. This bridge reads its routes through a durable
consumer, so a historian that was down catches up, and writes InfluxDB line protocol to ``/api/v2/write``::

    - name: historian
      type: influxdb
      url: http://influxdb:8086
      org: home
      bucket: readings
      token_env: INFLUX_TOKEN
      routes:
        - match: ha.*.state.changed
          measurement: "{component}"            # a template over the payload's fields and site
          ref: entity_id                        # dotted paths into the payload
          value: new_state.state
          unit: new_state.attributes.unit_of_measurement
          quality: quality
        - match: demo.*.reading.taken
          measurement: reading
          ref: sensor
          value: value
          unit: unit

Each point is tagged with ``site``, ``ref``, ``entity`` (the first Lattice id), ``unit`` and ``quality``, and stamped
with the envelope's ``time`` (when it was measured, not when it arrived). A value that isn't a number is skipped.
TimescaleDB and others are other bridges of the same shape.
"""

from __future__ import annotations

import asyncio
import math
import os
from dataclasses import dataclass
from typing import Any

import httpx

from ..durables import assign
from ..envelope import Envelope
from ..state import lookup
from ..subjects import check_pattern, matches
from . import Bridge
from .templating import fields, fill


def _escape_tag(v: str) -> str:
    return v.replace("\\", "\\\\").replace(",", "\\,").replace("=", "\\=").replace(" ", "\\ ")


def _escape_measurement(v: str) -> str:
    return v.replace("\\", "\\\\").replace(",", "\\,").replace(" ", "\\ ")


def number(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


@dataclass(frozen=True, slots=True)
class HistorianRoute:
    match: str
    measurement: str = "{kind}"
    ref: str | None = None
    value: str = "value"
    unit: str | None = None
    quality: str | None = "quality"


def line(env: Envelope, route: HistorianRoute) -> str | None:
    """One point of line protocol for ``env``, or ``None`` when it carries no number."""
    data = env.data if isinstance(env.data, dict) else {}
    value = number(lookup(data, route.value))
    if value is None:
        return None
    tags = {"site": env.source.site}
    for name, path in (("ref", route.ref), ("unit", route.unit), ("quality", route.quality)):
        v = lookup(data, path)
        if v not in (None, ""):
            tags[name] = str(v)
    if env.entities:
        tags["entity"] = env.entities[0]
    measurement = fill(route.measurement, fields(env)) or env.kind
    tag_text = ",".join(f"{_escape_tag(k)}={_escape_tag(v)}" for k, v in sorted(tags.items()))
    ns = int(env.time.timestamp() * 1_000_000_000)
    return f"{_escape_measurement(measurement)},{tag_text} value={value!r} {ns}"


class InfluxDbBridge(Bridge):
    type = "influxdb"

    def __init__(self, *args: Any, client: httpx.AsyncClient | None = None, **kw: Any) -> None:
        super().__init__(*args, **kw)
        self.routes = [
            HistorianRoute(
                check_pattern(r["match"]),
                r.get("measurement", "{kind}"),
                r.get("ref"),
                r.get("value", "value"),
                r.get("unit"),
                r.get("quality", "quality"),
            )
            for r in self.options.get("routes", [])
        ]
        token = os.environ.get(self.options.get("token_env", "INFLUX_TOKEN")) or self.options.get("token")
        headers = {"Authorization": f"Token {token}"} if token else {}
        self.client = client or httpx.AsyncClient(
            base_url=str(self.options.get("url", "http://localhost:8086")), headers=headers, timeout=10.0
        )
        self.params = {
            "org": str(self.options.get("org", "home")),
            "bucket": str(self.options.get("bucket", "readings")),
            "precision": "ns",
        }

    def lines(self, env: Envelope) -> list[str]:
        subject = str(env.subject)
        return [p for r in self.routes if matches(r.match, subject) and (p := line(env, r)) is not None]

    async def write(self, env: Envelope) -> int:
        points = self.lines(env)
        if points:
            r = await self.client.post("/api/v2/write", params=self.params, content="\n".join(points))
            r.raise_for_status()  # a failure is retried by the durable consumer, then parked in dead letters
        return len(points)

    async def handle(self, env: Envelope) -> None:
        await self.write(env)

    async def run(self) -> None:
        durable = str(self.options.get("durable", f"relay-{self.name}"))
        patterns = list(dict.fromkeys(r.match for r in self.routes))
        for pattern, name in (await assign(self.relay, durable, patterns)).items():
            await self.relay.consume(pattern, name, self.handle, deliver="all")
        await asyncio.Event().wait()
