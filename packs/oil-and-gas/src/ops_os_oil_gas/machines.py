"""Machines: a compressor stage's efficiency, and vibration against the standard's zones."""

from __future__ import annotations

import math
from datetime import timedelta
from typing import Any, Literal, Self

from pydantic import Field, model_validator
from seer.methods import Example, Inputs, Method, NotEnough, Series
from seer.methods.base import Number, Time
from seer.methods.builtin import as_of, on
from seer.methods.comparing import by_day, difference, judged, mean
from seer.methods.stats import LEVEL, median

from .gas import ATM, rankine
from .wells import _flat


class StageIn(Inputs):
    suction_pressure: Series = Field(description="psig")
    discharge_pressure: Series = Field(description="psig")
    suction_temperature: Series = Field(description="°F, at the stage's own inlet, so after the cooler before it")
    discharge_temperature: Series = Field(description="°F")
    kind: Literal["centrifugal", "reciprocating"] = Field(description="A stage with an impeller, or one with a piston and valves")
    heat_ratio: Number = Field(gt=1.05, lt=1.7, description="The gas's ratio of specific heats, about 1.27 for a lean gas")
    clean_from: Time | None = Field(None, description="Start of a time it is known to have run well, to compare with")
    clean_until: Time | None = Field(None, description="End of that time")
    days: int = Field(7, ge=5, le=60, description="How many of the last running days to judge")
    tolerance_points: Number = Field(3, ge=0, description="The smallest loss of efficiency that matters, in percentage points")

    @model_validator(mode="after")
    def _both(self) -> Self:
        if (self.clean_from is None) != (self.clean_until is None):
            raise ValueError("give both clean_from and clean_until, or neither")
        return self


def stage_efficiency(ratio: float, t1: float, t2: float, k: float, kind: str) -> float:
    """From absolute temperatures, as an ideal gas: polytropic for an impeller, adiabatic for a piston."""
    ideal = (k - 1) / k
    if kind == "centrifugal":
        return ideal * math.log(ratio) / math.log(t2 / t1)
    return float(t1 * (ratio**ideal - 1) / (t2 - t1))


def compressor_stage(x: StageIn) -> dict[str, Any]:
    within = timedelta(hours=1)
    others = [s.points() for s in (x.discharge_pressure, x.suction_temperature, x.discharge_temperature)]
    seen: dict[str, list[tuple[float, float, float, float]]] = {}
    low_ratio = impossible = 0
    for t, ps in x.suction_pressure.points():
        pd, ts, td = (as_of(o, t, within) for o in others)
        if pd is None or ts is None or td is None:
            continue
        ratio = (pd + ATM) / max(ps + ATM, 1.0)
        if ratio < 1.2:  # stopped, or its gas goes round
            low_ratio += 1
            continue
        t1, t2 = rankine(ts), rankine(td)
        e = stage_efficiency(ratio, t1, t2, x.heat_ratio, x.kind) if t2 > t1 + 5 else 9.0
        if e > 1.0:  # a gauge is wrong, or it has only just started
            impossible += 1
            continue
        seen.setdefault(on(t), []).append((e, ratio, ts, td))
    good = sum(map(len, seen.values()))
    if impossible > good:
        raise NotEnough(
            f"{impossible} of its {impossible + good} running readings give an efficiency above 100%, which can't be. Check the "
            "temperatures, their places and the heat ratio."
        )
    days = [(d, [median([v[i] for v in vs]) for i in range(4)]) for d, vs in seen.items()]
    late = days[-x.days :]
    if len(late) < 5:
        why = f" It was stopped or recycling in {low_ratio} readings." if low_ratio else ""
        raise NotEnough(f"There are {len(late)} days of running with all four readings, and it takes five.{why}")
    now = mean([v[0] for _, v in late]) * 100
    ratio, ts, td = (mean([v[i] for _, v in late]) for i in (1, 2, 3))
    word = "Polytropic" if x.kind == "centrifugal" else "Adiabatic"
    says = f"{word} efficiency is {now:.1f}% over the last {len(late)} running days, at a ratio of {ratio:.2f}."
    out: dict[str, Any] = {}
    if x.clean_from and x.clean_until:
        clean = [v for d, v in days[: -x.days] if on(x.clean_from) <= d <= on(x.clean_until)]
        if len(clean) < 5:
            raise NotEnough(f"There are {len(clean)} running days in the time it ran well, and it takes five.")
        was_ratio = mean([v[1] for v in clean])
        off, give = difference([v[0] * 100 for v in clean], [v[0] * 100 for _, v in late])
        was = now - off
        same = abs(ratio / was_ratio - 1) <= 0.15
        flag = ("efficiency_drop" if off < 0 else "efficiency_rise") if judged(off, give, x.tolerance_points) else None
        says += f" It was {was:.1f}% while it ran well"
        says += f", so it changed by {off:+.1f} points ({off - give:+.1f} to {off + give:+.1f})."
        if not flag:
            says += " That is too little to matter, or can be chance."
        if not same:
            says += f" But its ratio was {was_ratio:.2f} then, and efficiency changes with it."
        out = {"expected": was, "low": was - give, "high": was + give, "level": LEVEL, "flag": flag, "same_ratio": same}
    ideal = rankine(ts) * ratio ** ((x.heat_ratio - 1) / x.heat_ratio) - 459.67
    same_ratio = out.pop("same_ratio", None)
    return {
        "value": now,
        "unit": "%",
        "says": says,
        **out,
        "basis": f"{word.lower()} efficiency from pressures and temperatures as an ideal gas with a heat ratio of "
        f"{x.heat_ratio:g}. "
        "Compare it with itself; against a maker's figure, real gas and heat lost can be several points",
        "detail": {
            "ratio": ratio,
            "suction_f": ts,
            "discharge_f": td,
            "discharge_f_if_perfect": ideal,
            "same_ratio": same_ratio,
            "readings_not_running": low_ratio,
            "readings_impossible": impossible,
            "days": len(late),
        },
    }


# -- vibration ----------------------------------------------------------------------------------------------------------------
# ISO 20816-3: where zones A, B and C end, in mm/s RMS of velocity on the bearing housings
ZONES = {
    ("over 300 kW", "rigid"): (2.3, 4.5, 7.1),
    ("over 300 kW", "flexible"): (3.5, 7.1, 11.0),
    ("15 to 300 kW", "rigid"): (1.4, 2.8, 4.5),
    ("15 to 300 kW", "flexible"): (2.3, 4.5, 7.1),
}
MEANS = {
    "A": "as a new machine runs",
    "B": "fine for running without a limit",
    "C": "not fit to run for long, so plan the repair",
    "D": "enough to damage it",
}


class VibrationIn(Inputs):
    vibration: Series = Field(description="Overall RMS velocity on a bearing housing. Readings while stopped are left out")
    unit: Literal["mm/s", "in/s"] = Field(description="The readings' unit, RMS and not peak")
    size: Literal["over 300 kW", "15 to 300 kW"] = Field(description="Its rated power. 300 kW is 400 hp, and 15 kW is 20 hp")
    foundation: Literal["rigid", "flexible"] = Field(description="Flexible when it moves with the machine, as many skids do")
    running_above: Number = Field(0.2, ge=0, description="mm/s. Below this it is taken to be stopped")
    days: int = Field(7, ge=1, le=60, description="How many of the last running days to judge")


def vibration_zone(x: VibrationIn) -> dict[str, Any]:
    scale = 25.4 if x.unit == "in/s" else 1.0
    days = by_day([(t, v * scale) for t, v in x.vibration.points() if v * scale > x.running_above])
    if len(days) < 3:
        raise NotEnough(f"There are {len(days)} days of running, and it takes three.")
    late = days[-x.days :]
    now = median([v for _, v in late])
    a, b, c = ZONES[x.size, x.foundation]
    zone = "A" if now < a else "B" if now < b else "C" if now < c else "D"
    earlier = [v for _, v in days[: -x.days]]
    was = median(earlier) if len(earlier) >= 7 else None
    changed = was is not None and abs(now - was) > 0.25 * b
    flag = f"zone_{zone.lower()}" if zone in "CD" else "changed" if changed else None

    def said(v: float) -> str:
        return f"{v / scale:.2g} {x.unit}"

    says = f"{said(now)} is zone {zone}: {MEANS[zone]}."
    if changed and was is not None:
        says += f" It was {said(was)} before, which is a change worth finding the cause of, whatever the zone."
    return {
        "value": now / scale,
        "unit": x.unit,
        "low": None,
        "high": b / scale,
        "flag": flag,
        "says": says,
        "basis": f"the middle of the last {len(late)} running days against the zones for machines of {x.size} on a "
        f"{x.foundation} "
        "foundation; a change counts from a quarter of where zone B ends",
        "detail": {
            "zone": zone,
            "zones_end": {k: v / scale for k, v in zip("ABC", (a, b, c), strict=True)},
            "before": None if was is None else was / scale,
            "days": len(late),
        },
    }


COMPRESSOR_STAGE = Method(
    name="compressor_stage",
    title="How efficient a compressor stage is, and whether that fell",
    takes=StageIn,
    run=compressor_stage,
    standard="Ideal gas compression, as in the GPSA Engineering Data Book, section 13",
    holds="For one stage without a cooler or a side stream inside it, while running, below about 1,500 psi.",
    needs="Five running days of both pressures and both temperatures, and the gas's heat ratio.",
    examples=(
        Example(
            "Air (k 1.4) at 60 °F compressed 4 times: a perfect stage gives 772.2 °R. At 860 °R a piston's efficiency is "
            "(772.2 - 519.67) / (860 - 519.67), 74.2%.",
            {
                "suction_pressure": _flat(0),
                "discharge_pressure": _flat(3 * ATM),
                "suction_temperature": _flat(60),
                "discharge_temperature": _flat(860 - 459.67),
                "kind": "reciprocating",
                "heat_ratio": 1.4,
            },
            {"value": 74.2, "flag": None},
        ),
        Example(
            "The same through an impeller: 0.2857 x ln 4 / ln (860 / 519.67) is 78.6%.",
            {
                "suction_pressure": _flat(0),
                "discharge_pressure": _flat(3 * ATM),
                "suction_temperature": _flat(60),
                "discharge_temperature": _flat(860 - 459.67),
                "kind": "centrifugal",
                "heat_ratio": 1.4,
            },
            {"value": 78.6, "flag": None},
        ),
    ),
)
VIBRATION_ZONE = Method(
    name="vibration_zone",
    title="Whether a machine's vibration is acceptable",
    takes=VibrationIn,
    run=vibration_zone,
    standard="ISO 20816-3 (before, ISO 10816-3)",
    holds="For rotating machines of 15 kW and more at 120 to 30,000 rpm, measured on the bearing housings. Not for reciprocating "
    "compressors or engines, which ISO 20816-8 and their makers' limits cover.",
    needs="Three days of running, the machine's power and its foundation.",
    examples=(
        Example(
            "0.20 in/s is 5.1 mm/s. On a large machine on a rigid foundation that is between 4.5 and 7.1, which is zone C.",
            {"vibration": _flat(0.2), "unit": "in/s", "size": "over 300 kW", "foundation": "rigid"},
            {"value": 0.2, "flag": "zone_c"},
        ),
    ),
)
