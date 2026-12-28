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
from seer.methods import Method, Refusal, Register

from ops_os_oil_gas.gas import ATM, density, z_factor
from ops_os_oil_gas.wells import gas_cv

START = datetime(2025, 1, 1, 12, tzinfo=UTC)
NAMED = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]["entry-points"]["seer.methods"]
ALL: list[Method] = [getattr(import_module(v.split(":")[0]), v.split(":")[1]) for v in NAMED.values()]
REGISTER = Register(more=ALL)


def series(values: list[float], first: int = 0) -> dict[str, Any]:
    return {"readings": [{"at": (START + timedelta(days=first + i)).isoformat(), "value": v} for i, v in enumerate(values)]}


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


def test_the_gas_is_as_published() -> None:
    assert z_factor(2010, 75, 0.7, co2_pct=10, h2s_pct=7) == pytest.approx(0.772, abs=0.012)  # SPE's PetroWiki, Real gases
    assert z_factor(14.7, 60, 0.65) == pytest.approx(1, abs=0.004)
    assert density(300, 120, 0.65, 0.95) == pytest.approx(0.956, abs=0.03)
    with pytest.raises(Refusal):
        z_factor(1000, -150, 0.9)


# -- decline
def shale(days: int, qi: float = 12_000, d: float = 2.5, b: float = 1.2, noise: float = 0.05, seed: int = 1) -> list[float]:
    rng = random.Random(seed)
    return [qi / (1 + b * d * t / 365.25) ** (1 / b) * math.exp(rng.gauss(0, noise)) for t in range(days)]


def truly(days: int, qi: float = 12_000, d: float = 2.5, b: float = 1.2, floor: float = 50) -> float:
    """What such a well makes in all, day by day, with 10% a year at the least."""
    q, total, slowest = qi, 0.0, -math.log(0.9)
    for day in range(int(days + 50 * 365.25)):
        if q < floor:
            break
        total += q
        q *= math.exp(-max(d / (1 + b * d * day / 365.25), slowest) / 365.25)
    return total / 1000


async def test_what_a_shale_well_will_make_is_in_the_range_given() -> None:
    held, truth = 0, truly(700)
    for s in range(20):
        r = await run("gas_decline", rate=series(shale(700, seed=s)), abandon_rate=50)
        assert r.value == pytest.approx(truth, rel=0.1) and r.flag is None
        held += r.low <= truth <= r.high
    assert held >= 16


async def test_a_young_well_gives_a_wide_range_and_says_so() -> None:
    young = await run("gas_decline", rate=series(shale(150)), abandon_rate=50)
    old = await run("gas_decline", rate=series(shale(900)), abandon_rate=50)
    assert (young.high - young.low) / young.value > 3 * (old.high - old.low) / old.value
    assert "less than a year" in young.says and "less than a year" not in old.says


async def test_shut_ins_and_a_slow_start_are_no_decline() -> None:
    q = [2000.0 * (i + 1) for i in range(5)] + shale(600)
    for i in (100, 101, 102, 300, 301):
        q[i] = 0
    q[302] *= 0.3
    r = await run("gas_decline", rate=series(q), abandon_rate=50)
    assert r.flag is None and r.detail["days_left_out"] >= 6 and r.detail["b"] == pytest.approx(1.2, abs=0.3)


async def test_a_well_that_drops_off_its_decline_is_flagged() -> None:
    q = shale(600)
    r = await run("gas_decline", rate=series(q[:-14] + [v * 0.8 for v in q[-14:]]), abandon_rate=50)
    assert r.flag == "below_decline" and r.detail["off_decline_pct"] == pytest.approx(-20, abs=4)


async def test_what_has_no_decline_is_refused() -> None:
    assert (await run("gas_decline", rate=series([5000.0] * 200), abandon_rate=50)).refused == "not_applicable"
    assert (await run("gas_decline", rate=series(shale(60)), abandon_rate=50)).refused == "too_little_data"
    done = await run("gas_decline", rate=series(shale(700)), abandon_rate=9000)
    assert "already" in done.says and done.detail["to_come"] == 0


# -- liquid loading
async def test_a_well_too_slow_to_lift_its_water() -> None:
    given: dict[str, Any] = {"pressure": series([285.3] * 7), "temperature_f": 120, "tubing_id_in": 2.441, "gas_gravity": 0.65}
    assert (await run("liquid_loading", rate=series([600.0] * 7), **given)).flag == "loading"
    assert (await run("liquid_loading", rate=series([1200.0] * 7), **given)).flag is None
    wide = await run("liquid_loading", rate=series([1200.0] * 7), **given | {"tubing_id_in": 4.0})
    assert wide.flag == "loading" and wide.expected == pytest.approx(840 * (4 / 2.441) ** 2, rel=0.015)
    dry = await run("liquid_loading", rate=series([600.0] * 7), **given | {"makes_water": False})
    assert dry.flag is None, "condensate is lighter"
    assert (await run("liquid_loading", rate=series([0.0] * 7), **given)).refused == "too_little_data"


# -- choke
async def test_a_worn_choke_passes_more_than_its_curve() -> None:
    def well(worn: float, days: int = 20) -> dict[str, Any]:
        ups, downs = [1500.0 - 10 * i for i in range(days)], [600.0 + 30 * i for i in range(days)]  # choked, then not
        opens = [30 + i for i in range(days)]
        q = []
        for u, d, o in zip(ups, downs, opens, strict=True):
            one = gas_cv(1, u + ATM, d + ATM, 110, 0.6, z_factor(u + ATM, 110, 0.6), 1.27, 0.7)
            q.append(o * 0.2 * worn / one)
        names = {"rate": q, "upstream": ups, "downstream": downs, "opening": opens}
        return {k: series(v) for k, v in names.items()} | {
            "curve": [[0, 0], [100, 20]], "temperature_f": 110, "gas_gravity": 0.6
        }  # fmt: skip

    assert (await run("choke_wear", **well(1))).detail["off_curve_pct"] == pytest.approx(0, abs=0.1)
    r = await run("choke_wear", **well(1.3))
    assert r.flag == "worn" and r.detail["off_curve_pct"] == pytest.approx(30, abs=0.1)
    assert (await run("choke_wear", **well(0.7))).flag == "restricted"
    since = (START + timedelta(days=18)).isoformat()
    assert (await run("choke_wear", **well(1.3), replaced=since)).refused == "too_little_data"
    small = well(1) | {"curve": [[0, 0], [10, 2]]}
    assert "past the ends" in (await run("choke_wear", **small)).says


# -- compressor
async def test_a_stage_that_lost_efficiency() -> None:
    def stage(loss: float, ratio: float = 3.0) -> dict[str, Any]:
        rng = random.Random(1)
        td = []
        for i in range(60):
            e = 0.85 + rng.gauss(0, 0.004) - (loss if i >= 45 else 0)
            td.append(549.67 * (1 + (3 ** (0.27 / 1.27) - 1) / e) - 459.67)
        ps = [100.0] * 60
        return {
            "suction_pressure": series(ps), "discharge_pressure": series([(p + ATM) * ratio - ATM for p in ps]),
            "suction_temperature": series([90.0] * 60), "discharge_temperature": series(td), "kind": "reciprocating",
            "heat_ratio": 1.27, "clean_from": START.isoformat(), "clean_until": (START + timedelta(days=29)).isoformat(),
        }  # fmt: skip

    r = await run("compressor_stage", **stage(0.06))
    assert r.flag == "efficiency_drop" and r.value == pytest.approx(79, abs=0.5) and r.expected == pytest.approx(85, abs=0.5)
    assert (await run("compressor_stage", **stage(0))).flag is None
    assert "stopped or recycling" in (await run("compressor_stage", **stage(0, ratio=1.05))).says
    swapped = stage(0) | {"discharge_temperature": series([120.0] * 60)}
    assert "can't be" in (await run("compressor_stage", **swapped)).says


async def test_vibration_is_told_by_size_and_foundation() -> None:
    v = series([4.0] * 20)
    given: dict[str, Any] = {"unit": "mm/s", "size": "over 300 kW", "foundation": "rigid"}
    assert (await run("vibration_zone", vibration=v, **given)).detail["zone"] == "B"
    assert (await run("vibration_zone", vibration=v, **given | {"size": "15 to 300 kW"})).flag == "zone_c"
    assert (await run("vibration_zone", vibration=series([12.0] * 20), **given)).flag == "zone_d"
    assert (await run("vibration_zone", vibration=series([1.0] * 13 + [2.5] * 7), **given)).flag == "changed"
    assert (await run("vibration_zone", vibration=series([0.0] * 20), **given)).refused == "too_little_data"


# -- pipe
LINE = {"outside_diameter_in": 12.75, "pressure_psig": 1450, "yield_psi": 52000, "design_factor": 0.72}


def survey(*pairs: tuple[str, float]) -> dict[str, Any]:
    return {"readings": [{"at": d, "value": v} for d, v in pairs]}


async def test_the_place_that_ends_first_governs() -> None:
    places = {
        "thin but still": survey(("2020-01-01", 0.262), ("2025-01-01", 0.260)),
        "thick but fast": survey(("2020-01-01", 0.500), ("2025-01-01", 0.300)),
        "once": survey(("2025-01-01", 0.3)),
        "twice in a week": survey(("2025-01-01", 0.3), ("2025-01-06", 0.29)),
    }
    r = await run("pipe_wall", surveys=places, **LINE)
    assert r.detail["governs"] == "thick but fast" and r.flag == "retire_soon"
    assert r.value == pytest.approx((0.300 - 0.246895) / 0.04, rel=0.01) and "2 of its locations" in r.says
    late = await run("pipe_wall", surveys=places, **LINE, now="2026-06-01")
    assert late.value == pytest.approx(r.value - 1.41, abs=0.01)


async def test_a_wall_at_its_least_or_that_never_thins() -> None:
    thin = await run("pipe_wall", surveys={"a": survey(("2020-01-01", 0.30), ("2025-01-01", 0.24))}, **LINE)
    assert thin.flag == "too_thin" and thin.value < 0 and "engineer" in thin.says
    still = await run("pipe_wall", surveys={"a": survey(("2020-01-01", 0.375), ("2025-01-01", 0.376))}, **LINE)
    assert still.value is None and still.flag is None and still.detail["next_survey"].startswith("203")
    assert (await run("pipe_wall", surveys={"a": survey(("2025-01-01", 0.3))}, **LINE)).refused == "too_little_data"


async def test_co2_is_not_all_there_is() -> None:
    given: dict[str, Any] = {"temperature_f": 131, "pressure_psig": 1015, "co2_pct": 2.1}
    assert (await run("co2_corrosion", **given, h2s_ppmv=100)).refused == "not_applicable"
    assert (await run("co2_corrosion", **given | {"temperature_f": 350}, h2s_ppmv=0)).refused == "not_applicable"
    assert (await run("co2_corrosion", **given, h2s_ppmv=4, measured_mils_per_year=300)).flag == "above_prediction"
    hot = await run("co2_corrosion", **given | {"temperature_f": 250}, h2s_ppmv=0)
    assert hot.detail["film_factor"] < 1
