"""A house's heat: how fast it cools when the heating is off, and how much heating or cooling the weather asks for."""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, Literal, Self
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator
from seer.methods import Example, Inputs, Method, NotEnough, Refusal, Series
from seer.methods.base import Number, Time
from seer.methods.builtin import as_of
from seer.methods.comparing import difference, judged, mean
from seer.methods.stats import LEVEL, median, student_t

from .days import Zone, average, by_day, counted, hours, whole

HOUR = timedelta(hours=1)


# -- how long until it freezes ------------------------------------------------------------------------------------------------
class FreezeIn(Inputs):
    indoor: Series = Field(description="The temperature of the coldest room with pipes, °F, over some cold days")
    outdoor: Series = Field(description="The outdoor temperature over the same days, °F")
    heating: Series | None = Field(
        None,
        description="1 while the heating runs and 0 while not, over at most 3D so that no short run is missed. Leave "
        "out only when it "
        "was off all along",
    )
    zone: Zone
    coldest_ahead_f: Number = Field(description="The lowest outdoor temperature forecast for the time the heat may stay off, °F")
    earlier_loss_pct: Number | None = Field(
        None, gt=0, lt=30, description="detail.loses_pct_an_hour of an earlier result, for when the heat has only just gone off"
    )
    limit_f: Number = Field(
        40, ge=33, le=60, description="The room temperature to stay above, °F. Pipes in an outside wall are colder than the room"
    )


def loss(seen: list[tuple[float, float]]) -> tuple[float, float]:
    """The share of the difference that goes in an hour, and how far either side of that the truth may be. Hours that follow each
    other are often alike, so they count for less."""
    rate = sum(lost for _, lost in seen) / sum(d for d, _ in seen)  # the loss is in proportion to the difference
    left = [lost - rate * d for d, lost in seen]
    each = sum(e * e for e in left)
    alike = min(max(sum(p * q for p, q in zip(left, left[1:], strict=False)) / each, 0.0), 0.9) if each > 0 else 0.0
    worth = max(len(seen) * (1 - alike) / (1 + alike), 3)
    spread = math.sqrt(each / (len(seen) - 1))
    return rate, student_t(int(worth) - 1) * spread / (mean([d for d, _ in seen]) * math.sqrt(worth))


def freeze_time(x: FreezeIn) -> dict[str, Any]:
    inside, outside = x.indoor.points(), x.outdoor.points()
    heat = x.heating.points() if x.heating else None
    if not inside or not outside:
        raise NotEnough("There are no readings of the room or of outdoors.")
    seen: list[tuple[float, float]] = []  # how much warmer than outdoors, and how much it lost in an hour
    warmed = 0
    t, end = inside[0][0] + HOUR, inside[-1][0]
    while t + HOUR <= end:
        a, b, out = as_of(inside, t, HOUR), as_of(inside, t + HOUR, HOUR), as_of(outside, t + HOUR / 2, HOUR)
        # From an hour after the heating stopped, since before that only the air cools and not the walls. At night, without sun.
        idle = heat is None or (not any(v > 0 for at, v in heat if t - HOUR <= at <= t + HOUR) and as_of(heat, t, 96 * HOUR) == 0)
        dark = not 8 <= t.astimezone(ZoneInfo(x.zone)).hour < 20
        if a is not None and b is not None and out is not None and idle and dark and a - out >= 10:
            seen.append((a - out, a - b))
            warmed += b > a + 0.3
        t += HOUR
    if warmed > len(seen) / 10:
        raise Refusal(
            "not_applicable",
            f"The room got warmer in {warmed} of the {len(seen)} night hours when the heating is said to be off, so "
            "something heats it, and how fast it would cool isn't known.",
        )
    if len(seen) >= 6:
        rate, off_by = loss(seen)
        source = f"{len(seen)} night hours with the heating off"
    elif x.earlier_loss_pct is not None:
        rate, off_by = x.earlier_loss_pct / 100, x.earlier_loss_pct / 100 * 0.25
        source = "an earlier result, taken as right within a quarter"
    else:
        raise NotEnough(
            f"There are {len(seen)} night hours with the heating off and at least 10 °F colder outside, and it takes six "
            "to learn how "
            "fast the house cools. What an earlier result found can be given as earlier_loss_pct."
        )
    if rate - off_by <= 0:
        raise Refusal(
            "not_applicable",
            "It hardly cooled in those hours, so they don't say how fast it would. Something may have warmed it.",
        )
    now, cold = inside[-1][1], x.coldest_ahead_f
    detail: dict[str, Any] = {
        "room_f": now,
        "loses_pct_an_hour": rate * 100,
        "hours_learned_from": len(seen),
        "learned_from": source,
    }
    basis = "a house loses heat in proportion to how much colder it is outside, at the rate it did with the heating "
    basis += "off; it takes the "
    basis += "coldest forecast to last, and no sun or people, so it is on the early side. A pipe in an outside wall or "
    basis += "an attic freezes sooner"
    if now <= x.limit_f:
        return {
            "value": 0,
            "unit": "hours",
            "flag": "too_cold",
            "basis": basis,
            "detail": detail,
            "says": f"The room is at {now:g} °F, already at or below {x.limit_f:g}.",
        }
    if cold >= x.limit_f:
        return {
            "value": None,
            "unit": "hours",
            "flag": None,
            "basis": basis,
            "detail": detail,
            "says": f"It won't get down to {x.limit_f:g} °F: outside stays at {cold:g} or warmer.",
        }

    def hours(r: float) -> float:
        return math.log((now - cold) / (x.limit_f - cold)) / r

    # The rate is of an hour's loss, so it is a little under the one at every moment.
    value, soon, late = (hours(-math.log(1 - min(r, 0.9))) for r in (rate, rate + off_by, rate - off_by))
    flag = "within_a_day" if soon < 24 else None
    says = (
        f"With the heat off and {cold:g} °F outside, the room goes from {now:.0f} to {x.limit_f:g} °F in about {value:.0f} hours "
    )
    says += f"({soon:.0f} to {late:.0f})."
    return {
        "value": value,
        "unit": "hours",
        "low": soon,
        "high": late,
        "level": LEVEL,
        "flag": flag,
        "says": says,
        "basis": basis,
        "detail": detail | {"in_six_hours_f": cold + (now - cold) * (1 - rate) ** 6},
    }


# -- heating and cooling against the weather ----------------------------------------------------------------------------------
class Known(Inputs):
    """What an earlier run of this method found, since a historian's month is too short to look back a year."""

    turns_f: Number = Field(description="detail.turns_f of the earlier result")
    hours_per_degree: Number = Field(gt=0, description="detail.hours_per_degree of the earlier result")
    hours_anyway: Number = Field(0, ge=0, description="detail.hours_anyway of the earlier result")


class NeedIn(Inputs):
    hours: Series = Field(description="How long it has run so far today, in hours: a counter that starts again at midnight")
    outdoor: Series = Field(description="The outdoor temperature, °F")
    mode: Literal["heating", "cooling"]
    zone: Zone
    clean_from: Time | None = Field(
        None, description="Start of the time to compare with. The first half of the days when left out"
    )
    clean_until: Time | None = Field(None, description="End of that time")
    earlier: Known | None = Field(None, description="Instead of a time to compare with: what an earlier run found")
    tolerance_pct: Number = Field(10, ge=0, description="The smallest change that matters")

    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.clean_from is None) != (self.clean_until is None):
            raise ValueError("give both clean_from and clean_until, or neither")
        if self.earlier and self.clean_from:
            raise ValueError("give either earlier or a time to compare with")
        return self


def turning(temps: Sequence[float], hours: Sequence[float], sign: int) -> tuple[float, float, float]:
    """The outdoor temperature where it starts to run, hours for each degree past that, and what it runs anyway (ASHRAE's
    three-parameter model)."""
    best = (math.inf, 0.0, 0.0, 0.0)
    for turns in (45 + i / 2 for i in range(81)):  # 45 to 85 °F
        past = [max(sign * (turns - t), 0.0) for t in temps]
        if sum(p > 0 for p in past) < 5:
            continue
        mp, mh = mean(past), mean(hours)
        spread = sum((p - mp) ** 2 for p in past)
        slope = sum((p - mp) * (h - mh) for p, h in zip(past, hours, strict=True)) / spread if spread else 0.0
        anyway = mh - slope * mp
        if anyway < 0 or all(p > 0 for p in past):  # it can't run less than nothing, or no day shows what it runs anyway
            anyway = 0.0
            slope = sum(p * h for p, h in zip(past, hours, strict=True)) / sum(p * p for p in past)
        off = sum((h - anyway - slope * p) ** 2 for p, h in zip(past, hours, strict=True))
        if slope > 0 and off < best[0] - 1e-9:
            best = (off, turns, slope, anyway)
    if math.isinf(best[0]):
        raise Refusal(
            "not_applicable", "It doesn't run more as the weather gets more extreme on those days, so weather doesn't explain it."
        )
    return best[1:]


def heating_need(x: NeedIn) -> dict[str, Any]:
    ran, outside = by_day(x.hours, x.zone), hours(x.outdoor, x.zone)
    days = [
        (d, average(outside[d]), counted(ran.get(d, [])))  # a day without a reading is one it didn't run
        for d in sorted(outside)
        if ran and min(ran) <= d <= max(ran) and whole(outside[d])
    ]
    sign = 1 if x.mode == "heating" else -1
    word = "colder" if sign > 0 else "hotter"
    if x.earlier:
        turns, per, anyway = x.earlier.turns_f, x.earlier.hours_per_degree, x.earlier.hours_anyway
        clean, late = [], days
    else:
        if x.clean_from and x.clean_until:
            lo, hi = (t.date().isoformat() for t in (x.clean_from, x.clean_until))
            clean, late = [d for d in days if lo <= d[0] <= hi], [d for d in days if d[0] > hi]
        else:
            clean, late = days[: len(days) // 2], days[len(days) // 2 :]
        if len(clean) < 10:
            raise NotEnough(f"There are {len(clean)} whole days to compare with, and it takes ten.")
        temps = [t for _, t, _ in clean]
        if max(temps) - min(temps) < 8:
            raise NotEnough(
                f"Those days were all about as {word[:-3] + 'd' if sign > 0 else 'hot'}, so they don't show what weather does."
            )
        turns, per, anyway = turning(temps, [h for _, _, h in clean], sign)

    def should(t: float) -> float:
        return anyway + per * max(sign * (turns - t), 0.0)

    used = [(t, h) for _, t, h in late if sign * (turns - t) > 0]
    if len(used) < 5:
        raise NotEnough(f"There are {len(used)} later days {word} than {turns:.0f} °F, when it has to run, and it takes five.")
    if not x.earlier:
        lo_t, hi_t = min(t for _, t, _ in clean) - 5, max(t for _, t, _ in clean) + 5
        if (new := sum(not lo_t <= t <= hi_t for t, _ in used)) > len(used) / 2:
            raise NotEnough(f"{new} of the {len(used)} later days had weather that the days to compare with never had.")
    expected, actual = mean([should(t) for t, _ in used]), mean([h for _, h in used])
    before = [h - should(t) for _, t, h in clean if sign * (turns - t) > 0]
    after = [h - should(t) for t, h in used]
    if len(before) >= 5:
        off, give = difference(before, after)
    else:
        off, give = (
            mean(after),
            student_t(len(after) - 1) * math.sqrt(sum((a - mean(after)) ** 2 for a in after) / (len(after) - 1) / len(after)),
        )
    real = judged(off, give, expected * x.tolerance_pct / 100)
    flag = ("runs_longer" if off > 0 else "runs_shorter") if real else None
    pct = off / expected * 100
    says = f"It ran {actual:.1f} hours a day, and the same weather took {expected:.1f} before, so {abs(pct):.0f}% "
    says += f"{'more' if off > 0 else 'less'}."
    if not flag:
        says += " That is too little to matter, or can be chance."
    elif off > 0:
        says += " A dirty filter, low refrigerant, a leaking duct, an open window or a new setting can each do that."
    return {
        "value": actual,
        "unit": "hours a day",
        "expected": expected,
        "low": expected - give,
        "high": expected + give,
        "level": LEVEL,
        "flag": flag,
        "says": says,
        "basis": f"hours for each degree {word} than {turns:.0f} °F, by the day's mean outdoor temperature. Sun, wind, "
        "guests and another "
        "thermostat setting aren't in it",
        "detail": {
            "turns_f": turns,
            "hours_per_degree": per,
            "hours_anyway": anyway,
            "change_pct": pct,
            "days": len(used),
            "days_compared_with": len(clean),
            "typical_outdoor_f": median([t for t, _ in used]),
        },
    }


# -- worked examples ----------------------------------------------------------------------------------------------------------
def _at(i: float) -> str:
    return (datetime.fromisoformat("2026-01-01T00:00+00:00") + timedelta(hours=i)).isoformat()


def _cooling(n: int, start: float, outside: float, rate: float) -> dict[str, Any]:
    return {
        "readings": [{"at": _at(i / 2), "value": outside + (start - outside) * math.exp(-rate * i / 2)} for i in range(2 * n + 1)]
    }


def _hourly(days: Sequence[float], counter: bool = False) -> dict[str, Any]:
    return {
        "readings": [
            {"at": _at(24 * d + h), "value": v * h / 23 if counter else v} for d, v in enumerate(days) for h in range(24)
        ]
    }


_COLD = [30.0, 40, 50, 60, 70] * 6

FREEZE_TIME = Method(
    name="freeze_time",
    title="With the heat off, how long until a room is cold enough for its pipes to be at risk",
    takes=FreezeIn,
    run=freeze_time,
    standard="Newton's law of cooling, fitted to the house",
    holds="For a house whose heating is off or may fail, over hours to a few days.",
    needs="Six night hours with the heating off and at least 10 °F colder outside, and the coldest temperature forecast.",
    examples=(
        Example(
            "A house that loses 2% of the difference an hour, at 60 °F with 20 outside, is at 40 after ln(40 / 20) / "
            "0.02, 34.7 hours.",
            {
                "indoor": _cooling(36, 20 + 40 * math.exp(0.72), 20, 0.02),
                "outdoor": {"readings": [{"at": _at(i), "value": 20} for i in range(37)]},
                "coldest_ahead_f": 20,
                "zone": "UTC",
            },
            {"value": 34.66, "flag": None},
        ),
    ),
)
HEATING_NEED = Method(
    name="heating_need",
    title="Whether heating or cooling runs longer than it used to in the same weather",
    takes=NeedIn,
    run=heating_need,
    standard="ASHRAE Guideline 14, three-parameter change-point model",
    holds="For one system that turns on and off, with about the same thermostat setting throughout.",
    needs="Ten whole days to compare with and five since, each with the hours it ran and the outdoor temperature.",
    examples=(
        Example(
            "Heating that runs 0.2 hours for each degree under 60 °F, and 20% more in the last 15 days, on days of 30 to 70 °F.",
            {
                "hours": _hourly([0.2 * max(60 - t, 0) * (1.2 if i >= 15 else 1) for i, t in enumerate(_COLD)], counter=True),
                "outdoor": _hourly(_COLD),
                "mode": "heating",
                "zone": "UTC",
            },
            {
                "value": 4.8,
                "expected": 4.0,
                "flag": "runs_longer",
                "detail": {"turns_f": 60, "hours_per_degree": 0.2, "change_pct": 20},
            },
        ),
    ),
)
