"""Write the made-up map files that the synthetic sites have beside their registers, as other systems would export them.

    uv run --with pyproj --with pyshp python sim/kit/gis.py

They hold what isn't a thing in the register, such as pipelines, roads and taxiways, each in a form that a loader has to cope
with: GeoJSON, a zipped shapefile in feet of a state plane, and one that doesn't say which system it is in. The lines go by where
the register has the things, so run it again when the register is written anew. Its two libraries are needed for this alone.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pyproj
import shapefile

SIM = Path(__file__).resolve().parents[1]
FEET = 2278  # Texas South Central, NAD 83, in US survey feet
Lines = list[tuple[dict[str, Any], list[list[float]]]]


def places(site: str) -> dict[str, list[float]]:
    """The middle of each thing in the register."""
    out = {}
    for f in json.loads((SIM / site / "register" / "places.geojson").read_text())["features"]:
        c, kind = f["geometry"]["coordinates"], f["geometry"]["type"]
        ring = [c] if kind == "Point" else c[0][:-1] if kind == "Polygon" else c
        out[f["properties"]["element"]] = [round(sum(p[i] for p in ring) / len(ring), 6) for i in (0, 1)]
    return out


def bend(a: list[float], b: list[float]) -> list[list[float]]:
    """East or west first and then north or south, as lines in a field go along the roads."""
    return [a, [b[0], a[1]], b]


def geojson(file: Path, lines: Lines) -> None:
    rows = [
        json.dumps({"type": "Feature", "properties": p, "geometry": {"type": "LineString", "coordinates": c}}) for p, c in lines
    ]
    file.write_text('{"type": "FeatureCollection", "features": [\n' + ",\n".join(rows) + "\n]}\n")


def shapes(file: Path, rows: Lines, epsg: int, area: bool = False, says_system: bool = True) -> None:
    """A zipped shapefile, with every date in it the same so that writing it again changes nothing."""
    to = pyproj.Transformer.from_crs(4326, epsg, always_xy=True)
    parts = {x: io.BytesIO() for x in ("shp", "shx", "dbf")}
    with shapefile.Writer(**parts, shapeType=shapefile.POLYGON if area else shapefile.POLYLINE) as w:
        for name in rows[0][0]:
            w.field(name.upper()[:10], "C", 40)
        for properties, c in rows:
            points = [list(to.transform(*p)) for p in c]
            w.poly([points]) if area else w.line([points])
            w.record(*properties.values())
    dbf = bytearray(parts["dbf"].getvalue())
    dbf[1:4] = bytes((126, 1, 1))
    files = {f"{file.stem}.{x}": bytes(dbf) if x == "dbf" else parts[x].getvalue() for x in parts}
    if says_system:
        files[f"{file.stem}.prj"] = pyproj.CRS.from_epsg(epsg).to_wkt("WKT1_ESRI").encode()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data)


def northfield() -> None:
    at, to = places("northfield"), SIM / "northfield" / "gis"
    side = {"NCS": ("PAD-1", "PAD-2", "PAD-3"), "SCS": ("PAD-4", "PAD-5")}
    with (SIM / "northfield" / "register" / "elements.csv").open(newline="") as f:
        lifted = {e["parent"] for e in csv.DictReader(f) if e["lift_gas_from"]}
    lift: Lines = [
        (
            {"name": f"LL-{pad[4:]}", "service": "gas lift", "from": station, "to": pad, "diameter_in": 4},
            bend(at[station], at[pad]),
        )
        for station, pads in side.items()
        for pad in pads
        if pad in lifted
    ]
    water: Lines = [
        ({"name": f"WL-{pad[4:]}", "service": "water", "from_": pad, "to_": "SWD", "diam_in": "6"}, bend(at[pad], at["SWD"]))
        for pads in side.values()
        for pad in pads
    ]
    geojson(to / "lift-lines.geojson", lift)
    shapes(to / "water-lines.zip", water, FEET)
    west, east = min(p[0] for p in at.values()) - 0.008, max(p[0] for p in at.values()) + 0.008
    low, high = min(p[1] for p in at.values()) - 0.006, max(p[1] for p in at.values()) + 0.006
    middle = (west + east) / 2

    def lease(a: float, b: float) -> list[list[float]]:  # a shapefile's outer ring goes clockwise
        return [[a, low], [a, high], [b, high], [b, low], [a, low]]

    leases: Lines = [({"lease": "Northfield West"}, lease(west, middle)), ({"lease": "Northfield East"}, lease(middle, east))]
    shapes(to / "leases.zip", leases, FEET, area=True, says_system=False)


def airport() -> None:
    at, to = places("airport"), SIM / "airport" / "gis"
    ends = {f["properties"]["element"]: f["geometry"]["coordinates"]
            for f in json.loads((SIM / "airport" / "register" / "places.geojson").read_text())["features"]
            if f["geometry"]["type"] == "LineString"}  # fmt: skip
    ramp = at["RAMP"]
    ways: Lines = []
    for name, runway, off in (("A", "RWY-28R", -0.0016), ("B", "RWY-28L", 0.0016)):
        (x0, y0), (x1, y1) = ends[runway]
        ways.append(({"name": f"Taxiway {name}", "runway": runway}, [[x0, y0], [x0, y0 + off], [x1, y1 + off], [x1, y1]]))
        along = (ramp[0] - x0) / (x1 - x0)
        ways.append(({"name": f"Taxiway {name}1", "runway": runway}, [[ramp[0], y0 + off + along * (y1 - y0)], ramp]))
    ways = [(p, [[round(v, 6) for v in q] for q in c]) for p, c in ways]
    geojson(to / "taxiways.geojson", ways)


if __name__ == "__main__":
    northfield()
    airport()
