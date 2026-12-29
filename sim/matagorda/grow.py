"""Write the offshore field's register at any size: its platforms, wells and lines, their readings, what is known of them, and
their places, in ``register/``.

    python sim/matagorda/grow.py --platforms 8                             # as it is in the repo
    python sim/matagorda/grow.py --platforms 20 --to /srv/matagorda        # a copy of this folder, with a larger field in it

The field grows by wellhead platforms of five wells. The first eight are the same at every size, and so are their names. The two
satellites, the production platform, the gas platform and the flare are there once, and are built for what the field makes.
Nothing else in the folder has to change: the world and Sigint's settings go by what the register has.
"""

from __future__ import annotations

import argparse
import math
import shutil
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kit"))
from plot import Detail, Plot, Spot, outline  # noqa: E402

ORIGIN = (-96.42, 28.48)  # where the field's corner is said to be: Matagorda Bay, Texas, with no such field in it
LEAST, MOST, SLOTS = 8, 20, 5  # wellhead platforms, and wells on each
MBP, MBG, MBF = (9000, 7000), (9110, 7000), (9500, 6700)  # the two platforms stand side by side, and the flare on its own
SATELLITES = {"SAT-1": (5600, 5800), "SAT-2": (12600, 8400)}
SHORE = (-12300, 8000)  # Magnolia Beach
# What each wellhead platform is for, where it stands, and where its line goes: to a satellite, or to the platform before it
PLATFORMS: tuple[tuple[str, Spot, str], ...] = (
    ("gas lift", (3600, 4700), "SAT-1"),
    ("flowing", (4300, 7600), "SAT-1"),
    ("gas lift", (2600, 9100), "WP-2"),
    ("gas", (8300, 10300), "MBG"),
    ("gas lift", (13900, 10200), "SAT-2"),
    ("gas lift", (15900, 11300), "WP-5"),
    ("flowing", (14600, 7300), "SAT-2"),
    ("injection", (9700, 4300), "MBP"),
    ("gas lift", (6600, 3700), "SAT-1"),
    ("gas lift", (4600, 2900), "WP-9"),
    ("gas lift", (11700, 10900), "SAT-2"),
    ("gas", (6700, 11600), "MBG"),
    ("gas lift", (12300, 5900), "SAT-2"),
    ("flowing", (14600, 5300), "WP-13"),
    ("gas lift", (5600, 9600), "SAT-1"),
    ("injection", (11300, 3700), "MBP"),
    ("gas lift", (17300, 9300), "SAT-2"),
    ("gas lift", (2000, 6300), "SAT-1"),
    ("gas lift", (13700, 12600), "WP-11"),
    ("flowing", (7600, 1900), "WP-9"),
)
WELL_IS = {
    "gas lift": "Oil well on gas lift",
    "flowing": "Oil well that flows by itself",
    "gas": "Gas well, which also feeds the lift gas header",
    "injection": "Water injector, which keeps the reservoir's pressure up",
}
HEAD = [[0, 2600], [200, 2560], [400, 2430], [600, 2200], [800, 1850], [900, 1620]]  # an export pump's curve, gpm and ft
PUMP_TAKES = 700  # gpm that one is run at, at most
COLUMNS = "flows_to compressed_by cooled_by lift_gas_from water_from pumped_by kept_open_by dosed_by tripped_by"
TESTS = (
    ("2026-02-10", 0.45),
    ("2026-05-12", 0.65),
    ("2026-08-18", 0.9),
    ("2026-11-10", 1.15),
)  # lift gas, of what is best for a well


def between(name: str, what: str, low: float, high: float) -> float:
    """A number that is this thing's own and never changes."""
    return low + (high - low) * (zlib.crc32(f"{what}/{name}".encode()) % 1000) / 999


def tests(well: str) -> list[list[str | float]]:
    """What a well on gas lift made with more and less lift gas: day, lift gas, oil, water and gas. More helps less and less, and
    past a point it only takes up room in the tubing."""
    best, most, least = between(well, "best", 1700, 2600), between(well, "most", 520, 900), between(well, "least", 60, 160)
    cut, ratio = between(well, "cut", 0.35, 0.7), between(well, "ratio", 0.5, 0.8)
    out: list[list[str | float]] = []
    for day, part in TESTS:
        oil = least + (most - least) * (2 * part - part**2)
        out.append([day, round(best * part, 1), round(oil, 2), round(oil * cut / (1 - cut), 1), round(oil * ratio, 1)])
    return out


def along(a: Spot, b: Spot) -> str:
    return f"{a[0]} {a[1]}, {b[0]} {b[1]}"


def register(platforms: int) -> Plot:
    """A field of ``platforms`` wellhead platforms."""
    if not LEAST <= platforms <= MOST:
        raise ValueError(f"{platforms} wellhead platforms: it has to be from {LEAST} to {MOST}")
    plot = Plot(ORIGIN)
    add = plot.add
    add(
        "WX",
        "weather",
        "The production platform's weather station",
        {"wind": "kn", "waves": "ft", "sea": "°F", "air": "°F"},
        at="9030 7060",
    )
    made = {"rate": "bbl/d", "plan": "bbl/d", "of_plan": "%"}
    add("OIL", "production", "What the whole field makes, against the plan for the day", made)
    (sx, sy), (px, py), (gx, gy) = SHORE, MBP, MBG
    pipe: dict[str, Detail] = {"wall": (0.5, "in"), "grade": ("X60", ""), "mop": (1800, "psi"), "design_factor": (0.72, "")}
    add(
        "SHORE-OM",
        "meter",
        "The oil meter onshore, where the buyer takes it",
        {"flow": "bbl/d"},
        {"accuracy": (0.25, "%")},
        at=f"{sx} {sy}",
    )
    add(
        "SHORE-GM",
        "meter",
        "The gas meter onshore, where the buyer takes it",
        {"flow": "Mcf/d"},
        {"accuracy": (0.5, "%")},
        at=f"{sx} {sy + 60}",
    )
    add(
        "XO",
        "line",
        "Oil export line to shore",
        {"pressure": "psi"},
        {"outside_diameter": (10.75, "in"), **pipe},
        flows_to="SHORE-OM",
        at=along(MBP, SHORE),
    )
    add(
        "XG",
        "line",
        "Gas export line to shore",
        {"pressure": "psi"},
        {"outside_diameter": (12.75, "in"), **pipe},
        flows_to="SHORE-GM",
        at=along(MBG, (sx, sy + 60)),
    )
    _production(plot, platforms, px, py)
    _gas(plot, gx, gy)
    fx, fy = MBF
    add("MBF", "flare", "The flare, on a structure of its own", {"flow": "Mcf/d"}, at=outline(fx, fy, 30, 30))
    for name, (x, y) in SATELLITES.items():
        line = f"PL-{name[-1]}"
        add(
            line,
            "line",
            f"Line from {name} to the production platform",
            {"pressure": "psi"},
            {"outside_diameter": (14.0, "in"), **pipe},
            flows_to="MBP",
            at=along((x, y), MBP),
        )
        add(
            name,
            "satellite",
            "Gathers what its wellhead platforms make, and sends it on",
            {"open": "", "pressure": "psi"},
            {"water_depth": (190, "ft")},
            flows_to=line,
            at=outline(x, y, 50, 40),
        )
    for n, (duty, spot, to) in enumerate(PLATFORMS[:platforms], 1):
        _wellhead(plot, n, duty, spot, to)
    return plot


def _production(plot: Plot, platforms: int, x: int, y: int) -> None:
    add = plot.add
    wells = SLOTS * sum(duty in ("gas lift", "flowing") for duty, _, _ in PLATFORMS[:platforms])
    names = [f"MBP-P{i}" for i in range(1, 2 + math.ceil(wells * 750 * 42 / 1440 / PUMP_TAKES))]  # one more than it takes
    level = {"deck": ("production", ""), "deck_height": (62, "ft")}
    add(
        "MBP",
        "platform",
        "Production platform, with the control room and the quarters",
        {"aboard": ""},
        {"water_depth": (210, "ft"), "beds": (64, "")},
        flows_to="XO",
        pumped_by=";".join(names),
        at=outline(x, y, 90, 70),
    )
    add(
        "MBP-V",
        "separator",
        "Production separator, which parts oil, gas and water",
        {"level": "%", "oil": "bbl/d", "water": "bbl/d"},
        {"rated_oil": (1000 * wells, "bbl/d"), **level},
        parent="MBP",
        at=f"{x + 20} {y + 20}",
    )
    for i, name in enumerate(names):
        tags = {"running": "", "flow": "gpm", "suction_p": "psi", "discharge_p": "psi"}
        known: dict[str, Detail] = {
            "head_curve": (HEAD, "gpm, ft"),
            "best_flow": (620, "gpm"),
            "specific_gravity": (0.85, ""),
            **level,
        }
        add(name, "pump", "Oil export pump", tags, known, parent="MBP", at=f"{x + 40 + 6 * i} {y + 20}")
    add(
        "MBP-OM",
        "meter",
        "The platform's own oil meter",
        {"flow": "bbl/d", "apart": "%"},
        {"accuracy": (0.25, "%"), **level},
        parent="MBP",
        at=f"{x + 80} {y + 20}",
    )
    add(
        "MBP-WI",
        "pump",
        "Water injection pump",
        {"running": "", "flow": "bbl/d", "discharge_p": "psi"},
        {"deck": ("cellar", ""), "deck_height": (44, "ft")},
        parent="MBP",
        at=f"{x + 20} {y + 50}",
    )


def _gas(plot: Plot, x: int, y: int) -> None:
    add, trains = plot.add, [f"MBG-{t}" for t in "ABC"]
    main: dict[str, Detail] = {"deck": ("main", ""), "deck_height": (80, "ft")}
    cellar: dict[str, Detail] = {"deck": ("cellar", ""), "deck_height": (44, "ft")}
    add(
        "MBG",
        "platform",
        "Gas platform, joined to the production platform by a bridge",
        {"header_p": "psi", "handled": "Mcf/d", "exported": "Mcf/d", "lift": "Mcf/d", "fuel": "Mcf/d"},
        {"water_depth": (210, "ft")},
        flows_to="XG",
        compressed_by=";".join(trains),
        at=outline(x, y, 80, 70),
    )
    add(
        "MBG-V",
        "separator",
        "Inlet separator, which keeps liquid out of the compressors",
        {"level": "%", "demister_dp": "inH2O"},
        {"trips_at": (90, "%"), **cellar},
        parent="MBG",
        at=f"{x + 10} {y + 15}",
    )
    add(
        "MBG-DH",
        "dehydrator",
        "Dries the gas for the lift header and the buyer",
        {"wet": "lb/MMcf", "temp": "°F"},
        main,
        parent="MBG",
        at=f"{x + 70} {y + 15}",
    )
    for i, train in enumerate(trains):
        stages = [f"{train}{s}" for s in (1, 2, 3)]
        tags = {"speed": "rpm", "running": "", "tripped": "", "vibration": "in/s", "flow": "Mcf/d", "recycle": "%"}
        known: dict[str, Detail] = {"power": (7000, "hp"), "foundation": ("flexible", ""), "trips_at": (0.6, "in/s"), **main}
        add(
            train,
            "train",
            f"Compressor train {train[-1]}: three stages on one shaft, with a cooler after each",
            tags,
            known,
            parent="MBG",
            tripped_by="MBG-V",
            cooled_by=";".join(f"{s}C" for s in stages),
            at=f"{x + 20 + 18 * i} {y + 50}",
        )
        for n, stage in enumerate(stages):
            tags = {"suction_p": "psi", "discharge_p": "psi", "suction_t": "°F", "discharge_t": "°F"}
            add(
                stage,
                "stage",
                f"Stage {n + 1} of train {train[-1]}",
                tags,
                {"kind": ("centrifugal", ""), "heat_ratio": (1.27, "")},
                parent=train,
            )
            add(
                f"{stage}C",
                "cooler",
                f"Cools the gas after stage {n + 1} with sea water",
                {"inlet_t": "°F", "outlet_t": "°F", "flow": "Mcf/d"},
                {"cleaned": ("2026-10-05", "")},
                parent=train,
            )


def _wellhead(plot: Plot, n: int, duty: str, spot: Spot, to: str) -> None:
    add, name, (x, y) = plot.add, f"WP-{n}", spot
    ends = {f"WP-{i}": p for i, (_, p, _) in enumerate(PLATFORMS, 1)} | SATELLITES | {"MBP": MBP, "MBG": MBG}
    line, water = f"FL-{n}", duty == "injection"
    pipe: dict[str, Detail] = {"outside_diameter": (8.625, "in"), "wall": (0.5, "in"), "grade": ("X52", ""), "mop": (2200, "psi")}
    pipe |= {"design_factor": (0.72, "")}
    says = f"Injection line from the production platform to {name}" if water else f"Flowline from {name} to {to}"
    tags = {"inlet_p": "psi", "outlet_p": "psi", "inlet_t": "°F", "outlet_t": "°F"} if duty == "gas" else {"pressure": "psi"}
    add(
        line,
        "line",
        says,
        tags,
        pipe,
        at=along(*((ends[to], spot) if water else (spot, ends[to]))),
        **({} if water else {"flows_to": to}),
    )
    known: dict[str, Detail] = {"duty": (duty, ""), "water_depth": (round(between(name, "deep", 150, 240)), "ft")}
    onward = to
    while onward.startswith("WP"):  # by way of the platforms before it
        onward = PLATFORMS[int(onward.removeprefix("WP-")) - 1][2]
    more = {"kept_open_by": onward} if onward in SATELLITES else {}
    if duty == "gas":
        doser = f"{name}-MP"
        more["dosed_by"] = doser
    add(
        name,
        "wellhead_platform",
        f"Wellhead platform {n}, which nobody lives on",
        {"open": ""},
        known,
        at=outline(x, y, 24, 24),
        **({} if water else {"flows_to": line}),
        **more,
    )
    if duty == "gas":
        add(
            doser,
            "doser",
            "Methanol pump, which keeps hydrates out of the flowline",
            {"rate": "gal/d", "running": ""},
            parent=name,
            at=f"{x + 20} {y + 20}",
        )
    for w in range(1, SLOTS + 1):
        well = f"M-{n}{w:02}"
        where = {"parent": name, "at": f"{x + 3 + 4 * w} {y + 12}"}
        if water:
            add(
                well,
                "well",
                WELL_IS[duty],
                {"rate": "bbl/d", "tubing_p": "psi"},
                {"duty": (duty, "")},
                water_from="MBP-WI",
                **where,
            )
            continue
        tags = {"gas": "Mcf/d", "tubing_p": "psi", "wht": "°F"} | ({} if duty == "gas" else {"oil": "bbl/d", "water": "bbl/d"})
        of_it: dict[str, Detail] = {"duty": (duty, "")}
        if duty == "gas lift":
            tags |= {"lift": "Mcf/d", "casing_p": "psi"}
            of_it |= {"well_tests": (tests(well), "day, lift gas Mcf/d, oil bbl/d, water bbl/d, gas Mcf/d")}
            where["lift_gas_from"] = "MBG"
        add(well, "well", WELL_IS[duty], tags, of_it, flows_to=line, **where)


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--platforms", type=int, required=True, help=f"how many wellhead platforms, from {LEAST} to {MOST}")
    p.add_argument("--to", type=Path, help="copy the site's folder here first, and leave this one as it is")
    a = p.parse_args()
    plot = register(a.platforms)  # before anything is written
    if a.to:
        shutil.copytree(HERE, a.to, ignore=shutil.ignore_patterns("__pycache__"))
    plot.write((a.to or HERE) / "register", COLUMNS.split())


if __name__ == "__main__":
    main()
