"""Write the made-up map files that the synthetic sites have beside their registers, as other systems would export them.

    uv run --with pyproj --with pyshp python sim/kit/gis.py

They hold pipelines, leases and taxiways, each in a form that a loader has to cope with: GeoJSON, a zipped shapefile in feet of a
state plane, and one that doesn't say which system it is in. They draw what the register has, under the same names, so run it
again when the register is written anew. Its two libraries are needed for this alone.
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


def drawn(site: str, kind: str) -> dict[str, tuple[dict[str, str], list[list[float]]]]:
    """Each thing of a kind in the register that has a shape: its row, and its line or its outline."""
    folder = SIM / site / "register"
    with (folder / "elements.csv").open(newline="") as f:
        rows = {e["element"]: e for e in csv.DictReader(f) if e["kind"] == kind}
    out = {}
    for f in json.loads((folder / "places.geojson").read_text())["features"]:
        if (name := f["properties"]["element"]) in rows:
            c = f["geometry"]["coordinates"]
            out[name] = rows[name], c[0] if f["geometry"]["type"] == "Polygon" else c
    return out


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
    to, lines = SIM / "northfield" / "gis", drawn("northfield", "line")
    lift: Lines = [
        ({"name": n, "service": "gas lift", "from": e["lift_gas_from"], "to": e["parent"], "diameter_in": 4}, c)
        for n, (e, c) in lines.items()
        if e["lift_gas_from"]
    ]
    water: Lines = [
        ({"name": n, "service": "water", "from_": e["parent"], "to_": e["water_to"], "diam_in": "6"}, c)
        for n, (e, c) in lines.items()
        if e["water_to"]
    ]
    geojson(to / "lift-lines.geojson", lift)
    shapes(to / "water-lines.zip", water, FEET)
    leases: Lines = [
        ({"lease": n}, c[::-1]) for n, (_, c) in drawn("northfield", "lease").items()
    ]  # a shapefile's goes clockwise
    shapes(to / "leases.zip", leases, FEET, area=True, says_system=False)


def airport() -> None:
    ways: Lines = [({"name": n, "runway": e["serves"]}, c) for n, (e, c) in drawn("airport", "taxiway").items()]
    geojson(SIM / "airport" / "gis" / "taxiways.geojson", ways)


if __name__ == "__main__":
    northfield()
    airport()
