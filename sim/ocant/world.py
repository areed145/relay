"""Ocant, Fuzer's made-up offshore field, as a world that answers: six platforms, 24 jackets and 177 wells.

``register/`` is Ocant's own (``take.py``), and so is ``register/normal.csv``: what each of its instruments says when all is well.
Most readings are that, a little up and down. What an upset or a command changes follows here from its causes, by the same
simple rules as Fuzer's model of the field has, so that the two can be laid side by side:

- All the gas goes through one inlet separator to three compression trains. Together they have 15 % to spare. What they can't
  take is flared, and the lift gas header loses pressure.
- The three gas wells feed the same header. Without the largest there is too little gas in it.
- A well on gas lift gets less as the header drops, and makes less, by its own curve.
- Some jackets send what they make by way of a neighbor, so a jacket that is shut also shuts in those behind it.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections.abc import Iterator, Sequence
from functools import cached_property
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kit"))
from cameras import Box, Pass, Scene  # noqa: E402
from world import STEP, NotFor, Reading, Refused, World, toward  # noqa: E402


def _rows(name: str) -> list[dict[str, str]]:
    with (HERE / "register" / f"{name}.csv").open(newline="") as f:
        return list(csv.DictReader(f))


REGISTER = {e["element"]: e for e in _rows("elements")}
DETAILS: dict[str, dict[str, Any]] = {}
for _f in _rows("details"):
    DETAILS.setdefault(_f["element"], {})[_f["detail"]] = json.loads(_f["value"])
NORMAL = {r["tag"]: (float(r["normal"]), float(r["width"])) for r in _rows("normal")}


def _of(kind: str) -> list[str]:
    return [n for n, e in REGISTER.items() if e["kind"] == kind]


def _usual(thing: str, what: str) -> float:
    return NORMAL[f"{thing}.{what}"][0]


TRAINS, JACKETS, COMPRESSORS = map(_of, ("train", "jacket", "compressor"))
PARTS = {t: [n for n, e in REGISTER.items() if e["parent"] == t] for t in TRAINS}
SHAFT = {c: t for t in TRAINS for c in [t, *REGISTER[t]["stopped_by"].split(";")]}  # what an order for a train can name
COOLERS = {c: t for t in TRAINS for c in REGISTER[t]["cooled_by"].split(";")}
LIFTED = [w for w in _of("well") if DETAILS[w]["duty"] == "gas lift"]
FLOWING = [w for w in _of("well") if DETAILS[w]["duty"] == "flowing"]
GASSY = [w for w in _of("well") if DETAILS[w]["duty"] == "gas"]
MAKES = {w: float(DETAILS[w]["makes"]) for w in LIFTED + FLOWING}  # bbl/d
BEHIND = {j: REGISTER[j]["kept_open_by"] for j in JACKETS}  # the neighbor whose valve it needs open too
INLET, HEADER, SHORE, EXPORT = "20-V-2001", "LG-HDR-GGCP", "ESCRAVOS", "10-FT-3001"
HEADERS = {h: [w for w in LIFTED if REGISTER[w]["lift_gas_from"] == h] for h in _of("header")}
THROUGH = {  # an oil meter, and the wells whose oil goes through it
    "30-FT-3001": HEADERS["LG-HDR-ST1"],
    "40-FT-3001": HEADERS["LG-HDR-ST2"],
}

SPARE = 1.15  # what the trains, or the gas wells, can give of what the lift needs
SHARE = {"OK-NWP-G1": 0.08, "OK-NWP-G2": 0.23, "OK-NWP-G3": 0.08}  # of the header's gas, from each gas well
FULL_LOAD = _usual(HEADER, "flow") + _usual("20-FT-3001", "flow")  # Mscf/d that the trains compress
SHAKES, HUM = 0.28, _usual(COMPRESSORS[0], "vibration")  # in/s: where a compressor trips its train, and a good bearing
LEVEL, FULL = _usual(INLET, "liquid_level"), 82.1  # %, and where every train trips
BLOCKS, CLEARS = 90, 40  # minutes that a gas well's line takes to fill with hydrates, and to clear with methanol in it
SHUT_IN = {"oil": 650.0, "gas": 2030.0}  # psig at a wellhead that is shut
SLOW = 30  # minutes between two readings of what no alarm needs by the minute
STOPPED = {"vibration": 0.012, "shaft_vibration": 0.12, "axial_position": 0.001, "flow": 0.0, "asv": 100.0, "seal_vent": 0.9}
STILL = {"speed": 0.0, "fuel_flow": 0.0, "power": 0.0, "lube_pressure": 0.0}  # a turbine that stands still
HOT = {"discharge_temperature", "journal_temperature", "thrust_temperature", "lube_temperature", "exhaust_temperature"}
SEA, DECK, STEEL = (34, 74, 92), (112, 108, 100), (150, 154, 160)
LIT, RED, FROSTY, FLAME, ORANGE = (70, 190, 90), (205, 60, 50), (225, 240, 250), (245, 150, 40), (250, 120, 20)
LANDINGS = {f"J{j[4:]}-CAM": j for j in JACKETS if f"J{j[4:]}-CAM" in REGISTER} | {"ST2-CAM": "OKA_ST2"}
# What is read every minute: all that an alarm goes by
QUICK = {"running", "tripped", "vibration", "esdv", "apart", "rate", "of_plan"}


class Ocant(World):
    tags = {r["tag"]: r["unit"] for r in _rows("attributes")}
    orders = {"train.start": "start_train", "train.stop": "stop_train", "jacket.open": "open_jacket"}
    by_hand = {
        "change_bearing": "change_bearing",
        "wash_cooler": "wash_cooler",
        "free_drain": "free_drain",
        "inject_methanol": "inject_methanol",
        "prove_meter": "prove_meter",
    }
    upsets = {
        name: name
        for name in ("bearing_wears", "cooler_fouls", "liquid_carries_over", "hydrates_form", "valve_shuts", "meter_drifts")
    }

    # how it stands ----------------------------------------------------------------------------------------------------
    def begin(self) -> dict[str, Any]:
        return {
            "trains": {t: {"on": True, "why": "", "load": 1.0} for t in TRAINS},
            "bearings": {c: {"worn": 0.0, "wears": 0.0} for c in COMPRESSORS},
            "clean": dict.fromkeys(COOLERS, 1.0),  # how much of a cooler's surface still works
            "fouls": dict.fromkeys(COOLERS, 0.0),
            "header": 1.0,  # its pressure, as a part of what it is when all is well
            "flow": 1.0,
            "inlet": {"level": LEVEL, "rises": 0.0},
            "shut": [],  # the jackets whose own valve closed
            "on": dict.fromkeys(JACKETS, 1.0),  # how far each jacket's wells flow
            "ice": {w: {"grows": False, "blocked": 0.0, "methanol": False} for w in GASSY},
            "meter": {"off": 0.0, "drifts": 0.0},
        }

    # what follows from what ---------------------------------------------------------------------------------------------
    def _takes(self, train: str) -> float:
        """What a train can take, of its full load: less, the warmer the gas is that its coolers leave."""
        if not self.state["trains"][train]["on"]:
            return 0.0
        dirtiest = min(self.state["clean"][c] for c, t in COOLERS.items() if t == train)
        return 1 - 0.25 * (1 - dirtiest)

    def _supply(self) -> float:
        """The compressed gas there is, of what the field wants."""
        trains = SPARE * sum(map(self._takes, TRAINS)) / len(TRAINS)
        wells = SPARE * (1 - sum(SHARE[w] * self.state["ice"][w]["blocked"] for w in GASSY))
        return min(1.0, trains, wells)

    def _open(self, jacket: str) -> bool:
        while jacket:
            if jacket in self.state["shut"]:
                return False
            jacket = BEHIND[jacket]
        return True

    def _flows(self, well: str) -> float:
        """How far its jacket lets a well flow. One on the new wells platform has no such valve."""
        return float(self.state["on"].get(REGISTER[well]["parent"], 1.0))

    def _lift(self, well: str) -> float:
        """The lift gas that it gets, of what is usual."""
        return float(self.state["header"] ** 2 * self._flows(well))

    def _oil(self, well: str) -> float:
        """What it makes, bbl/d. Without lift gas a well still makes half, and the gas helps less and less."""
        if well not in LIFT_SET:
            return MAKES[well] * self._flows(well)
        knee, usual = DETAILS[well]["lift_knee"], _usual(well, "glir")

        def curve(gas: float) -> float:
            return 0.55 + 0.45 * (1 - math.exp(-gas / knee))

        return MAKES[well] * self._flows(well) * curve(usual * self._lift(well)) / curve(usual)

    # a minute -----------------------------------------------------------------------------------------------------------
    def step(self) -> None:
        s = self.state
        self._compression()
        for ice in s["ice"].values():
            if ice["grows"]:
                ice["blocked"] = min(1.0, ice["blocked"] + 1 / BLOCKS)
            elif ice["methanol"]:
                ice["blocked"] = max(0.0, ice["blocked"] - 1 / CLEARS)
                ice["methanol"] = ice["blocked"] > 0
        supply = self._supply()
        s["header"] = toward(s["header"], supply**1.5, 20)
        s["flow"] = toward(s["flow"], supply**0.8, 10)
        for j in JACKETS:
            s["on"][j] = toward(s["on"][j], float(self._open(j)), 8)
        s["meter"]["off"] = min(6.0, s["meter"]["off"] + s["meter"]["drifts"])

    def _compression(self) -> None:
        s, inlet = self.state, self.state["inlet"]
        inlet["level"] = min(100.0, inlet["level"] + inlet["rises"]) if inlet["rises"] else toward(inlet["level"], LEVEL, 10)
        for compressor, b in s["bearings"].items():
            train = s["trains"][SHAFT[compressor]]
            if train["on"]:
                b["worn"] = min(1.1, b["worn"] + b["wears"])
                if self._shakes(compressor) >= SHAKES:
                    train |= {"on": False, "why": "vibration"}
        for cooler, by in s["fouls"].items():
            s["clean"][cooler] = max(0.3, s["clean"][cooler] - by)
        for t in s["trains"].values():
            if t["on"] and inlet["level"] >= FULL:
                t |= {"on": False, "why": "liquid"}
            t["load"] = toward(t["load"], float(t["on"]), 3)

    def _shakes(self, compressor: str) -> float:
        """A bearing that wears shakes more and more, and faster and faster."""
        return float(HUM * (SHAKES / HUM) ** self.state["bearings"][compressor]["worn"])

    # what the instruments say ----------------------------------------------------------------------------------------------
    def _usually(self, tag: str) -> float:
        level, width = NORMAL[tag]
        return level + self.noise(tag, width)

    @cached_property
    def _turns(self) -> list[list[str]]:
        """Which instruments are read in each of SLOW minutes. The slow ones take turns, or a thousand would be read at once."""
        late = {f"{c}.outlet_temperature" for c in COOLERS} | {f"{HEADER}.{x}" for x in ("pressure", "flow")}
        late |= {f"{INLET}.liquid_level", "25-FT-4003.flow", f"{EXPORT}.flow", f"{SHORE}.flow"}
        late |= {f"{p}.discharge_pressure" for p in _of("pump")} | {f"{w}.whp" for w in GASSY}
        quick = [t for t in self.tags if t in late or t.rpartition(".")[2] in QUICK]
        rest = [t for t in self.tags if t not in quick]
        return [quick + rest[n::SLOW] for n in range(SLOW)]

    def readings(self) -> dict[str, Reading]:
        return self._say(list(self.tags))

    def until(self, at: float) -> Iterator[tuple[float, dict[str, Reading]]]:
        """As the kit's, but with only what was read in that minute."""
        while self.at + STEP <= at:
            self.at += STEP
            self.step()
            yield self.at, self._say(self._turns[int(self.at // STEP) % SLOW])

    def _say(self, tags: list[str]) -> dict[str, Reading]:
        field = self._field()
        out: dict[str, Reading] = {}
        for tag in tags:
            thing, _, what = tag.rpartition(".")
            value = field[tag] if tag in field else self._of_a_thing(tag, thing, what)
            out[tag] = value if isinstance(value, bool) else round(value, 4 if abs(value) < 1 else 2)
        return out

    def _field(self) -> dict[str, Reading]:
        """What is read of the field as a whole."""
        s = self.state
        made = {w: self._oil(w) for w in MAKES}
        oil, usual = sum(made.values()), sum(MAKES.values())
        share, plan = oil / usual, round(0.97 * _usual(EXPORT, "flow"), -1)
        ashore = _usual(EXPORT, "flow") * share * (1 + self.noise("ashore", 0.002))
        off = s["meter"]["off"] + self.noise("meter", 0.15)
        supply = self._supply()
        out: dict[str, Reading] = {
            "OCANT-OIL.rate": round(ashore),
            "OCANT-OIL.plan": plan,
            "OCANT-OIL.of_plan": 100 * ashore / plan,
        }
        out |= {f"{SHORE}.flow": round(ashore), f"{EXPORT}.flow": round(ashore * (1 + off / 100)), f"{EXPORT}.apart": off}
        out[f"{INLET}.liquid_level"] = s["inlet"]["level"] + self.noise("inlet", 1.5)
        for meter, wells in THROUGH.items():
            part = sum(made[w] for w in wells) / sum(MAKES[w] for w in wells)
            out[f"{meter}.flow"] = self._usually(f"{meter}.flow") * part
        for h in HEADERS:
            out[f"{h}.pressure"] = self._usually(f"{h}.pressure") * s["header"]
            out[f"{h}.flow"] = self._usually(f"{h}.flow") * s["flow"]
        out["20-FT-3001.flow"] = self._usually("20-FT-3001.flow") * max(0.0, 1 - 2.2 * (1 - supply))
        out["25-FT-4003.flow"] = self._usually("25-FT-4003.flow") + 0.6 * FULL_LOAD * (1 - self._taken())
        for p in _of("pump"):
            if _usual(p, "flow"):
                out[f"{p}.flow"] = self._usually(f"{p}.flow") * share
        for t, x in s["trains"].items():
            out |= {f"{t}.running": x["on"], f"{t}.tripped": not x["on"] and x["why"] != "stopped"}
        return out

    def _taken(self) -> float:
        """How much of the gas that comes the trains take."""
        return min(1.0, SPARE * sum(map(self._takes, TRAINS)) / len(TRAINS))

    def _of_a_thing(self, tag: str, thing: str, what: str) -> float:
        e, usual = REGISTER[thing], self._usually(tag)
        if e["kind"] == "well":
            return self._well_says(thing, what, usual)
        if e["kind"] == "jacket":
            if what == "esdv":
                return 100.0 if self._open(thing) else 0.0
            on = self.state["on"][thing]
            return usual * on * self.state["header"] ** 2 if what == "gas_lift_supply" else usual * (1 + 1.5 * (1 - on))
        if e["parent"] in self.state["trains"]:
            return self._train_says(e["parent"], thing, e["kind"], what, usual)
        return usual

    def _well_says(self, well: str, what: str, usual: float) -> float:
        on, air = self._flows(well), self._usually("20-TT-3004.ambient")
        if what == "glir":
            return usual * self._lift(well)
        if what == "casp":
            return usual * self.state["header"] * (0.6 + 0.4 * on)
        if well in GASSY and what != "choke":
            blocked = self.state["ice"][well]["blocked"]
            return {
                "qgas": usual * (1 - 0.95 * blocked),
                "whp": usual + (SHUT_IN["gas"] - usual) * blocked,
                "wht": usual + (air - 15 - usual) * blocked,
            }[what]
        if what == "whp":
            return usual + (SHUT_IN["oil"] - usual) * (1 - on)
        return air + (usual - air) * on if what == "wht" else usual

    def _train_says(self, train: str, thing: str, kind: str, what: str, usual: float) -> float:
        load, air = self.state["trains"][train]["load"], self._usually("20-TT-3004.ambient")
        if kind == "compressor":
            worn = self._shakes(thing) / HUM
            if what in ("vibration", "shaft_vibration"):
                usual *= worn
            elif what in ("journal_temperature", "thrust_temperature"):
                usual += 12 * (worn - 1)
            elif what == "flow":
                usual *= self._takes(train) or 1.0
        elif kind == "cooler":
            sea = air + 2
            left = (usual - sea) / 140  # of the heat that a clean one leaves in the gas
            foul = 1 - self.state["clean"][thing]
            usual = sea + 140 * min(1.0, left + 0.55 * foul)
        if what in HOT or what.startswith("exhaust") or kind == "cooler":
            return air + (usual - air) * load
        still = (STOPPED | STILL).get(what)
        return usual if still is None else still + (usual - still) * load

    # what the cameras see -------------------------------------------------------------------------------------------------
    def scenes(self, at: float, passed: Sequence[Pass] = ()) -> dict[str, Scene]:
        """The compression deck, the gas wells' lines, and the landings of a satellite and four jackets. Nothing in them moves by
        itself, so a picture is another one only when something has changed."""
        hour = (at / 3600 + 1) % 24  # as it is there
        sky = (150, 176, 190) if 8 <= hour < 18 else (92, 78, 88) if 6 <= hour < 19 else (16, 20, 30)
        inside: dict[str, int] = {}
        for when, place, came in passed:
            while when <= at and place:  # whoever is at a part of something is at all of it
                inside[place] = inside.get(place, 0) + (1 if came else -1)
                place = REGISTER[place]["parent"]
        there = {place for place, n in inside.items() if n > 0}
        out = {c: self._landing_seen(on, on in there) for c, on in LANDINGS.items()}
        out |= {"GGCP-CAM": self._deck_seen("OK_GGCP" in there), "NWP-CAM": self._lines_seen("OKA_NWP" in there)}
        return {c: Scene(sky, boxes) for c, boxes in out.items()}

    @staticmethod
    def _person(x: float, y: float) -> tuple[Box, ...]:
        return Box(ORANGE, x, y + 6, 10, 20), Box((240, 240, 240), x + 1, y, 8, 6)

    def _deck_seen(self, visited: bool) -> tuple[Box, ...]:
        """The three trains, each with the smoke of its turbine while it runs, and the flare boom: its flame is the larger, the
        more of the gas the trains can't take."""
        boxes = [Box(SEA, 0, 100, 320, 80), Box(DECK, 0, 124, 226, 40), Box(STEEL, 222, 92, 70, 5), Box(STEEL, 222, 92, 5, 40)]
        for i, t in enumerate(TRAINS):
            x = 14 + 68 * i
            boxes += [Box((170, 120, 70), x, 92, 54, 32), Box(STEEL, x + 8, 62, 10, 30)]
            if self.state["trains"][t]["load"] > 0.5:
                boxes += [Box((196, 196, 200), x + 6, 44, 16, 16), Box((176, 176, 182), x + 14, 28, 20, 14)]
        left = math.ceil(4 * (1 - self._taken()))  # quarters of the gas
        high = 10 + 14 * left
        boxes += [
            Box(FLAME, 284 - 3 * left, 92 - high, 8 + 6 * left, high),
            Box((255, 225, 120), 286 - left, 90 - high / 2, 4 + 2 * left, high / 2),
        ]
        return (*boxes, *(self._person(206, 100) if visited else ()))

    def _lines_seen(self, visited: bool) -> tuple[Box, ...]:
        """The line of each of the three gas wells, white with ice as far as hydrates have grown in it."""
        boxes = [Box(SEA, 0, 110, 320, 70), Box(DECK, 0, 150, 320, 14)]
        for i, w in enumerate(GASSY):
            y, ice = 52 + 34 * i, math.ceil(4 * self.state["ice"][w]["blocked"]) * 50
            boxes += [Box(STEEL, 20, y - 14, 10, 34), Box(STEEL, 12, y - 6, 26, 6), Box(STEEL, 30, y, 250, 9)]
            boxes.append(Box(FROSTY, 50, y - 3, ice, 15))
        return (*boxes, *(self._person(296, 124) if visited else ()))

    def _landing_seen(self, on: str, visited: bool) -> tuple[Box, ...]:
        """A small platform from the water, with a boat beside it while somebody is there. A jacket has a lamp on its shutdown
        valve, green while it is open and red while it is shut."""
        boxes = [Box(SEA, 0, 120, 320, 60), *(Box(STEEL, x, 84, 7, 62) for x in (70, 120, 170)), Box(DECK, 56, 74, 136, 12)]
        boxes += [Box(STEEL, 70 + 24 * i, 50, 7, 24) for i in range(4)]
        if on in JACKETS:
            boxes += [Box(STEEL, 166, 56, 20, 18), Box(LIT if self._open(on) else RED, 170, 42, 12, 12)]
        if visited:
            boxes += [Box((220, 220, 225), 206, 130, 80, 16), Box((60, 110, 170), 236, 112, 26, 18), *self._person(214, 104)]
        return tuple(boxes)

    def well(self) -> bool:
        s = self.state
        trains = all(t["on"] for t in s["trains"].values()) and not any(b["worn"] for b in s["bearings"].values())
        coolers = all(c == 1.0 for c in s["clean"].values()) and not any(s["fouls"].values())
        lines = not s["shut"] and not any(i["grows"] or i["blocked"] for i in s["ice"].values())
        steady = not s["inlet"]["rises"] and s["inlet"]["level"] < LEVEL + 10 and not s["meter"]["drifts"]
        return trains and coolers and lines and steady and s["header"] > 0.97 and min(s["on"].values()) > 0.95

    # what the control system can be told ----------------------------------------------------------------------------------
    def _here(self, among: dict[str, Any], thing: str, what: str) -> Any:
        if thing not in among:
            raise NotFor(f"{thing} has no {what}")
        return among[thing]

    def start_train(self, thing: str) -> dict[str, Reading]:
        """Start the train that a thing is, or is a compressor of: they turn on one shaft."""
        name = self._here(SHAFT, thing, "train to start")
        if self.state["inlet"]["level"] >= 72.1 or self.state["inlet"]["rises"]:
            raise Refused(f"there is liquid at {name}'s inlet")
        for c in (c for c in COMPRESSORS if SHAFT[c] == name):
            if self._shakes(c) > 1.6 * HUM:
                raise Refused(f"{c}'s bearing is worn")
        self.state["trains"][name] |= {"on": True, "why": ""}
        return {f"{name}.running": True, f"{name}.tripped": False}

    def stop_train(self, thing: str) -> dict[str, Reading]:
        name = self._here(SHAFT, thing, "train to stop")
        if self.state["trains"][name]["on"]:
            self.state["trains"][name] |= {"on": False, "why": "stopped"}
        return {f"{name}.running": False}

    def open_jacket(self, thing: str) -> dict[str, Reading]:
        self._here(self.state["on"], thing, "shutdown valve")
        if (behind := BEHIND[thing]) and not self._open(behind):
            raise Refused(f"{thing} sends what it makes through {behind}, which is shut")
        self.state["shut"] = [j for j in self.state["shut"] if j != thing]
        return {f"{thing}.esdv": 100.0}

    # what someone on board can do ------------------------------------------------------------------------------------------
    def change_bearing(self, thing: str) -> None:
        bearing = self._here(self.state["bearings"], thing, "bearing")
        if self.state["trains"][SHAFT[thing]]["on"]:
            raise Refused(f"{thing} is running")
        bearing |= {"worn": 0.0, "wears": 0.0}

    def wash_cooler(self, thing: str) -> None:
        self._here(self.state["clean"], thing, "cooler to wash")
        self.state["clean"][thing], self.state["fouls"][thing] = 1.0, 0.0

    def free_drain(self, thing: str) -> None:
        if thing != INLET:
            raise Refused(f"{thing} has no drain to free")
        self.state["inlet"] |= {"rises": 0.0, "level": LEVEL + 5}  # it empties within a minute or two

    def inject_methanol(self, thing: str) -> None:
        self._here(self.state["ice"], thing, "line to put methanol into")
        self.state["ice"][thing] |= {"grows": False, "methanol": True}

    def prove_meter(self, thing: str) -> None:
        if thing != EXPORT:
            raise Refused(f"{thing} isn't the platform's oil meter")
        self.state["meter"] |= {"off": 0.0, "drifts": 0.0}

    # what goes wrong --------------------------------------------------------------------------------------------------------
    def bearing_wears(self, thing: str, hours: float) -> None:
        """A compressor shakes more and more, and trips its train when so many hours have gone by if nobody stops it."""
        self.state["bearings"][thing]["wears"] = 1 / (60 * hours)

    def cooler_fouls(self, thing: str, hours: float) -> None:
        self.state["fouls"][thing] = 0.7 / (60 * hours)

    def liquid_carries_over(self, thing: str, per_minute: float) -> None:
        """The inlet separator's drain sticks, and it fills until every train trips."""
        self.state["inlet"]["rises"] = float(per_minute)

    def hydrates_form(self, thing: str) -> None:
        """Ice of gas and water grows in a gas well's line until hardly anything gets through."""
        self.state["ice"][thing]["grows"] = True

    def valve_shuts(self, thing: str) -> None:
        """A jacket's shutdown valve closes for no good reason, and everything behind it stops."""
        self.state["shut"].append(thing)

    def meter_drifts(self, thing: str, per_hour: float) -> None:
        """The platform's oil meter reads more and more, and not a drop is lost on the way to shore."""
        self.state["meter"]["drifts"] = per_hour / 60


LIFT_SET = frozenset(LIFTED)
SITE = Ocant
