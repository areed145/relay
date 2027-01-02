"""Two pumped wells that fill a small tank, a transfer pump that empties it, and the power they all run on.

A pump that stops lets its well's flow and pressure fall. A transfer pump that stops lets the tank rise, and near the top the
control system shuts the wells in, until there is room again. A power dip drops out every pump, and none starts again by itself.
Once a week one well is stopped for planned work, and its mode says so.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kit"))
from world import NotFor, Reading, Refused, World, toward  # noqa: E402

MAKES = {"W-1": 320.0, "W-2": 210.0}  # bbl/d
FLOWING, STATIC = 180.0, 60.0  # psi at the wellhead
BBL_PER_FT = 5.0
EMPTIES = 2.0  # bbl/min, the transfer pump
START, STOP, SHUT_IN, ROOM = 12.0, 6.0, 17.0, 13.0  # ft in the tank
VOLTS = 480.0
WORK = "W-2", 3 * 60, 6 * 60  # planned work on this well once a week, from and until these minutes of the week
SAID = 10  # minutes that its mode says so before the pump is stopped, and after it runs again
FLOW, PRESSURE = 8.0, 10.0  # minutes to come most of the way


class Toy(World):
    tags = {
        **{
            f"{w}.{what}": unit
            for w in MAKES
            for what, unit in (("flow", "bbl/d"), ("tubing_p", "psi"), ("running", ""), ("mode", ""))
        },
        "TANK.level": "ft",
        "TP-1.running": "",
        "TP-1.fault": "",
        "PWR.volts": "V",
    }
    orders = {"pump.start": "start"}
    by_hand = {"reset": "reset", "calibrate": "calibrate", "clear": "clear"}
    upsets = {name: name for name in ("overload", "transfer_fails", "power_dip", "gauge_drifts")}

    def begin(self) -> dict[str, Any]:
        well = {"on": True, "overload": False, "flow": 0.0, "pressure": FLOWING, "drift": 0.0, "drifting": 0.0}
        return {
            "wells": {w: well | {"flow": q} for w, q in MAKES.items()},
            "level": 9.0,
            "shut_in": False,  # by the control system, for want of room
            "transfer": {"on": False, "blocked": False, "dropped": False},
            "week": -2
            * 1440
            % 10080,  # minutes into the week. Thirty days of history end as one begins, and no upset comes that early
            "dark": 0,  # minutes of the dip that are left
        }

    def step(self) -> None:
        s, power = self.state, self.state["dark"] <= 0
        s["dark"] = max(0, s["dark"] - 1)
        s["week"] = (s["week"] + 1) % 10080
        for name, w in s["wells"].items():
            if not power:
                w["on"] = False
            makes = w["on"] and not s["shut_in"] and not self.worked_on(name)
            target = MAKES[name] * (1 + self.daily(0.03)) if makes else 0.0
            w["flow"] = toward(w["flow"], target, FLOW)
            w["pressure"] = toward(w["pressure"], FLOWING if makes else STATIC, PRESSURE)
            w["drift"] = min(w["drift"] + w["drifting"], 150.0)
        pump = s["transfer"]
        if not power:
            pump["dropped"] = True
        if pump["blocked"] or pump["dropped"]:
            pump["on"] = False
        elif s["level"] >= START:
            pump["on"] = True
        elif s["level"] <= STOP:
            pump["on"] = False
        comes = sum(w["flow"] for w in s["wells"].values()) / 1440
        s["level"] = max(0.0, s["level"] + (comes - (EMPTIES if pump["on"] else 0.0)) / BBL_PER_FT)
        s["shut_in"] = s["level"] >= SHUT_IN or (s["shut_in"] and s["level"] > ROOM)

    def worked_on(self, well: str, give: int = 0) -> bool:
        return well == WORK[0] and WORK[1] - give <= self.state["week"] < WORK[2] + give

    def readings(self) -> dict[str, Reading]:
        s, out = self.state, dict[str, Reading]()
        for name, w in s["wells"].items():
            out[f"{name}.flow"] = max(0.0, round(w["flow"] + self.noise(f"{name}.flow", 4), 1))
            out[f"{name}.tubing_p"] = max(0.0, round(w["pressure"] - w["drift"] + self.noise(f"{name}.tubing_p", 2), 1))
            out[f"{name}.running"] = bool(w["on"] and not s["shut_in"] and not self.worked_on(name))
            out[f"{name}.mode"] = "workover" if self.worked_on(name, SAID) else "producing"
        out["TANK.level"] = round(s["level"] + self.noise("TANK.level", 0.05), 2)
        out["TP-1.running"] = bool(s["transfer"]["on"])
        out["TP-1.fault"] = bool(s["transfer"]["blocked"] or s["transfer"]["dropped"])
        out["PWR.volts"] = round((VOLTS if s["dark"] <= 0 else 0.0) + self.noise("PWR.volts", 3), 1) if s["dark"] <= 0 else 0.0
        return out

    def well(self) -> bool:
        s = self.state
        fine = all(w["on"] and w["flow"] > 0.8 * MAKES[n] and not w["drift"] and not w["overload"] for n, w in s["wells"].items())
        pump = s["transfer"]
        return fine and not (pump["blocked"] or pump["dropped"] or s["shut_in"] or s["dark"]) and s["level"] < START + 1

    # what the control system can be told --------------------------------------------------------------------------------
    def start(self, thing: str) -> dict[str, Reading]:
        s = self.state
        if thing != "TP-1" and thing not in s["wells"]:
            raise NotFor(f"{thing} has no pump")
        if s["dark"]:
            raise Refused("there is no power")
        if thing == "TP-1":
            if s["transfer"]["blocked"]:
                raise Refused("TP-1 is blocked")
            s["transfer"]["dropped"] = False
            s["transfer"]["on"] = True
            return {"TP-1.running": True}
        w = s["wells"][thing]
        if w["overload"]:
            raise Refused(f"{thing}'s overload hasn't been reset")
        w["on"] = True
        return {f"{thing}.running": True}

    # what someone on site can do ----------------------------------------------------------------------------------------
    def reset(self, thing: str) -> None:
        if thing not in self.state["wells"]:
            raise Refused(f"{thing} has no overload to reset")
        self.state["wells"][thing]["overload"] = False

    def calibrate(self, thing: str) -> None:
        if thing not in self.state["wells"]:
            raise Refused(f"{thing} has no gauge to calibrate")
        self.state["wells"][thing] |= {"drift": 0.0, "drifting": 0.0}

    def clear(self, thing: str) -> None:
        self.state["transfer"]["blocked"] = False
        self.state["transfer"]["dropped"] = True  # it is clear, and waits to be started

    # what goes wrong ------------------------------------------------------------------------------------------------------
    def overload(self, thing: str) -> None:
        self.state["wells"][thing] |= {"on": False, "overload": True}

    def transfer_fails(self, thing: str) -> None:
        self.state["transfer"] |= {"on": False, "blocked": True}

    def power_dip(self, thing: str, minutes: int) -> None:
        self.state["dark"] = minutes

    def gauge_drifts(self, thing: str, psi_per_minute: int) -> None:
        """The gauge reads lower and lower, and the well is fine."""
        self.state["wells"][thing] |= {"drift": 1.0, "drifting": float(psi_per_minute)}


SITE = Toy
