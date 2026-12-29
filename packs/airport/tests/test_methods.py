"""Each method against a published or hand-worked answer, against made-up data whose truth is known, and where it must refuse."""

from __future__ import annotations

import csv
import json
import random
import sys
import tomllib
from datetime import UTC, datetime, timedelta
from importlib import import_module
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from seer.methods import Method, Reading, Register, Result

ZONE = "America/Chicago"
SITE = Path(__file__).resolve().parents[3] / "sim" / "airport"
NAMED = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]["entry-points"]["seer.methods"]
ALL: list[Method] = [getattr(import_module(v.split(":")[0]), v.split(":")[1]) for v in NAMED.values()]
REGISTER = Register(more=ALL)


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


def said(at: datetime, value: float) -> dict[str, Any]:
    return {"readings": [{"at": at.isoformat(), "value": value}]}


# -- flights, against what the synthetic airport then does
def airport(seed: str, at: datetime) -> Any:
    sys.path[:0] = [str(SITE.parent / "kit"), str(SITE)]
    from world import load

    return load(SITE)(seed, at.timestamp())


def timetable() -> dict[str, list[str]]:
    """Each gate's departures, as the airport's register has them."""
    with (SITE / "register" / "details.csv").open(newline="") as f:
        return {row["element"]: json.loads(row["value"]) for row in csv.DictReader(f) if row["detail"] == "timetable"}


@pytest.mark.parametrize("hour,storm", [(8, 60), (11, 120), (11, 200), (15, 90), (17, 150)])
async def test_it_says_what_the_synthetic_airport_then_does(hour: int, storm: int) -> None:
    """Asked half an hour into a storm, with the ramp opening 15 minutes after its last strike."""
    begin = datetime(2026, 11, 3, hour, tzinfo=ZoneInfo(ZONE))
    w = airport("1", begin - timedelta(hours=1))

    def minutes(n: int) -> None:
        for _ in range(n):
            w.at += 60
            w.step()

    minutes(60)
    w.storm("WX", storm)
    minutes(30)
    now = datetime.fromtimestamp(w.at, UTC)
    canceled = w.state["canceled"]
    r = await run(
        "flight_recovery", timetable=timetable(), behind={g: said(now, w._behind(g)) for g in timetable()}, time_zone=ZONE,
        now=now.isoformat(), stopped=True, ramp_closed=True,
        opens=(now + timedelta(minutes=storm - 30 + 15)).isoformat(), per_hour=7.5, turn_min=45,
    )  # fmt: skip
    w.state["held"] = True  # somebody says when work starts again
    late_until = 0.0
    for i in range(14 * 60):
        before = {g: (x["due"], w.at) for g, x in w.state["gates"].items()}
        minutes(1)
        for g, x in w.state["gates"].items():
            if x["due"] != before[g][0] and w.at - before[g][0] >= 15 * 60:
                late_until = i + 1
    assert r.detail["canceled"] == w.state["canceled"] - canceled
    assert r.value * 60 == pytest.approx(late_until, abs=20)


async def test_a_later_opening_gives_the_range() -> None:
    now = datetime(2026, 11, 3, 18, tzinfo=UTC)
    given: dict[str, Any] = {
        "timetable": timetable(), "behind": {g: said(now, 0) for g in timetable()}, "time_zone": ZONE, "now": now.isoformat(),
        "per_hour": 7.5, "turn_min": 45,
    }  # fmt: skip
    calm = await run("flight_recovery", **given, stopped=False)
    assert "No flight" in calm.says and calm.value == 0
    r = await run("flight_recovery", **given, stopped=True, opens="2026-11-03T19:00:00Z", opens_latest="2026-11-03T23:00:00Z")
    assert r.low == r.value < r.high and r.detail["canceled"] <= r.detail["canceled_latest"] and "at the latest" in r.says
    assert (await run("flight_recovery", **given, stopped=True, opens="2026-11-03T17:00:00Z")).refused == "missing_input"
    few = await run("flight_recovery", **given | {"per_hour": 2}, stopped=True, opens="2026-11-03T19:00:00Z")
    assert few.refused == "not_applicable" or few.detail["canceled"] > 5
    quiet = {g: said(now - timedelta(hours=6), 0) for g in timetable()}
    still = await run("flight_recovery", **given | {"behind": quiet}, stopped=True, opens="2026-11-03T19:00:00Z")
    assert still.value == r.value
    stuck = given["behind"] | {"A1": said(now - timedelta(hours=1), 40)}
    assert "feed may have stopped" in (await run("flight_recovery", **given | {"behind": stuck}, stopped=False)).says
    del given["behind"]["B4"]
    assert "B4" in (await run("flight_recovery", **given, stopped=False)).says
    with pytest.raises(ValueError, match="needs opens"):
        await run("flight_recovery", **given, stopped=True)
    with pytest.raises(ValueError, match="not a time"):
        await run("flight_recovery", **given | {"timetable": {"A1": ["6:40"]}}, stopped=False)


# -- deicing fluid
def tank(hours: float, start: float, per_hour: float, truck_at: float | None = None, seed: int = 1) -> dict[str, Any]:
    rng, first = random.Random(seed), datetime(2026, 1, 5, 6, tzinfo=UTC)
    out, level = [], start
    for m in range(int(hours * 60) + 1):
        level -= per_hour / 60 if m else 0
        if truck_at is not None and m == int(truck_at * 60):
            level += 8000
        out.append({"at": (first + timedelta(minutes=m)).isoformat(), "value": level + rng.gauss(0, 20)})
    return {"readings": out}


async def test_the_tank_is_told_in_time() -> None:
    given: dict[str, Any] = {"icing_since": "2026-01-05T06:00:00Z", "icing_until": "2026-01-05T16:00:00Z", "delivery_hours": 2}
    for seed in range(10):
        r = await run("fluid_lasts", level=tank(2, 10_000, 1200, seed=seed), **given)
        assert r.low <= 7600 / 1200 <= r.high and r.flag == "order_soon" and r.detail["per_hour"] == pytest.approx(1200, rel=0.05)
    assert (await run("fluid_lasts", level=tank(2, 10_000, 3000), **given)).flag == "too_late"
    ends = given | {"icing_until": "2026-01-05T10:00:00Z"}
    assert "so it lasts" in (await run("fluid_lasts", level=tank(2, 10_000, 1200), **ends)).says
    coming = await run("fluid_lasts", level=tank(2, 10_000, 1200), **given, on_its_way="2026-01-05T10:00:00Z", truck_gal=8000)
    assert coming.flag is None and "in time" in coming.says


async def test_a_delivery_is_no_use_of_fluid() -> None:
    given: dict[str, Any] = {"icing_since": "2026-01-05T06:00:00Z", "icing_until": "2026-01-06T06:00:00Z", "delivery_hours": 2}
    r = await run("fluid_lasts", level=tank(4, 8000, 1500, truck_at=2.1), **given)
    assert r.detail["per_hour"] == pytest.approx(1500, rel=0.05) and r.detail["level"] == pytest.approx(10_000, abs=80)
    assert (await run("fluid_lasts", level=tank(0.5, 8000, 1500), **given)).refused == "too_little_data"
    still = {"readings": [r | {"value": 8000.0} for r in tank(3, 8000, 0)["readings"]]}
    assert "No fluid is being used" in (await run("fluid_lasts", level=still, **given)).says


# -- the weekly exercise's own upsets, answered from the readings that Sigint would give
class Watched:
    """The synthetic airport, with every reading it sends kept as the historian keeps it."""

    def __init__(self, seed: str, at: datetime) -> None:
        self.w, self.kept = airport(seed, at), dict[str, list[Reading]]()

    def live(self, minutes: int) -> None:
        for _ in range(minutes):
            self.w.at += 60
            self.w.step()
            for tag, v in self.w.readings().items():
                its = self.kept.setdefault(tag, [])
                if not its or its[-1].value != float(v):  # Relay sends only changes
                    its.append(Reading(at=self.now, value=float(v)))

    @property
    def now(self) -> datetime:
        return datetime.fromtimestamp(self.w.at, UTC)

    async def ask(self, method: str, **given: Any) -> Result:
        async def history(tags: list[str], since: str) -> dict[str, list[Reading]]:
            return {t: self.kept[t] for t in tags}

        return await Register(history, more=ALL).run(method, given)


@pytest.mark.parametrize("seed", range(6))
async def test_the_weekly_storm(seed: int) -> None:
    rng = random.Random(seed)
    minutes = rng.randint(60, 150)
    a = Watched(str(seed), datetime(2026, 11, 3, rng.randint(7, 15), tzinfo=ZoneInfo(ZONE)))
    a.live(60)
    rate = a.kept["FEED.rate"][-1].value
    a.w.go_wrong("storm", "WX", minutes=minutes)
    a.live(20)
    a.w.hold_ramp("RAMP")
    assert a.kept["FEED.rate"][-1].value == 0, "no runway is open"
    said = await a.ask(
        "flight_recovery", timetable=timetable(), behind={g: {"tag": f"{g}.behind", "since": "1D"} for g in timetable()},
        now=a.now.isoformat(), time_zone=ZONE, stopped=True, ramp_closed=True,
        opens=(a.now + timedelta(minutes=minutes - 20 + 15)).isoformat(),
        per_hour=rate, turn_min=45,
    )  # fmt: skip
    a.live(14 * 60)
    late = [r.at for g in timetable() for r in a.kept[f"{g}.behind"] if r.value >= 15]
    then = a.now - timedelta(minutes=14 * 60)
    assert said.refused is None and said.detail["canceled"] == a.w.state["canceled"]
    assert said.value * 60 == pytest.approx((max(late) - then) / timedelta(minutes=1), abs=30), said.says


@pytest.mark.parametrize("seed", range(6))
async def test_the_weekly_shortage_of_fluid(seed: int) -> None:
    async def asked(a: Watched) -> Result:
        return await a.ask(
            "fluid_lasts", level={"tag": "DEICE.level", "since": "1D"}, icing_since=began.isoformat(),
            icing_until=(began + timedelta(hours=hours)).isoformat(), delivery_hours=1,
        )  # fmt: skip

    hours = random.Random(seed).randint(5, 8)
    a = Watched(str(seed), datetime(2027, 1, 5, 10, tzinfo=ZoneInfo(ZONE)))
    a.live(10)
    began = a.now
    a.w.go_wrong("fluid_runs_short", "DEICE", hours=hours)
    a.live(70)
    first = await asked(a)
    empty = 10_000 / 2_400 * 60 - 70  # nobody orders, and it goes on
    assert first.low * 60 - 5 <= empty <= first.high * 60 + 5 and first.flag in ("order_soon", "order_now")
    while a.now < began + timedelta(hours=hours):  # somebody orders when it says to
        a.live(15)
        r = await asked(a)
        assert a.w.state["fluid"] > 200, "it ran out"
        if r.flag in ("order_now", "too_late") and not a.w.state["truck"]:
            assert r.flag == "order_now"
            a.w.order_fluid("DEICE")
            a.live(1)
            assert a.kept["DEICE.truck"][-1].value == 59
