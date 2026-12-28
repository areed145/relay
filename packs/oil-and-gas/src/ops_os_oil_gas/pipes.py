"""Pipes: how long their walls last, and how fast wet CO2 can eat them."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from pydantic import Field
from seer.methods import Example, Inputs, Method, NotEnough, Refusal, Series
from seer.methods.base import Number, Time
from seer.methods.builtin import on
from seer.methods.stats import median

from .gas import ATM

YEAR = 365.25
LONGEST = 10.0  # years between surveys, whatever the wall says


class WallIn(Inputs):
    surveys: dict[str, Series] = Field(
        min_length=1, max_length=500, description="Wall thickness in inches at each location, by the location's name"
    )
    outside_diameter_in: Number = Field(gt=0, description="The real one: a 12 in line is 12.75 in")
    pressure_psig: Number = Field(gt=0, description="The highest pressure it may run at")
    yield_psi: Number = Field(gt=20_000, lt=130_000, description="The steel's specified minimum yield: 52000 for X52")
    design_factor: Number = Field(gt=0, le=0.8, description="0.72, 0.6, 0.5 or 0.4 by where the line lies, from its design")
    joint_factor: Number = Field(1.0, gt=0, le=1, description="Of its long seam. 1 for seamless and for most welded pipe")
    now: Time | None = Field(None, description="The day to reckon from. The last survey when left out")
    warn_years: Number = Field(5, gt=0, description="Less life than this is flagged")


@dataclass(frozen=True)
class Place:
    name: str
    wall: float
    long: float
    short: float
    rate: float
    last: datetime
    years: float  # from its last survey

    @property
    def ends(self) -> datetime:
        return self.last + timedelta(days=self.years * YEAR)


def pipe_wall(x: WallIn) -> dict[str, Any]:
    least = x.pressure_psig * x.outside_diameter_in / (2 * x.yield_psi * x.design_factor * x.joint_factor)
    rows, once = [], []
    for name, s in x.surveys.items():
        pts = [(t, v) for t, v in s.points() if v > 0]
        apart = [(pts[-1][0] - t).days / YEAR for t, _ in pts]
        far = [i for i, y in enumerate(apart) if y >= 0.5]
        if not far:
            once.append(name)
            continue
        long, short = ((pts[i][1] - pts[-1][1]) / apart[i] for i in (far[0], far[-1]))
        rate = max(long, short, 0.0)
        years = min(max((pts[-1][1] - least) / rate, -100), 1000) if rate else 1000.0
        rows.append(Place(name, pts[-1][1], long, short, rate, pts[-1][0], years))
    if not rows:
        raise NotEnough("No location was measured twice at least half a year apart, so there is no rate of loss.")
    now = x.now or max(r.last for r in rows)
    first = min(rows, key=lambda r: r.ends)
    life, rate = (first.ends - now).days / YEAR, first.rate
    thin = [r.name for r in rows if r.wall <= least]
    due = min(r.last + timedelta(days=min(max(r.years, 0) / 2, LONGEST) * YEAR) for r in rows)
    flag = "too_thin" if thin else "retire_soon" if life < x.warn_years else "survey_overdue" if due < now else None
    if thin:
        says = f"{', '.join(thin[:5])} {'is' if len(thin) == 1 else 'are'} at or below the {least:.3f} in the line needs at "
        says += f"{x.pressure_psig:g} psig. That is for an engineer to judge now."
    elif rate == 0:
        says = f"No location has lost wall. The line needs {least:.3f} in, and the thinnest has {min(r.wall for r in rows):.3f}."
    else:
        says = f"{first.name} governs: {first.wall:.3f} in, losing {rate * 1000:.1f} mils a year, reaches the "
        says += f"{least:.3f} in it needs "
        says += f"in about {max(life, 0):.1f} years. Survey the line again by {on(due)}."
    if once:
        says += f" {len(once)} of its locations {'has' if len(once) == 1 else 'have'} too few surveys to say."
    return {
        "value": None if rate == 0 else life,
        "unit": "years",
        "flag": flag,
        "says": says,
        "basis": "each location's faster loss of the long term and the last interval, down to the thickness that holds "
        "the pressure; "
        "the next survey is at half the life that is left, and within ten years. Pits, bends and outside loads aren't "
        "in it, and an "
        "interval's loss carries the gauge's error",
        "detail": {
            "governs": first.name,
            "needed_in": least,
            "wall_in": first.wall,
            "long_term_per_year": first.long,
            "last_interval_per_year": first.short,
            "last_survey": on(first.last),
            "next_survey": on(due),
            "too_thin": thin,
            "too_few_surveys": once,
            "locations": len(rows),
            "median_loss_per_year": median([r.rate for r in rows]),
        },
    }


class CorrosionIn(Inputs):
    temperature_f: Number = Field(description="The water's temperature in the line, °F")
    pressure_psig: Number = Field(ge=0, description="The line's pressure")
    co2_pct: Number = Field(gt=0, le=100, description="CO2 in the gas, mol %")
    h2s_ppmv: Number = Field(ge=0, description="H2S in the gas, ppmv. Give 0 only when it was measured as none")
    measured_mils_per_year: Number | None = Field(None, ge=0, description="The loss that surveys show, to compare with")


def co2_corrosion(x: CorrosionIn) -> dict[str, Any]:
    kelvin = (x.temperature_f - 32) / 1.8 + 273.15
    psia = x.pressure_psig + ATM
    bar = psia / 14.5038
    partial = bar * x.co2_pct / 100
    if not 273 <= kelvin <= 413 or partial > 10:
        raise Refusal("not_applicable", "It holds from 32 to 284 °F, and up to 145 psi of CO2. This line is outside that.")
    if x.h2s_ppmv and (sweet := x.co2_pct / 100 / (x.h2s_ppmv / 1e6)) < 500:
        raise Refusal(
            "not_applicable",
            f"There is {sweet:.0f} times as much CO2 as H2S. Under 500, H2S takes part, and this is for CO2 alone.",
        )
    escape = 10 ** (min(bar, 250) * (0.0031 - 1.4 / kelvin))
    acting = partial * escape
    bare = 10 ** (5.8 - 1710 / kelvin + 0.67 * math.log10(acting))
    film = min(1.0, 10 ** (2400 / kelvin - 0.6 * math.log10(acting) - 6.7))
    mils = bare * film * 1000 / 25.4
    says = f"Water with {x.co2_pct:g}% CO2 over it at {x.pressure_psig:g} psig and {x.temperature_f:g} °F can eat bare "
    says += "steel at up to "
    says += f"{mils:.0f} mils a year. Inhibitor, oil on the wall and a high pH all make it much less."
    out: dict[str, Any] = {}
    if x.measured_mils_per_year is not None:
        share = x.measured_mils_per_year / mils
        out = {"flag": "above_prediction" if share > 1 else None}
        says += f" The {x.measured_mils_per_year:g} measured is {share * 100:.0f}% of that"
        says += ", so something else is eating it too." if share > 1 else "."
    return {
        "value": mils,
        "unit": "mils/year",
        "low": 0,
        "high": mils,
        "says": says,
        **out,
        "basis": "the highest rate for steel that is wet with water and has no inhibitor, with the film that forms when "
        "hot. It doesn't "
        "know the water's pH or how fast it flows",
        "detail": {
            "co2_partial_psi": partial * 14.5038,
            "fugacity_coefficient": escape,
            "film_factor": film,
            "measured_share": None if x.measured_mils_per_year is None else x.measured_mils_per_year / mils,
        },
    }


PIPE_WALL = Method(
    name="pipe_wall",
    title="How long a pipe's wall lasts, and when to survey it again",
    takes=WallIn,
    run=pipe_wall,
    standard="ASME B31.8 for the thickness it needs; API 570 for the rates and the interval",
    holds="For a steel gas line's straight pipe that thins evenly, measured at the same places each time.",
    needs="Two surveys at least half a year apart at one location or more, and the line's design.",
    examples=(
        Example(
            "12.75 in of X52 at 1,450 psig and a 0.72 factor needs 1450 x 12.75 / (2 x 52000 x 0.72), 0.2469 in. 0.354 "
            "then 0.339 in a "
            "year later loses 15 mils a year, so 0.092 in lasts 6.15 years.",
            {
                "surveys": {
                    "CML-1": {
                        "readings": [
                            {"at": "2015-01-01", "value": 0.394},
                            {"at": "2020-01-01", "value": 0.354},
                            {"at": "2021-01-01", "value": 0.339},
                        ]
                    }
                },
                "outside_diameter_in": 12.75,
                "pressure_psig": 1450,
                "yield_psi": 52000,
                "design_factor": 0.72,
            },
            {"value": 6.15, "flag": None},
        ),
    ),
)
CO2_CORROSION = Method(
    name="co2_corrosion",
    title="How fast wet CO2 can corrode a line",
    takes=CorrosionIn,
    run=co2_corrosion,
    standard="de Waard and Milliams (1991), with de Waard, Lotz and Milliams' corrections (1993)",
    holds="For bare carbon steel wet with water, from 32 to 284 °F, with at least 500 times as much CO2 as H2S. An upper bound.",
    needs="The water's temperature, the line's pressure, and CO2 and H2S in the gas.",
    examples=(
        Example(
            "At 131 °F and 1,030 psia with 2.1% CO2, 1.49 bar of CO2 acts as 1.24, and 5.8 - 1710 / 328.15 + 0.67 x log "
            "1.24 gives 4.46 "
            "mm a year, which is 176 mils.",
            {"temperature_f": 131, "pressure_psig": 1015.074, "co2_pct": 2.1, "h2s_ppmv": 0},
            {"value": 175.7},
        ),
    ),
)
