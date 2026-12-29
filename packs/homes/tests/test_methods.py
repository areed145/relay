"""Each method against a published or hand-worked answer, against made-up data whose truth is known, and where it must refuse."""

from __future__ import annotations

import math
import random
import tomllib
from datetime import UTC, datetime, timedelta
from importlib import import_module
from pathlib import Path
from typing import Any

import pytest
from seer.methods import Method, Register

from ops_os_homes.garden import reference_et
from ops_os_homes.heat import turning

START = datetime(2026, 1, 1, 6, tzinfo=UTC)  # midnight in Houston
ZONE = "America/Chicago"
NAMED = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]["entry-points"]["seer.methods"]
ALL: list[Method] = [getattr(import_module(v.split(":")[0]), v.split(":")[1]) for v in NAMED.values()]
REGISTER = Register(more=ALL)


def hourly(values: list[float], start: datetime = START) -> dict[str, Any]:
    return {"readings": [{"at": (start + timedelta(hours=i)).isoformat(), "value": v} for i, v in enumerate(values)]}


async def run(name: str, **inputs: Any) -> Any:
    return await REGISTER.run(name, inputs)


def close(got: Any, want: Any) -> None:
    if isinstance(want, dict):
        for k, v in want.items():
            close(got[k], v)
    else:  # the examples are worked with rounded figures
        assert got == (pytest.approx(want, rel=0.015) if isinstance(want, float | int) else want)


def test_each_is_named_as_it_is_registered_and_none_is_shadowed() -> None:
    assert [m.name for m in ALL] == list(NAMED)
    assert all(REGISTER.get(m.name) is m for m in ALL)


@pytest.mark.parametrize("m", ALL, ids=lambda m: m.name)
async def test_each_gives_its_worked_example(m: Method) -> None:
    assert m.examples
    for x in m.examples:
        got = (await run(m.name, **x.inputs)).model_dump()
        assert got["refused"] is None, got["says"]
        close(got, x.gives)
        assert got["basis"] and got["standard"] and got["says"]


# -- freezing
def house(days: int, rate: float, heat_until: int, outside: float = 25, set_at: float = 68, seed: int = 1) -> dict[str, Any]:
    """An hour at a time: a thermostat that holds the room until its heating fails after some hours."""
    rng = random.Random(seed)
    t, room, heat, out = set_at, [], [], []
    for h in range(days * 24):
        o = outside + 6 * math.sin(2 * math.pi * (h - 9) / 24) + rng.gauss(0, 0.5)
        on = h < heat_until and t < set_at
        room.append(round(t + rng.gauss(0, 0.1), 1))
        heat.append(1.0 if on else 0.0)
        out.append(o)
        t = o + (t - o) * math.exp(-rate) + (3.5 if on else 0)
    return {"indoor": hourly(room), "outdoor": hourly(out), "heating": hourly(heat), "zone": ZONE}


async def test_a_house_that_lost_its_heat() -> None:
    for seed in range(5):
        r = await run("freeze_time", **house(3, 0.02, 30, seed=seed), coldest_ahead_f=20)
        now = r.detail["room_f"]
        true = math.log((now - 20) / 20) / 0.02
        assert r.low <= true * 1.02 and r.value == pytest.approx(true, rel=0.15)
    warm = await run("freeze_time", **house(3, 0.02, 30), coldest_ahead_f=45)
    assert warm.value is None and "won't get down" in warm.says
    cold = await run("freeze_time", **house(5, 0.04, 2), coldest_ahead_f=10)
    assert cold.flag == "too_cold" and cold.value == 0
    just = await run("freeze_time", **house(3, 0.02, 70), coldest_ahead_f=20, earlier_loss_pct=2)
    assert just.low < 55 < just.high and "earlier" in just.detail["learned_from"]
    leaky = await run("freeze_time", **house(3, 0.05, 70), coldest_ahead_f=5, earlier_loss_pct=5)
    assert leaky.flag == "within_a_day"


async def test_a_house_that_is_being_heated_is_not_taken_for_a_warm_one() -> None:
    held = house(3, 0.02, 999)
    assert (await run("freeze_time", **held, coldest_ahead_f=20)).refused == "too_little_data"
    del held["heating"]
    assert (await run("freeze_time", **held, coldest_ahead_f=20)).refused == "not_applicable", "it isn't off"


# -- heating against the weather
def season(
    days: int, per: float, worse: float = 0, seed: int = 1, turns: float = 62, sign: int = 1, base: float = 50
) -> dict[str, Any]:
    rng = random.Random(seed)
    hours, out = [], []
    for d in range(days):
        o = base + rng.gauss(0, 9)
        ran = max(per * max(sign * (turns - o), 0) * (1 + (worse if d >= days // 2 else 0)) + rng.gauss(0, 0.3), 0)
        hours += [ran * h / 23 for h in range(24)]
        out += [o + 7 * math.sin(2 * math.pi * (h - 9) / 24) for h in range(24)]
    return {"hours": hourly(hours), "outdoor": hourly(out), "zone": ZONE, "mode": "heating" if sign > 0 else "cooling"}


async def test_a_dirty_filter_is_told_from_colder_weather() -> None:
    r = await run("heating_need", **season(60, 0.2, worse=0.3))
    assert r.flag == "runs_longer" and r.detail["change_pct"] == pytest.approx(30, abs=6)
    assert r.detail["turns_f"] == pytest.approx(62, abs=4) and r.detail["hours_per_degree"] == pytest.approx(0.2, rel=0.2)
    flagged = len([s for s in range(40) if (await run("heating_need", **season(60, 0.2, seed=s))).flag])
    assert flagged <= 4
    hot = await run("heating_need", **season(60, 0.3, worse=0.3, turns=70, sign=-1, base=82))
    assert hot.flag == "runs_longer" and hot.detail["change_pct"] == pytest.approx(30, abs=6)


async def test_last_year_can_be_given_as_what_was_found_then() -> None:
    then = (await run("heating_need", **season(60, 0.2))).detail
    now = season(20, 0.27, seed=9)
    earlier = {k: then[k] for k in ("turns_f", "hours_per_degree", "hours_anyway")}
    r = await run("heating_need", **now, earlier=earlier)
    assert r.flag == "runs_longer" and r.detail["change_pct"] == pytest.approx(35, abs=8)


async def test_weather_that_shows_nothing_is_refused() -> None:
    mild = season(60, 0.2, base=90)
    assert (await run("heating_need", **mild)).refused == "not_applicable"
    assert (await run("heating_need", **season(12, 0.2))).refused == "too_little_data"
    with pytest.raises(ValueError, match="time zone"):
        await run("heating_need", **mild | {"zone": "Texas"})


def test_where_heating_starts() -> None:
    temps = [30.0, 40, 50, 60, 70, 75] * 3
    assert turning(temps, [0.5 + 0.1 * max(60 - t, 0) for t in temps], 1) == pytest.approx((60, 0.1, 0.5))


# -- watering
def test_the_water_use_is_as_the_standard_works_it_out() -> None:
    """FAO-56, example 18: Brussels, 6 July, 3.9 mm."""
    got = reference_et(12.3, 21.5, 1.409, 2.078, 22.07, 50.8, 100, 187)
    assert got == pytest.approx(3.9, abs=0.05)


def summer(
    days: int, rain: dict[int, float] | None = None, minutes: dict[int, float] | None = None, **more: Any
) -> dict[str, Any]:
    start = datetime(2026, 7, 1, 5, tzinfo=UTC)  # midnight in Houston in summer
    day = [2 * math.pi * (h - 15) / 24 for h in range(24)]

    def counter(by: dict[int, float]) -> dict[str, Any]:
        return hourly([by.get(d, 0.0) * (h >= 6) for d in range(days) for h in range(24)], start)

    return {
        "temperature": hourly([85 + 10 * math.cos(a) for a in day] * days, start), "wind": hourly([6.0] * 24 * days, start),
        "humidity": hourly([65 - 20 * math.cos(a) for a in day] * days, start),
        "sun": hourly([max(0, 850 * math.sin(math.pi * (h - 6) / 13)) if 6 < h < 19 else 0 for h in range(24)] * days, start),
        "rain": counter(rain or {}), "zone": ZONE, "latitude": 30, "soil": "loam",
    } | ({"sprinkled": counter(minutes), "sprinkler_in_per_hour": 1.5} if minutes else {}) | more  # fmt: skip


async def test_rain_or_sprinklers_do_the_watering() -> None:
    dry = await run("watering_need", **summer(20))
    assert dry.flag == "water_now" and 0.1 < dry.detail["uses_in_a_day"] < 0.2, "a warm lawn in Texas in July"
    wet = await run("watering_need", **summer(20, rain={18: 1.2}))
    assert wet.flag is None and wet.detail["days_left"] < 6
    ran = await run("watering_need", **summer(20, minutes={18: 48}))
    assert ran.value == pytest.approx(wet.value, abs=1e-6), "48 minutes at 1.5 in an hour are 1.2 in"
    morning = summer(20)
    for k, v in {"temperature": 80.0, "humidity": 90.0, "wind": 3.0, "sun": 0.0, "rain": 1.2}.items():
        morning[k]["readings"] += hourly([v] * 8, datetime(2026, 7, 21, 5, tzinfo=UTC))["readings"]
    assert (await run("watering_need", **morning)).flag is None, "it rained this morning"
    due = await run("watering_need", **summer(20, minutes={2: 10}))
    assert due.detail["minutes"] == pytest.approx(due.value / 1.5 * 60, rel=1e-4)


async def test_deep_roots_and_few_days_leave_it_open() -> None:
    r = await run("watering_need", **summer(6, root_depth_in=36))
    assert r.refused == "too_little_data" and "screwdriver" in r.says
    assert (await run("watering_need", **summer(3))).refused == "too_little_data"
    gap = summer(20)
    gap["sun"]["readings"] = gap["sun"]["readings"][: 24 * 10]
    assert "9 of the 19 days miss some of the weather" in (await run("watering_need", **gap)).says
    with pytest.raises(ValueError, match="cups"):
        await run("watering_need", **summer(20, minutes={1: 5}) | {"sprinkler_in_per_hour": None})


# -- readings as Home Assistant sends them: only when they change
def changes(given: dict[str, Any]) -> dict[str, Any]:
    def only(s: dict[str, Any]) -> dict[str, Any]:
        rs = s["readings"]
        return {"readings": rs[:1] + [b for a, b in zip(rs, rs[1:], strict=False) if a["value"] != b["value"]]}

    return {k: only(v) if isinstance(v, dict) and "readings" in v else v for k, v in given.items()}


async def test_a_dark_night_and_a_dry_day_say_nothing_and_still_count() -> None:
    for more in ({}, {"rain": {18: 1.2}}, {"minutes": {2: 10, 9: 30}}):
        given = summer(20, **more)
        given["wind"] = hourly([6.0 + (h % 3) for h in range(480)], datetime(2026, 7, 1, 5, tzinfo=UTC))
        full, few = await run("watering_need", **given), await run("watering_need", **changes(given))
        assert few.value == pytest.approx(full.value, rel=1e-6) and few.detail["days"] == full.detail["days"]
    dry = summer(20)
    dry["rain"] = {"readings": []}
    assert "rain gauge said nothing" in (await run("watering_need", **dry)).says


async def test_a_day_without_heating_says_nothing_and_still_counts() -> None:
    given = season(60, 0.2, worse=0.3, base=58)
    full, few = await run("heating_need", **given), await run("heating_need", **changes(given))
    assert few.flag == full.flag == "runs_longer"
    assert few.detail["change_pct"] == pytest.approx(full.detail["change_pct"], abs=3), "it may end a mild day earlier"
