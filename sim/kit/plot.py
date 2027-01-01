"""What a site's ``grow.py`` draws a field with: its things, their readings, what is known of them and their places, and the
files in ``register/`` that say so. Which things there are is the site's own to say.
"""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

Detail = tuple[Any, str]  # a value and its unit
Spot = tuple[int, int]  # meters east and north of the site's corner
Rows = list[dict[str, str]]


def outline(x: int, y: int, wide: int, high: int) -> str:
    return f"{x} {y}, {x + wide} {y}, {x + wide} {y + high}, {x} {y + high}, {x} {y}"


def _ids(rows: Rows) -> list[str]:
    """The columns with what another system calls things, which only some sites have."""
    return list(dict.fromkeys(c for r in rows for c in r if c.startswith("id:")))


class Plot:
    """A site as it is drawn. ``origin`` is where its corner is said to be, in longitude and latitude."""

    def __init__(self, origin: tuple[float, float]) -> None:
        self.origin = origin
        self.things: Rows = []
        self.readings: Rows = []
        self.details: Rows = []

    def add(
        self,
        name: str,
        kind: str,
        says: str,
        tags: dict[str, str] | None = None,
        known: dict[str, Detail] | None = None,
        **more: str,
    ) -> None:
        """A thing, with its readings and their units, and what is known of it. ``more`` is its relations, and ``at`` its place:
        ``x y`` in meters, or several of those with commas between them."""
        self.things.append({"element": name, "kind": kind, "description": says, **more})
        self.readings.extend(
            {"element": name, "attribute": t, "tag": f"{name}.{t}", "unit": u, "own": "yes" if t == "mode" else ""}
            for t, u in (tags or {}).items()
        )
        self.details.extend(
            {"element": name, "detail": f, "value": json.dumps(v), "unit": u} for f, (v, u) in (known or {}).items()
        )

    def geometry(self, at: str) -> dict[str, Any]:
        """A place in meters from the corner, as GeoJSON: one point, a line, or an area's outline."""
        degree = math.radians(1) * 6_371_000
        lon, lat = self.origin
        across = degree * math.cos(math.radians(lat))
        ring = [
            [round(lon + float(x) / across, 6), round(lat + float(y) / degree, 6)] for x, y in (p.split() for p in at.split(","))
        ]
        if len(ring) == 1:
            return {"type": "Point", "coordinates": ring[0]}
        return {"type": "Polygon", "coordinates": [ring]} if ring[0] == ring[-1] else {"type": "LineString", "coordinates": ring}

    def write(self, folder: Path, relations: Sequence[str]) -> None:
        """The four files of a register. ``relations`` are the columns that name other things, in their order."""
        for name, columns, rows in (
            ("elements", ["element", "kind", "parent", *relations, *_ids(self.things), "description"], self.things),
            ("attributes", ["element", "attribute", "tag", "unit", "own", *_ids(self.readings)], self.readings),
            ("details", ["element", "detail", "value", "unit"], self.details),
        ):
            with (folder / f"{name}.csv").open("w", newline="") as f:
                out = csv.DictWriter(f, columns, restval="", extrasaction="ignore", lineterminator="\n")
                out.writeheader()
                out.writerows(rows)
        shapes = [
            json.dumps({"type": "Feature", "properties": {"element": t["element"]}, "geometry": self.geometry(t["at"])})
            for t in self.things
            if t.get("at")
        ]
        (folder / "places.geojson").write_text('{"type": "FeatureCollection", "features": [\n' + ",\n".join(shapes) + "\n]}\n")
