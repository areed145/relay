"""An offshore oil field: small wellhead platforms, two satellites, a production platform and a gas platform joined by a bridge, a
flare on its own, and two lines to shore.

``register/`` says what there is and what hangs on what; ``grow.py`` writes one of any size. Oil, water and gas come up the
wells, by way of a satellite, to the production platform, where pumps send the oil to shore. All the gas goes to three
compressor trains of three stages, each with a cooler after it that runs on sea water. Most of what they make goes back down the
wells to lift the oil, and the rest to the buyer. The lift gas and the buyer draw on one header, and nobody puts either first:
when a train stops, there is too little for both, each lift gas well gets less, and what the trains can't take is flared.

A well on gas lift makes what its own well tests say it makes at that much lift gas, so the field follows from its register.
A gas well's line is as cold as the sea, and stays open only while methanol goes into it.
"""

from __future__ import annotations

import csv
import json
import math
import sys
import zlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kit"))
from world import STEP, Reading, Refused, World, toward  # noqa: E402


def _rows(name: str) -> list[dict[str, str]]:
    with (HERE / "register" / f"{name}.csv").open(newline="") as f:
        return list(csv.DictReader(f))


REGISTER = {e["element"]: e for e in _rows("elements")}
DETAILS: dict[str, dict[str, Any]] = {}
for _f in _rows("details"):
    DETAILS.setdefault(_f["element"], {})[_f["detail"]] = json.loads(_f["value"])


def _of(kind: str) -> list[str]:
    return [n for n, e in REGISTER.items() if e["kind"] == kind]


def _between(name: str, what: str, low: float, high: float) -> float:
    """A number that is this thing's own and never changes."""
    return low + (high - low) * (zlib.crc32(f"{what}/{name}".encode()) % 1000) / 999


SATELLITES, PLATFORMS, TRAINS = map(_of, ("satellite", "wellhead_platform", "train"))
WELLS: dict[str, list[str]] = {
    d: [w for w in _of("well") if DETAILS[w]["duty"] == d] for d in ("gas lift", "flowing", "gas", "injection")
}
OILY = WELLS["gas lift"] + WELLS["flowing"]
PUMPS = [p for p in _of("pump") if "head_curve" in DETAILS.get(p, {})]
DOSERS = [e["dosed_by"] for e in REGISTER.values() if e["dosed_by"]]
STAGES = {t: [s for s in _of("stage") if REGISTER[s]["parent"] == t] for t in TRAINS}


def _way(platform: str) -> list[str]:
    """The satellites that a wellhead platform's oil or gas goes through."""
    out, at = [], platform
    while at := REGISTER[at]["flows_to"]:
        out += [at] if at in SATELLITES else []
    return out


BY_WAY_OF = {p: _way(p) for p in PLATFORMS}

# the wells --------------------------------------------------------------------------------------------------------------
RATIO = {w: _between(w, "ratio", 0.5, 0.8) for w in WELLS["flowing"]}  # Mcf of gas with each barrel of oil
CUT = {w: _between(w, "cut", 0.2, 0.5) for w in WELLS["flowing"]}  # the part that is water
FLOWS = {w: _between(w, "oil", 450, 850) for w in WELLS["flowing"]}  # bbl/d
GAS = {w: _between(w, "gas", 2000, 2900) for w in WELLS["gas"]}  # Mcf/d
TAKES = {w: _between(w, "takes", 3500, 6000) for w in WELLS["injection"]}  # bbl/d
SET = {w: 0.8 * DETAILS[w]["well_tests"][2][1] for w in WELLS["gas lift"]}  # the lift gas it is given, Mcf/d


def _oil(well: str, lift: float) -> float:
    """What a well on gas lift makes with this much, bbl/d: the curve through its last three tests."""
    points = [(t[1], t[2]) for t in DETAILS[well]["well_tests"][-3:]]
    out = 0.0
    for i, (x, y) in enumerate(points):
        for j, (other, _) in enumerate(points):
            y *= (lift - other) / (x - other) if i != j else 1.0
        out += y
    return max(0.0, out)


def _with(well: str, column: int) -> float:
    """Its water (3) or gas (4) with each barrel of oil."""
    test = DETAILS[well]["well_tests"][2]
    return float(test[column] / test[2])


CAN = {w: _oil(w, SET[w]) for w in SET} | FLOWS  # bbl/d, when all is well
FORMED = sum(CAN[w] * _with(w, 4) for w in SET) + sum(FLOWS[w] * RATIO[w] for w in FLOWS) + sum(GAS.values())  # Mcf/d, new gas
MOST_GAS = FORMED + sum(SET.values())  # and with the lift gas that comes back

# the gas platform ---------------------------------------------------------------------------------------------------------
SPARE = 1.06  # what the trains take together, of what comes
FUEL = 0.03  # of what they take
ATM, RANKINE = 14.7, 459.67
SUCTION, HEADER, SHORT = (
    100.0,
    1500.0,
    500.0,
)  # psi before the trains and in the header, and how much of that goes if all the gas does
RATIO_EACH = ((HEADER + ATM) / (SUCTION + ATM)) ** (1 / 3)
IDEAL = (1.27 - 1) / 1.27
EFFICIENT = {s: _between(s, "efficient", 0.75, 0.79) for t in TRAINS for s in STAGES[t]}
COOLS = 1.7  # a clean cooler: how much of the way to the sea's temperature it takes the gas, as an exponent
INLET = 88.0  # °F at the first stage
WARM = 95.0  # °F, what a stage takes its full rate at
RPM = 9800.0
HUM, SHAKES = 0.14, 0.6  # in/s: a good bearing, and where the train trips
LEVEL, FULL = 40.0, 90.0  # % in the inlet separator, and where every train trips

# the lines ------------------------------------------------------------------------------------------------------------------
DOSE = 45.0  # gal/d of methanol
UNDOSED = 25  # minutes that a line stays clear without it
BLOCKS, CLEARS = 90, 45  # minutes that it takes to block, and to clear again
TO_SHORE, AT_SHORE = 940.0, 1340.0  # psi in the oil line and the gas line
SLOW = 10  # minutes between two readings of what no alarm needs by the minute


class Matagorda(World):
    tags = {f"{r['element']}.{r['attribute']}": r["unit"] for r in _rows("attributes")}
    orders = {"train.start": "start_train", "train.stop": "stop_train", "platform.open": "open_satellite"}
    by_hand = {
        "change_bearing": "change_bearing",
        "wash_cooler": "wash_cooler",
        "free_drain": "free_drain",
        "fix_doser": "fix_doser",
        "prove_meter": "prove_meter",
    }
    upsets = {
        name: name
        for name in ("bearing_wears", "cooler_fouls", "liquid_carries_over", "doser_stops", "valves_shut", "meter_drifts")
    }

    # how it stands ----------------------------------------------------------------------------------------------------
    def begin(self) -> dict[str, Any]:
        coolers = {f"{s}C": 1.0 for t in TRAINS for s in STAGES[t]}
        return {
            "lift": dict(SET),  # Mcf/d that goes down each well
            "oil": dict(CAN),
            "gas": dict(GAS),
            "trains": {t: {"on": True, "why": "", "rpm": RPM, "worn": 0.0, "wears": 0.0} for t in TRAINS},
            "clean": coolers,  # how much of a cooler's surface still works
            "fouls": dict.fromkeys(coolers, 0.0),
            "header": HEADER,
            "inlet": {"level": LEVEL, "rises": 0.0},
            "open": dict.fromkeys(SATELLITES, True),
            "dosers": {d: {"on": True, "off_for": 0, "blocked": 0.0} for d in DOSERS},
            "meter": {"off": 0.0, "drifts": 0.0},
            "sea": {"temp": 63.0, "air": 62.0, "wind": 12.0},
        }

    # what follows from what ---------------------------------------------------------------------------------------------
    def _formed(self) -> float:
        """The gas that comes to the gas platform, Mcf/d."""
        s = self.state
        out = sum(s["oil"][w] * _with(w, 4) + s["lift"][w] for w in SET) + sum(s["oil"][w] * RATIO[w] for w in FLOWS)
        return float(out + sum(s["gas"].values()))

    def _stage(self, train: str) -> list[dict[str, float]]:
        """The pressures and temperatures along a train that runs: each stage's, and its cooler's outlet."""
        out, p, t = [], SUCTION + ATM, INLET + RANKINE
        ratio = ((self.state["header"] + ATM) / p) ** (1 / 3)
        sea = self.state["sea"]["temp"] + RANKINE
        for stage in STAGES[train]:
            hot = t * ratio ** (IDEAL / EFFICIENT[stage])
            cooled = sea + (hot - sea) * math.exp(-COOLS * self.state["clean"][f"{stage}C"])
            out.append({"p1": p - ATM, "p2": p * ratio - ATM, "t1": t - RANKINE, "t2": hot - RANKINE, "out": cooled - RANKINE})
            p, t = p * ratio, cooled
        return out

    def _takes(self, train: str) -> float:
        """What a train can take, Mcf/d: less, the warmer the gas at its second and third stage."""
        if not self.state["trains"][train]["on"]:
            return 0.0
        warmest = max(x["out"] for x in self._stage(train)[:-1])
        return SPARE * MOST_GAS / len(TRAINS) * min(1.0, (WARM + RANKINE) / (max(warmest, WARM) + RANKINE))

    def _gas(self) -> dict[str, float]:
        """Where the gas goes, Mcf/d."""
        comes, can = self._formed(), sum(map(self._takes, TRAINS))
        handled = min(comes, can)
        fuel, lift = FUEL * handled, sum(self.state["lift"].values()) if handled else 0.0
        return {"comes": comes, "can": can, "handled": handled, "fuel": fuel, "lift": lift} | {
            "exported": max(0.0, handled - fuel - lift),
            "flared": comes - handled,
        }

    # a minute -----------------------------------------------------------------------------------------------------------
    def step(self) -> None:
        s = self.state
        s["sea"]["air"] = 62 + self.daily(6, peak=21)
        s["sea"]["wind"] = max(0.0, 12 + self.daily(4, peak=22) + self.noise("wind", 2))
        self._platform()
        self._lines()
        g = self._gas()
        short = max(
            0.0, 1 - g["can"] / MOST_GAS
        )  # what comes when all is well, so that a train that is down shows until it is back
        s["header"] = toward(s["header"], HEADER - SHORT * short, 6)
        share = min(1.0, g["can"] / MOST_GAS)
        for w, full in SET.items():
            shut = not self._open(REGISTER[w]["parent"])
            s["lift"][w] = toward(s["lift"][w], 0.0 if shut else full * share, 8)
            s["oil"][w] = toward(s["oil"][w], 0.0 if shut else _oil(w, s["lift"][w]), 15)
        for w, full in FLOWS.items():
            s["oil"][w] = toward(s["oil"][w], full if self._open(REGISTER[w]["parent"]) else 0.0, 8)
        s["meter"]["off"] = min(6.0, s["meter"]["off"] + s["meter"]["drifts"])

    def _open(self, platform: str) -> bool:
        return all(self.state["open"][x] for x in BY_WAY_OF[platform])

    def _platform(self) -> None:
        s, inlet = self.state, self.state["inlet"]
        inlet["level"] = min(100.0, inlet["level"] + inlet["rises"]) if inlet["rises"] else toward(inlet["level"], LEVEL, 10)
        for train, t in s["trains"].items():
            t["worn"] = min(1.0, t["worn"] + t["wears"]) if t["on"] else t["worn"]
            if t["on"] and self._shakes(train) >= SHAKES:
                t |= {"on": False, "why": "vibration"}
            if t["on"] and inlet["level"] >= FULL:
                t |= {"on": False, "why": "liquid"}
            t["rpm"] = toward(t["rpm"], RPM if t["on"] else 0.0, 2)
        for cooler, by in s["fouls"].items():
            s["clean"][cooler] = max(0.3, s["clean"][cooler] - by)

    def _shakes(self, train: str) -> float:
        """A bearing that wears shakes more and more, and faster and faster."""
        return float(HUM * math.exp(1.7 * self.state["trains"][train]["worn"]))

    def _lines(self) -> None:
        for doser, d in self.state["dosers"].items():
            d["off_for"] = 0 if d["on"] else d["off_for"] + 1
            if d["off_for"] > UNDOSED:
                d["blocked"] = min(1.0, d["blocked"] + 1 / BLOCKS)
            elif d["on"]:
                d["blocked"] = max(0.0, d["blocked"] - 1 / CLEARS)
            for w in (w for w in GAS if REGISTER[w]["parent"] == REGISTER[doser]["parent"]):
                self.state["gas"][w] = GAS[w] * (1 - d["blocked"])

    # what the instruments say ----------------------------------------------------------------------------------------------
    def _now(self) -> dict[str, Reading]:
        """What is read every minute: all that an alarm goes by."""
        s, g, out = self.state, self._gas(), dict[str, Reading]()
        oil, plan = sum(s["oil"].values()), round(0.97 * sum(CAN.values()), -1)
        out |= {"OIL.rate": round(oil), "OIL.plan": plan, "OIL.of_plan": round(100 * oil / plan, 1)}
        out["MBG.header_p"] = round(s["header"] + self.noise("header", 5), 1)
        out |= {f"MBG.{k}": round(g[k]) for k in ("handled", "exported", "lift", "fuel")}
        out["MBF.flow"] = round(g["flared"])
        out["MBG-V.level"] = round(s["inlet"]["level"] + self.noise("inlet", 1.5), 1)
        off = s["meter"]["off"] + self.noise("meter", 0.15)
        ashore = oil * (1 + self.noise("ashore", 0.001))
        out |= {"SHORE-OM.flow": round(ashore), "MBP-OM.flow": round(ashore * (1 + off / 100)), "MBP-OM.apart": round(off, 2)}
        for name, t in s["trains"].items():
            out |= {f"{name}.running": t["on"], f"{name}.tripped": not t["on"] and t["why"] != "stopped"}
            out[f"{name}.speed"] = max(0.0, round(t["rpm"] + (self.noise(f"{name}.speed", 20) if t["on"] else 0.0)))
            out[f"{name}.vibration"] = round(self._shakes(name) + self.noise(f"{name}.vibration", 0.01), 3) if t["on"] else 0.0
        for train in TRAINS:
            for stage, x in zip(STAGES[train], self._train(train), strict=True):
                out[f"{stage}C.outlet_t"] = round(x["out"] + self.noise(f"{stage}C", 0.8), 1)
        for name, is_open in s["open"].items():
            out[f"{name}.open"] = is_open
        for name in PLATFORMS:
            out[f"{name}.open"] = self._open(name)
        for name, d in s["dosers"].items():
            out |= {f"{name}.running": d["on"], f"{name}.rate": round(DOSE + self.noise(name, 1), 1) if d["on"] else 0.0}
        return out

    def _train(self, train: str) -> list[dict[str, float]]:
        """As ``_stage``; along one that stands still the pressure is the same everywhere, and it is as warm as the air."""
        if self.state["trains"][train]["on"]:
            return self._stage(train)
        air = self.state["sea"]["air"]
        return [{"p1": 260.0, "p2": 260.0, "t1": air, "t2": air, "out": air} for _ in STAGES[train]]

    def _slowly(self) -> dict[str, Reading]:
        """What no alarm needs by the minute."""
        s, g, out = self.state, self._gas(), dict[str, Reading]()

        def say(tag: str, value: float, width: float, digits: int = 1) -> None:
            out[tag] = max(0.0, round(value + self.noise(tag, width), digits))

        def rate(tag: str, value: float, digits: int = 1) -> None:
            out[tag] = round(value * (1 + self.noise(tag, 0.01)), digits)

        say("WX.wind", s["sea"]["wind"], 1)
        say("WX.waves", s["sea"]["wind"] / 5, 0.3)
        say("WX.sea", s["sea"]["temp"], 0.2)
        say("WX.air", s["sea"]["air"], 0.3)
        out["MBP.aboard"] = 38
        rate("SHORE-GM.flow", g["exported"], 0)
        say("XO.pressure", TO_SHORE, 4)
        say("XG.pressure", AT_SHORE, 5)
        say("MBG-V.demister_dp", 2.0 + 0.2 * max(0.0, s["inlet"]["level"] - 70), 0.1, 2)
        say("MBG-DH.wet", 3.6, 0.2, 2)
        say("MBG-DH.temp", 385, 2)
        self._oil_out(out, say, rate)
        for train in TRAINS:
            takes = g["handled"] * self._takes(train) / g["can"] if g["can"] else 0.0
            rate(f"{train}.flow", takes, 0)
            out[f"{train}.recycle"] = 0.0 if s["trains"][train]["on"] else 100.0
            for stage, x in zip(STAGES[train], self._train(train), strict=True):
                say(f"{stage}.suction_p", x["p1"], 0.004 * x["p1"])
                say(f"{stage}.discharge_p", x["p2"], 0.004 * x["p2"])
                say(f"{stage}.suction_t", x["t1"], 0.8)
                say(f"{stage}.discharge_t", x["t2"], 1)
                out[f"{stage}C.inlet_t"], out[f"{stage}C.flow"] = out[f"{stage}.discharge_t"], out[f"{train}.flow"]
        for name in SATELLITES:
            say(f"{name}.pressure", 190.0 if s["open"][name] else 900.0, 4)
            say(f"{REGISTER[name]['flows_to']}.pressure", 170.0, 3)
        return out | self._far_out()

    def _oil_out(self, out: dict[str, Reading], say: Any, rate: Any) -> None:
        s = self.state
        oil = sum(s["oil"].values())
        say("MBP-V.level", 50, 2)
        rate("MBP-V.oil", oil, 0)
        rate("MBP-V.water", sum(q * self._water(w) for w, q in s["oil"].items()), 0)
        run = max(1, math.ceil(oil * 42 / 1440 / 700))
        each = oil * 42 / 1440 / run
        for i, name in enumerate(PUMPS):
            on = i < run and i < len(PUMPS)
            out[f"{name}.running"] = on
            rate(f"{name}.flow", each if on else 0.0)
            say(f"{name}.suction_p", 60, 0.6)
            say(f"{name}.discharge_p", 60 + _head(each) * DETAILS[name]["specific_gravity"] / 2.31 if on else 60.0, 4)
        out["MBP-WI.running"] = True
        rate("MBP-WI.flow", sum(TAKES.values()), 0)
        say("MBP-WI.discharge_p", 2150, 10)

    def _far_out(self) -> dict[str, Reading]:
        """The wells, and the lines from their platforms."""
        s, out = self.state, dict[str, Reading]()

        def say(tag: str, value: float, share: float = 0.01) -> None:
            out[tag] = round(value * (1 + self.noise(tag, share)), 1)

        for w, oil in s["oil"].items():
            shut = not self._open(REGISTER[w]["parent"])
            say(f"{w}.oil", oil)
            say(f"{w}.water", oil * self._water(w), 0.02)
            say(f"{w}.gas", oil * (_with(w, 4) if w in SET else RATIO[w]), 0.02)
            say(
                f"{w}.tubing_p",
                1150 if shut else _between(w, "tubing", 230, 330) if w in SET else _between(w, "tubing", 380, 620),
            )
            say(f"{w}.wht", 70 if shut else 128)
            if w in SET:
                say(f"{w}.lift", s["lift"][w])
                say(f"{w}.casing_p", 0.88 * s["header"], 0.004)
        for w, gas in s["gas"].items():
            say(f"{w}.gas", gas)
            blocked = 1 - gas / GAS[w]
            say(f"{w}.tubing_p", _between(w, "tubing", 1250, 1500) + 700 * blocked)
            say(f"{w}.wht", 96 - 30 * blocked)
        for w, water in TAKES.items():
            say(f"{w}.rate", water)
            say(f"{w}.tubing_p", _between(w, "tubing", 1700, 2000), 0.004)
        for name in PLATFORMS:
            line = f"FL-{name.removeprefix('WP-')}"
            if f"{line}.pressure" in self.tags:
                water = DETAILS[name]["duty"] == "injection"
                say(f"{line}.pressure", 2140 if water else 210 if self._open(name) else 1100, 0.005)
                continue
            blocked = s["dosers"][REGISTER[name]["dosed_by"]]["blocked"]
            say(f"{line}.inlet_p", 1050 + 800 * blocked, 0.004)
            say(f"{line}.outlet_p", 960 - 700 * blocked, 0.004)
            say(f"{line}.inlet_t", 94 - 28 * blocked, 0.005)
            say(f"{line}.outlet_t", s["sea"]["temp"] + 2, 0.005)
        return out

    def _water(self, well: str) -> float:
        """Barrels of water with each barrel of oil."""
        return _with(well, 3) if well in SET else CUT[well] / (1 - CUT[well])

    def readings(self) -> dict[str, Reading]:
        return self._now() | self._slowly()

    def until(self, at: float) -> Iterator[tuple[float, dict[str, Reading]]]:
        """As the kit's, but with only what was read in that minute."""
        while self.at + STEP <= at:
            self.at += STEP
            self.step()
            yield self.at, self._now() | ({} if self.at // STEP % SLOW else self._slowly())

    def well(self) -> bool:
        s = self.state
        trains = all(t["on"] and not t["worn"] for t in s["trains"].values())
        coolers = all(c == 1.0 for c in s["clean"].values()) and not any(s["fouls"].values())
        lines = all(d["on"] and not d["blocked"] for d in s["dosers"].values()) and all(s["open"].values())
        steady = not s["inlet"]["rises"] and s["inlet"]["level"] < LEVEL + 10 and not s["meter"]["drifts"]
        return trains and coolers and lines and steady and all(q > 0.95 * CAN[w] for w, q in s["oil"].items())

    # what the control system can be told ----------------------------------------------------------------------------------
    def _here(self, among: dict[str, Any], thing: str, what: str) -> Any:
        if thing not in among:
            raise Refused(f"{thing} has no {what}")
        return among[thing]

    def start_train(self, thing: str) -> dict[str, Reading]:
        train = self._here(self.state["trains"], thing, "train to start")
        if self.state["inlet"]["level"] >= FULL - 20 or self.state["inlet"]["rises"]:
            raise Refused(f"there is liquid at {thing}'s inlet")
        if self._shakes(thing) > 2 * HUM:
            raise Refused(f"{thing}'s bearing is worn")
        train |= {"on": True, "why": ""}
        return {f"{thing}.running": True, f"{thing}.tripped": False}

    def stop_train(self, thing: str) -> dict[str, Reading]:
        train = self._here(self.state["trains"], thing, "train to stop")
        if train["on"]:
            train |= {"on": False, "why": "stopped"}
        return {f"{thing}.running": False}

    def open_satellite(self, thing: str) -> dict[str, Reading]:
        self._here(self.state["open"], thing, "shutdown valves")
        self.state["open"][thing] = True
        return {f"{thing}.open": True}

    # what someone on board can do ------------------------------------------------------------------------------------------
    def change_bearing(self, thing: str) -> None:
        train = self._here(self.state["trains"], thing, "bearing")
        if train["on"]:
            raise Refused(f"{thing} is running")
        train |= {"worn": 0.0, "wears": 0.0}

    def wash_cooler(self, thing: str) -> None:
        self._here(self.state["clean"], thing, "cooler to wash")
        self.state["clean"][thing], self.state["fouls"][thing] = 1.0, 0.0

    def free_drain(self, thing: str) -> None:
        if thing != "MBG-V":
            raise Refused(f"{thing} has no drain to free")
        self.state["inlet"] |= {"rises": 0.0, "level": LEVEL + 5}  # it empties within a minute or two

    def fix_doser(self, thing: str) -> None:
        self._here(self.state["dosers"], thing, "methanol pump")["on"] = True

    def prove_meter(self, thing: str) -> None:
        if thing != "MBP-OM":
            raise Refused(f"{thing} isn't the platform's oil meter")
        self.state["meter"] |= {"off": 0.0, "drifts": 0.0}

    # what goes wrong --------------------------------------------------------------------------------------------------------
    def bearing_wears(self, thing: str, hours: float) -> None:
        """A train shakes more and more, and trips when so many hours have gone by if nobody stops it."""
        self.state["trains"][thing]["wears"] = math.log(SHAKES / HUM) / 1.7 / (60 * hours)

    def cooler_fouls(self, thing: str, hours: float) -> None:
        self.state["fouls"][thing] = 0.7 / (60 * hours)

    def liquid_carries_over(self, thing: str, per_minute: float) -> None:
        """The inlet separator's drain sticks, and it fills until every train trips."""
        self.state["inlet"]["rises"] = float(per_minute)

    def doser_stops(self, thing: str) -> None:
        self.state["dosers"][thing]["on"] = False

    def valves_shut(self, thing: str) -> None:
        """A satellite's shutdown valves close for no good reason, and everything behind it stops."""
        self.state["open"][thing] = False

    def meter_drifts(self, thing: str, per_hour: float) -> None:
        """The platform's oil meter reads more and more, and not a drop is lost on the way to shore."""
        self.state["meter"]["drifts"] = per_hour / 60


def _head(gpm: float) -> float:
    """An export pump's head at a flow, ft, by its curve."""
    curve = DETAILS[PUMPS[0]]["head_curve"]
    for (x0, y0), (x1, y1) in zip(curve, curve[1:], strict=False):
        if gpm <= x1:
            return float(y0 + (y1 - y0) * (gpm - x0) / (x1 - x0))
    return float(curve[-1][1])


SITE = Matagorda
