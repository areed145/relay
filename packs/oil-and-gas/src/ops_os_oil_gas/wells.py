"""Gas wells: how they decline, whether they lift their water, and whether a choke is worn."""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, Self

from pydantic import Field, model_validator
from seer.methods import Example, Inputs, Method, NotEnough, Refusal, Series
from seer.methods.base import Number, Time
from seer.methods.builtin import as_of, on, on_curve
from seer.methods.comparing import by_day
from seer.methods.stats import LEVEL, median, student_t

from .gas import ATM, density, rankine, z_factor

YEAR = 365.25
MOST_YEARS = 50


def noon(day: str) -> datetime:
    return datetime.fromisoformat(f"{day}T12:00+00:00")


# -- decline ------------------------------------------------------------------------------------------------------------------
class DeclineIn(Inputs):
    rate: Series = Field(description="The well's gas rate, Mcf/d. Days it was shut in or on for part of the day are left out")
    abandon_rate: Number = Field(gt=0, description="The lowest rate it is worth producing at, Mcf/d")
    terminal_pct: Number = Field(
        10, gt=0, lt=50, description="The decline it is taken to keep to once it has slowed to it, percent a year"
    )
    produced_before: Number = Field(0, ge=0, description="What it produced before the first reading, MMcf")
    tolerance_pct: Number = Field(10, ge=0, description="How far off its decline the last two weeks may be before it is flagged")


def lowest(f: Callable[[float], float], low: float, high: float, steps: int) -> float:
    """Where ``f`` is lowest, by golden section."""
    g = (math.sqrt(5) - 1) / 2
    a, b = high - g * (high - low), low + g * (high - low)
    fa, fb = f(a), f(b)
    for _ in range(steps):
        if fa < fb:
            high, b, fb = b, a, fa
            a = high - g * (high - low)
            fa = f(a)
        else:
            low, a, fa = a, b, fb
            b = low + g * (high - low)
            fb = f(b)
    return (low + high) / 2


class Hyperbolic:
    """Arps' hyperbolic decline, with an exponential one from where it has slowed to ``slowest`` a year. ``t`` is in years."""

    def __init__(self, ts: list[float], qs: list[float], b: float, slowest: float) -> None:
        self.b, self.slowest = b, slowest
        logs = [math.log(q) for q in qs]

        def fit(d: float) -> tuple[float, float]:
            down = [self._down(d, t) for t in ts]
            at = sum(y + x for x, y in zip(down, logs, strict=True)) / len(ts)
            return at, sum((y + x - at) ** 2 for x, y in zip(down, logs, strict=True))

        self.d = math.exp(lowest(lambda e: fit(math.exp(e))[1], math.log(1e-3), math.log(100), 30))
        at, self.left = fit(self.d)
        self.qi = math.exp(at)

    def _down(self, d: float, t: float) -> float:
        """How far the log of the rate has fallen."""
        if self.b == 0 or d <= self.slowest:
            return d * t
        turns = (d / self.slowest - 1) / (self.b * d)
        early = min(t, turns)
        return math.log(1 + self.b * d * early) / self.b + self.slowest * (t - early)

    def __call__(self, t: float) -> float:
        return self.qi * math.exp(-self._down(self.d, t))

    def until(self, q: float) -> float:
        low, high = 0.0, 500.0
        for _ in range(60):
            mid = (low + high) / 2
            low, high = (mid, high) if self(mid) > q else (low, mid)
        return low

    def volume(self, t0: float, t1: float) -> float:
        """MMcf between two times, for a rate in Mcf/d (Simpson's rule)."""
        if t1 <= t0:
            return 0.0
        n = 2000
        h = (t1 - t0) / n
        inner = sum((4 if i % 2 else 2) * self(t0 + i * h) for i in range(1, n))
        return (self(t0) + inner + self(t1)) * h / 3 * YEAR / 1000


def fit_shape(ts: list[float], qs: list[float], slowest: float) -> tuple[Hyperbolic, dict[float, Hyperbolic]]:
    """The one that fits best, and those of other shapes, by their b."""
    tried = {b / 5: Hyperbolic(ts, qs, b / 5, slowest) for b in range(0, 11)}
    b = min(tried, key=lambda k: tried[k].left)
    b = lowest(lambda k: Hyperbolic(ts, qs, k, slowest).left, max(b - 0.2, 0), min(b + 0.2, 2), 10)
    tried[b] = Hyperbolic(ts, qs, b, slowest)
    return min(tried.values(), key=lambda f: f.left), tried


def whole_days(days: list[tuple[str, float]]) -> list[tuple[str, float]]:
    """Without those far under the week around them, when it was shut in or on for part of the day."""
    out = []
    for i, (d, q) in enumerate(days):
        around = median([v for _, v in days[max(i - 5, 0) : i + 6] if v > 0] or [0])
        if q > 0.7 * around > 0:
            out.append((d, q))
    return out


def gas_decline(x: DeclineIn) -> dict[str, Any]:
    every = by_day(x.rate.points())
    days = whole_days(every)
    if len(days) < 90:
        raise NotEnough(f"There are {len(days)} days of flow, and a gas well's decline needs at least 90.")
    week = [median([q for _, q in days[i : i + 7]]) for i in range(len(days) - 6)]
    top = week.index(max(week))  # it cleans up and is opened first, which is no decline
    fitted = days[top:]
    if len(fitted) < 90:
        raise NotEnough(
            f"Its rate peaked around {days[top][0]}, {len(fitted)} days of flow ago, and a decline needs 90 after that."
        )
    start = noon(fitted[0][0])
    ts, qs = [(noon(d) - start).days / YEAR for d, _ in fitted], [q for _, q in fitted]
    slowest = -math.log(1 - x.terminal_pct / 100)
    best, tried = fit_shape(ts, qs, slowest)
    if best(ts[-1]) > 0.97 * best(0):
        raise Refusal("not_applicable", f"It isn't declining: its rate has been level or rising since {fitted[0][0]}.")
    off = [math.log(q / best(t)) for t, q in zip(ts, qs, strict=True)]
    alike = sum(a * b for a, b in zip(off, off[1:], strict=False)) / best.left if best.left > 1e-9 else 0.0
    alike = min(max(alike, 0.0), 0.95)
    free = max(int(len(ts) * (1 - alike) / (1 + alike)) - 3, 2)
    limit = max(best.left * (1 + student_t(free) ** 2 / free), 1e-9)

    def edge(side: int) -> Hyperbolic:
        """The shape furthest to one side that still fits nearly as well."""
        good, bad = best, None
        for b in sorted((b for b in tried if (b - best.b) * side > 0), reverse=side < 0):
            if tried[b].left > limit:
                bad = b
                break
            good = tried[b]
        for _ in range(7 if bad is not None else 0):
            assert bad is not None
            f = Hyperbolic(ts, qs, (good.b + bad) / 2, slowest)
            good, bad = (f, bad) if f.left <= limit else (good, f.b)
        return good

    near = [edge(-1), best, edge(1)]

    last, today = ts[-1], best(ts[-1])
    total = x.produced_before
    pts = [((noon(d) - noon(every[0][0])).days, q) for d, q in every]
    total += sum((a + b) / 2 * (t1 - t0) for (t0, a), (t1, b) in zip(pts, pts[1:], strict=False)) / 1000

    def left(f: Hyperbolic) -> float:
        return f.volume(last, min(f.until(x.abandon_rate), last + MOST_YEARS))

    ends = [left(f) for f in near]
    remains, low, high = left(best), min(ends), max(ends)
    # the last two weeks, against what came before them
    n = 14
    before, _ = fit_shape(ts[:-n], qs[:-n], slowest)
    ratio = [q / before(t) for t, q in zip(ts[-n:], qs[-n:], strict=True)]
    pct = (median(ratio) - 1) * 100
    usual = median([abs(o) for o in off]) * 1.4826 * 100
    flag = None
    if abs(pct) > x.tolerance_pct and abs(pct) > 2 * usual / math.sqrt(n * (1 - alike) / (1 + alike)):
        flag = "below_decline" if pct < 0 else "above_decline"
    ends_at = best.until(x.abandon_rate)
    when = "in more than 50 years" if ends_at - last > MOST_YEARS else f"around {on(start + timedelta(days=ends_at * YEAR))[:4]}"
    next_year = (1 - best(last + 1) / today) * 100
    says = f"It should produce about {total + remains:,.0f} MMcf in all, {remains:,.0f} of it still to come "
    says += f"({low:,.0f} to {high:,.0f}), and reach {x.abandon_rate:g} Mcf/d {when}. It falls about {next_year:.0f}% in "
    says += "the next year."
    if today <= x.abandon_rate:
        says = f"It is already at about {today:.4g} Mcf/d, at or below the {x.abandon_rate:g} it is worth producing at."
    if flag:
        says += f" The last two weeks are {abs(pct):.0f}% {'below' if pct < 0 else 'above'} its decline."
    young = last < 1
    if young:
        says += " It has declined for less than a year, so what is to come is a rough guess."
    return {
        "value": total + remains,
        "unit": "MMcf",
        "low": total + low,
        "high": total + high,
        "level": LEVEL,
        "flag": flag,
        "says": says,
        "basis": f"Arps' hyperbolic decline fitted in log rate since its peak on {fitted[0][0]}, then "
        f"{x.terminal_pct:g}% a year; "
        "the range is over the shapes that fit nearly as well, and leaves out what a repair, a neighboring well or a change of "
        "pressure would do",
        "detail": {
            "b": best.b,
            "b_low": min(f.b for f in near),
            "b_high": max(f.b for f in near),
            "initial_rate": best.qi,
            "initial_decline_per_year": best.d,
            "rate_now": today,
            "produced": total,
            "to_come": remains,
            "off_decline_pct": pct,
            "decline_pct_next_year": next_year,
            "since": fitted[0][0],
            "days_fitted": len(fitted),
            "days_left_out": len(every) - len(days),
            "less_than_a_year": young,
        },
    }


def _falling(n: int, qi: float, d: float, b: float) -> dict[str, Any]:
    start = noon("2025-01-01")
    return {
        "readings": [
            {"at": (start + timedelta(days=i)).isoformat(), "value": qi / (1 + b * d * i / YEAR) ** (1 / b)} for i in range(n)
        ]
    }


# -- liquid loading -----------------------------------------------------------------------------------------------------------
TURNER, COLEMAN = 1.912, 1.593
LIQUID = {"water": (60.0, 67.0), "condensate": (20.0, 45.0)}  # surface tension in dynes/cm and density in lb/ft3, both Turner's


class LoadingIn(Inputs):
    rate: Series = Field(description="The gas rate up the tubing, Mcf/d")
    pressure: Series = Field(description="The flowing pressure at the wellhead, psig")
    temperature_f: Number = Field(gt=-40, lt=400, description="The flowing temperature at the wellhead, °F")
    tubing_id_in: Number = Field(gt=0.5, lt=12, description="The inside diameter of what the gas flows up, in")
    gas_gravity: Number = Field(ge=0.55, le=1.2, description="The gas's weight against air's")
    makes_water: bool = Field(True, description="False only for a well that makes condensate and no water")
    days: int = Field(7, ge=1, le=60, description="How many of the last days to judge")


def lifting_rate(psia: float, temp_f: float, id_in: float, gravity: float, water: bool, z: float, factor: float) -> float:
    """The gas rate in Mcf/d that just carries the largest drops of liquid upward."""
    tension, heavy = LIQUID["water" if water else "condensate"]
    light = density(psia, temp_f, gravity, z)
    speed = factor * (tension * (heavy - light)) ** 0.25 / math.sqrt(light)  # ft/s
    area = math.pi / 4 * (id_in / 12) ** 2
    return float(speed * area * 86400 * psia / 14.73 * 519.67 / (rankine(temp_f) * z) / 1000)


def liquid_loading(x: LoadingIn) -> dict[str, Any]:
    rates, pressures = by_day(x.rate.points()), dict(by_day(x.pressure.points()))
    seen = []
    for day, q in rates[-x.days :]:
        if q <= 0 or day not in pressures:
            continue
        psia = pressures[day] + ATM
        z = z_factor(psia, x.temperature_f, x.gas_gravity)
        low, high = (
            lifting_rate(psia, x.temperature_f, x.tubing_id_in, x.gas_gravity, x.makes_water, z, f) for f in (COLEMAN, TURNER)
        )
        seen.append((q, low, high))
    if len(seen) < min(3, x.days):
        raise NotEnough(f"Only {len(seen)} of the last {x.days} days have both a rate above zero and a pressure.")
    q, low, high = (median([s[i] for s in seen]) for i in range(3))
    flag = "loading" if q < low else "near_loading" if q < high else None
    liquid = "water" if x.makes_water else "condensate"
    says = f"It flows {q:,.0f} Mcf/d, and it takes {low:,.0f} to {high:,.0f} to carry its {liquid} out. "
    says += {
        "loading": "It is too slow, so liquid gathers in the well and holds the gas back.",
        "near_loading": "It is close to the point where liquid starts to gather.",
        None: "It lifts its liquid.",
    }[flag]
    return {
        "value": q,
        "unit": "Mcf/d",
        "expected": high,
        "low": low,
        "high": high,
        "flag": flag,
        "says": says,
        "basis": f"the speed that carries the largest drops, at the wellhead, over the last {len(seen)} days: the low "
        "end as Coleman "
        "found it below 500 psi, the high end with Turner's 20% on top. Lower down, in a bend or where the pipe is wider it can "
        "take more",
        "detail": {"rate_over_needed": q / high, "days": len(seen), "days_too_slow": sum(a < b for a, b, _ in seen)},
    }


def _flat(value: float, n: int = 7) -> dict[str, Any]:
    return {"readings": [{"at": (noon("2026-01-01") + timedelta(days=i)).isoformat(), "value": value} for i in range(n)]}


# -- choke --------------------------------------------------------------------------------------------------------------------
class ChokeIn(Inputs):
    rate: Series = Field(description="The gas rate through it, Mcf/d")
    upstream: Series = Field(description="The pressure before it, psig")
    downstream: Series = Field(description="The pressure after it, psig")
    opening: Series = Field(description="How far open it is, percent")
    curve: list[tuple[Number, Number]] = Field(min_length=2, description="The maker's curve: pairs of opening (percent) and Cv")
    temperature_f: Number = Field(gt=-40, lt=400, description="The gas's temperature before it, °F")
    gas_gravity: Number = Field(ge=0.55, le=1.2, description="The gas's weight against air's")
    heat_ratio: Number = Field(1.27, gt=1, lt=1.7, description="The gas's ratio of specific heats, about 1.27 for a lean gas")
    choked_at: Number = Field(
        0.7, gt=0.1, lt=1, description="The maker's xT: the share of the pressure at which more drop adds none"
    )
    replaced: Time | None = Field(None, description="When its trim was last replaced. Only readings since then count")
    tolerance_pct: Number = Field(15, gt=0, description="How far off its curve it may be before it is flagged")
    days: int = Field(14, ge=3, le=60, description="How many of the last days of flow to judge")

    @model_validator(mode="after")
    def _apart(self) -> Self:
        if len({p[0] for p in self.curve}) < len(self.curve):
            raise ValueError("two points of the curve have the same opening")
        return self


def gas_cv(mcfd: float, p1: float, p2: float, temp_f: float, gravity: float, z: float, k: float, xt: float) -> float:
    """The flow coefficient that passes this much gas (IEC 60534-2-1, in cubic feet an hour, psia and °R)."""
    most = k / 1.4 * xt
    x = min((p1 - p2) / p1, most)
    return mcfd * 1000 / 24 / (1360 * p1 * (1 - x / (3 * most)) * math.sqrt(x / (gravity * rankine(temp_f) * z)))


def choke_wear(x: ChokeIn) -> dict[str, Any]:
    curve, within = sorted(x.curve), timedelta(hours=2)
    ups, downs, opens = x.upstream.points(), x.downstream.points(), x.opening.points()
    by: dict[str, list[tuple[float, float]]] = {}
    off_curve = 0
    for t, q in x.rate.points():
        up, down, at = as_of(ups, t, within), as_of(downs, t, within), as_of(opens, t, within)
        if up is None or down is None or at is None or q <= 0 or (x.replaced and t < x.replaced):
            continue
        p1, p2 = up + ATM, down + ATM
        if (p1 - p2) / p1 < 0.05:  # so small a drop is mostly the instruments' error
            continue
        should = on_curve(curve, at)
        if not should:
            off_curve += 1
            continue
        z = z_factor(p1, x.temperature_f, x.gas_gravity)
        cv = gas_cv(q, p1, p2, x.temperature_f, x.gas_gravity, z, x.heat_ratio, x.choked_at)
        by.setdefault(on(t), []).append((cv, should))
    if len(by) < 3:
        more = f" Another {off_curve} readings were past the ends of its curve." if off_curve else ""
        raise NotEnough(f"There are {len(by)} days with flow, both pressures and an opening, and it takes three.{more}")
    days = [(median([cv / s for cv, s in v]), median([cv for cv, _ in v]), median([s for _, s in v])) for v in by.values()]
    late = days[-x.days :]
    ratio, cv, should = (median([d[i] for d in late]) for i in range(3))
    pct = (ratio - 1) * 100
    flag = None if abs(pct) <= x.tolerance_pct else "worn" if pct > 0 else "restricted"
    says = f"It passes {abs(pct):.0f}% {'more' if pct > 0 else 'less'} than its curve at the same opening"
    says += {
        "worn": ", as one that sand has worn does.",
        "restricted": ", as one with ice, scale or something stuck in it does.",
        None: f", within the {x.tolerance_pct:g}% allowed.",
    }[flag]
    return {
        "value": cv,
        "unit": "Cv",
        "expected": should,
        "flag": flag,
        "says": says,
        "basis": f"the flow coefficient from the rate and both pressures as dry gas, the middle of the last {len(late)} "
        "days of flow. "
        "Water or condensate in the gas makes it look more open than it is",
        "detail": {
            "off_curve_pct": pct,
            "days": len(late),
            "first_off_pct": (median([d[0] for d in days[:3]]) - 1) * 100,
            "readings_off_the_curve": off_curve,
        },
    }


GAS_DECLINE = Method(
    name="gas_decline",
    title="What a gas well will produce, and whether it keeps to its decline",
    takes=DeclineIn,
    run=gas_decline,
    standard="Arps (1945), with a terminal decline as in Robertson (1988)",
    holds="For one well flowing at a fairly steady pressure since its peak, including shale wells, whose decline slows "
    "more than an "
    "ordinary one's.",
    needs="90 days of flow since its peak, and the lowest rate worth producing at.",
    examples=(
        Example(
            "A well that starts at 10,000 Mcf/d and falls by q = 10000 / (1 + 2.4 t) ** (1 / 1.2) has slowed to 10% a "
            "year after 7.5 "
            "years.",
            {"rate": _falling(730, 10_000, 2.0, 1.2), "abandon_rate": 50},
            {"flag": None, "detail": {"b": 1.2}},
        ),
    ),
)
LIQUID_LOADING = Method(
    name="liquid_loading",
    title="Whether a gas well flows fast enough to lift its liquid",
    takes=LoadingIn,
    run=liquid_loading,
    standard="Turner, Hubbard and Dukler (1969); Coleman and others (1991)",
    holds="For gas with up to about 130 barrels of liquid a million cubic feet, in near vertical pipe.",
    needs="Rates and wellhead pressures on the same days, the pipe's inside diameter, and the gas's gravity and temperature.",
    examples=(
        Example(
            "At 300 psia and 120 °F, 0.65 gas in 2.441 in tubing needs about 15.6 ft/s, or 840 Mcf/d, by Turner. 700 "
            "Mcf/d is under it.",
            {"rate": _flat(700), "pressure": _flat(300 - ATM), "temperature_f": 120, "tubing_id_in": 2.441, "gas_gravity": 0.65},
            {"value": 700, "expected": 840, "flag": "near_loading"},
        ),
    ),
)
CHOKE_WEAR = Method(
    name="choke_wear",
    title="Whether a gas well's choke is worn or blocked",
    takes=ChokeIn,
    run=choke_wear,
    standard="IEC 60534-2-1, for gas",
    holds="For a choke that passes nearly dry gas, with a drop of at least 5% of the pressure before it.",
    needs="Three days with a rate, both pressures and an opening, and the maker's curve.",
    examples=(
        Example(
            "At 1000 psia before it, choked, with 0.65 gas at 100 °F, a Cv of 10 passes 10 x 1360 x 1000 x 2/3 x (0.635 "
            "/ (0.65 x 559.67 "
            "x 0.875)) ** 0.5 cubic feet an hour, about 9,700 Mcf/d.",
            {
                "rate": _flat(9715),
                "upstream": _flat(1000 - ATM),
                "downstream": _flat(200),
                "opening": _flat(50),
                "curve": [[0, 0], [100, 20]],
                "temperature_f": 100,
                "gas_gravity": 0.65,
            },
            {"value": 10, "expected": 10, "flag": None},
        ),
    ),
)
