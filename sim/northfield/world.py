"""A shale gas field: wells on pads, gathering lines, compressor stations, a sales meter, a water system, power, radio and
weather.

``register/`` says what there is and what hangs on what, so a well added there is a well here; ``grow.py`` writes one of any
size. A pad's gas goes down its gathering line to its side's station, which takes out the liquid, compresses the gas, dries it
and sends it down a trunk line to the buyer. A well makes less each year. New ones flow by themselves, and older ones need a
plunger, or gas from the station's header, to lift their water. A unit that trips lets the pressure in the gathering lines rise,
so every well behind it makes less, and lowers the header, so the wells on gas lift lose their lift as well. Gas that is too wet
isn't sold: it is flared.

Each well is held open by its pad's power, and heard over its side's tower. A pad that loses power shuts its wells, and they
stay shut until they are opened again. All the wells' water goes through one tank and one pump. A pad's readings come by radio,
every few minutes, and not at all while its tower is down.

Each week one well is worked on for a day shift, as planned, and its mode says so.
"""

from __future__ import annotations

import csv
import json
import sys
import zlib
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from functools import cache
from math import sqrt
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kit"))
from cameras import Box, Pass, Scene, truck, words  # noqa: E402
from world import STEP, NotFor, Reading, Refused, World, toward  # noqa: E402


def _rows(name: str) -> list[dict[str, str]]:
    with (HERE / "register" / f"{name}.csv").open(newline="") as f:
        return list(csv.DictReader(f))


REGISTER = {e["element"]: e for e in _rows("elements")}


def _of(kind: str) -> list[str]:
    return [n for n, e in REGISTER.items() if e["kind"] == kind]


WELLS, PADS, UNITS = map(_of, ("well", "pad", "compressor"))
STATIONS, TOWERS, GATES = map(_of, ("station", "tower", "gate"))
[PUMP], [TANK], [WEATHER], [FIELD], [SALES] = map(_of, ("pump", "tank", "weather", "production", "meter"))
DETECTOR, DRIER, FLARE, SEPARATOR = (
    {REGISTER[d]["parent"]: d for d in _of(kind)} for kind in ("detector", "dehydrator", "flare", "separator")
)  # each station's, and each pad's own test separator
LINE_OF = {REGISTER[w]["parent"]: REGISTER[w]["flows_to"] for w in WELLS}  # each pad's gathering line
STATION_OF = {pad: REGISTER[line]["flows_to"] for pad, line in LINE_OF.items()}

VISIT, LAST = 3 * 60, 86400  # seconds that a truck is in a gate's picture, and that the count beside the gate goes back
GRAVEL, STEEL, LIT, RED = (96, 88, 74), (128, 134, 142), (70, 190, 90), (205, 60, 50)
FROSTY, FLAME = (225, 240, 250), (245, 150, 40)


def _gate_of(thing: str) -> str | None:
    """The lease gate on the way to a thing, or to a whole route."""
    e = REGISTER[thing]
    if e["kind"] == "route":
        return next((g for g in GATES if REGISTER[g]["on_route"] == thing), None)
    return e["behind"] or (_gate_of(e["parent"]) if e["parent"] else None)


DETAILS: dict[str, dict[str, Any]] = {}
for _f in _rows("details"):
    DETAILS.setdefault(_f["element"], {})[_f["detail"]] = json.loads(_f["value"])


def _between(well: str, what: str, low: float, high: float) -> float:
    """A number that is this well's own and never changes."""
    return low + (high - low) * (zlib.crc32(f"{what}/{well}".encode()) % 1000) / 999


LIFT = {w: DETAILS[w]["lift"] for w in WELLS}  # flowing, plunger or gas lift
FIRST_GAS = {w: datetime.fromisoformat(DETAILS[w]["first_gas"]).replace(tzinfo=UTC).timestamp() for w in WELLS}
FIRST_RATE = {w: _between(w, "gas", 9000, 15000) for w in WELLS}  # Mcf/d
FALLS = {w: _between(w, "falls", 4, 6) for w in WELLS}  # how fast at first, per year
BENDS = {w: _between(w, "bends", 1.2, 1.4) for w in WELLS}  # and how soon that eases off: above 1, as in shale


@cache
def _makes(well: str, day: int) -> float:
    """What a well can make on a day, Mcf/d: a hyperbolic decline since its first gas."""
    years = max(30.0, day - FIRST_GAS[well] / 86400) / 365.25
    return FIRST_RATE[well] / (1 + BENDS[well] * FALLS[well] * years) ** (1 / BENDS[well])


BUILT = 20_727  # the day in October 2026 for which the water system and the stations were sized
WATER = {w: _between(w, "water 10", 0.04, 0.12) for w in WELLS}  # bbl with each Mcf
MOST_WATER = sum(_makes(w, BUILT) * WATER[w] for w in WELLS)  # bbl/d
OVER = {w: _between(w, "flowing", 500, 1200) if LIFT[w] == "flowing" else _between(w, "flowing", 30, 90) for w in WELLS}
# psi that a well's tubing is above its line while it flows, and here in its casing when it isn't on gas lift
CASING_OWN = {w: _between(w, "casing", 980, 1080) for w in WELLS}
RISES = {w: _between(w, "rises", 8, 13) for w in WELLS}  # minutes that a plunger takes to come up
FREEZES = {w: _between(w, "freezes", 30, 100) for w in WELLS}  # minutes of hard frost that a well's line can take


@cache
def _opening(well: str, day: int) -> float:
    """How far open a well's choke is on a day, %: what its maker's curve needs to pass that day's gas from the tubing to the line
    (IEC 60534-2-1). Somebody trims it as the well declines."""
    d = DETAILS[well]
    before, after = LINE + OVER[well] + 14.7, LINE + 14.7
    most = 1.27 / 1.4 * d["choke_xt"]
    drop = min((before - after) / before, most)
    ideal = 1 - 0.00012 * before  # gas like this at 85 °F takes up less room, the higher its pressure
    cv = _makes(well, day) * 1000 / 24 / (1360 * before * (1 - drop / (3 * most)) * sqrt(drop / (d["gas_gravity"] * 545 * ideal)))
    for (low, passes), (high, more) in zip(d["choke_cv"], d["choke_cv"][1:], strict=False):
        if cv <= more:
            return round(max(low + (high - low) * (cv - passes) / (more - passes), 0.0), 1)
    return 100.0


SPARE = 1.05  # what a station's units take together, of what its wells make: next to nothing to spare
LINE, RISE = 350.0, 400.0  # psi in the gathering lines, and how much higher it is when the station takes nothing
HEADER, SHORT = 1190.0, 300.0  # psi in the header, and how much of it goes if all the gas does
CASING = 0.8  # of the header's pressure
SHUT_IN = 900.0  # psi more than that at the wellhead of a well that can't flow
RPM, VOLTS = 1180.0, 480.0
TANK_HOLDS = 160 * MOST_WATER / 1440  # bbl: what the whole field makes in 160 minutes
PUMPS = 1.5 * MOST_WATER / 1440  # bbl a minute
START, STOP, HIGH, ROOM = 60.0, 30.0, 90.0, 70.0  # % in the tank: the pump starts and stops, the wells are shut in and let go
UNITS_OF = {s: [u for u in UNITS if REGISTER[u]["parent"] == s] for s in STATIONS}
WELLS_OF = {s: [w for w in WELLS if STATION_OF[REGISTER[w]["parent"]] == s] for s in STATIONS}
TRIPS_AT, CLEAR = 40.0, 5.0  # %LEL at which the safety system stops the station, and at which it can start again
FROST, THAW = 20.0, 36.0  # °F
HOT, DRY, WET, SOLD = (
    380.0,
    3.5,
    7.0,
    6.0,
)  # °F in the reboiler; and lb of water in a MMcf: as it is, refused by the buyer, and taken again
BUYER = 950.0  # psi in the pipeline that the gas is sold into
POLL, SLOW = 10, 5  # minutes between two readings of a well, and of what no alarm needs by the minute at a station
WEEK, WORK = 7 * 1440, (5 * 1440 + 14 * 60, 5 * 1440 + 21 * 60)  # planned work, in minutes of a week that begins on Thursday, UTC
BEFORE, AFTER = 30, 120  # minutes that a well's mode says so before the work, and after it, until the gas is back in the casing


class Northfield(World):
    tags = {f"{r['element']}.{r['attribute']}": r["unit"] for r in _rows("attributes")}
    orders = {"compressor.start": "start_unit", "pump.start": "start_pump", "pad.open": "open_pad"}
    by_hand = {
        "reset": "reset",
        "isolate": "isolate",
        "clear": "clear",
        "methanol": "methanol",
        "repair_radio": "repair_radio",
        "calibrate": "calibrate",
        "relight": "relight",
    }
    upsets = {
        name: name
        for name in (
            "unit_trips",
            "cold_front",
            "disposal_fails",
            "power_dip",
            "tower_down",
            "gas_leak",
            "trips_into_gas",
            "gauge_drifts",
            "burner_out",
        )
    }

    # how it stands --------------------------------------------------------------------------------------------------------
    def begin(self) -> dict[str, Any]:
        well = {"open": True, "frozen": False, "frost": 0, "treated": False, "drift": 0.0, "drifting": 0.0}
        return {
            "wells": {
                w: well | {"gas": self._can(w), "tubing": LINE + OVER[w], "casing": self._casing(w, HEADER), "temp": 85.0}
                for w in WELLS
            },
            "units": {u: {"on": True, "fault": False, "rpm": RPM, "temp": 270.0} for u in UNITS},
            "headers": dict.fromkeys(STATIONS, HEADER),
            "lines": dict.fromkeys(STATIONS, LINE),  # the pressure where a station's gathering lines come in
            "driers": {s: {"lit": True, "temp": HOT, "refused": False} for s in STATIONS},
            "gas": {s: {"at": 0.0, "leaks": 0} for s in STATIONS},
            "dark": dict.fromkeys(PADS, 0),  # minutes without power that are left
            "shut": dict.fromkeys(PADS, False),  # since the last dip, until somebody opens the pad
            "links": dict.fromkeys(TOWERS, True),
            "water": {"level": 45.0, "on": False, "blocked": False, "stopped": False, "shut_in": False},
            "weather": {"temp": 50.0, "low": 0.0, "left": 0},
            "said": {},  # what the control system last heard by radio
        }

    def _can(self, well: str) -> float:
        return _makes(well, int(self.at // 86400))

    def _casing(self, well: str, header: float) -> float:
        return header * CASING if LIFT[well] == "gas lift" else CASING_OWN[well]

    def _wet(self, station: str) -> float:
        """The water left in a station's gas, lb in a MMcf: more, the colder its reboiler."""
        return DRY + 11 * (1 - self.state["driers"][station]["temp"] / HOT)

    def _through(self, station: str) -> float:
        """The gas that goes through a station, Mcf/d."""
        return float(sum(self.state["wells"][w]["gas"] for w in WELLS_OF[station]))

    def _sold(self) -> float:
        return sum(self._through(s) for s in STATIONS if not self.state["driers"][s]["refused"])

    def _worked_on(self, well: str, before: int = 0, after: int = 0) -> bool:
        week, minute = divmod(int(self.at) // STEP, WEEK)
        if not WORK[0] - before <= minute < WORK[1] + after:
            return False
        return well == WELLS[zlib.crc32(f"{self.seed}/work/{week}".encode()) % len(WELLS)]

    def _flows(self, well: str) -> bool:
        w = self.state["wells"][well]
        if self._worked_on(well):
            return False
        return bool(w["open"] and not w["frozen"] and not self.state["water"]["shut_in"])

    def _heard(self, pad: str) -> bool:
        return bool(self.state["links"][REGISTER[pad]["radio_by"]])

    # a minute -------------------------------------------------------------------------------------------------------------
    def step(self) -> None:
        self._weather()
        self._stations()
        self._driers()
        for name in WELLS:
            self._well(name)
        self._water()
        for pad, left in self.state["dark"].items():
            self.state["shut"][pad] = bool(left or self.state["shut"][pad])
            self.state["dark"][pad] = max(0, left - 1)
        self.state["said"] |= self._polled()

    def _weather(self) -> None:
        w = self.state["weather"]
        w["left"] = max(0, w["left"] - 1)
        target = w["low"] if w["left"] else 52 + self.daily(9, peak=21)
        w["temp"] = toward(w["temp"], target, 45 if w["left"] else 90)

    def _stations(self) -> None:
        s = self.state
        for station in STATIONS:
            gas, units = s["gas"][station], UNITS_OF[station]
            gas["at"] = min(gas["at"] + gas["leaks"], 90.0) if gas["leaks"] else toward(gas["at"], 0.0, 5)
            if gas["at"] >= TRIPS_AT:  # the station's own safety system, which needs nobody
                for u in units:
                    s["units"][u]["on"] = False
            taken_in, squeezed = 510 + 0.4 * s["weather"]["temp"], s["headers"][station] / s["lines"][station]
            for u in units:
                unit = s["units"][u]
                unit["rpm"] = toward(unit["rpm"], RPM if unit["on"] else 0.0, 1)
                hot = taken_in * squeezed**0.25 - 460 if unit["on"] else s["weather"]["temp"]
                unit["temp"] = toward(unit["temp"], hot, 5 if unit["on"] else 60)
            comes = sum(self._can(w) for w in WELLS_OF[station] if self._flows(w))
            takes = SPARE * sum(map(self._can, WELLS_OF[station])) * sum(s["units"][u]["on"] for u in units) / len(units)
            short = max(0.0, 1 - takes / comes) if comes else 0.0
            s["headers"][station] = toward(s["headers"][station], HEADER - SHORT * short, 8)
            s["lines"][station] = toward(s["lines"][station], LINE + RISE * short, 8)

    def _driers(self) -> None:
        for station, d in self.state["driers"].items():
            d["temp"] = toward(d["temp"], HOT if d["lit"] else self.state["weather"]["temp"], 20 if d["lit"] else 60)
            d["refused"] = self._wet(station) >= (SOLD if d["refused"] else WET)

    def _well(self, name: str) -> None:
        w, e, cold = self.state["wells"][name], REGISTER[name], self.state["weather"]["temp"]
        if self.state["dark"][e["powered_by"]]:
            w["open"] = False  # its valve is held open by the power
        if e["exposed_to"]:
            w["frost"] = w["frost"] + 1 if cold < FROST else 0
            if w["frost"] > FREEZES[name] and not w["treated"]:
                w["frozen"] = True
            if cold > THAW:
                w["frozen"] = w["treated"] = False
        worked_on = self._worked_on(name)  # no gas goes to it, and no pressure is left on it
        station = STATION_OF[e["parent"]]
        header, line = self.state["headers"][station], self.state["lines"][station]
        w["casing"] = toward(w["casing"], 0.0 if worked_on else self._casing(name, header), 10)
        lift = max(0.0, 1 - 3 * max(0.0, 1 - w["casing"] / self._casing(name, HEADER)))
        held_back = max(0.0, 1 - max(0.0, line - LINE) / RISE)
        flows = self._flows(name)
        w["gas"] = toward(w["gas"], self._can(name) * lift * held_back * (1 + self.daily(0.02)) if flows else 0.0, 5)
        w["tubing"] = toward(w["tubing"], 0.0 if worked_on else line + OVER[name] + (0.0 if flows else SHUT_IN), 10)
        w["temp"] = toward(w["temp"], 85.0 if flows else cold, 30)
        w["drift"] = min(w["drift"] + w["drifting"], 300.0)

    def _water(self) -> None:
        t = self.state["water"]
        if t["blocked"] or t["stopped"]:
            t["on"] = False
        elif t["level"] >= START:
            t["on"] = True
        elif t["level"] <= STOP:
            t["on"] = False
        comes = sum(WATER[n] * w["gas"] for n, w in self.state["wells"].items()) / 1440
        t["level"] = min(100.0, max(0.0, t["level"] + 100 * (comes - (PUMPS if t["on"] else 0.0)) / TANK_HOLDS))
        t["shut_in"] = t["level"] >= HIGH or (t["shut_in"] and t["level"] > ROOM)

    # what the instruments say -----------------------------------------------------------------------------------------------
    def _polled(self, every: bool = False) -> dict[str, Reading]:
        """What came by radio this minute: each pad's power, and one well in ten of those whose tower is up, or ``every`` one."""
        s, out = self.state, dict[str, Reading]()
        for pad in filter(self._heard, PADS):
            out[f"{pad}.volts"] = 0.0 if s["dark"][pad] else round(VOLTS + self.noise(f"{pad}.volts", 3), 1)
            out[f"{pad}.shut"] = s["shut"][pad]
            wells = [w for w in WELLS if REGISTER[w]["parent"] == pad]
            n = int(self.at // 86400) % len(wells)  # each well flows through the test separator for a day
            tested, test = s["wells"][wells[n]]["gas"], SEPARATOR[pad]
            out[f"{test}.well"] = n + 1
            out[f"{test}.gas"] = max(0.0, round(tested * (1 + self.noise(f"{test}.gas", 0.01))))
            out[f"{test}.water"] = max(0.0, round(tested * WATER[wells[n]] * (1 + self.noise(f"{test}.water", 0.02)), 1))
        for i, name in enumerate(WELLS):
            if (not every and (self.at // STEP + i) % POLL) or not self._heard(REGISTER[name]["parent"]):
                continue
            w = s["wells"][name]
            out[f"{name}.casing_p"] = round(w["casing"] - w["drift"] + self.noise(f"{name}.casing_p", 4), 1)
            out[f"{name}.tubing_p"] = round(w["tubing"] + self.noise(f"{name}.tubing_p", 4), 1)
            out[f"{name}.gas"] = round(w["gas"] * (1 + self.noise(f"{name}.gas", 0.02)), 1)
            out[f"{name}.water"] = round(w["gas"] * WATER[name] * (1 + self.noise(f"{name}.water", 0.04)), 1)
            out[f"{name}.wht"] = round(w["temp"] + self.noise(f"{name}.wht", 1), 1)
            out[f"{name}.choke"] = _opening(name, int(self.at // 86400))
            if LIFT[name] == "plunger":
                out[f"{name}.rise"] = round(RISES[name] + self.noise(f"{name}.rise", 1.5), 1)
            out[f"{name}.open"] = bool(w["open"] and not s["water"]["shut_in"] and not self._worked_on(name))
        return out

    def _wired(self) -> dict[str, Reading]:
        """What the control system hears without the radio."""
        s, out = self.state, dict[str, Reading]()
        out[f"{WEATHER}.temp"] = round(s["weather"]["temp"] + self.noise("temp", 0.5), 1)
        sold, plan = self._sold(), round(0.97 * sum(map(self._can, WELLS)), -1)
        out |= {f"{FIELD}.rate": round(sold), f"{FIELD}.plan": plan, f"{FIELD}.of_plan": round(100 * sold / plan, 1)}
        out |= {f"{SALES}.flow": round(sold), f"{SALES}.pressure": round(BUYER + self.noise("sales", 3), 1)}
        for tower, up in s["links"].items():
            out[f"{tower}.link"] = up
        for station in STATIONS:
            out[f"{station}.header_p"] = round(s["headers"][station] + self.noise(f"{station}.header_p", 4), 1)
            d, drier, through = s["driers"][station], DRIER[station], self._through(station)
            out[f"{drier}.burner"] = d["lit"]
            out[f"{drier}.wet"] = round(self._wet(station) + self.noise(f"{drier}.wet", 0.1), 2)
            out[f"{FLARE[station]}.flow"] = round(through) if d["refused"] else 0
            out[f"{DETECTOR[station]}.gas"] = round(max(0.0, s["gas"][station]["at"] + self.noise(f"{station}.gas", 0.5)), 1)
        for name, u in s["units"].items():
            out[f"{name}.speed"] = max(0.0, round(u["rpm"] + (self.noise(f"{name}.speed", 6) if u["on"] else 0.0)))
            out[f"{name}.tripped"] = not u["on"]
        for name in WELLS:  # the control room says so, not the well
            out[f"{name}.mode"] = "workover" if self._worked_on(name, BEFORE, AFTER) else "producing"
        out[f"{TANK}.level"] = round(s["water"]["level"] + self.noise("level", 0.3), 1)
        out[f"{PUMP}.running"] = bool(s["water"]["on"])
        out[f"{PUMP}.fault"] = bool(s["water"]["blocked"] or s["water"]["stopped"])
        return out

    def _slowly(self, every: bool = False) -> dict[str, Reading]:
        """What no alarm needs by the minute, and the control system reads every few."""
        s, out = self.state, dict[str, Reading]()
        if not every and self.at // STEP % SLOW:
            return out
        for pad, line in LINE_OF.items():
            out[f"{line}.pressure"] = round(s["lines"][STATION_OF[pad]] + self.noise(f"{line}.pressure", 3), 1)
        for station in STATIONS:
            out[f"{REGISTER[station]['flows_to']}.pressure"] = round(BUYER + 60 + self.noise(f"{station}.trunk", 3), 1)
            out[f"{SEPARATOR[station]}.level"] = round(40 + self.noise(f"{station}.level", 4), 1)
            drier = DRIER[station]
            out[f"{drier}.temp"] = round(s["driers"][station]["temp"] + self.noise(f"{drier}.temp", 2), 1)
        for name, u in s["units"].items():
            station = REGISTER[name]["parent"]
            out[f"{name}.suction_p"] = round(s["lines"][station] + self.noise(f"{name}.suction_p", 3), 1)
            out[f"{name}.discharge_p"] = round(s["headers"][station] + self.noise(f"{name}.discharge_p", 4), 1)
            out[f"{name}.suction_t"] = round(50 + 0.4 * s["weather"]["temp"] + self.noise(f"{name}.suction_t", 1), 1)
            out[f"{name}.discharge_t"] = round(u["temp"] + self.noise(f"{name}.discharge_t", 1), 1)
            out[f"{name}.vibration"] = round(0.15 + self.noise(f"{name}.vibration", 0.02), 3) if u["on"] else 0.0
        return out

    def readings(self) -> dict[str, Reading]:
        """All of it, also what a field that has just begun hasn't heard by radio yet."""
        return self._polled(every=True) | self.state["said"] | self._wired() | self._slowly(every=True)

    def until(self, at: float) -> Iterator[tuple[float, dict[str, Reading]]]:
        """As the kit's, but with only what was heard in that minute, or a month would be ten million readings."""
        while self.at + STEP <= at:
            self.at += STEP
            self.step()
            yield self.at, self._polled() | self._wired() | self._slowly()

    # what the cameras see -------------------------------------------------------------------------------------------------
    def scenes(self, at: float, passed: Sequence[Pass] = ()) -> dict[str, Scene]:
        """Each pad from its corner, each lease gate from the road, and each station's flare. Nothing in them moves by itself, so
        a picture is another one only when something has changed."""
        hour = (at / 3600 - 6) % 24  # as it is there in winter
        sky = (118, 146, 170) if 8 <= hour < 17 else (74, 70, 92) if 7 <= hour < 18 else (20, 22, 32)
        now = [p for p in passed if p[0] <= at]
        inside: dict[str, int] = {}
        for _, place, came in now:
            inside[place] = inside.get(place, 0) + (1 if came else -1)
        there = {place for place, n in inside.items() if n > 0}
        out = {f"{p}-CAM": Scene(sky, self._pad_seen(p, there)) for p in PADS}
        out |= {f"{s}-CAM": Scene(sky, self._flare_seen(s, s in there or bool(there & set(UNITS_OF[s])))) for s in STATIONS}
        return out | {f"{g}-CAM": Scene(sky, self._gate_seen(g, at, now)) for g in GATES}

    def _pad_seen(self, pad: str, there: set[str]) -> tuple[Box, ...]:
        """Its eight wells, each with a lamp on its valve: green while that is open and red while shut. Without power the lamps
        are out, and so is the cabinet's. A frozen well is white, and one that is worked on has a rig over it."""
        s, wells = self.state, [w for w in WELLS if REGISTER[w]["parent"] == pad]
        dark = bool(s["dark"][pad])
        boxes = [Box(GRAVEL, 0, 70, 320, 110), Box(STEEL, 272, 44, 34, 40), Box((0, 0, 0) if dark else LIT, 284, 50, 10, 8)]
        for i, name in enumerate(wells):
            x, y, w = 24 + 62 * (i % 4), 62 + 52 * (i // 4), s["wells"][name]
            if self._worked_on(name):
                boxes += [Box((220, 180, 60), x - 4, y - 42, 4, 74), Box((220, 180, 60), x + 20, y - 42, 4, 74)]
                boxes.append(Box((220, 180, 60), x - 4, y - 42, 28, 5))
            tree = FROSTY if w["frozen"] else STEEL
            boxes += [Box(tree, x + 6, y, 8, 32), Box(tree, x - 2, y + 10, 24, 5), Box(tree, x, y + 28, 20, 6)]
            open_ = w["open"] and not s["water"]["shut_in"] and not self._worked_on(name)
            boxes.append(Box((0, 0, 0) if dark else LIT if open_ else RED, x + 5, y - 8, 10, 8))
        return (*boxes, *(truck(262, 126) if there & {pad, *wells} else ()))

    def _flare_seen(self, station: str, visited: bool) -> tuple[Box, ...]:
        """The flare, with its pilot or all of the station's gas, and the compressor building: smoke over each unit that runs, and
        a red light while there is enough gas in it to stop the station. Gas itself can't be seen."""
        s, units = self.state, UNITS_OF[station]
        boxes = [Box(GRAVEL, 0, 140, 320, 40), Box((150, 140, 120), 16, 92, 150, 52), Box((90, 84, 72), 16, 86, 150, 6)]
        for i, u in enumerate(units):
            boxes.append(Box(STEEL, 34 + 46 * i, 66, 8, 20))
            if s["units"][u]["on"]:
                boxes += [Box((170, 170, 175), 32 + 46 * i, 48, 14, 16), Box((150, 150, 156), 38 + 46 * i, 30, 18, 16)]
        if s["gas"][station]["at"] >= TRIPS_AT:
            boxes.append(Box(RED, 144, 74, 14, 12))
        boxes += [Box(STEEL, 262, 72, 6, 72), Box(FLAME, 263, 67, 4, 5)]
        if s["driers"][station]["refused"]:
            boxes += [Box(FLAME, 251, 40, 28, 32), Box(FLAME, 257, 24, 18, 16), Box((255, 225, 120), 259, 50, 12, 22)]
        return (*boxes, *(truck(186, 126) if visited else ()))

    def _gate_seen(self, gate: str, at: float, passed: list[Pass]) -> tuple[Box, ...]:
        """The gate, open while a truck goes through, and how many came and left in a day, as the camera counts them."""
        here = [(when, came) for when, place, came in passed if _gate_of(place) == gate]
        through = [came for when, came in here if at - when < VISIT]
        day = [came for when, came in here if at - when < LAST]
        boxes = [Box(GRAVEL, 0, 100, 320, 80), Box((110, 116, 84), 0, 92, 320, 8)]
        boxes += [Box(STEEL, 70, 62, 8, 72), Box(STEEL, 242, 62, 8, 72)]
        if through:
            boxes += [Box(STEEL, 78, 50, 6, 74), *truck(130, 104, facing_in=through[-1])]
        else:
            boxes += [Box(STEEL, 78, y, 164, 5) for y in (72, 90, 108, 124)]
        said = f"LAST 24 H  IN {day.count(True)} OUT {day.count(False)}"
        return (*boxes, Box((0, 0, 0), 0, 20, 8 + 8 * len(said), 16), *words(said, 4, 23))

    def well(self) -> bool:
        s, water = self.state, self.state["water"]
        wells = all(
            self._worked_on(n, after=AFTER) or (self._flows(n) and w["gas"] > 0.85 * self._can(n) and not w["drifting"])
            for n, w in s["wells"].items()
        )
        gas = all(g["at"] < CLEAR and not g["leaks"] for g in s["gas"].values())
        dry = all(d["lit"] and not d["refused"] for d in s["driers"].values())
        plant = (
            dry and all(u["on"] and not u["fault"] for u in s["units"].values()) and not (water["blocked"] or water["stopped"])
        )
        return wells and gas and plant and all(s["links"].values()) and not any(s["dark"].values()) and water["level"] < START + 5

    # what the control system can be told --------------------------------------------------------------------------------------
    def start_unit(self, thing: str) -> dict[str, Reading]:
        if thing not in UNITS:
            raise NotFor(f"{thing} isn't a compressor")
        unit, station = self.state["units"][thing], REGISTER[thing]["parent"]
        if self.state["gas"][station]["at"] >= CLEAR:
            raise Refused(f"there is gas in {station}'s building")
        if unit["fault"]:
            raise Refused(f"{thing}'s shutdown hasn't been reset")
        unit["on"] = True
        return {f"{thing}.tripped": False}

    def start_pump(self, thing: str) -> dict[str, Reading]:
        if thing != PUMP:
            raise NotFor(f"{thing} isn't a pump")
        if self.state["water"]["blocked"]:
            raise Refused(f"{thing} is blocked")
        self.state["water"] |= {"stopped": False, "on": True}
        return {f"{thing}.running": True}

    def open_pad(self, thing: str) -> dict[str, Reading]:
        if thing not in PADS:
            raise NotFor(f"{thing} isn't a pad")
        if not self._heard(thing):
            raise Refused(f"{thing} can't be reached: {REGISTER[thing]['radio_by']} is down")
        if self.state["dark"][thing]:
            raise Refused(f"{thing} has no power")
        wells = [w for w in WELLS if REGISTER[w]["parent"] == thing]
        for w in wells:
            self.state["wells"][w]["open"] = True
        self.state["shut"][thing] = False
        return {f"{thing}.shut": False}

    # what someone on site can do ------------------------------------------------------------------------------------------------
    def _here(self, among: dict[str, Any], thing: str, what: str) -> Any:
        if thing not in among:
            raise Refused(f"{thing} has no {what}")
        return among[thing]

    def reset(self, thing: str) -> None:
        self._here(self.state["units"], thing, "shutdown panel")["fault"] = False

    def isolate(self, thing: str) -> None:
        """Shut the gas off to the building, from outside it."""
        self._here(self.state["gas"], REGISTER[thing]["parent"], "gas to shut off")["leaks"] = 0

    def clear(self, thing: str) -> None:
        if thing != PUMP:
            raise Refused(f"{thing} isn't the disposal pump")
        if not self.state["water"]["blocked"]:
            raise Refused(f"{thing} isn't blocked")  # nobody stops a pump that runs to clear it once more
        self.state["water"] |= {"blocked": False, "stopped": True}  # it is clear, and waits to be started

    def methanol(self, thing: str) -> None:
        """Thaw what is frozen on a route, and keep the rest from freezing until the frost is over."""
        for name, w in self.state["wells"].items():
            if REGISTER[name]["exposed_to"] and thing in (name, REGISTER[name]["on_route"]):
                w |= {"treated": True, "frozen": False}

    def repair_radio(self, thing: str) -> None:
        self._here(self.state["links"], thing, "radio")
        self.state["links"][thing] = True

    def calibrate(self, thing: str) -> None:
        self._here(self.state["wells"], thing, "gauge").update(drift=0.0, drifting=0.0)

    def relight(self, thing: str) -> None:
        """Light the reboiler's burner again."""
        self._here(self.state["driers"], REGISTER[thing]["parent"], "burner")["lit"] = True

    # what goes wrong ----------------------------------------------------------------------------------
    def unit_trips(self, thing: str) -> None:
        self.state["units"][thing] |= {"on": False, "fault": True}

    def cold_front(self, thing: str, low: int, hours: int) -> None:
        self.state["weather"] |= {"low": float(low), "left": 60 * hours}

    def disposal_fails(self, thing: str) -> None:
        self.state["water"] |= {"on": False, "blocked": True}

    def power_dip(self, thing: str, minutes: int) -> None:
        self.state["dark"][thing] = minutes

    def tower_down(self, thing: str) -> None:
        self.state["links"][thing] = False

    def gas_leak(self, thing: str, per_minute: int) -> None:
        self.state["gas"][REGISTER[thing]["parent"]]["leaks"] = per_minute

    def trips_into_gas(self, thing: str, per_minute: int) -> None:
        """The unit trips by itself, and what broke in it lets gas out: three minutes later the first of it is at the detector."""
        self.unit_trips(thing)
        self.state["gas"][REGISTER[thing]["parent"]] |= {"at": -3.0 * per_minute, "leaks": per_minute}

    def gauge_drifts(self, thing: str, psi_per_minute: int) -> None:
        """The casing gauge reads lower and lower, and the well is fine."""
        self.state["wells"][thing] |= {"drift": 1.0, "drifting": float(psi_per_minute)}

    def burner_out(self, thing: str) -> None:
        """The dehydrator's reboiler goes cold, and the gas gets wetter and wetter."""
        self.state["driers"][REGISTER[thing]["parent"]]["lit"] = False


SITE = Northfield
