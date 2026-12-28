"""Write the field's register at any size: ``register/elements.csv`` and ``attributes.csv``.

    python sim/northfield/grow.py --wells 40                         # as it is in the repo
    python sim/northfield/grow.py --wells 200 --to /srv/northfield   # a copy of this folder, with a larger field in it
    python sim/northfield/grow.py --wells 200 --to /srv/northfield --without-seer   # where Seer has no part in it

The field grows by blocks of five pads: three on the north route and two on the south, each side with a compressor station and a
radio tower of its own. The first forty wells are the same at every size, and so are their names. The water system is one for the
whole field and grows with it, so when it fails every well is shut in. Nothing else in the folder has to change: the world and
Sigint's settings go by what the register has.
"""

from __future__ import annotations

import argparse
import csv
import shutil
import zlib
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAD, BLOCK = 8, 5  # wells on a pad, and pads in a block
COLUMNS = "element kind parent compressed_by lift_gas_from powered_by emptied_by water_to tripped_by exposed_to radio_by on_route"
Rows = list[dict[str, str]]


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
    add("WX", "weather", "The field's weather station", {"temp": "°F"})
    made = {"rate": "bbl/d", "plan": "bbl/d", "of_plan": "%"}
    add("OIL", "production", "What the whole field makes, against the plan for the day", made)
    add("SWD-P", "pump", "Disposal pump, which puts the field's water down the disposal wells", {"running": "", "fault": ""})
    add("SWD", "tank", "Water tank ahead of the disposal pump", {"level": "%"}, emptied_by="SWD-P")
    pads = range(1, wells // PAD + 1)
    for first in pads[::BLOCK]:
        block = "" if first == 1 else str(first // BLOCK + 1)
        for route, units, mine in (("NORTH", "ABC", pads[first - 1 : first + 2]), ("SOUTH", "AB", pads[first + 2 : first + 4])):
            if mine:
                _side(add, route, f"{route[0]}CS{block}", f"TWR-{route[0]}{block}", units[: len(mine)], mine)
    return things, readings


def _side(add: Callable[..., None], route: str, station: str, tower: str, units: str, pads: range) -> None:
    side, detector, names = route.lower(), f"{station}-GD", [f"{station}-{u}" for u in units]
    add(tower, "tower", f"Radio tower for {side} pads", {"link": ""}, on_route=route)
    add(station, "station", f"Compressor station for {side} pads", {"header_p": "psi"}, compressed_by=";".join(names))
    add(detector, "detector", "Gas detector in the compressor building", {"gas": "%LEL"}, parent=station)
    for unit in names:
        add(
            unit,
            "compressor",
            f"Lift gas compressor {unit[-1]}",
            {"speed": "rpm", "tripped": ""},
            parent=station,
            tripped_by=detector,
        )
    for p in pads:
        pad = f"PAD-{p}"
        add(pad, "pad", f"Well pad {p}, on a power line of its own", {"volts": "V", "shut": ""}, radio_by=tower, on_route=route)
        for w in range(1, PAD + 1):
            name = f"W-{p}{w:02}"
            cold = {"exposed_to": "WX"} if zlib.crc32(f"cold/{name}".encode()) % 4 == 0 else {}
            tags = {"casing_p": "psi", "tubing_p": "psi", "flow": "bbl/d", "open": "", "mode": ""}
            where = {"parent": pad, "powered_by": pad, "lift_gas_from": station, "water_to": "SWD", "on_route": route}
            add(name, "well", "Gas lift well", tags, **where, **cold)


def write(folder: Path, wells: int) -> None:
    things, readings = register(wells)
    for name, columns, rows in (
        ("elements", [*COLUMNS.split(), "description"], things),
        ("attributes", ["element", "attribute", "tag", "unit", "own"], readings),
    ):
        with (folder / f"{name}.csv").open("w", newline="") as f:
            out = csv.DictWriter(f, columns, restval="", lineterminator="\n")
            out.writeheader()
            out.writerows(rows)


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
