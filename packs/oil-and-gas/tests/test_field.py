"""The methods against the synthetic shale gas field, whose wells and machines are sound and whose future can be had."""

from __future__ import annotations

import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from seer.methods import Register

from ops_os_oil_gas.machines import COMPRESSOR_STAGE
from ops_os_oil_gas.wells import CHOKE_WEAR, GAS_DECLINE, LIQUID_LOADING

SITE = Path(__file__).resolve().parents[3] / "sim" / "northfield"
REGISTER = Register(more=[COMPRESSOR_STAGE, CHOKE_WEAR, GAS_DECLINE, LIQUID_LOADING])
START = datetime(2026, 11, 3, tzinfo=UTC)


@pytest.fixture(scope="module")
def field() -> Any:
    """The field's module, with twelve days of its readings, one an hour."""
    sys.path[:0] = [str(SITE.parent / "kit"), str(SITE)]
    from world import load

    kind = load(SITE)
    module = sys.modules[kind.__module__]
    seen: dict[str, list[tuple[float, float]]] = {}
    last: dict[str, float] = {}
    for at, readings in kind("2", START.timestamp()).until(START.timestamp() + 12 * 86400):
        for tag, v in readings.items():
            if not isinstance(v, bool | str) and at - last.get(tag, 0) >= 3600:
                last[tag] = at
                seen.setdefault(tag, []).append((at, float(v)))
    module.seen = seen  # type: ignore[attr-defined]
    return module


def series(points: list[tuple[float, float]], times: float = 1) -> dict[str, Any]:
    return {"readings": [{"at": datetime.fromtimestamp(at, UTC).isoformat(), "value": v * times} for at, v in points]}


def choke(field: Any, well: str, passes: float = 1) -> dict[str, Any]:
    d, line = field.DETAILS[well], field.LINE_OF[field.REGISTER[well]["parent"]]
    return {
        "rate": series(field.seen[f"{well}.gas"], passes), "upstream": series(field.seen[f"{well}.tubing_p"]),
        "downstream": series(field.seen[f"{line}.pressure"]), "opening": series(field.seen[f"{well}.choke"]),
        "curve": d["choke_cv"], "choked_at": d["choke_xt"], "gas_gravity": d["gas_gravity"], "temperature_f": 85,
    }  # fmt: skip


async def test_no_sound_choke_is_flagged_and_a_worn_or_blocked_one_is(field: Any) -> None:
    for well in field.WELLS:
        r = await REGISTER.run("choke_wear", choke(field, well))
        assert r.refused is None and r.flag is None, f"{well}: {r.says}"
        assert r.detail["off_curve_pct"] == pytest.approx(0, abs=4), well
    for passes, flag in ((1.25, "worn"), (0.75, "restricted")):
        for well in field.WELLS[::8]:
            assert (await REGISTER.run("choke_wear", choke(field, well, passes))).flag == flag, well


async def test_only_wells_on_gas_lift_are_too_slow_to_lift_their_water(field: Any) -> None:
    flags: dict[str, set[str | None]] = {}
    for well in field.WELLS:
        d = field.DETAILS[well]
        r = await REGISTER.run(
            "liquid_loading",
            {"rate": series(field.seen[f"{well}.gas"]), "pressure": series(field.seen[f"{well}.tubing_p"]), "temperature_f": 85,
             "tubing_id_in": d["tubing_id"], "gas_gravity": d["gas_gravity"]},
        )  # fmt: skip
        assert r.refused is None, f"{well}: {r.says}"
        flags.setdefault(d["lift"], set()).add(r.flag)
    assert flags["flowing"] == {None} and "loading" not in flags["plunger"]
    assert "loading" in flags["gas lift"], "which is why they are on it"


async def test_every_stage_is_steady_and_a_leaking_valve_shows(field: Any) -> None:
    for unit in field.UNITS:
        d, hot = field.DETAILS[unit], field.seen[f"{unit}.discharge_t"]
        given = {
            "suction_pressure": series(field.seen[f"{unit}.suction_p"]),
            "discharge_pressure": series(field.seen[f"{unit}.discharge_p"]),
            "suction_temperature": series(field.seen[f"{unit}.suction_t"]), "discharge_temperature": series(hot),
            "kind": d["kind"], "heat_ratio": d["heat_ratio"], "days": 5, "clean_from": START.isoformat(),
            "clean_until": (START + timedelta(days=5)).isoformat(),
        }  # fmt: skip
        sound = await REGISTER.run("compressor_stage", given)
        assert sound.refused is None and sound.flag is None and 70 < sound.value < 95, f"{unit}: {sound.says}"
        late = (START + timedelta(days=5)).timestamp()
        leaks = series([(at, v + 25 * (at > late)) for at, v in hot])
        assert (await REGISTER.run("compressor_stage", given | {"discharge_temperature": leaks})).flag == "efficiency_drop", unit


async def test_what_a_well_will_make_is_about_what_it_then_makes(field: Any) -> None:
    """From the daily rates since its first gas, which the field's historian doesn't keep yet (relay#674)."""
    today, held, asked = int(START.timestamp() // 86400), 0, 0
    for well in field.WELLS[::4]:
        first, rng = int(field.FIRST_GAS[well] // 86400) + 30, random.Random(well)
        if today - first < 365:
            continue
        rate = series([(day * 86400, field._makes(well, day) * rng.gauss(1, 0.02)) for day in range(first, today)])
        r = await REGISTER.run("gas_decline", {"rate": rate, "abandon_rate": 50, "terminal_pct": 5})
        assert r.refused is None and r.flag is None, f"{well}: {r.says}"
        # what it makes in the end, on the same terms: 5 percent a year once it falls no faster, for 50 years or until 50 Mcf/d
        total, q, share = 0.0, field._makes(well, first), 0.95 ** (1 / 365.25)
        for day in range(first, today + int(50 * 365.25)):
            q = min(q * share, field._makes(well, day)) if day > first else q
            if q < 50:
                break
            total += q / 1000
        assert r.value == pytest.approx(total, rel=0.02), f"{well}: {r.says}"
        asked += 1
        held += r.low <= total <= r.high
    assert asked >= 5 and held >= 0.8 * asked
