"""Write the field's register at any size: ``elements.csv``, ``attributes.csv`` and ``places.geojson`` in ``register/``.

    python sim/northfield/grow.py --wells 40                         # as it is in the repo
    python sim/northfield/grow.py --wells 200 --to /srv/northfield   # a copy of this folder, with a larger field in it
    python sim/northfield/grow.py --wells 200 --to /srv/northfield --without-seer   # where Seer has no part in it

The field grows by blocks of five pads: three on the north route and two on the south, each side with a compressor station and a
radio tower of its own. The first forty wells are the same at every size, and so are their names. The water system is one for the
whole field and grows with it, so when it fails every well is shut in. The field's map grows
with it, a block beside or above the last, on dry land. Nothing else in the folder has to change: the world and
Sigint's settings go by what the register has.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ORIGIN = (-96.562, 28.41)  # where the field's corner is said to be: ranch land west of Port O'Connor, Texas, with no such field
APART = (9000, 6000)  # meters from one block of pads to the next, on the field's map
# Where the blocks go, in columns to the east and rows to the north of the first: around Powderhorn Lake, and never in it
BLOCKS = ((0, 0), (-1, 0), (-2, 0), (-2, 1), (-2, 2), (-1, 2))
# Where things are in a block, in meters from its corner: made up, as the field is
PADS = ((700, 4300), (500, 2900), (4700, 3900), (3700, 700), (7300, 500))
SIDES = {"NORTH": {"station": (2500, 3500), "tower": (3200, 4800)}, "SOUTH": {"station": (5400, 1600), "tower": (6900, 2100)}}
PAD, BLOCK = 8, 5  # wells on a pad, and pads in a block
COLUMNS = "element kind parent compressed_by lift_gas_from powered_by emptied_by water_to tripped_by exposed_to radio_by on_route"
Rows = list[dict[str, str]]


def geometry(at: str) -> dict[str, Any]:
    """A place in meters from the field's corner, as GeoJSON: one point, or an area's outline."""
    degree = math.radians(1) * 6_371_000
    lon, lat = ORIGIN
    across = degree * math.cos(math.radians(lat))
    ring = [[round(lon + float(x) / across, 6), round(lat + float(y) / degree, 6)] for x, y in (p.split() for p in at.split(","))]
    return {"type": "Polygon", "coordinates": [ring]} if len(ring) > 1 else {"type": "Point", "coordinates": ring[0]}


def outline(x: int, y: int, wide: int, high: int) -> str:
    return f"{x} {y}, {x + wide} {y}, {x + wide} {y + high}, {x} {y + high}, {x} {y}"


def corner(block: int) -> tuple[int, int]:
    """Where a block's corner is. None moves when the field grows: after the ones named, they go inland, three to a row."""
    more = block - len(BLOCKS)
    column, row = BLOCKS[block] if more < 0 else (-2 - more % 3, 3 + more // 3)
    return column * APART[0], row * APART[1]


def register(wells: int) -> tuple[Rows, Rows]:
    """What there is, and each thing's readings, in a field of ``wells`` wells."""
    if wells < PAD * BLOCK or wells % PAD:
        raise ValueError(f"{wells} wells: it has to be {PAD * BLOCK} or more, in pads of {PAD}")
    things: Rows = []
    readings: Rows = []

    def add(name: str, kind: str, says: str, tags: dict[str, str] | None = None, **more: str) -> None:
        things.append({"element": name, "kind": kind, "description": says, **more})
        readings.extend(
            {"element": name, "attribute": t, "tag": f"{name}.{t}", "unit": u, "own": "yes" if t == "mode" else ""}
            for t, u in (tags or {}).items()
        )

    add("NORTH", "route", "The north pumper's round")
    add("SOUTH", "route", "The south pumper's round")
    add("WX", "weather", "The field's weather station", {"temp": "°F"}, at="3600 2500")
    made = {"rate": "bbl/d", "plan": "bbl/d", "of_plan": "%"}
    add("OIL", "production", "What the whole field makes, against the plan for the day", made)
    add(
        "SWD-P",
        "pump",
        "Disposal pump, which puts the field's water down the disposal wells",
        {"running": "", "fault": ""},
        at="1900 1300",
    )
    add("SWD", "tank", "Water tank ahead of the disposal pump", {"level": "%"}, emptied_by="SWD-P", at="1500 1500")
    pads = range(1, wells // PAD + 1)
    for first in pads[::BLOCK]:
        block, at = "" if first == 1 else str(first // BLOCK + 1), corner(first // BLOCK)
        for route, units, mine in (("NORTH", "ABC", pads[first - 1 : first + 2]), ("SOUTH", "AB", pads[first + 2 : first + 4])):
            if mine:
                _side(add, route, f"{route[0]}CS{block}", f"TWR-{route[0]}{block}", units[: len(mine)], mine, at)
    return things, readings


def _side(
    add: Callable[..., None], route: str, station: str, tower: str, units: str, pads: range, corner: tuple[int, int]
) -> None:
    side, detector, names = route.lower(), f"{station}-GD", [f"{station}-{u}" for u in units]
    left, low = corner
    (sx, sy), (tx, ty) = SIDES[route]["station"], SIDES[route]["tower"]
    sx, sy = left + sx, low + sy
    add(tower, "tower", f"Radio tower for {side} pads", {"link": ""}, on_route=route, at=f"{left + tx} {low + ty}")
    add(
        station,
        "station",
        f"Compressor station for {side} pads",
        {"header_p": "psi"},
        compressed_by=";".join(names),
        at=outline(sx, sy, 180, 120),
    )
    add(
        detector,
        "detector",
        "Gas detector in the compressor building",
        {"gas": "%LEL"},
        parent=station,
        at=f"{sx + 90} {sy + 100}",
    )
    for i, unit in enumerate(names):
        add(
            unit,
            "compressor",
            f"Lift gas compressor {unit[-1]}",
            {"speed": "rpm", "tripped": ""},
            parent=station,
            tripped_by=detector,
            at=f"{sx + 30 + 60 * i} {sy + 40}",
        )
    for p in pads:
        pad = f"PAD-{p}"
        px, py = PADS[(p - 1) % BLOCK]
        px, py = left + px, low + py
        near = {"radio_by": tower, "on_route": route, "at": outline(px, py, 260, 160)}
        add(pad, "pad", f"Well pad {p}, on a power line of its own", {"volts": "V", "shut": ""}, **near)
        for w in range(1, PAD + 1):
            name = f"W-{p}{w:02}"
            cold = {"exposed_to": "WX"} if zlib.crc32(f"cold/{name}".encode()) % 4 == 0 else {}
            tags = {"casing_p": "psi", "tubing_p": "psi", "flow": "bbl/d", "open": "", "mode": ""}
            where = {"parent": pad, "powered_by": pad, "lift_gas_from": station, "water_to": "SWD", "on_route": route}
            where["at"] = f"{px + 40 + 60 * ((w - 1) % 4)} {py + (110 if w <= 4 else 50)}"
            add(name, "well", "Gas lift well", tags, **where, **cold)


def write(folder: Path, wells: int) -> None:
    things, readings = register(wells)
    for name, columns, rows in (
        ("elements", [*COLUMNS.split(), "description"], things),
        ("attributes", ["element", "attribute", "tag", "unit", "own"], readings),
    ):
        with (folder / f"{name}.csv").open("w", newline="") as f:
            out = csv.DictWriter(f, columns, restval="", extrasaction="ignore", lineterminator="\n")
            out.writeheader()
            out.writerows(rows)
    shapes = [
        json.dumps({"type": "Feature", "properties": {"element": t["element"]}, "geometry": geometry(t["at"])})
        for t in things
        if t.get("at")
    ]
    (folder / "places.geojson").write_text('{"type": "FeatureCollection", "features": [\n' + ",\n".join(shapes) + "\n]}\n")


def without_seer(site: Path) -> None:
    """Take Seer's part out of a copy: its lessons, and the step that a case would wait at when no Seer works Dispatch's tasks."""
    for file, starts in ((site / "site.yaml", "seer:"), (site / "setup" / "dispatch.yaml", "- {name: brief,")):
        lines = file.read_text().splitlines(keepends=True)
        kept = [x for x in lines if not x.lstrip().startswith(starts)]
        if len(kept) != len(lines) - 1:
            raise ValueError(f"{file} has no one line that starts with {starts!r}")
        file.write_text("".join(kept))
    shutil.rmtree(site / "seer")


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--wells", type=int, required=True, help=f"how many, in pads of {PAD}, and {PAD * BLOCK} at least")
    p.add_argument("--to", type=Path, help="copy the site's folder here first, and leave this one as it is")
    p.add_argument("--without-seer", action="store_true", help="leave out its lessons and its step in a case; only with --to")
    a = p.parse_args()
    if a.without_seer and not a.to:
        p.error("--without-seer changes a copy: say where with --to")
    register(a.wells)  # before anything is written
    if a.to:
        shutil.copytree(HERE, a.to, ignore=shutil.ignore_patterns("__pycache__"))
    if a.without_seer:
        without_seer(a.to)
    write((a.to or HERE) / "register", a.wells)


if __name__ == "__main__":
    main()
