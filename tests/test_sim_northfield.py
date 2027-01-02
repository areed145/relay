"""The synthetic shale gas field (sim/northfield): that its world does what a field does, and that its folder holds together.

The whole of it, with every piece, is run by ``sim/kit/stand.py``. The kit itself is tested in ``test_sim_kit.py``.
"""

from __future__ import annotations

import asyncio
import csv
import json
import re
import shutil
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import free_port

ROOT = Path(__file__).resolve().parents[1]
KIT, FIELD = ROOT / "sim" / "kit", ROOT / "sim" / "northfield"
sys.path[:0] = [str(KIT), str(FIELD), str(ROOT / "tools")]
import grow  # noqa: E402
import onboard  # noqa: E402
import register  # noqa: E402
from control import ControlSystem  # noqa: E402
from world import FIND, QUIET, Reading, Refused, World, load  # noqa: E402

START = 1_790_000_040.0
HOUR, DAY = 3600, 86400
KIND = load(FIELD)
REGISTER = {e["element"]: e for e in csv.DictReader((FIELD / "register" / "elements.csv").open(newline=""))}
WELLS = [n for n, e in REGISTER.items() if e["kind"] == "well"]


def tags_of(source: dict[str, Any]) -> set[str]:
    """Every tag in a register. A well has its mode's as another name of its own, in a list."""
    found = [r["identifiers"].get("tag") or [] for r in source["records"]]
    return {t for tag in found for t in ([tag] if isinstance(tag, str) else tag)}


def read(name: str) -> Any:
    return yaml.safe_load((FIELD / name).read_text())


# what crosses a limit in sigint/assets.yaml, worked out from that file
LIMITS = {(a["select"]["kind"], role): x for a in read("sigint/assets.yaml")["assets"] for role, x in a["limits"].items()}


def crossed(readings: dict[str, Reading]) -> set[str]:
    out = set()
    for tag, value in readings.items():
        if isinstance(value, str):
            continue
        thing, _, role = tag.rpartition(".")
        limit = LIMITS.get((REGISTER[thing]["kind"], role), {})
        if value < limit.get("low", float("-inf")) or value > limit.get("high", float("inf")):
            out.add(tag)
    return out


def world(days: float = 2) -> World:  # by default after the week's planned work, which is on a Tuesday
    w = KIND("1", START)
    list(w.until(START + days * DAY))
    return w


def after(w: World, hours: float) -> dict[str, int]:
    """Live on, and give the minute in which each reading first crossed its limit."""
    first: dict[str, int] = {}
    began = w.at
    for at, readings in w.until(began + hours * HOUR):
        for tag in crossed(readings):
            first.setdefault(tag, round((at - began) / 60))
    return first


# -- the world ---------------------------------------------------------------------------------------------------------
def test_a_field_that_was_stopped_goes_on_as_it_would_have() -> None:
    whole, part, again = KIND("1", START), KIND("1", START), KIND("1", START)
    want = list(whole.until(START + DAY))
    got = list(part.until(START + DAY / 3))
    again.restore(json.loads(json.dumps(part.kept())))
    assert got + list(again.until(START + DAY)) == want


def test_a_well_is_heard_every_ten_minutes_and_a_plant_every_minute() -> None:
    said = [r for _, r in world().until(START + 2 * DAY + 20 * 60)]
    assert sum("W-101.gas" in r for r in said) == 2 and all("NCS.header_p" in r for r in said)
    assert sum("NCS-A.vibration" in r for r in said) == 4
    assert set().union(*said) == set(KIND.tags)


@pytest.mark.parametrize(("unit", "wells"), [("NCS-B", 8), ("SCS-A", 16)])
def test_a_trip_holds_back_every_well_and_takes_the_lift_from_those_on_the_header(unit: str, wells: int) -> None:
    w = world()
    before = w.readings()
    w.go_wrong("unit_trips", unit)
    with pytest.raises(Refused, match="hasn't been reset"):
        w.order("compressor.start", unit)
    first = after(w, 2)
    station = REGISTER[unit]["parent"]
    low = {t.removesuffix(".casing_p") for t in first if t.endswith(".casing_p")}
    assert low == {n for n in WELLS if REGISTER[n]["lift_gas_from"] == station} and len(low) == wells
    assert first[f"{unit}.tripped"] < first[f"{station}.header_p"] < min(first[f"{n}.casing_p"] for n in low)
    now = w.readings()
    held = {n for n in WELLS if now[f"{n}.gas"] < 0.85 * before[f"{n}.gas"]}  # whether they have gas lift or not
    lines = {n for n, e in REGISTER.items() if e["flows_to"] == station}
    assert held == {n for n in WELLS if REGISTER[n]["flows_to"] in lines} and all(now[f"{x}.pressure"] > 450 for x in lines)
    assert not {t for t in first if t.endswith(".gas")}  # and none of them stands still
    w.hand("reset", unit)
    assert w.order("compressor.start", unit) == {f"{unit}.tripped": False}
    after(w, 2)
    assert w.well()


def test_a_frost_freezes_only_the_exposed_wells_and_methanol_brings_them_back() -> None:
    w = world()
    w.go_wrong("cold_front", "WX", low=8, hours=6)
    first = after(w, 4)
    exposed = {n for n in WELLS if REGISTER[n]["exposed_to"]}
    assert {t.removesuffix(".gas") for t in first if t.endswith(".gas")} == exposed
    assert first["WX.temp"] < min(first[f"{n}.gas"] for n in exposed)
    w.hand("methanol", "NORTH")
    assert not w.well()  # the south's are still frozen
    w.hand("methanol", "SOUTH")
    after(w, 1.5)
    assert w.well()


def test_wells_treated_in_time_do_not_freeze() -> None:
    w = world()
    w.go_wrong("cold_front", "WX", low=8, hours=6)
    after(w, 1)
    w.hand("methanol", "NORTH")
    w.hand("methanol", "SOUTH")
    assert not [t for t in after(w, 8) if t.endswith(".gas")]


def test_a_blocked_disposal_pump_shuts_the_whole_field_in_until_there_is_room() -> None:
    w = world()
    w.go_wrong("disposal_fails", "SWD-P")
    first = after(w, 4)
    assert first["SWD-P.fault"] < first["SWD.level"] < min(first[f"{n}.gas"] for n in WELLS)
    with pytest.raises(Refused, match="blocked"):
        w.order("pump.start", "SWD-P")
    w.hand("clear", "SWD-P")
    w.order("pump.start", "SWD-P")
    with pytest.raises(Refused, match="isn't blocked"):  # somebody who takes over late must not stop it again
        w.hand("clear", "SWD-P")
    after(w, 3)
    assert w.well()


def test_a_dip_shuts_one_pads_wells_until_somebody_opens_the_pad() -> None:
    w = world()
    w.go_wrong("power_dip", "PAD-2", minutes=8)
    after(w, 0.05)
    with pytest.raises(Refused, match="no power"):
        w.order("pad.open", "PAD-2")
    first = after(w, 3)
    assert {t.partition(".")[0] for t in first if t.endswith(".gas")} == {n for n in WELLS if REGISTER[n]["parent"] == "PAD-2"}
    w.order("pad.open", "PAD-2")
    after(w, 2)
    assert w.well()


def test_behind_a_tower_that_is_down_nothing_is_heard_or_reached_and_all_goes_on() -> None:
    w = world()
    w.go_wrong("tower_down", "TWR-S")
    south = {n for n, e in REGISTER.items() if e["radio_by"] == "TWR-S"}
    for _, readings in w.until(w.at + HOUR):
        assert not {t.partition(".")[0] for t in readings if not t.endswith(".mode")} & (
            south | {n for n in WELLS if REGISTER[n]["parent"] in south}
        )
        assert crossed(readings) <= {"TWR-S.link"} and readings["GAS.of_plan"] > 95
    with pytest.raises(Refused, match="TWR-S is down"):
        w.order("pad.open", "PAD-5")
    w.hand("repair_radio", "TWR-S")
    assert w.well()


def test_a_station_stops_itself_in_gas_and_cannot_be_started_into_it() -> None:
    w = world()
    w.go_wrong("gas_leak", "SCS-GD", per_minute=4)
    first = after(w, 0.5)
    assert first["SCS-GD.gas"] < first["SCS-A.tripped"] == first["SCS-B.tripped"] and "NCS-A.tripped" not in first
    with pytest.raises(Refused, match="there is gas"):
        w.order("compressor.start", "SCS-A")
    w.hand("isolate", "SCS-GD")
    after(w, 0.5)
    for unit in ("SCS-A", "SCS-B"):
        w.order("compressor.start", unit)
    after(w, 2)
    assert w.well()


def test_gas_comes_to_a_building_whose_unit_has_tripped_by_itself() -> None:
    w = world()
    w.go_wrong("trips_into_gas", "SCS-A", per_minute=4)
    first = after(w, 0.5)
    assert first["SCS-A.tripped"] < first["SCS-GD.gas"] < first["SCS-B.tripped"]
    w.hand("reset", "SCS-A")
    with pytest.raises(Refused, match="there is gas"):
        w.order("compressor.start", "SCS-A")
    w.hand("isolate", "SCS-GD")
    after(w, 0.5)
    for unit in ("SCS-A", "SCS-B"):
        w.order("compressor.start", unit)
    after(w, 2)
    assert w.well()


def test_what_makes_an_option_unsafe_is_an_alarm_of_the_field_that_opens_cases() -> None:
    """Dispatch can't tell a wrong name from an alarm that is quiet, so a typo here would price a restart into gas."""
    alarms = {r["id"] for r in read("sigint/alarms.yaml")["records"] if r.get("response")}
    decides = [s["decision"] for p in read("setup/dispatch.yaml")["processes"].values() for s in p["steps"] if "decision" in s]
    named = [set(why) for d in decides for why in (d.get("unsafe_while") or {}).values()]
    assert named and all(x <= alarms for x in named)
    [way] = [d for d in decides if "estimates" in d]
    assert set(way["unsafe_while"]) == set(way["estimates"]), "there is no price for going near gas"


def test_a_gauge_that_drifts_says_what_is_not_so() -> None:
    w = world()
    w.go_wrong("gauge_drifts", "W-503", psi_per_minute=3)
    assert set(after(w, 2)) == {"W-503.casing_p"}
    assert w.readings()["W-503.gas"] > 0.9 * world().readings()["W-503.gas"] and not w.well()
    w.hand("calibrate", "W-503")
    assert w.well()


def test_a_burner_that_goes_out_makes_the_gas_too_wet_to_sell_and_leaves_the_wells_alone() -> None:
    w = world()
    w.go_wrong("burner_out", "SCS-DH")
    first = after(w, 1.5)
    assert set(first) == {"SCS-DH.wet", "GAS.of_plan"} and first["SCS-DH.wet"] < first["GAS.of_plan"]
    now = w.readings()
    assert now["SCS-FL.flow"] > 0 == now["NCS-FL.flow"] and now["SALES.flow"] == now["GAS.rate"]
    w.hand("relight", "SCS-DH")
    after(w, 1)
    assert w.well() and w.readings()["SCS-FL.flow"] == 0


def test_a_well_makes_less_each_year_and_a_new_one_loses_the_most() -> None:
    now, later = KIND("1", START).readings(), KIND("1", START + 365 * DAY).readings()
    left = {n: later[f"{n}.gas"] / now[f"{n}.gas"] for n in WELLS}
    new = {n for n in WELLS if REGISTER[n]["parent"] == "PAD-3"}
    assert max(left[n] for n in new) < 0.7 < min(left[n] for n in left.keys() - new) and max(left.values()) < 1


def test_the_test_separator_measures_one_well_a_day() -> None:
    w = world()
    seen = {}
    for _, r in w.until(w.at + 8 * DAY):
        n = r["PAD-1-TS.well"]
        if abs(r["PAD-1-TS.gas"] / w.state["wells"][f"W-10{n}"]["gas"] - 1) < 0.02:
            seen[n] = True
    assert len(seen) == 8


def test_all_gas_finds_its_way_from_each_well_to_the_buyer() -> None:
    for name in WELLS:
        way = [name]
        while onward := REGISTER[way[-1]]["flows_to"]:
            way.append(onward)
        assert [REGISTER[x]["kind"] for x in way] == ["well", "line", "station", "line", "meter"]


# -- the folder ----------------------------------------------------------------------------------------------------------
def test_the_field_fits_its_ontology_and_its_world() -> None:
    onto, source = onboard.Site(FIELD).register() or ({}, {})
    assert tags_of(source) == set(KIND.tags) and onto["strict"]


def test_the_hierarchy_of_flow_has_every_well_under_the_sales_meter_and_is_not_what_it_is_part_of() -> None:
    hierarchies = read("lattice/field.yaml")["hierarchies"]
    assert next(iter(hierarchies)) == "equipment", "the physical one is first"
    flow = hierarchies["flow"]
    assert flow["relations"] == ["flows_to"] and flow["contains"] is False
    ends = {e["flows_to"] for e in REGISTER.values()} - {"", *(n for n, e in REGISTER.items() if e["flows_to"])}
    assert ends == {"SALES"}


def test_every_upset_is_one_that_the_world_the_process_and_the_register_know() -> None:
    asked = [s for p in read("setup/dispatch.yaml")["processes"].values() for s in p["steps"] if "decision" in s]
    options = [o for s in asked for o in s["decision"]["options"]]
    rotas = read("setup/dispatch.yaml")["on_call"]["rotas"]
    for u in read("upsets.yaml")["upsets"]:
        things = u["thing"] if isinstance(u["thing"], list) else [u["thing"]]
        assert u["does"] in {*KIND.upsets, QUIET} and set(things) <= set(REGISTER)
        assert {u["key"]["first"], u["key"].get("then", "decline")} <= {*options, "decline"} and u["key"]["who"] in rotas
        assert all(a in KIND.orders for c in u["key"]["commands"] for a in c)
    steps = [s for k in read("crew.yaml")["knows"] for s in [*k["does"], *k.get("otherwise", [])]]
    assert {s[k] for s in steps for k in ("decide", "instead") if k in s} <= set(options)
    assert {s["hand"] for s in steps if "hand" in s} <= {*KIND.by_hand, FIND}
    assert {s["ask"] for s in steps if "ask" in s} <= set(KIND.orders)


def test_every_alarm_means_something_to_the_crew() -> None:
    knows = read("crew.yaml")["knows"]
    for record in read("sigint/alarms.yaml")["records"]:
        if record.get("response"):
            assert any(re.search(k["says"], record["summary"]) for k in knows), record["id"]


def test_everyone_on_a_rota_has_a_phone_and_the_same_role_in_dispatch_and_helm() -> None:
    crew, dispatch, helm = read("crew.yaml")["people"], read("setup/dispatch.yaml"), read("setup/helm.yaml")
    assert dispatch["roles"] == helm["roles"] == {who: [p["role"]] for who, p in crew.items()}
    pager = next(b for b in read("config/relay.yaml")["bridges"] if b["name"] == "pager")
    assert pager["people"] == {who: [{"crew": p["phone"]}] for who, p in crew.items()}


def test_every_name_the_field_adds_is_its_own() -> None:
    """Names are shared by the whole node (#454), so these must not meet another site's."""
    dispatch, helm = read("setup/dispatch.yaml"), read("setup/helm.yaml")
    names = [*dispatch["processes"], *dispatch["on_call"]["rotas"], *dispatch["paging"]["escalation"]]
    names += [x["name"] for x in [*dispatch["triggers"], *dispatch["paging"]["events"], *helm["policies"]]]
    assert all(n.startswith("field-") for n in names), names


def test_nothing_on_the_test_setup_can_reach_anything_but_this_machine() -> None:
    for file in [*(FIELD / "config").glob("*.yaml"), FIELD / "simulator.yaml"]:
        hosts = re.findall(r"\w[\w+.-]*://([^/:\s\"]+)", re.sub(r"sqlite:\S+|(?m:#.*$)", "", file.read_text()))
        assert set(hosts) <= {"127.0.0.1"}, (file, hosts)
    assert {a["type"] for a in read("config/helm.yaml")["adapters"].values()} == {"sim_control"}


# -- its size ------------------------------------------------------------------------------------------------------------
def test_the_register_in_the_folder_is_what_grow_writes(tmp_path: Path) -> None:
    grow.write(tmp_path, len(WELLS))
    for name in ("elements.csv", "attributes.csv", "details.csv", "places.geojson"):
        assert (tmp_path / name).read_text() == (FIELD / "register" / name).read_text()


def test_a_larger_field_has_the_first_wells_as_they_were_and_fails_the_same_way(tmp_path: Path) -> None:
    big = tmp_path / "big"
    shutil.copytree(FIELD, big, ignore=shutil.ignore_patterns("__pycache__"))
    grow.write(big / "register", 120)
    kind = load(big)
    things = {e["element"]: e for e in csv.DictReader((big / "register" / "elements.csv").open(newline=""))}
    assert sum(e["kind"] == "well" for e in things.values()) == 120 and REGISTER.items() <= things.items()
    onto, source = onboard.Site(big).register() or ({}, {})
    assert tags_of(source) == set(kind.tags) and onto["strict"]
    w = kind("1", START)
    list(w.until(START + 2 * DAY))
    assert w.well()
    w.go_wrong("unit_trips", "NCS2-A")
    readings = [r for _, r in w.until(w.at + HOUR)][-30:]
    low = {t.partition(".")[0] for r in readings for t, v in r.items() if t.endswith(".casing_p") and v < 910}
    assert low == {n for n, e in things.items() if e.get("lift_gas_from") == "NCS2" and e["kind"] == "well"}


def test_everything_in_a_field_of_any_size_has_a_place_of_its_own_on_its_map(tmp_path: Path) -> None:
    things = {e["element"]: e for e in grow.register(400).things}
    grow.write(tmp_path, 400)
    at = {n: g["coordinates"] for n, g in register.places(tmp_path / "places.geojson").items()}
    nowhere = {n for n in things.keys() - at.keys() if things[n]["kind"] != "area"}
    assert nowhere == {"NORTH", "SOUTH", "GAS"}  # these are not anywhere
    assert len({json.dumps(c) for c in at.values()}) == len(at)
    for name, e in things.items():
        if things.get(e.get("parent", ""), {}).get("kind") in ("pad", "station") and e["kind"] not in ("line", "camera"):
            (x, y), [outline] = at[name], at[e["parent"]]
            assert outline[0] == outline[-1] and min(p[0] for p in outline) < x < max(p[0] for p in outline)
            assert min(p[1] for p in outline) < y < max(p[1] for p in outline)
    kinds = ("pad", "station", "tower", "tank", "pump", "weather")
    apart = [c[0][0] if isinstance(c[0], list) else c for n, c in at.items() if things[n]["kind"] in kinds]
    assert all(max(abs(ax - bx), abs(ay - by)) > 0.0025 for i, (ax, ay) in enumerate(apart) for bx, by in apart[:i])  # some 250 m


AIRPORT_MAP = (FIELD.parent / "airport", "taxiways", "taxiway")


@pytest.mark.parametrize(("site", "database"), [("northfield", "cmms"), ("airport", "facilities"), ("ocant", "records")])
def test_a_things_cards_are_of_columns_that_its_tables_have(site: str, database: str) -> None:
    folder, shown = FIELD.parent / site, set()
    with sqlite3.connect(":memory:") as c:
        c.executescript((folder / "documents" / f"{database}.sql").read_text())
        for source in yaml.safe_load((folder / "documents.yaml").read_text())["sources"]:
            for t in source.get("tables", []):
                there = {r[1] for r in c.execute(f"PRAGMA table_info({t['table']})")}
                for card in t.get("cards", []):
                    one = {card[k] for k in ("text", "label", "at") if k in card}
                    noted = {c for n in card.get("note", []) for c in re.findall(r"{(.+?)}", n) or [n]}  # every {days} days
                    named = one.union(card.get("where", {}), noted)
                    assert named <= there, (t["table"], card["title"], named - there)
                    shown.add(card["title"])
    assert shown if site == "airport" else {"Open work orders", "Spare parts", "Down now", "Downtime"} <= shown


@pytest.mark.parametrize(("site", "file", "kind"), [(FIELD, "lift-lines", "line"), AIRPORT_MAP])
def test_what_a_map_file_draws_is_a_thing_with_the_same_shape(site: Path, file: str, kind: str) -> None:
    with (site / "register" / "elements.csv").open(newline="") as f:
        kinds = {e["element"]: e["kind"] for e in csv.DictReader(f)}
    at = register.places(site / "register" / "places.geojson")
    drawn = json.loads((site / "gis" / f"{file}.geojson").read_text())["features"]
    for feature in drawn:
        name = feature["properties"]["name"]
        assert kinds[name] == kind and at[name] == feature["geometry"]
    sources = yaml.safe_load((site / "documents.yaml").read_text())["sources"]
    readers = [d["reader"] for s in sources for d in s.get("documents", []) if d["reader"]["type"] == "map"]
    assert readers and all("thing" in r for r in readers), "Dossier is told which thing each shape is"


def test_no_level_of_a_field_is_a_long_list_and_a_lease_has_all_that_is_behind_its_gate() -> None:
    things = {e["element"]: e for e in grow.register(200).things}
    of = Counter(e.get("parent", "") for e in things.values())
    assert of[""] == 9 and max(of.values()) == 13  # a pad: its wells, its test separator, its three lines and its camera
    for e in things.values():
        if e["kind"] in ("pad", "station", "tower"):
            assert e["parent"] == things[e["behind"]]["parent"] and e["parent"] != ""
        if e["kind"] == "camera":
            assert e["parent"] in e["sees"].split(";")
    plot = {n: [[float(v) for v in p.split()] for p in e["at"].split(",")] for n, e in things.items() if e.get("at")}
    for name, e in things.items():
        if things.get(e.get("parent", ""), {}).get("kind") == "lease" and e["kind"] != "line":
            (x0, y0), _, (x1, y1), *_ = plot[e["parent"]]
            assert all(x0 < x < x1 and y0 < y < y1 for x, y in plot[name]), f"{name} is on its lease"


def test_a_field_without_seer_waits_for_no_agent_and_changes_nothing_else(tmp_path: Path) -> None:
    lean = tmp_path / "lean"
    shutil.copytree(FIELD, lean, ignore=shutil.ignore_patterns("__pycache__"))
    grow.without_seer(lean)
    site = onboard.Site(lean)
    assert not site.has("seer")
    was, now = read("setup/dispatch.yaml"), yaml.safe_load((lean / "setup" / "dispatch.yaml").read_text())
    for process in was["processes"].values():
        process["steps"] = [s for s in process["steps"] if "agent" not in s]
    assert now == was and [len(was["processes"][p]["steps"]) for p in ("field-alarm", "field-unit")] == [3, 4]
    with pytest.raises(ValueError, match="site.yaml has no line"):
        grow.without_seer(lean)


def test_a_field_is_made_of_whole_pads() -> None:
    for wells in (0, 32, 41):
        with pytest.raises(ValueError, match="in pads of 8"):
            grow.register(wells)


def test_what_is_late_never_goes_to_the_only_role_that_approves() -> None:
    """Whoever takes a case over asks Helm for the command, and nobody approves what they asked for."""
    dispatch = read("setup/dispatch.yaml")
    later = {s["escalate_to"] for s in dispatch["processes"]["field-alarm"]["steps"] if "escalate_to" in s}
    later |= {to["to"] for rungs in dispatch["paging"]["escalation"].values() for to in rungs}
    for policy in read("setup/helm.yaml")["policies"]:
        assert all(set(policy["approvers"]) - {role} for role in later), policy["name"]
    pages = {e["to"] for e in dispatch["paging"]["events"]}
    assert not pages & later  # who is asked to approve isn't who took it over


# -- planned work --------------------------------------------------------------------------------------------------------
def test_a_quiet_fortnight_crosses_no_limit_but_at_the_one_well_a_week_that_is_worked_on() -> None:
    w = KIND("1", START)
    worked, low = set(), 0
    for _, readings in w.until(START + 14 * DAY):
        assert w.well()
        for tag in crossed(readings):
            thing = tag.partition(".")[0]
            assert readings[f"{thing}.mode"] == "workover", tag
            low += 1
        worked |= {t.partition(".")[0] for t, v in readings.items() if v == "workover"}
    assert len(worked) == 2 and low > 50


def test_a_wells_mode_is_said_while_its_tower_is_down() -> None:
    w = KIND("1", START)
    list(w.until(START + DAY))
    w.go_wrong("tower_down", "TWR-S")
    said = [r for _, r in w.until(START + 2 * DAY)]
    assert not any("W-408.gas" in r for r in said[1:])
    assert {r["W-408.mode"] for r in said} >= {"producing"} and all(r.keys() >= {f"{n}.mode" for n in WELLS} for r in said)


def test_the_control_system_knows_a_switch_before_anything_was_heard_by_radio() -> None:
    async def first_start() -> Any:
        w = KIND("1", START)
        system = ControlSystem(w, free_port())
        await system.start()
        try:
            for at, readings in w.until(START + 10 * 60):
                await system.tell(at, readings)
            return [await system.field.nodes[thing].read_value() for thing in ("PAD-1.shut", "W-101.open", "W-101.mode")]
        finally:
            await system.field.stop()

    assert set(KIND("1", START).readings()) == set(KIND.tags)
    assert asyncio.run(first_start()) == [False, True, "producing"]
