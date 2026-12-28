"""The aircraft of Harbor: the airport's own flights in the air and on the ground, what passes by, and what is stuck on a runway.

The world's flights are times at a gate. This gives each an aircraft that comes in before it and flies off after it. The
aircraft follow the world and change nothing in it: a runway that is shut holds them up here, as it holds up the gates there.

Each of the airport's own is a ``move`` in the world's state: the way it goes, and how many minutes it has come along that. A way
is a list of places with the minute it is at each, and everything between is worked out. What passes by comes from
the seed and the time alone. Every address begins with f8, which no country's do, so none is a real aircraft's.
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kit"))
from sensors import Craft, chance  # noqa: E402

HERE = Path(__file__).resolve().parent
Point = tuple[float, float]  # nautical miles east and north of the ramp
Way = list[tuple[float, float, float, float]]  # minute, east, north, feet above the ground
Move = dict[str, Any]

OUT_SHORT, OUT_END = 6, 20  # minutes after it left its gate that a departure is at the runway, and out of sight
# minutes after it came into sight that an arrival is where it may hold, on its final, and at its gate
IN_FIX, IN_FINAL, IN_GATE = 11, 14, 23
AHEAD = 60 + IN_GATE  # minutes before its flight leaves that an aircraft comes into sight: it is an hour at the gate
FAR = 45.0  # nautical miles from the airport at which its own flights come into sight
APART = 3  # minutes between two aircraft on a runway
CIRCLE, GIVES_UP = 4, 40  # minutes of one turn in the hold, and after how many an arrival goes elsewhere
LOW = 3000.0  # feet on the final and in the lowest place of the hold


# where things are ---------------------------------------------------------------------------------------------------------
@cache
def _places() -> dict[str, list[list[float]]]:
    out = {}
    for f in json.loads((HERE / "register" / "places.geojson").read_text())["features"]:
        c, kind = f["geometry"]["coordinates"], f["geometry"]["type"]
        out[f["properties"]["element"]] = [c] if kind == "Point" else c[0][:-1] if kind == "Polygon" else c
    return out


@cache
def _middle() -> Point:
    ring = _places()["RAMP"]
    return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)


def flat(p: list[float]) -> Point:
    lon, lat = _middle()
    return (p[0] - lon) * 60 * math.cos(math.radians(lat)), (p[1] - lat) * 60


def on_earth(x: float, y: float) -> Point:
    lon, lat = _middle()
    return lon + x / 60 / math.cos(math.radians(lat)), lat + y / 60


def _along(a: Point, b: Point, part: float) -> Point:
    return a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part


def _toward(bearing: float, miles: float) -> Point:
    return miles * math.sin(math.radians(bearing)), miles * math.cos(math.radians(bearing))


@cache
def _runway(runway: str) -> tuple[Point, Point]:
    """Where a runway begins and ends for traffic that goes west, as all of it does here."""
    west, east = _places()[f"RWY-{runway}"]
    return flat(east), flat(west)


@cache
def _taxi(gate: str, runway: str, part: float) -> tuple[Point, Point, Point]:
    """From a gate over the ramp to the taxiway beside a runway, and along it to beside a place on the runway."""
    begins, ends = _runway(runway)
    side = -0.1 if begins[1] > 0 else 0.1  # the taxiway is between the runway and the gates
    g, on = flat(_places()[gate][0]), _along(begins, ends, part)
    way = (g[0] - begins[0]) / (ends[0] - begins[0])
    joins = _along(begins, ends, way)
    return g, (joins[0], joins[1] + side), (on[0], on[1] + side)


# the ways -----------------------------------------------------------------------------------------------------------------
@cache
def way_out(gate: str, runway: str, bearing: float) -> Way:
    g, joins, short = _taxi(gate, runway, 0.0)
    begins, ends = _runway(runway)
    lifts, far = _along(begins, ends, 0.75), _toward(bearing, FAR)
    turns = _along(begins, ends, 4.0)
    return [
        (0, *g, 0), (2, *joins, 0), (OUT_SHORT, *short, 0), (OUT_SHORT + 0.5, *begins, 0), (OUT_SHORT + 1.2, *lifts, 0),
        (OUT_SHORT + 3.5, *turns, 5000), (OUT_END, *far, 24000),
    ]  # fmt: skip


@cache
def _fix(bearing: float) -> Point:
    """Where arrivals wait: one place in the northeast, and one in the southeast."""
    return (15.0, 7.0) if math.cos(math.radians(bearing)) >= 0 else (15.0, -7.0)


@cache
def way_in(gate: str, runway: str, bearing: float) -> Way:
    g, joins, clear = _taxi(gate, runway, 0.8)
    begins, ends = _runway(runway)
    final = (9.0, 0.0)  # between the two runways, so that either can still be taken there
    return [
        (0, *_toward(bearing, FAR), 14000), (IN_FIX, *_fix(bearing), 6000), (IN_FINAL, *final, LOW),
        (IN_FINAL + 4, *_along(begins, ends, 0.1), 0), (IN_FINAL + 4.8, *_along(begins, ends, 0.8), 0),
        (IN_FINAL + 5.3, *clear, 0), (IN_FINAL + 7.5, *joins, 0), (IN_GATE, *g, 0),
    ]  # fmt: skip


@cache
def way_elsewhere(bearing: float) -> Way:
    return [(0, *_fix(bearing), 6000), (12, *_toward(bearing, 1.6 * FAR), 20000)]


def _way(m: Move) -> Way:
    if m["way"] == "elsewhere":
        return way_elsewhere(m["bearing"])
    return (way_out if m["way"] == "out" else way_in)(m["gate"], m["runway"], m["bearing"])


def _at(way: Way, minute: float) -> tuple[float, float, float]:
    for a, b in zip(way, way[1:], strict=False):
        if minute <= b[0]:
            part = max(0.0, (minute - a[0]) / (b[0] - a[0]))
            return tuple(a[i] + (b[i] - a[i]) * part for i in (1, 2, 3))  # type: ignore[return-value]
    return way[-1][1:]


# a minute -----------------------------------------------------------------------------------------------------------------
def leaves(gate: str, flight: str, seed: str, runway: str) -> Move:
    return {"way": "out", "gate": gate, "flight": flight, "runway": runway, "bearing": bearing(seed, flight, "out"), "at": 0}


def comes(gate: str, flight: str, seed: str, runway: str) -> Move:
    return {"way": "in", "gate": gate, "flight": flight, "runway": runway, "bearing": bearing(seed, flight, "in"), "at": 0}


def bearing(seed: str, flight: str, way: str) -> float:
    return round(chance(seed, flight, way) * 72) * 5.0  # of 73 ways, so that each is worked out once


def step(moves: list[Move], used: dict[str, float], runways: list[str], minute: float) -> list[Move]:
    """One minute of all of them. ``runways`` are those that are open, and ``used`` has when each was last given."""

    def given(m: Move) -> bool:
        free = [r for r in runways if minute - used.get(r, -APART) >= APART]
        if m["way"] == "out" and m["runway"] not in free:
            return False  # it stands at that one
        if not free:
            return False
        m["runway"] = m["runway"] if m["runway"] in free else free[0]
        used[m["runway"]] = minute
        return True

    out = []
    for m in moves:
        if m["way"] == "out" and m["at"] == OUT_SHORT:
            goes = given(m)
        elif m["way"] == "in" and m["at"] == IN_FIX:
            held = m.get("held", 0)
            goes = held % CIRCLE == 0 and given(m)
            if not goes:
                if held == 0:
                    taken = {
                        o.get("level") for o in moves if o is not m and _waits(o) and _fix(o["bearing"]) == _fix(m["bearing"])
                    }
                    m["level"] = next(n for n in range(len(moves) + 1) if n not in taken)
                m["held"] = held + 1
                if held >= GIVES_UP and held % CIRCLE == 0:
                    m |= {"way": "elsewhere", "at": 0}
                    goes = True
        else:
            goes = True
            if m["way"] == "in" and IN_FINAL <= m["at"] < IN_FINAL + 4 and runways and m["runway"] not in runways:
                m["runway"] = runways[0]  # it was shut in front of it
        m["at"] += goes
        m["goes"] = bool(goes)
        if m["at"] <= _way(m)[-1][0]:
            out.append(m)
    return out


def _waits(m: Move) -> bool:
    return bool(m["way"] == "in" and m["at"] == IN_FIX and m.get("held") and not m["goes"])


def _holds(m: Move, minute: float) -> tuple[float, float, float]:
    """In the hold: a circle that begins and ends at the fix, each aircraft on a level of its own, a thousand feet apart."""
    x, y = _fix(m["bearing"])
    turn = math.tau * minute / CIRCLE
    wide = 1.5 + 0.4 * m["level"]  # the higher ones fly wider, so that a map shows each
    return x + wide * math.sin(turn), y + wide * (1 - math.cos(turn)), 6000 + 1000.0 * m["level"] * min(1.0, max(0.0, minute / 2))


# where they are ------------------------------------------------------------------------------------------------------------
Track = Callable[[float], tuple[float, float, float]]


def craft(track: Track, minute: float, flight: str, seed: str, **more: Any) -> Craft:
    """An aircraft on its way: its speed, heading and climb come from where it is a moment before and after."""
    (x, y, up), a, b = track(minute), track(minute - 0.05), track(minute + 0.05)
    east, north = b[0] - a[0], b[1] - a[1]
    lon, lat = on_earth(x, y)
    moved = math.hypot(east, north)
    n = int(chance(seed, flight, "number") * 900) + 100
    address = f"f8{int(chance(seed, flight, 'address') * 65536):04x}"
    return Craft(
        **{
            "address": address, "label": f"HARB{n}", "lon": lon, "lat": lat, "altitude_ft": up, "speed_kt": moved * 600,
            "heading_deg": math.degrees(math.atan2(east, north)) % 360 if moved > 1e-6 else 280.0,
            "climb_fpm": (b[2] - a[2]) * 10, "on_ground": up <= 0,
            "squawk": f"{int(chance(seed, flight, 'code') * 3584) + 512:04o}",
        } | more
    )  # fmt: skip


def own(moves: list[Move], seed: str, part: float) -> list[Craft]:
    """The airport's own flights, ``part`` of a minute after the last step."""
    out = []
    for m in moves:
        way, goes = _way(m), m.get("goes", True)
        if _waits(m):
            out.append(craft(lambda t, m=m: _holds(m, t), m["held"] - 1 + part, m["flight"], seed))
            continue
        # it is on its way from where the step before left it, or stands
        minute = m["at"] - 1 + part if goes else float(m["at"])
        track: Track = (lambda t, w=way: _at(w, t)) if goes else (lambda t, w=way, at=minute: _at(w, at))
        out.append(craft(track, minute, m["flight"], seed))
    return out


def stuck(runway: str, since: int, seed: str) -> Craft:
    """An aircraft that stopped on a runway, and hears nobody."""
    begins, ends = _runway(runway)
    x, y = _along(begins, ends, 0.55)
    return craft(lambda t: (x, y, 0.0), 0, f"stuck/{runway}/{since}", seed)


def passing(seed: str, at: float, light: bool) -> list[Craft]:
    """What passes by: airliners up high at all hours, and small aircraft down low by day. Half of those have no ADS-B, and half
    of these no transponder either, so that a radar alone sees them."""
    out = []
    minute = at / 60
    for kind, every, knots, reach in (("high", 6, 450.0, 110.0), ("low", 12, 105.0, 40.0)):
        lasts = 2 * reach / knots * 60
        first = int((minute - lasts) // every)
        for n in range(first, int(minute // every) + 1):
            name, along = f"{kind}/{n}", minute - n * every
            if along > lasts or (kind == "low" and (not light or chance(seed, name, "goes") < 0.4)):
                continue
            to, side = chance(seed, name, "to") * 360, 25 * (2 * chance(seed, name, "side") - 1)
            side += math.copysign(6, side) if kind == "low" else 0  # clear of the airport's own
            dx, dy = _toward(to, 1.0)
            level = round(chance(seed, name, "level") * 9)
            up = 30000 + 1000 * level if kind == "high" else 1500 + 500 * level

            def track(
                t: float, p: Point = (dx, dy), v: Point = (knots, reach), h: Point = (side, up)
            ) -> tuple[float, float, float]:
                far = t / 60 * v[0] - v[1]
                return p[0] * far + p[1] * h[0], p[1] * far - p[0] * h[0], h[1]

            more: dict[str, Any] = {}
            if kind == "low":
                has = chance(seed, name, "has")
                more = {"squawk": "1200", "says_where": has < 0.5, "transponder": has < 0.75}
                more["label"] = f"HARBG{int(has * 100):02d}"
            out.append(craft(track, along, name, seed, **more))
    return out
