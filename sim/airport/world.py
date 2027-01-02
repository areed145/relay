"""An airport with two runways and two concourses, and a day's flights that need all of it.

Every gate has a flight every hour and forty minutes, from six in the morning until ten at night. An aircraft is turned around at
its gate: unloaded, fueled, loaded with bags, and in icy weather deiced. That takes power, a bag line and a ramp that people can
work on. Then it needs a runway that is open. Whatever stops one of these makes flights late, and a late flight keeps the
next one from its gate, so a delay outlives what caused it. That is what a house and a field don't have: trouble that is
measured against a plan, and goes on after its cause is over.

Its aircraft can be seen by the made-up ADS-B receiver and radar (``moving``, from ``traffic.py``). They follow all this and
change nothing in it. It has none to command, and nothing here stands in for a certified system.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "kit")]
import traffic  # noqa: E402
from cameras import Box, Pass, Scene  # noqa: E402
from sensors import Craft  # noqa: E402
from world import NotFor, Reading, Refused, World  # noqa: E402

HERE = ZoneInfo("America/Chicago")  # the clock the schedule is written on
GATES = {"A": ("A1", "A2", "A3", "A4"), "B": ("B1", "B2", "B3", "B4")}
LINE = {"A": "BAG-1", "B": "BAG-2"}
RUNWAYS = ("28R", "28L")
FIRST, LAST = 6 * 60, 22 * 60  # minutes after midnight between which flights are scheduled
EVERY, APART = 100, 12  # minutes between two flights at a gate, and between two gates
AT_GATE, TURN, BAGS = 60, 45, 15  # minutes before departure it arrives, its work, and the last of that, which needs its bags
CANCELED = 180  # minutes late at which the airline gives up on a flight
SLOT = 16  # minutes between two of these departures on one runway; the rest is other traffic
VOLTS, SPEED = 480.0, 300.0  # a feeder; ft/min of a bag line
STRIKES, CLEAR, ALL_CLEAR = (
    3.0,
    40.0,
    15,
)  # miles to the lightning in a storm and otherwise; minutes to wait after the last strike
OUT = 40.0  # uA: how far a failing glide slope wanders
FULL, TRUCK, LOW = 12000.0, 8000.0, 4000.0  # gal of deicing fluid
DAY = 86400
BAG_COLORS = ((46, 110, 200), (190, 120, 50), (90, 150, 90), (150, 70, 130), (170, 170, 175))


class Airport(World):
    tags = {
        **{f"{n}-{r}.{what}": unit for n in ("LOC", "GS") for r in RUNWAYS for what, unit in (("ddm", "uA"), ("standby", ""))},
        **{f"CCR-{r}.current": "A" for r in RUNWAYS},
        **{f"RWY-{r}.occupied": "min" for r in RUNWAYS},
        **{f"PWR-{c}.{what}": unit for c in GATES for what, unit in (("volts", "V"), ("standby", ""))},
        **{f"{b}.{what}": unit for b in LINE.values() for what, unit in (("speed", "ft/min"), ("running", ""), ("jam", ""))},
        **{f"{g}.behind": "min" for gates in GATES.values() for g in gates},
        **{f"CON-{c}.behind": "min" for c in GATES},
        "DEICE.level": "gal",
        "DEICE.truck": "min",
        "RAMP.idle": "min",
        "WX.lightning": "mi",
        "WX.temperature": "degF",
        "FEED.age": "min",
        "FEED.rate": "/h",
    }
    orders = {"navaid.transfer": "transfer", "power.transfer": "to_standby", "conveyor.start": "start", "feed.restart": "restart"}
    by_hand = {
        "hold_ramp": "hold_ramp",
        "count_in": "count_in",
        "try_standby": "try_standby",
        "resume": "resume",
        "tow": "tow",
        "inspect": "inspect",
        "order_fluid": "order_fluid",
        "clear": "clear",
        "clean": "clean",
    }
    upsets = {
        **{name: name for name in ("storm", "disabled_aircraft", "bag_jam", "dirty_eye")},
        **{name: name for name in ("power_cut", "fluid_runs_short", "glide_slope", "feed_freezes")},
    }

    def begin(self) -> dict[str, Any]:
        navaids = [f"{n}-{r}" for n in ("LOC", "GS") for r in RUNWAYS]
        return {
            "gates": {g: self._turn(self._after(g, self.at)) for gates in GATES.values() for g in gates},
            "canceled": 0,
            "slots": 0.0,  # departures the runways have room for now
            "blocked": {r: 0 for r in RUNWAYS},  # minutes that an aircraft has been stuck there
            "unseen": {r: False for r in RUNWAYS},  # it is off, and nobody has looked at the runway yet
            "navaids": {n: {"standby": False, "bad": False, "off": 0.0, "wanders": 0.0, "repair": 0} for n in navaids},
            "power": {c: {"standby": False, "out": 0} for c in GATES},  # out: minutes until the main feeder is mended
            "bags": {b: {"on": True, "jam": False, "dirty": False} for b in LINE.values()},
            "storm": 0,  # minutes that are left of it
            "since": 9999,  # minutes since the last strike
            "stopped": False,  # nobody works on the ramp
            "uncounted": False,  # nobody has said yet that everyone is in from the ramp
            "untried": False,  # nobody has seen yet that the standby power would start
            "held": False,  # and somebody has said when they go out again
            "idle": 0,  # minutes that it could have been worked on and wasn't
            "fluid": 10000.0,
            "icing": 0,
            "short": False,  # the supplier isn't coming
            "truck": 0,  # minutes until one is here
            "frozen": False,
            "age": 0,
            "board": {},  # what the flight feed said last
            "moves": [],  # the airport's own aircraft that are on their way (traffic.py)
            "used": {},  # when each runway was last given to one of them, in minutes
        }

    def restore(self, kept: dict[str, Any]) -> None:
        super().restore(kept)
        new = {"moves": [], "used": {}, "uncounted": False, "untried": False}
        for name, empty in new.items():  # one that was kept before there were any
            self.state.setdefault(name, empty)
        for g in self.state["gates"].values():
            g.setdefault("came", self.at >= g["due"] - 60 * AT_GATE)

    # the schedule -------------------------------------------------------------------------------------------------------
    @staticmethod
    def _after(gate: str, at: float) -> float:
        """The first scheduled departure from a gate after a moment."""
        gates = [g for some in GATES.values() for g in some]
        midnight = datetime.fromtimestamp(at, HERE).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        for day in (midnight, midnight + DAY):
            for minute in range(FIRST + APART * gates.index(gate), LAST, EVERY):
                if day + 60 * minute > at:
                    return day + 60 * minute
        raise AssertionError("no flight within two days")

    def _turn(self, due: float) -> dict[str, Any]:
        """A flight on time: what is left to do can be done by when it is due."""
        return {"due": due, "left": min(TURN, int((due - self.at) / 60)), "came": self.at >= due - 60 * traffic.AHEAD}

    def _behind(self, gate: str) -> float:
        """How late the flight at a gate will leave, if all goes well from now on."""
        g = self.state["gates"][gate]
        return max(0.0, (self.at + 60 * g["left"] - g["due"]) / 60) if self.at >= g["due"] - 60 * AT_GATE else 0.0

    def _lit(self, concourse: str) -> bool:
        p = self.state["power"][concourse]
        return bool(p["standby"] or p["out"] <= 0)

    def _flights(self) -> None:
        s = self.state
        open_runways = len(self._open())
        s["slots"] = min(1.0, s["slots"] + open_runways / SLOT)
        ready = []
        for c, gates in GATES.items():
            line = s["bags"][LINE[c]]
            for name in gates:
                g = s["gates"][name]
                if self.at < g["due"] - 60 * AT_GATE:
                    continue
                if g["left"] > 0 and self._lit(c) and not s["stopped"] and (g["left"] > BAGS or line["on"]):
                    g["left"] -= 1
                if self.at - g["due"] >= 60 * CANCELED:
                    s["canceled"] += 1
                    self._next(name)
                elif g["left"] <= 0 and self.at >= g["due"] and not s["stopped"] and not (s["icing"] and s["fluid"] < 200):
                    ready.append(name)
        for name in sorted(ready, key=lambda n: s["gates"][n]["due"]):
            if s["slots"] < 1:
                break
            s["slots"] -= 1
            shortest = min(self._open() or RUNWAYS, key=lambda r: s["used"].get(r, 0))
            s["moves"].append(traffic.leaves(name, self._flight(name), self.seed, shortest))
            self._next(name)

    def _open(self) -> list[str]:
        s = self.state
        return [r for r in RUNWAYS if not s["blocked"][r] and not s["unseen"][r] and not s["storm"]]

    def _flight(self, gate: str) -> str:
        return f"{gate}/{int(self.state['gates'][gate]['due'])}"

    def _aircraft(self) -> None:
        """Move those that are on their way, and let those come that have a flight soon."""
        s = self.state
        s["moves"] = traffic.step(s["moves"], s["used"], self._open(), self.at / 60)
        for name, g in s["gates"].items():
            if not g.get("came") and self.at >= g["due"] - 60 * traffic.AHEAD:
                g["came"] = True
                s["moves"].append(traffic.comes(name, self._flight(name), self.seed, RUNWAYS[len(s["moves"]) % 2]))

    def moving(self, at: float) -> list[Craft]:
        s, part = self.state, min(1.0, max(0.0, (at - self.at) / 60))
        light = 7 <= datetime.fromtimestamp(at, HERE).hour < 19 and not s["storm"]
        held = [traffic.stuck(r, int(self.at // 60) - n, self.seed) for r, n in s["blocked"].items() if n]
        return [*traffic.own(s["moves"], self.seed, part), *held, *traffic.passing(self.seed, at, light)]

    def _next(self, gate: str) -> None:
        self.state["gates"][gate] = {"due": self._after(gate, self.state["gates"][gate]["due"]), "left": TURN}

    # a minute -----------------------------------------------------------------------------------------------------------
    def step(self) -> None:
        s = self.state
        s["since"] = 0 if s["storm"] else min(9999, s["since"] + 1)
        s["storm"] = max(0, s["storm"] - 1)
        if s["held"] and s["since"] >= ALL_CLEAR:
            s["stopped"] = s["held"] = False
        s["idle"] = s["idle"] + 1 if s["stopped"] and s["since"] >= ALL_CLEAR else 0
        for r in RUNWAYS:
            if s["blocked"][r]:
                s["blocked"][r] += 1
        for n in s["navaids"].values():
            n["off"] = min(OUT, n["off"] + n["wanders"])
            if n["repair"]:
                n["repair"] -= 1
                n["bad"] = n["bad"] and n["repair"] > 0
        for p in s["power"].values():
            p["out"] = max(0, p["out"] - 1)
            p["standby"] = p["standby"] and p["out"] > 0  # back on the main feeder once it is mended
        s["icing"] = max(0, s["icing"] - 1)
        s["fluid"] = max(0.0, s["fluid"] - (40.0 if s["icing"] else 0.5))
        if not s["truck"] and not s["short"] and (s["icing"] or s["fluid"] < FULL - TRUCK / 2):
            s["truck"] = 100
        if s["truck"]:
            s["truck"] -= 1
            if not s["truck"]:
                s["fluid"] = min(FULL, s["fluid"] + TRUCK)
        self._flights()
        self._aircraft()
        s["age"] = s["age"] + 1 if s["frozen"] else 0
        if not s["frozen"]:
            s["board"] = {g: round(self._behind(g)) for g in s["gates"]}

    def readings(self) -> dict[str, Reading]:
        s, out = self.state, dict[str, Reading]()
        for name, n in s["navaids"].items():
            off = n["off"] if n["bad"] and not n["standby"] else 0.0
            out[f"{name}.ddm"] = round(off + self.noise(f"{name}.ddm", 3), 1)
            out[f"{name}.standby"] = bool(n["standby"])
        for r in RUNWAYS:
            out[f"CCR-{r}.current"] = round(6.6 + self.noise(f"CCR-{r}.current", 0.05), 2)
            out[f"RWY-{r}.occupied"] = round(max(0.8 + self.noise(f"RWY-{r}.occupied", 0.6), float(s["blocked"][r])), 1)
        for c, p in s["power"].items():
            out[f"PWR-{c}.volts"] = round(VOLTS + self.noise(f"PWR-{c}.volts", 3), 1) if self._lit(c) else 0.0
            out[f"PWR-{c}.standby"] = bool(p["standby"])
        for name, b in s["bags"].items():
            out[f"{name}.speed"] = round(SPEED + self.noise(f"{name}.speed", 5), 1) if b["on"] else 0.0
            out[f"{name}.running"] = bool(b["on"])
            out[f"{name}.jam"] = bool(b["jam"] or b["dirty"])
        for c, gates in GATES.items():
            late = [float(s["board"].get(g, 0)) for g in gates]
            out |= {f"{g}.behind": x for g, x in zip(gates, late, strict=True)}
            out[f"CON-{c}.behind"] = round(sum(late) / len(late), 1)
        out["DEICE.level"] = round(s["fluid"] + self.noise("DEICE.level", 20))
        out["DEICE.truck"] = float(s["truck"])  # until the one on its way is here, and 0 when none is
        out["RAMP.idle"] = float(s["idle"])
        out["WX.lightning"] = round((STRIKES if s["storm"] else CLEAR) + self.noise("WX.lightning", 1), 1)
        out["WX.temperature"] = round(
            (28.0 if s["icing"] else 45 + self.daily(6, peak=21)) + self.noise("WX.temperature", 0.5), 1
        )
        out["FEED.age"] = float(s["age"])
        out["FEED.rate"] = 60 * len(self._open()) / SLOT  # how many flights the open runways take
        return out

    def scenes(self, at: float, passed: Sequence[Pass] = ()) -> dict[str, Scene]:
        """A camera over each bag line: the belt, with its bags and the photo eye at the end. They move while the belt does,
        also when the eye is dirty, and lie in a heap in front of it when it is jammed."""
        out = {}
        for n, b in enumerate(self.state["bags"].values(), 1):
            boxes = [Box((70, 74, 82), 0, 70, 320, 60), Box((38, 40, 46), 0, 78, 320, 44)]
            boxes += [Box((200, 60, 50), 262, 52, 8, 18), Box((200, 60, 50), 262, 130, 8, 18)]
            ride = at / 60 * 47 % 64 if b["on"] else 0.0
            for i in range(6):
                x, y, tall = ride + 64 * i - 64, 86.0, 28.0
                if b["jam"]:
                    x, y, tall = 262 - 26 * (i // 2 + 1), 84.0 - 14 * (i % 2), 30.0
                boxes.append(Box(BAG_COLORS[i % len(BAG_COLORS)], x, y, 34, tall))
            out[f"CAM-{n}"] = Scene((24, 26, 31), tuple(boxes))
        return out

    def well(self) -> bool:
        s = self.state
        works = (
            not any(s["blocked"].values()) and not any(s["unseen"].values()) and all(map(self._lit, GATES)) and not s["frozen"]
        )
        works = works and all(b["on"] and not b["jam"] and not b["dirty"] for b in s["bags"].values())
        works = works and not any(n["bad"] and not n["standby"] for n in s["navaids"].values())
        works = works and not s["uncounted"] and not s["untried"]  # what the other teams do in a storm
        weather = not s["storm"] and not s["stopped"] and not s["short"] and s["fluid"] > LOW
        return bool(works and weather and all(self._behind(g) < 15 for g in s["gates"]))

    # what the control system can be told --------------------------------------------------------------------------------
    @staticmethod
    def _one(among: dict[str, Any], thing: str, what: str) -> Any:
        if thing not in among:
            raise NotFor(f"{thing} has no {what}")
        return among[thing]

    def transfer(self, thing: str) -> dict[str, Reading]:
        """Put a navaid on its other transmitter."""
        n = self._one(self.state["navaids"], thing, "transmitter")
        if n["standby"] and n["bad"]:
            raise Refused(f"{thing}'s main transmitter isn't mended yet")
        n["standby"] = not n["standby"]
        if n["bad"] and not n["repair"]:
            n["repair"] = 24 * 60
        return {f"{thing}.standby": n["standby"]}

    def to_standby(self, thing: str) -> dict[str, Reading]:
        """Feed a concourse from its other feeder."""
        p = self._one({f"PWR-{c}": p for c, p in self.state["power"].items()}, thing, "transfer switch")
        if p["out"] <= 0:
            raise Refused(f"{thing}'s main feeder is on")
        p["standby"] = True
        return {f"{thing}.standby": True}

    def start(self, thing: str) -> dict[str, Reading]:
        b = self._one(self.state["bags"], thing, "bag line")
        if b["jam"]:
            raise Refused(f"{thing} is jammed")
        b["on"] = True
        return {f"{thing}.running": True}

    def restart(self, thing: str) -> dict[str, Reading]:
        if thing != "FEED":
            raise NotFor(f"{thing} has no feed to restart")
        self.state["frozen"], self.state["age"] = False, 0
        return {"FEED.age": 0.0}

    # what someone on site can do ------------------------------------------------------------------------------------------
    def hold_ramp(self, thing: str) -> None:
        """Say when work on the ramp starts again: a quarter of an hour after the last strike. Until then nobody goes."""
        self.state["stopped"] = self.state["held"] = True

    def count_in(self, thing: str) -> None:
        """Count everyone in from the ramp, by the list of who was out there. No instrument says so."""
        self.state["uncounted"] = False

    def try_standby(self, thing: str) -> None:
        """Run the standby feeders without a load, from indoors, before a strike takes a main one. Nor does one say this."""
        self.state["untried"] = False

    def resume(self, thing: str) -> None:
        """Send them out again, when nobody said beforehand when that would be."""
        if self.state["since"] < ALL_CLEAR:
            raise Refused("there was lightning a moment ago")
        self.state["stopped"] = self.state["held"] = False

    def tow(self, thing: str) -> None:
        r = thing.removeprefix("RWY-")
        if not self._one(self.state["blocked"], r, "aircraft to tow"):
            raise Refused(f"nothing is stuck on {thing}")
        self.state["blocked"][r], self.state["unseen"][r] = 0, True

    def inspect(self, thing: str) -> None:
        """Look for what it left behind. The runway opens again only after that, though no instrument says so."""
        r = thing.removeprefix("RWY-")
        if self._one(self.state["blocked"], r, "runway to inspect"):
            raise Refused(f"the aircraft is still on {thing}")
        self.state["unseen"][r] = False

    def order_fluid(self, thing: str) -> None:
        self.state["short"] = False
        self.state["truck"] = 60

    def clear(self, thing: str) -> None:
        self._one(self.state["bags"], thing, "bag line")["jam"] = False

    def clean(self, thing: str) -> None:
        self._one(self.state["bags"], thing, "photo eye")["dirty"] = False

    # what goes wrong ------------------------------------------------------------------------------------------------------
    def storm(self, thing: str, minutes: int) -> None:
        self.state |= {"storm": minutes, "since": 0, "stopped": True, "uncounted": True, "untried": True}

    def disabled_aircraft(self, thing: str) -> None:
        self.state["blocked"][thing.removeprefix("RWY-")] = 1

    def bag_jam(self, thing: str) -> None:
        self.state["bags"][thing] |= {"on": False, "jam": True}

    def dirty_eye(self, thing: str) -> None:
        """The photo eye says jam, and the bags go on."""
        self.state["bags"][thing]["dirty"] = True

    def power_cut(self, thing: str, minutes: int) -> None:
        self.state["power"][thing.removeprefix("PWR-")]["out"] = minutes

    def fluid_runs_short(self, thing: str, hours: int) -> None:
        """Ice for hours, and the supplier's truck doesn't come."""
        self.state |= {"icing": hours * 60, "short": True, "truck": 0}

    def glide_slope(self, thing: str, ua_per_minute: int) -> None:
        self.state["navaids"][thing] |= {"bad": True, "standby": False, "off": 1.0, "wanders": float(ua_per_minute), "repair": 0}

    def feed_freezes(self, thing: str) -> None:
        """The board goes on showing what it showed."""
        self.state["frozen"] = True


SITE = Airport
