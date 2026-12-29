"""A gas lift field: wells on pads, compressor stations, a water disposal system, power lines, radio towers and the weather.

``register/`` says what there is and what hangs on what, so a well added there is a well here; ``grow.py`` writes one of any size.
Each well is lifted by gas from its station's header, held open by its pad's power, and heard over its side's tower. A unit that
trips lowers the header, so every well on it makes less. A pad that loses power shuts its wells, and they stay shut until they are
opened again. All the wells' water goes through one tank and one pump. A pad's readings come by radio, every few minutes, and
not at all while its tower is down.

Each week one well is worked on for a day shift, as planned, and its mode says so.
"""

from __future__ import annotations

import csv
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


def _of(kind: str) -> list[str]:
    return [n for n, e in REGISTER.items() if e["kind"] == kind]


WELLS, PADS, UNITS, STATIONS, TOWERS = map(_of, ("well", "pad", "compressor", "station", "tower"))
[PUMP], [TANK], [WEATHER], [FIELD] = map(_of, ("pump", "tank", "weather", "production"))
DETECTOR = {REGISTER[d]["parent"]: d for d in _of("detector")}


def _between(well: str, what: str, low: float, high: float) -> float:
    """A number that is this well's own and never changes."""
    return low + (high - low) * (zlib.crc32(f"{what}/{well}".encode()) % 1000) / 999


OIL = {w: round(_between(w, "oil", 40, 260)) for w in WELLS}  # bbl/d
WATER = {w: OIL[w] * _between(w, "water", 1, 3) for w in WELLS}  # bbl/d
FLOWING = {w: _between(w, "flowing", 150, 210) for w in WELLS}  # psi at the wellhead
FREEZES = {w: _between(w, "freezes", 30, 100) for w in WELLS}  # minutes of hard frost that a well's line can take
PLAN = round(0.97 * sum(OIL.values()), -1)

LIFT = 500.0  # Mscf/d that each well is given
SPARE = 1.05  # what a station's units give together, of what its wells ask: next to nothing to spare
HEADER, SHORT = 1190.0, 300.0  # psi in the header, and how much of it goes if all the gas does
CASING = 0.8  # of the header's pressure
SHUT_IN = 480.0  # psi at the wellhead of a well that can't flow
RPM, VOLTS = 1180.0, 480.0
TANK_HOLDS = 160 * sum(WATER.values()) / 1440  # bbl: what the whole field makes in 160 minutes
PUMPS = 1.5 * sum(WATER.values()) / 1440  # bbl a minute
START, STOP, HIGH, ROOM = 60.0, 30.0, 90.0, 70.0  # % in the tank: the pump starts and stops, the wells are shut in and let go
UNITS_OF = {s: [u for u in UNITS if REGISTER[u]["parent"] == s] for s in STATIONS}
WELLS_OF = {s: [w for w in WELLS if REGISTER[w]["lift_gas_from"] == s] for s in STATIONS}
TRIPS_AT, CLEAR = 40.0, 5.0  # %LEL at which the safety system stops the station, and at which it can start again
FROST, THAW = 20.0, 36.0  # °F
POLL = 10  # minutes between two readings of a well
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
    }
    upsets = {
        name: name
        for name in (
            "unit_trips", "cold_front", "disposal_fails", "power_dip", "tower_down", "gas_leak", "trips_into_gas", "gauge_drifts",
        )
    }

    # how it stands --------------------------------------------------------------------------------------------------------
    def begin(self) -> dict[str, Any]:
        well = {"open": True, "frozen": False, "frost": 0, "treated": False, "drift": 0.0, "drifting": 0.0}
        return {
            "wells": {w: well | {"flow": OIL[w], "tubing": FLOWING[w], "casing": HEADER * CASING} for w in WELLS},
            "units": {u: {"on": True, "fault": False, "rpm": RPM} for u in UNITS},
            "headers": dict.fromkeys(STATIONS, HEADER),
            "gas": {s: {"at": 0.0, "leaks": 0} for s in STATIONS},
            "dark": dict.fromkeys(PADS, 0),  # minutes without power that are left
            "shut": dict.fromkeys(PADS, False),  # since the last dip, until somebody opens the pad
            "links": dict.fromkeys(TOWERS, True),
            "water": {"level": 45.0, "on": False, "blocked": False, "stopped": False, "shut_in": False},
            "weather": {"temp": 50.0, "low": 0.0, "left": 0},
            "said": {},  # what the control system last heard by radio
        }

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
            for u in units:
                s["units"][u]["rpm"] = toward(s["units"][u]["rpm"], RPM if s["units"][u]["on"] else 0.0, 1)
            asks = LIFT * sum(map(self._flows, WELLS_OF[station]))
            gives = SPARE * LIFT * len(WELLS_OF[station]) * sum(s["units"][u]["on"] for u in units) / len(units)
            short = max(0.0, 1 - gives / asks) if asks else 0.0
            s["headers"][station] = toward(s["headers"][station], HEADER - SHORT * short, 8)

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
        w["casing"] = toward(w["casing"], 0.0 if worked_on else self.state["headers"][e["lift_gas_from"]] * CASING, 10)
        lift = max(0.0, 1 - 6 * max(0.0, 1 - w["casing"] / (HEADER * CASING)))
        flows = self._flows(name)
        w["flow"] = toward(w["flow"], OIL[name] * lift * (1 + self.daily(0.02)) if flows else 0.0, 12)
        w["tubing"] = toward(w["tubing"], 0.0 if worked_on else FLOWING[name] if flows else SHUT_IN, 10)
        w["drift"] = min(w["drift"] + w["drifting"], 300.0)

    def _water(self) -> None:
        t = self.state["water"]
        if t["blocked"] or t["stopped"]:
            t["on"] = False
        elif t["level"] >= START:
            t["on"] = True
        elif t["level"] <= STOP:
            t["on"] = False
        comes = sum(WATER[n] * w["flow"] / OIL[n] for n, w in self.state["wells"].items()) / 1440
        t["level"] = min(100.0, max(0.0, t["level"] + 100 * (comes - (PUMPS if t["on"] else 0.0)) / TANK_HOLDS))
        t["shut_in"] = t["level"] >= HIGH or (t["shut_in"] and t["level"] > ROOM)

    # what the instruments say -----------------------------------------------------------------------------------------------
    def _polled(self, every: bool = False) -> dict[str, Reading]:
        """What came by radio this minute: each pad's power, and one well in ten of those whose tower is up, or ``every`` one."""
        s, out = self.state, dict[str, Reading]()
        for pad in filter(self._heard, PADS):
            out[f"{pad}.volts"] = 0.0 if s["dark"][pad] else round(VOLTS + self.noise(f"{pad}.volts", 3), 1)
            out[f"{pad}.shut"] = s["shut"][pad]
        for i, name in enumerate(WELLS):
            if (not every and (self.at // STEP + i) % POLL) or not self._heard(REGISTER[name]["parent"]):
                continue
            w = s["wells"][name]
            out[f"{name}.casing_p"] = round(w["casing"] - w["drift"] + self.noise(f"{name}.casing_p", 4), 1)
            out[f"{name}.tubing_p"] = round(w["tubing"] + self.noise(f"{name}.tubing_p", 4), 1)
            out[f"{name}.flow"] = max(0.0, round(w["flow"] + self.noise(f"{name}.flow", 2), 1))
            out[f"{name}.open"] = bool(w["open"] and not s["water"]["shut_in"] and not self._worked_on(name))
        return out

    def _wired(self) -> dict[str, Reading]:
        """What the control system hears without the radio."""
        s, out = self.state, dict[str, Reading]()
        out[f"{WEATHER}.temp"] = round(s["weather"]["temp"] + self.noise("temp", 0.5), 1)
        made = sum(w["flow"] for w in s["wells"].values())
        out |= {f"{FIELD}.rate": round(made), f"{FIELD}.plan": PLAN, f"{FIELD}.of_plan": round(100 * made / PLAN, 1)}
        for tower, up in s["links"].items():
            out[f"{tower}.link"] = up
        for station in STATIONS:
            out[f"{station}.header_p"] = round(s["headers"][station] + self.noise(f"{station}.header_p", 4), 1)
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

    def readings(self) -> dict[str, Reading]:
        """All of it, also what a field that has just begun hasn't heard by radio yet."""
        return self._polled(every=True) | self.state["said"] | self._wired()

    def until(self, at: float) -> Iterator[tuple[float, dict[str, Reading]]]:
        """As the kit's, but with only what was heard in that minute, or a month would be ten million readings."""
        for now, _ in super().until(at):
            yield now, self._polled() | self._wired()

    def well(self) -> bool:
        s, water = self.state, self.state["water"]
        wells = all(
            self._worked_on(n, after=AFTER) or (self._flows(n) and w["flow"] > 0.85 * OIL[n] and not w["drifting"])
            for n, w in s["wells"].items()
        )
        gas = all(g["at"] < CLEAR and not g["leaks"] for g in s["gas"].values())
        plant = all(u["on"] and not u["fault"] for u in s["units"].values()) and not (water["blocked"] or water["stopped"])
        return wells and gas and plant and all(s["links"].values()) and not any(s["dark"].values()) and water["level"] < START + 5

    # what the control system can be told --------------------------------------------------------------------------------------
    def start_unit(self, thing: str) -> dict[str, Reading]:
        if thing not in UNITS:
            raise Refused(f"{thing} isn't a compressor")
        unit, station = self.state["units"][thing], REGISTER[thing]["parent"]
        if self.state["gas"][station]["at"] >= CLEAR:
            raise Refused(f"there is gas in {station}'s building")
        if unit["fault"]:
            raise Refused(f"{thing}'s shutdown hasn't been reset")
        unit["on"] = True
        return {f"{thing}.tripped": False}

    def start_pump(self, thing: str) -> dict[str, Reading]:
        if thing != PUMP:
            raise Refused(f"{thing} isn't a pump")
        if self.state["water"]["blocked"]:
            raise Refused(f"{thing} is blocked")
        self.state["water"] |= {"stopped": False, "on": True}
        return {f"{thing}.running": True}

    def open_pad(self, thing: str) -> dict[str, Reading]:
        if thing not in PADS:
            raise Refused(f"{thing} isn't a pad")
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


SITE = Northfield
