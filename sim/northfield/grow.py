"""Write the field's register at any size: the things, their readings, what is known of them, and their places, in
``register/``.

    python sim/northfield/grow.py --wells 40                         # as it is in the repo
    python sim/northfield/grow.py --wells 200 --to /srv/northfield   # a copy of this folder, with a larger field in it
    python sim/northfield/grow.py --wells 200 --to /srv/northfield --without-seer   # where Seer has no part in it

The field grows by blocks of five pads: three on the north route and two on the south, each side with a compressor station and a
radio tower of its own, and a trunk line to the one sales meter. The first forty wells are the same at every size, and so are
their names. The water system is one for the whole field and grows with it, so when it fails every well is shut in. The field's
map grows with it, a block beside or above the last, on dry land. Nothing else in the folder has to change: the world and
Sigint's settings go by what the register has.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import zlib
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kit"))
from lean import without_seer  # noqa: E402
from plot import Detail, Plot, outline  # noqa: E402

ORIGIN = (-96.562, 28.41)  # where the field's corner is said to be: ranch land west of Port O'Connor, Texas, with no such field
APART = (9000, 6000)  # meters from one block of pads to the next, on the field's map
# Where the blocks go, in columns to the east and rows to the north of the first: around Powderhorn Lake, and never in it
BLOCKS = ((0, 0), (-1, 0), (-2, 0), (-2, 1), (-2, 2), (-1, 2))
# Where things are in a block, in meters from its corner: made up, as the field is
PADS = ((700, 4300), (500, 2900), (4700, 3900), (3700, 700), (7300, 500))
SIDES: dict[str, dict[str, tuple[int, ...]]] = {
    "NORTH": {"station": (2500, 3500), "tower": (3200, 4800), "gate": (200, 3700), "lease": (100, 2700, 5100, 2300)},
    "SOUTH": {"station": (5400, 1600), "tower": (6900, 2100), "gate": (2900, 1000), "lease": (2700, 300, 5100, 2000)},
}
SALES = (100, 2100)  # the way out is to the west
TANK = (1500, 1500)
PAD, BLOCK = 8, 5  # wells on a pad, and pads in a block
# How old the wells of a block's pads are, and what brings their water up: new ones flow by themselves
PADS_ARE = (
    ("2021-03-01", "gas lift"),
    ("2023-02-01", "plunger"),
    ("2026-02-01", "flowing"),
    ("2020-06-01", "gas lift"),
    ("2021-10-01", "gas lift"),
)
# The choke's maker says how much it passes at each opening
CHOKE_CV = [[10, 0.6], [20, 1.9], [30, 4.1], [40, 7.4], [50, 11.8], [60, 17.5], [70, 24.0], [80, 31.0], [90, 37.0], [100, 41.0]]
WELL_IS = {"flowing": "Gas well that flows by itself", "plunger": "Gas well on plunger lift", "gas lift": "Gas well on gas lift"}
COLUMNS = "flows_to compressed_by dried_by lift_gas_from powered_by emptied_by water_to tripped_by exposed_to radio_by on_route "
COLUMNS += "behind sees"


def along(a: tuple[int, int], b: tuple[int, int]) -> str:
    """A line from one place to another, east or west first and then north or south, as lines go along the roads."""
    return f"{a[0]} {a[1]}, {b[0]} {a[1]}, {b[0]} {b[1]}"


def corner(block: int) -> tuple[int, int]:
    """Where a block's corner is. None moves when the field grows: after the ones named, they go inland, three to a row."""
    more = block - len(BLOCKS)
    column, row = BLOCKS[block] if more < 0 else (-2 - more % 3, 3 + more // 3)
    return column * APART[0], row * APART[1]


def register(wells: int) -> Plot:
    """A field of ``wells`` wells."""
    if wells < PAD * BLOCK or wells % PAD:
        raise ValueError(f"{wells} wells: it has to be {PAD * BLOCK} or more, in pads of {PAD}")
    plot = Plot(ORIGIN)
    add = plot.add
    add("NORTH", "route", "The north pumper's round")
    add("SOUTH", "route", "The south pumper's round")
    add("WX", "weather", "The field's weather station", {"temp": "°F"}, parent="Central facilities", at="3600 2500")
    made = {"rate": "Mcf/d", "plan": "Mcf/d", "of_plan": "%"}
    add("Central facilities", "area", "What the whole field shares: the way to the buyer, and where the water goes")
    add("GAS", "production", "What the whole field sells, against the plan for the day", made)
    x, y = SALES
    shared = {"parent": "Central facilities"}
    add(
        "SALES",
        "meter",
        "Where the buyer's pipeline takes the gas",
        {"flow": "Mcf/d", "pressure": "psi"},
        **shared,
        at=f"{x} {y}",
    )
    add(
        "SWD-P",
        "pump",
        "Disposal pump, which puts the field's water down the disposal wells",
        {"running": "", "fault": ""},
        **shared,
        behind="LG-S",
        at="1900 1300",
    )
    water = {"emptied_by": "SWD-P", "behind": "LG-S", "at": f"{TANK[0]} {TANK[1]}"}
    add("SWD", "tank", "Water tank ahead of the disposal pump", {"level": "%"}, **shared, **water)
    pads = range(1, wells // PAD + 1)
    for first in pads[::BLOCK]:
        block, at = "" if first == 1 else str(first // BLOCK + 1), corner(first // BLOCK)
        area = f"Area {block or 1}"
        add(area, "area", "Five well pads, with a lease to the north and one to the south")
        for route, units, mine in (("NORTH", "ABC", pads[first - 1 : first + 2]), ("SOUTH", "AB", pads[first + 2 : first + 4])):
            if mine:
                _side(add, route, f"{route[0]}CS{block}", f"TWR-{route[0]}{block}", units[: len(mine)], mine, at, area)
    return plot


def _side(
    add: Callable[..., None], route: str, station: str, tower: str, units: str, pads: range, corner: tuple[int, int], area: str
) -> None:
    side, detector, names = route.lower(), f"{station}-GD", [f"{station}-{u}" for u in units]
    left, low = corner
    (sx, sy), (tx, ty) = SIDES[route]["station"], SIDES[route]["tower"]
    sx, sy = left + sx, low + sy
    middle, trunk = (sx + 160, sy + 60), f"TL-{station[0]}{station[3:]}"
    pipe = {
        "service": ("trunk", ""),
        "outside_diameter": (16.0, "in"),
        "wall": (0.375, "in"),
        "grade": ("X60", ""),
        "mop": (1440, "psi"),
    } | {"design_factor": (0.6, "")}
    lease = f"Lease {station[0]}{station[3:]}"
    lx, ly, wide, high = SIDES[route]["lease"]
    ground = outline(left + lx, low + ly, wide, high)
    add(lease, "lease", f"The lease with the {side} pads, their station and their radio tower", parent=area, at=ground)
    add(
        trunk,
        "line",
        f"Trunk line from {station} to the sales meter",
        {"pressure": "psi"},
        pipe,
        parent=lease,
        flows_to="SALES",
        at=along(middle, SALES),
    )
    gate, (gx, gy) = f"LG-{station[0]}{station[3:]}", SIDES[route]["gate"]
    add(gate, "gate", f"Gate of the lease with the {side} pads", parent=lease, on_route=route, at=f"{left + gx} {low + gy}")
    add(f"{gate}-CAM", "camera", "Camera at the lease gate", parent=gate, sees=gate, at=f"{left + gx + 20} {low + gy}")
    add(
        tower,
        "tower",
        f"Radio tower for {side} pads",
        {"link": ""},
        parent=lease,
        on_route=route,
        behind=gate,
        at=f"{left + tx} {low + ty}",
    )
    add(
        station,
        "station",
        f"Compressor station for {side} pads",
        {"header_p": "psi"},
        parent=lease,
        compressed_by=";".join(names),
        dried_by=f"{station}-DH",
        flows_to=trunk,
        behind=gate,
        at=outline(sx, sy, 320, 120),
    )
    seen = f"{station}-FL;{station}"
    add(
        f"{station}-CAM",
        "camera",
        "Camera on the flare, with the compressor building",
        parent=station,
        sees=seen,
        at=f"{sx + 310} {sy + 10}",
    )
    add(
        f"{station}-V",
        "separator",
        "Inlet separator, which takes the liquid out before the compressors",
        {"level": "%"},
        parent=station,
        at=f"{sx + 20} {sy + 100}",
    )
    add(
        f"{station}-DH",
        "dehydrator",
        "Dries the gas for the buyer, with glycol that its reboiler keeps hot",
        {"burner": "", "temp": "°F", "wet": "lb/MMcf"},
        parent=station,
        at=f"{sx + 220} {sy + 60}",
    )
    add(
        f"{station}-FL",
        "flare",
        "Burns the gas that can't be sold",
        {"flow": "Mcf/d"},
        parent=station,
        at=f"{sx + 300} {sy + 60}",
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
            f"Gas compressor {unit[-1]}, which feeds the trunk line and the lift gas header",
            {
                "speed": "rpm",
                "tripped": "",
                "suction_p": "psi",
                "discharge_p": "psi",
                "suction_t": "°F",
                "discharge_t": "°F",
                "vibration": "in/s",
            },
            {"kind": ("reciprocating", ""), "power": (1340, "hp"), "foundation": ("rigid", ""), "heat_ratio": (1.27, "")},
            parent=station,
            tripped_by=detector,
            at=f"{sx + 30 + 60 * i} {sy + 40}",
        )
    for p in pads:
        pad = f"PAD-{p}"
        px, py = PADS[(p - 1) % BLOCK]
        px, py = left + px, low + py
        line, (since, lift) = f"GL-{p}", PADS_ARE[(p - 1) % BLOCK]
        pipe = {
            "service": ("gathering", ""),
            "outside_diameter": (8.625, "in"),
            "wall": (0.322, "in"),
            "grade": ("X52", ""),
            "mop": (1000, "psi"),
        } | {"design_factor": (0.72, "")}
        heart = (px + 130, py + 80)
        to = along(heart, middle)
        add(
            line,
            "line",
            f"Gathering line from pad {p} to {station}",
            {"pressure": "psi"},
            pipe,
            parent=pad,
            flows_to=station,
            at=to,
        )
        if lift == "gas lift":
            says = f"Lift gas line from {station} to pad {p}"
            add(
                f"LL-{p}",
                "line",
                says,
                known={"service": ("lift gas", "")},
                parent=pad,
                lift_gas_from=station,
                at=along(middle, heart),
            )
        water = {"service": ("water", "")}
        add(
            f"WL-{p}",
            "line",
            f"Water line from pad {p} to the tank",
            known=water,
            parent=pad,
            water_to="SWD",
            at=along(heart, TANK),
        )
        near = {"parent": lease, "radio_by": tower, "on_route": route, "behind": gate, "at": outline(px, py, 260, 160)}
        add(pad, "pad", f"Well pad {p}, on a power line of its own", {"volts": "V", "shut": ""}, **near)
        add(f"{pad}-CAM", "camera", f"Camera over well pad {p}", parent=pad, sees=pad, at=f"{px + 250} {py + 10}")
        tests = {"well": "", "gas": "Mcf/d", "water": "bbl/d"}
        add(
            f"{pad}-TS",
            "separator",
            "Test separator, which measures one well a day",
            tests,
            parent=pad,
            at=f"{px + 245} {py + 80}",
        )
        for w in range(1, PAD + 1):
            name = f"W-{p}{w:02}"
            cold = {"exposed_to": "WX"} if zlib.crc32(f"cold/{name}".encode()) % 4 == 0 else {}
            tags = {"casing_p": "psi", "tubing_p": "psi", "gas": "Mcf/d", "water": "bbl/d", "wht": "°F", "choke": "%"}
            tags |= {"open": "", "mode": ""} | ({"rise": "min"} if lift == "plunger" else {})
            known: dict[str, Detail] = {
                "lift": (lift, ""),
                "first_gas": (since, ""),
                "tubing_id": (2.441 if lift == "flowing" else 1.995, "in"),
                "gas_gravity": (0.6, ""),
                "choke_cv": (CHOKE_CV, "%, Cv"),
                "choke_xt": (0.7, ""),
            }
            where = {"parent": pad, "flows_to": line, "powered_by": pad, "water_to": "SWD", "on_route": route}
            if lift == "gas lift":
                where["lift_gas_from"] = station
            where["at"] = f"{px + 40 + 60 * ((w - 1) % 4)} {py + (110 if w <= 4 else 50)}"
            add(name, "well", WELL_IS[lift], tags, known, **where, **cold)


def write(folder: Path, wells: int) -> None:
    register(wells).write(folder, COLUMNS.split())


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
