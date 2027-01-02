"""Take Ocant's things, their normal readings and their records out of the files that Fuzer's generator writes, into this folder.

    cd fuzer && uv run fakeplant generate
    uv run python ../relay/sim/ocant/take.py fakeplant/data/ocant --day 2027-01-01

It needs Fuzer, and beside it Dossier with its extra ``scan``, which recognizes the text on the drawings once. It takes some
minutes, and runs only when Ocant itself changes: what it writes is in the repo, and nothing else here knows Fuzer.
Ocant is written as if today were the last day of 2025. ``--day`` says which day that becomes here, and every whole date moves
by as much. ``sim/kit/records.py`` moves the records on again, to the day an exercise begins.

It writes ``register/`` (and ``register/normal.csv``, what each reading says when all is well), and ``documents/``.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import shutil
import sqlite3
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DOSSIER = HERE.parents[2] / "dossier" / ".venv" / "bin" / "dossier"  # with its extra scan
sys.path.insert(0, str(HERE.parent / "kit"))
from plot import Detail, Plot, outline  # noqa: E402
from records import move  # noqa: E402

WRITTEN = date(2025, 12, 31)  # the day that Fuzer's generator takes for today
QUIET = datetime(2025, 9, 23), datetime(2025, 9, 30)  # a week in which nothing planted in its readings is going on
ORIGIN = (4.94, 5.38)
RELATIONS = (
    "flows_to lift_gas_to compressed_by driven_by stopped_by cooled_by tripped_by lift_gas_from gas_from pumped_by kept_open_by "
    "sees"
).split()
KINDS = {"vessel": "separator", "gas_turbine": "turbine", "compressor": "compressor", "cooler": "cooler", "pump": "pump"}
HEADERS = {"header:20": "LG-HDR-GGCP", "header:30": "LG-HDR-ST1", "header:40": "LG-HDR-ST2"}
METERS = {
    "meter:oil_export": "10-FT-3001",
    "meter:st1": "30-FT-3001",
    "meter:st2": "40-FT-3001",
    "meter:egp_export": "20-FT-3001",
    "meter:nwp_export": "50-FT-3001",
}
# What Fuzer has as points of the flares alone: the thing each is on, and what it reads there
ON_A_FLARE = {
    "25-PT-4001": ("25-V-4001", "vessel_pressure"),
    "25-LT-4001": ("25-V-4001", "liquid_level"),
    "25-FT-4003": ("25-FT-4003", "flow"),
    "25-TT-4010": ("25-FL-4010", "flame_temperature"),
    "25-XV-4020": ("25-FL-4010", "valve"),
    "25-XV-4021": ("26-FL-4030", "valve"),
    "26-TT-4030": ("26-FL-4030", "flame_temperature"),
    "26-LT-4032": ("26-V-4032", "liquid_level"),
}
# The levels between the field and its equipment. Ocant has the platforms, and nothing between a platform and a pump
AREAS = {
    "Central platforms": "Production, compression and the flare, joined by bridges",
    "Central jackets": "The jackets whose oil goes straight to the production platform",
    "Satellite 1 area": "Satellite 1 and the jackets that it gathers from",
    "Satellite 2 area": "Satellite 2 and the jackets that it gathers from",
    "Main pipelines": "The lines between the platforms, and to shore",
    "Shore": "Where the field's oil and gas land",
}
SYSTEMS = {  # what it is part of, what it is, and which things are in it
    "PP separation": ("OKA_PP", "Parts the oil, the gas and the water", "10-V-2001 10-V-2002 10-V-2003"),
    "PP oil export": (
        "OKA_PP",
        "Cools, meters and pumps the oil to shore",
        "10-E-3001 10-V-2004 10-P-1001A 10-P-1001B 10-P-1001C 10-FT-3001",
    ),
    "GGCP gas compression": (
        "OK_GGCP",
        "The inlet separator and the three trains behind it",
        "20-V-2001 GGCP-TRAIN-A GGCP-TRAIN-B GGCP-TRAIN-C 20-XV-3100",
    ),
    "GGCP gas delivery": (
        "OK_GGCP",
        "Dries the gas, shares out the lift gas and meters what goes to shore",
        "20-V-2400 20-V-2002 LG-HDR-GGCP 20-FT-3001",
    ),
    "GGCP flare": ("OK_GGCP", "Burns what the trains can't take", "25-V-4001 25-FT-4003 25-FL-4010"),
    "NWP gas wells": ("OKA_NWP", "The wells that feed the lift gas header", ""),
    "NWP oil wells": ("OKA_NWP", "The wells whose oil goes to the production platform", ""),
    "NWP separation and export": (
        "OKA_NWP",
        "Parts the oil from the gas, and meters the gas",
        "50-V-2001 50-V-2002 50-FT-3001 50-XV-3100",
    ),
    "Oil pipelines": ("Main pipelines", "From the satellites to the production platform, and on to shore", ""),
    "Gas pipelines": ("Main pipelines", "From the new wells to the compressors, and to shore", ""),
    "Lift gas pipelines": ("Main pipelines", "From the compressors to the satellites", ""),
    "Flare pipelines": ("Main pipelines", "From the platforms to where the gas is burned", ""),
}
CARRIES = {
    "production trunkline": "Oil pipelines",
    "oil export": "Oil pipelines",
    "gas": "Gas pipelines",
    "gas export": "Gas pipelines",
    "gas lift": "Lift gas pipelines",
    "flare": "Flare pipelines",
}
WELL_IS = {
    "GL": "Oil well on gas lift",
    "NF": "Oil well that flows by itself",
    "gas": "Gas well, which feeds the lift gas header",
}
TAG = re.compile(r"\b(\d\d)-?([A-Z]{1,3})-?(\d{4}[A-C]?)\b|\bOK-(?:J\d\d|NWP)-\w\d\b|\bOKJ-\d\d\b")


class Files:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def rows(self, name: str) -> list[dict[str, str]]:
        with (self.folder / f"{name}.csv").open(newline="") as f:
            return list(csv.DictReader(f))

    def json(self, name: str) -> Any:
        return json.loads((self.folder / name).read_text())


class Ocant:
    def __init__(self, files: Files, day: date) -> None:
        self.files, self.days = files, (day - WRITTEN).days
        self.day = day
        self.model = files.json("process_model.json")
        self.units: dict[str, dict[str, Any]] = self.model["units"]
        self.plot = Plot(ORIGIN)
        self.floc = {r["floc"]: r for r in files.rows("sap_floc")}
        self.says = {self.short(f): r["description"] for f, r in self.floc.items()}
        self.at = {
            f["properties"].get("floc") or f["properties"].get("well_name"): f["geometry"]["coordinates"]
            for name in ("gis_facilities.geojson", "gis_wells.geojson")
            for f in files.json(name)["features"]
        }
        self.place = {f["properties"]["floc"]: f["properties"] for f in files.json("gis_facilities.geojson")["features"]}
        self.points: dict[str, list[tuple[str, str]]] = defaultdict(list)  # a thing's attributes, with the point of each
        for point, (unit, what) in self.model["points"].items():
            thing, what = ON_A_FLARE.get(unit, (unit, what))
            self.points[thing].append(("auto" if what == "mode" else what, point))
        self.points["10-E-3001"].append(("outlet_temperature", "OKA_PP.10TT3001.PV"))
        self.unit = {r["tag"]: r["engunits"] for r in files.rows("pi_points")}
        self.normal = self._normal()
        self.levels: list[dict[str, Any]] = []
        self.runs: dict[str, tuple[str, str, str]] = {}  # what each line carries, and the places it runs between
        self.spots: dict[str, int] = defaultdict(int)

    # names ---------------------------------------------------------------------------------------------------------------
    @staticmethod
    def short(floc: str) -> str:
        """What a place in the maintenance system is called on a drawing: ``OCANT-20-K2200B`` is ``20-K-2200B``."""
        if m := re.fullmatch(r"OCANT-WELL-OK(J\d\d|NWP)-(\w+)", floc):
            return f"OK-{m[1]}-{m[2]}"
        if m := re.fullmatch(r"OCANT-(\d\d)-([A-Z]+)(\d\w*)", floc):
            return f"{m[1]}-{m[2]}-{m[3]}"
        return floc

    def thing(self, floc: str) -> str:
        """The thing in the register that a place in the maintenance system is, or is part of."""
        while floc:
            name = self.place[floc]["facility_id"] if floc in self.place else self.short(floc)
            if name in self.known:
                return name
            floc = self.floc.get(floc, {}).get("parent", "")
        return ""

    @property
    def known(self) -> set[str]:
        return {t["element"] for t in self.plot.things}

    def area(self, number: str) -> str:
        return str(self.place[f"OCANT-{number}"]["facility_id"])

    # readings --------------------------------------------------------------------------------------------------------------
    def _normal(self) -> dict[str, tuple[float, float]]:
        """What each point says in a quiet week, and how far it goes up and down."""
        from fuzer.sources.timeseries import SyntheticProvider

        says, out = SyntheticProvider(self.files.folder), {}
        for r in self.files.rows("pi_points"):
            got = [v for _, v in says.values(r["tag"], r["engunits"], *QUIET, 60, [], r["descriptor"])]
            low, *_, high = statistics.quantiles(got, n=20)
            out[r["tag"]] = (statistics.median(got), (high - low) / 2)
        for what in "PT", "TT", "VT", "FT", "JT":  # two pumps run and the third stands by. That week they take turns
            for of, like in (("A", "B"), ("C", "C")):
                out[f"OKA_PP.10{what}1001{of}.PV"] = out[f"OKA_PP.10{what}1001{like}.PV"]
        return out

    # the register ----------------------------------------------------------------------------------------------------------
    def meters(self, c: list[float]) -> tuple[int, int]:
        degree = math.radians(1) * 6_371_000
        return round((c[0] - ORIGIN[0]) * degree * math.cos(math.radians(ORIGIN[1]))), round((c[1] - ORIGIN[1]) * degree)

    def add(self, name: str, kind: str, says: str, known: dict[str, Detail] | None = None, unit: str = "", **more: str) -> None:
        points = self.points[unit or name]
        self.plot.add(name, kind, says, {w: self.unit[p] for w, p in points}, known, **{k: v for k, v in more.items() if v})
        for row, (what, point) in zip(self.plot.readings[len(self.plot.readings) - len(points) :], points, strict=True):
            row["id:point"] = point
            level, width = self.normal[point]
            self.levels.append(
                {"tag": f"{name}.{what}", "normal": f"{level:.4g}" if level < 1 else round(level, 2), "width": f"{width:.3g}"}
            )

    def extra(self, name: str, tags: dict[str, str]) -> None:
        """Readings that Ocant lacks and an exercise needs."""
        self.plot.readings += [
            {"element": name, "attribute": t, "tag": f"{name}.{t}", "unit": u, "own": ""} for t, u in tags.items()
        ]

    def aboard(self, platform: str) -> str:
        """A spot on a platform. Ocant has a place for each platform and none for what is on it, so these stand in rows."""
        n = self.spots[platform]
        self.spots[platform] += 1
        floc = next(f for f, p in self.place.items() if p["facility_id"] == platform)
        x, y = self.meters(self.at[floc])
        return f"{x - 24 + 7 * (n % 8)} {y - 20 + 7 * (n // 8)}"

    def register(self) -> Plot:
        self._places()
        self._lines()
        self._platforms()
        self._trains()
        self._wells()
        self._cameras()
        self._levels()
        flocs = {
            self.thing(f): f
            for f in reversed(list(self.floc))
            if self.thing(f) in {self.short(f), self.place.get(f, {}).get("facility_id")}
        }
        for t in self.plot.things:
            t["id:floc"] = flocs.get(t["element"], "")
        return self.plot

    def _places(self) -> None:
        kinds = {
            "production platform": "platform",
            "compression platform": "platform",
            "satellite platform": "satellite",
            "wellhead platform": "satellite",
            "wellhead jacket": "jacket",
            "flare jacket": "platform",
            "field facility": "terminal",
        }
        on = {r["from"][:-3]: r["to"] for r in self.files.json("ec_network.json")["edges"] if r["from"].endswith("-PM")}
        lift = {r["to"][:-4]: r["from"] for r in self.files.json("ec_network.json")["edges"] if r["to"].endswith("-GLM")}
        ends = {"PP-HPSEP": "OKA_PP", "ST1-PRODSEP": "OKA_ST1", "ST2-PRODSEP": "OKA_ST2"}
        sent = {"LG-HDR-GGCP": "OK_GGCP", "LG-HDR-ST1": "OKA_ST1", "LG-HDR-ST2": "OKA_ST2"}

        def jacket(node: str) -> str:
            return f"OKJ-{node[3:5]}"

        self.next = {jacket(a): ends.get(b) or jacket(b) for a, b in on.items()}
        self.lifted = {jacket(a): sent.get(b) or jacket(b) for a, b in lift.items() if a != "NWP"}
        for floc, p in self.place.items():
            name, kind = p["facility_id"], kinds[p["type"]]
            x, y = self.meters(self.at[floc])
            half = {"platform": 30, "satellite": 22, "jacket": 9}.get(kind)
            known: dict[str, Detail] = {"water_depth": (p["water_depth_ft"], "ft")} if half else {}
            if p.get("install_year"):
                known["installed"] = (p["install_year"], "")
            self.add(
                name,
                kind,
                p["name"],
                known,
                unit=f"jacket:{floc[6:]}" if kind == "jacket" else name,
                at=outline(x - half, y - half, 2 * half, 2 * half) if half else f"{x} {y}",
                kept_open_by=self.next[name] if self.next.get(name, "").startswith("OKJ") else "",
            )
        self.extra("ESCRAVOS", {"flow": "bbl/d"})
        self.plot.add("OCANT-OIL", "production", "What the whole field makes, against its plan for the day")
        self.extra("OCANT-OIL", {"rate": "bbl/d", "plan": "bbl/d", "of_plan": "%"})

    def _lines(self) -> None:
        ends = {p["facility_id"]: p["facility_id"] for p in self.place.values()} | {
            f[6:]: p["facility_id"] for f, p in self.place.items() if f.startswith("OCANT-")
        }
        things = {t["element"]: t for t in self.plot.things}
        for f in self.files.json("gis_pipelines.geojson")["features"]:
            p = f["properties"]
            a, b = (ends[x] for x in re.fullmatch(r".* (\S+) to (\S+?)( .*)?", p["name"]).groups()[:2])  # type: ignore[union-attr]
            known: dict[str, Detail] = {
                "service": (p["service"], ""),
                "outside_diameter": (p["diameter_in"], "in"),
                "length": (p["length_mi"], "mi"),
                "mop": (p["mop_psig"], "psig"),
                "installed": (p["install_year"], ""),
                "status": (p["status"], ""),
            }
            at = ", ".join(f"{x} {y}" for x, y in map(self.meters, f["geometry"]["coordinates"]))
            self.runs[p["line_id"]] = p["service"], a, b
            used = p["status"] == "in service"
            which = "lift_gas_to" if p["service"] == "gas lift" else "flows_to"
            self.add(p["line_id"], "line", p["name"].replace('"', " in"), known, at=at, **{which: b} if used else {})
            if used:
                things[a][which] = ";".join(filter(None, [things[a].get(which), p["line_id"]]))

    def _platforms(self) -> None:
        sap = {self.short(r["floc"]): r for r in self.files.rows("sap_equipment")}
        for name, u in self.units.items():
            kind = KINDS.get(u["type"])
            if kind and "train" not in u:
                known: dict[str, Detail] = {"rated_power": (float(hp), "hp")} if (hp := sap[name]["motor_rated_hp"]) else {}
                self.add(name, kind, self.says[name], known, parent=self.area(name[:2]), at=self.aboard(self.area(name[:2])))
        pumps = ";".join(n for n, u in self.units.items() if u["type"] == "pump")
        next(t for t in self.plot.things if t["element"] == "OKA_PP")["pumped_by"] = pumps
        self.add("10-E-3001", "cooler", self.says["10-E-3001"], parent="OKA_PP", at=self.aboard("OKA_PP"))
        for unit, name in HEADERS.items():
            first = unit == "header:20"
            on = {"header:20": "OK_GGCP", "header:30": "OKA_ST1", "header:40": "OKA_ST2"}[unit]
            self.add(
                name,
                "header",
                f"Lift gas header on {on}",
                unit=unit,
                parent=on,
                at=self.aboard(on),
                compressed_by=";".join(f"GGCP-TRAIN-{x}" for x in "ABC") if first else "",
                gas_from=";".join(self.units[unit]["gas_wells"]) if first else "",
                lift_gas_from="" if first else "LG-HDR-GGCP",
            )
        for unit, name in METERS.items():
            on = self.area(name[:2])
            self.add(name, "meter", self._point(unit), unit=unit, parent=on, at=self.aboard(on))
        self.extra("10-FT-3001", {"apart": "%"})
        for unit in ("valve:20-XV-3100", "valve:50-XV-3100"):
            name, on = unit[6:], self.area(unit[6:8])
            self.add(name, "valve", self._point(unit), unit=unit, parent=on, at=self.aboard(on))
        self.add(
            "20-TT-3004", "weather", "Air temperature on OK_GGCP", unit="weather", parent="OK_GGCP", at=self.aboard("OK_GGCP")
        )
        for name, u in self.units.items():
            if u["type"] == "loop":
                on = next(r["controlled_item"] for r in self.files.rows("dcs_loops") if r["loop_tag"] == name)
                says = next(r["description"] for r in self.files.rows("dcs_loops") if r["loop_tag"] == name)
                self.add(name, "loop", says, parent=on if on in self.known else self.area(name[:2]))
        for name, kind, on in (
            ("25-V-4001", "separator", "OK_GGCP"),
            ("25-FT-4003", "meter", "OK_GGCP"),
            ("25-FL-4010", "flare", "OK_GGCP"),
            ("26-V-4032", "separator", "OKA_FLJ"),
            ("26-FL-4030", "flare", "OKA_FLJ"),
        ):
            self.add(name, kind, self.says[name], parent=on, at=self.aboard(on))

    def _point(self, unit: str) -> str:
        """What the historian calls a thing that has one reading."""
        point = self.points[unit][0][1]
        return next(r["descriptor"] for r in self.files.rows("pi_points") if r["tag"] == point)

    def _trains(self) -> None:
        parts = {t: [n for n, u in self.units.items() if u.get("train") == f"train:{t}"] for t in "ABC"}
        sap = {self.short(r["floc"]): r for r in self.files.rows("sap_equipment")}
        for t, names in parts.items():
            train = f"GGCP-TRAIN-{t}"
            of = {k: [n for n in names if KINDS[self.units[n]["type"]] == k] for k in ("turbine", "compressor", "cooler")}
            self.plot.add(
                train,
                "train",
                f"Compression train {t}: three compressors on one shaft, driven by a gas turbine",
                {"running": "", "tripped": ""},
                parent="OK_GGCP",
                at=self.aboard("OK_GGCP"),
                driven_by=of["turbine"][0],
                stopped_by=";".join(of["compressor"]),
                cooled_by=";".join(of["cooler"]),
                tripped_by="20-V-2001",
            )
            for n in names:
                u, known = self.units[n], dict[str, Detail]()
                if u["type"] == "compressor":
                    known = {"kind": ("centrifugal", ""), "stage": (u["stage"], ""), "trips_at": (0.28, "in/s")}
                elif hp := sap[n]["motor_rated_hp"]:
                    known = {"rated_power": (float(hp), "hp")}
                self.add(n, KINDS[u["type"]], f"{self.says[n]}", known, parent=train)

    def _cameras(self) -> None:
        """Made up here, as Ocant has none: where a picture helps with what goes wrong."""
        for name, on, sees, says in (
            ("GGCP-CAM", "OK_GGCP", ["OK_GGCP", "25-FL-4010"], "Camera over the compression deck, with the flare boom"),
            ("NWP-CAM", "OKA_NWP", ["OKA_NWP"], "Camera on the gas wells' lines"),
            ("ST2-CAM", "OKA_ST2", ["OKA_ST2"], "Camera at the landing of Satellite 2"),
            *((f"J{n}-CAM", f"OKJ-{n}", [f"OKJ-{n}"], f"Camera at the landing of Jacket {n}") for n in ("01", "05", "07", "18")),
        ):
            floc = next(f for f, p in self.place.items() if p["facility_id"] == on)
            x, y = self.meters(self.at[floc])
            self.plot.add(name, "camera", says, sees=";".join(sees), at=f"{x + 4} {y + 6}")

    def _levels(self) -> None:
        """Put each thing in its area or its system. A jacket is with the platform that its oil ends up at, its own two lines are
        part of it, and a camera is part of the place that it looks at."""
        things = {t["element"]: t for t in self.plot.things}
        gathers = {"OKA_PP": "Central jackets", "OKA_ST1": "Satellite 1 area", "OKA_ST2": "Satellite 2 area"}
        parent = dict.fromkeys(("OKA_PP", "OK_GGCP", "OKA_FLJ"), "Central platforms")
        parent |= {"EGP": "Shore", "ESCRAVOS": "Shore"} | {"OKA_ST1": "Satellite 1 area", "OKA_ST2": "Satellite 2 area"}
        for system, (_, _, names) in SYSTEMS.items():
            parent |= dict.fromkeys(names.split(), system)
        for name, t in things.items():
            if t["kind"] == "jacket":
                end = name
                while end in self.next:
                    end = self.next[end]
                parent[name] = gathers[end]
            elif t["kind"] == "camera":
                parent[name] = t["sees"].split(";")[0]
            elif t["kind"] == "well" and t["parent"] == "OKA_NWP":
                parent[name] = "NWP gas wells" if t["description"] == WELL_IS["gas"] else "NWP oil wells"
            elif t["kind"] == "line":
                service, start, end = self.runs[name]
                jacket = end if service == "gas lift" else start
                parent[name] = jacket if things[jacket]["kind"] == "jacket" else CARRIES[service]
        for name, on in parent.items():
            things[name]["parent"] = on
        groups = [{"element": n, "kind": "area", "description": says} for n, says in AREAS.items()]
        groups += [{"element": n, "kind": "system", "description": says, "parent": on} for n, (on, says, _) in SYSTEMS.items()]
        self.plot.things[:0] = groups

    def _wells(self) -> None:
        tests: dict[str, list[dict[str, str]]] = defaultdict(list)
        for r in self.files.rows("ec_well_tests"):
            tests[r["well"]].append(r)
        for w in self.files.json("wells.json"):
            name, u = w["name"], self.units[w["name"]]
            on = "OKA_NWP" if w["site"] == "NWP" else f"OKJ-{w['site'][1:]}"
            known: dict[str, Detail] = {
                "duty": ({"GL": "gas lift", "NF": "flowing"}[w["lift"]] if w["type"] == "oil" else "gas", "")
            }
            if w["type"] == "oil":
                last = sorted(tests[name], key=lambda r: r["test_date"])[-4:]
                known["makes"] = (round(statistics.mean(float(r["oil_bbld"]) for r in last), 1), "bbl/d")
                known["well_tests"] = ([self._test(r) for r in last], "day, lift gas Mscf/d, oil bbl/d, water bbl/d, gas Mscf/d")
            if w["lift"] == "GL":
                known["lift_knee"] = (round(u["knee"] * 35.3147, 1), "Mscf/d")
            x, y = self.meters(self.at[name])
            self.add(
                name,
                "well",
                WELL_IS[w["lift"] if w["type"] == "oil" else "gas"],
                known,
                parent=on,
                at=f"{x} {y}",
                lift_gas_from=HEADERS[u["header"]] if w["lift"] == "GL" else "",
            )

    def _test(self, r: dict[str, str]) -> list[str | float]:
        oil, cut = float(r["oil_bbld"]), float(r["water_cut_pct"]) / 100
        gas = oil * float(r["gor_scf_bbl"]) / 1000
        return [move(r["test_date"], self.days), float(r["lift_gas_mscfd"]), oil, round(oil * cut / (1 - cut), 1), round(gas, 1)]

    # the records -------------------------------------------------------------------------------------------------------------
    def records(self) -> sqlite3.Connection:
        """The maintenance system, the log book and the laboratory, as one database. Each row names its thing as the drawings do,
        and keeps the name that the system itself has for the place."""
        db, f = sqlite3.connect(":memory:"), self.files
        at = {r["equnr"]: r["floc"] for r in f.rows("sap_equipment")}
        since = (WRITTEN - timedelta(days=90)).isoformat()

        def table(name: str, columns: str, rows: list[tuple[Any, ...]]) -> None:
            names = columns.split()
            db.execute(f"CREATE TABLE {name} ({', '.join([f'{names[0]} TEXT PRIMARY KEY', *names[1:]])})")
            marks = ", ".join("?" * len(names))
            db.executemany(
                f"INSERT INTO {name} VALUES ({marks})", [tuple(move(v, self.days, self.day) or None for v in r) for r in rows]
            )

        def place(r: dict[str, str]) -> tuple[str, str]:
            floc = r.get("floc") or at.get(r.get("equnr", ""), "")
            return self.thing(at.get(floc.removeprefix("EQ-"), floc)), floc

        table(
            "work_orders",
            "number equipment place title status priority started finished found hours",
            [
                (
                    r["aufnr"],
                    *place(r),
                    r["text"],
                    r["status"],
                    r["priority"],
                    r["start"],
                    r["finish"],
                    r["confirmation"],
                    r["arbei"],
                )
                for r in f.rows("sap_work_orders")
            ],
        )
        table(
            "notifications",
            "number equipment place title raised priority damage cause status",
            [
                (
                    r["qmnum"],
                    *place(r),
                    r["short_text"],
                    r["created"],
                    r["priority"],
                    r["damage_code"],
                    r["cause_code"],
                    r["status"],
                )
                for r in f.rows("sap_notifications")
            ],
        )
        table(
            "maintenance_plans",
            "plan equipment place task every_days last_done next_due needs_shutdown",
            [
                (
                    r["plan"],
                    *place(r),
                    r["task"],
                    r["interval_days"],
                    r["last_done"],
                    r["next_due"],
                    "yes" if r["needs_shutdown"] else "no",
                )
                for r in f.rows("sap_maintenance_plans")
            ],
        )
        sap = [r for r in f.rows("sap_equipment") if "HCV" not in r["floc"]]
        table(
            "equipment",
            "tag what maker model serial rated_power installed",
            [
                (self.short(r["floc"]), r["description"], r["manufacturer"], r["model"], r["serial"])
                + (f"{r['motor_rated_hp']} hp" if r["motor_rated_hp"] else "", r["valid_from"])
                for r in sap
            ],
        )
        table(
            "chokes",
            "id tag well maker model serial installed",
            [
                (r["equnr"], self.short(r["floc"]), place(r)[0], r["manufacturer"], r["model"], r["serial"], r["valid_from"])
                for r in f.rows("sap_equipment")
                if "HCV" in r["floc"]
            ],
        )
        parts = {r["matnr"]: r for r in f.rows("sap_materials")}
        table(
            "spares",
            "id equipment part part_number in_stock needed bin lead_days",
            [
                (
                    f"{r['equnr']}/{r['matnr']}",
                    self.thing(at[r["equnr"]]),
                    p["description"],
                    p["mpn"],
                    p["stock"],
                    r["quantity"],
                    p["bin"],
                    p["plifz"],
                )
                for r in f.rows("sap_bom")
                for p in [parts[r["matnr"]]]
            ],
        )
        permits = [(r, *place(r)) for r in f.rows("ptw_permits")]
        table(
            "permits",
            "number equipment place kind state valid_from valid_to issued_to work",
            [
                (r["permit_no"], a, b, r["permit_type"], r["state"], r["valid_from"], r["valid_to"], r["issued_to"], r["work"])
                for r, a, b in permits
            ],
        )
        table(
            "isolations",
            "number permit equipment point method state",
            [
                (r["isolation_id"], r["permit_no"], next((a for p, a, _ in permits if p["permit_no"] == r["permit_no"]), ""))
                + (r["point"], r["method"], r["state"])
                for r in f.rows("ptw_isolations")
            ],
        )
        table(
            "downtime",
            "number about started ended reason lost_oil_bbl lost_gas_mscf what_happened",
            [
                (r["event_id"], self.named(r["object_code"]) or self.named(r["comment"]), r["start"], r["end"], r["reason_code"])
                + (r["lost_oil_bbl"], r["lost_gas_mscf"], r["comment"])
                for r in f.rows("ec_downtime")
            ],
        )
        table(
            "log_book",
            "entry written by about said",
            [
                (r["entry_id"], r["timestamp"], r["author"], self.named(r["text"]), r["text"])
                for r in f.rows("oplogs")
                if r["timestamp"] >= since
            ],
        )
        table(
            "wall_thickness",
            "reading about spot surveyed thickness nominal unit method",
            [
                (
                    r["reading_id"],
                    r["tag"] or r["line_id"],
                    r["cml"],
                    r["survey_date"],
                    r["thickness"],
                    r["nominal"],
                    r["unit"],
                    r["method"],
                )
                for r in f.rows("inspection_readings")
            ],
        )
        table(
            "lab_results",
            "id about sampled sample_point analyte result unit method",
            [
                (f"{r['sample_id']}/{r['analyte']}", r["tag"] or r["well"], r["sampled_at"], r["sample_point"], r["analyte"])
                + (r["result"], r["unit"], r["method"])
                for r in f.rows("lims_results")
            ],
        )
        table("alarm_settings", "id equipment reading low_low low high high_high unit", self._settings())
        db.commit()
        return db

    def _settings(self) -> list[tuple[Any, ...]]:
        """What the control system is set to warn of, for each reading of a thing. Its own names leave the dashes out."""
        whose = {re.sub(r"^.*[.:](?=\d)|-|\.PV$", "", r["id:point"]): r for r in self.plot.readings if r.get("id:point")}
        out: dict[str, dict[str, str]] = defaultdict(dict)
        for r in self.files.rows("dcs_alarms"):
            if r["tag"] in whose and r["enabled"] == "Y":
                out[r["tag"]][r["alarm"]] = r["setpoint"]
        return [
            (x["tag"], x["element"], x["attribute"], a.get("PVLL"), a.get("PVLO"), a.get("PVHI"), a.get("PVHH"), x["unit"])
            for tag, a in out.items()
            for x in [whose[tag]]
        ]

    def named(self, text: str) -> str:
        """The things that a text names, as the register has them."""
        found = dict.fromkeys(f"{m[1]}-{m[2]}-{m[3]}" if m[1] else m[0] for m in TAG.finditer(text))
        return "; ".join(n for n in found if n in self.known)

    def documents(self, to: Path) -> None:
        for name in ("drawings", "manuals", "procedures"):
            shutil.rmtree(to / name, ignore_errors=True)
            (to / name).mkdir(parents=True)
        from PIL import Image

        for s in self.files.json("pid_sheets.json"):
            picture = to / "drawings" / f"{s['sheet']}.png"
            Image.open(self.files.folder / s["image"]).convert("L").quantize(16).save(picture, bits=4)
            recognize(picture)
        for d in self.files.json("documents.json"):
            if d["status"] != "current":
                continue
            kind = "procedures" if d["doc_type"] in ("procedure", "troubleshooting_guide") else "manuals"
            file = self.files.folder / d["file"]
            title = re.sub(r"[^\w -]", "", d["title"])
            copy = to / kind / f"{d['doc_number']} {title}{file.suffix}"
            shutil.copy(file, copy)
            if file.suffix == ".pdf" and b"/Font" not in file.read_bytes():  # a scan, with no letters in it
                recognize(copy)


def recognize(scan: Path) -> None:
    """Put a PDF with the text behind the picture in place of a scan, so that a Dossier with little memory can read it."""
    made = scan.with_suffix(".searchable")
    subprocess.run([DOSSIER, "recognize", scan, made], check=True, stdout=subprocess.DEVNULL)
    scan.unlink()
    made.rename(scan.with_suffix(".pdf"))


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("files", type=Path, help="the folder that fakeplant generate wrote, fakeplant/data/ocant")
    p.add_argument("--day", type=date.fromisoformat, default=date.today(), help="the day that Ocant's last day becomes")
    a = p.parse_args()
    ocant = Ocant(Files(a.files.resolve()), a.day)
    ocant.register().write(HERE / "register", RELATIONS)
    with (HERE / "register" / "normal.csv").open("w", newline="") as f:
        out = csv.DictWriter(f, ["tag", "normal", "width"], lineterminator="\n")
        out.writeheader()
        out.writerows(ocant.levels)
    ocant.documents(HERE / "documents")
    said = "\n".join(line for line in ocant.records().iterdump())
    (HERE / "documents" / "records.sql").write_text(
        f"-- Ocant's records, as of {a.day}. sim/kit/records.py makes a database of them\n{said}\n"
    )


if __name__ == "__main__":
    main()
