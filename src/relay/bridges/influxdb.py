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
          values: {"on": 1, "off": 0, locked: 1, unlocked: 0}   # words that are written as numbers
        - match: demo.*.reading.taken
          measurement: reading
          ref: sensor
          value: value
          unit: unit

Each point is tagged with ``site``, ``ref``, ``entity`` (the first Lattice id), ``unit`` and ``quality``, and stamped
with the envelope's ``time`` (when it was measured, not when it arrived). True and false, such as an alarm of a
control system, are written as 1 and 0. Any other value that isn't a number is skipped, unless the route's ``values``
says which number the word stands for; quote ``"on"`` and ``"off"``, or YAML reads them as true and false. ``words``
does the same for a state made of several words in any order, by the first of its own that is one of them: with
``words: {OB: 0, OL: 1}`` a UPS that says ``ALARM OB DISCHRG RB`` is 0. A state that neither names, such as
``unavailable``, is still skipped.

TimescaleDB and others are other bridges of the same shape.
"""

from __future__ import annotations

import asyncio
import math
import os
from dataclasses import dataclass, field
from typing import Any

import httpx

from ..durables import follow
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
    values: dict[str, float] = field(default_factory=dict)
    words: dict[str, float] = field(default_factory=dict)

    def number(self, raw: Any) -> float | None:
        """The number ``raw`` is, or stands for."""
        if isinstance(raw, bool):
            return float(raw)
        if isinstance(raw, str):
            if raw in self.values:
                return self.values[raw]
            said = raw.split()
            if (word := next((w for w in self.words if w in said), None)) is not None:
                return self.words[word]
        return number(raw)


def _values(name: str, given: Any, key: str = "values") -> dict[str, float]:
    """A route's ``values`` or ``words``, checked: an unquoted ``on`` would match no word, and never say so."""
    out: dict[str, float] = {}
    for word, n in dict(given or {}).items():
        if not isinstance(word, str):
            raise ValueError(f'bridge {name!r}: {key} has {word!r} for a word; quote it, as in "on": 1')
        if (v := number(n)) is None:
            raise ValueError(f"bridge {name!r}: {key}.{word} must be a number, not {n!r}")
        out[word] = v
    return out


def line(env: Envelope, route: HistorianRoute) -> str | None:
    """One point of line protocol for ``env``, or ``None`` when it carries no number."""
    data = env.data if isinstance(env.data, dict) else {}
    value = route.number(lookup(data, route.value))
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
                _values(self.name, r.get("values")),
                _values(self.name, r.get("words"), "words"),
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
        patterns, before = [r.match for r in self.routes], [f"{durable}-{i}" for i in range(len(self.routes))]
        await follow(self.relay, durable, patterns, self.handle, history=True, before=before)
        await asyncio.Event().wait()
