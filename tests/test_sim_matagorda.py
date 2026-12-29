"""The synthetic offshore field (sim/matagorda): that its world does what a field at sea does, and that its folder is whole."""

from __future__ import annotations

import csv
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
KIT, BAY = ROOT / "sim" / "kit", ROOT / "sim" / "matagorda"
sys.path[:0] = [str(KIT), str(ROOT / "tools"), str(ROOT / "drill" / "kit")]
import onboard  # noqa: E402
import register  # noqa: E402
from scada_sim import URI  # noqa: E402
from world import FIND, QUIET, Reading, Refused, World, load  # noqa: E402

START = 1_790_000_040.0
HOUR, DAY = 3600, 86400
KIND = load(BAY)
SPEC = importlib.util.spec_from_file_location("grow_matagorda", BAY / "grow.py")  # the onshore field's is called grow too
assert SPEC and SPEC.loader
grow = importlib.util.module_from_spec(SPEC)
sys.modules["grow_matagorda"] = grow
SPEC.loader.exec_module(grow)
REGISTER = {e["element"]: e for e in csv.DictReader((BAY / "register" / "elements.csv").open(newline=""))}
WELLS = [n for n, e in REGISTER.items() if e["kind"] == "well"]
TRAINS = [n for n, e in REGISTER.items() if e["kind"] == "train"]


def tags_of(source: dict[str, Any]) -> set[str]:
    found = [r["identifiers"].get("tag") or [] for r in source["records"]]
    return {t for tag in found for t in ([tag] if isinstance(tag, str) else tag)}


def read(name: str) -> Any:
    return yaml.safe_load((BAY / name).read_text())


def write(folder: Path, platforms: int) -> None:
    grow.register(platforms).write(folder, grow.COLUMNS.split())


def world(days: float = 1) -> World:
    w = KIND("1", START)
    list(w.until(START + days * DAY))
    return w


def after(w: World, hours: float) -> dict[str, Reading]:
    """Live on, and give the last of everything that was heard."""
    heard: dict[str, Reading] = {}
    for _, readings in w.until(w.at + hours * HOUR):
        heard |= readings
    return heard


def lifted(heard: dict[str, Reading]) -> float:
    return sum(float(v) for t, v in heard.items() if t.endswith(".lift"))


def test_a_field_that_was_stopped_goes_on_as_it_would_have() -> None:
    whole, part, again = KIND("1", START), KIND("1", START), KIND("1", START)
    want = list(whole.until(START + DAY))
    got = list(part.until(START + DAY / 3))
    again.restore(json.loads(json.dumps(part.kept())))
    assert got + list(again.until(START + DAY)) == want


def test_everything_in_the_register_is_heard_and_a_quiet_week_stays_well() -> None:
    w = KIND("1", START)
    said = [r for _, r in w.until(START + 7 * DAY)]
    assert set().union(*said) == set(KIND.tags) and w.well()
    assert not any(v for r in said for t, v in r.items() if t.endswith(".tripped"))
    assert all(r["MBF.flow"] < 2000 for r in said if "MBF.flow" in r)


def test_a_bearing_that_nobody_sees_to_trips_its_train_and_every_well_on_lift_gets_less() -> None:
    w = world()
    before = after(w, 1)
    w.go_wrong("bearing_wears", "MBG-A", hours=4)
    warned = after(w, 3)
    assert warned["MBG-A.vibration"] > 0.3 and not warned["MBG-A.tripped"]
    late = after(w, 2)
    assert late["MBG-A.tripped"] and not late["MBG-B.tripped"] and late["MBF.flow"] > 2000
    assert late["MBG.header_p"] < 1420 and lifted(late) < 0.8 * lifted(before)
    with pytest.raises(Refused, match="bearing is worn"):
        w.order("train.start", "MBG-A")
    w.hand("change_bearing", "MBG-A")
    w.order("train.start", "MBG-A")
    assert after(w, 3)["MBF.flow"] < 2000 and w.well()


def test_a_train_that_is_stopped_for_its_bearing_has_not_tripped() -> None:
    w = world()
    w.go_wrong("bearing_wears", "MBG-B", hours=5)
    after(w, 3)
    with pytest.raises(Refused, match="is running"):
        w.hand("change_bearing", "MBG-B")
    w.order("train.stop", "MBG-B")
    heard = after(w, 0.5)
    assert not heard["MBG-B.running"] and not heard["MBG-B.tripped"]
    w.hand("change_bearing", "MBG-B")
    w.order("train.start", "MBG-B")
    after(w, 3)
    assert w.well()


def test_a_foul_cooler_warms_the_gas_and_its_train_takes_less() -> None:
    w = world()
    before = after(w, 0.5)
    w.go_wrong("cooler_fouls", "MBG-B2C", hours=6)
    foul = after(w, 6)
    assert foul["MBG-B2C.outlet_t"] > 115 > foul["MBG-A2C.outlet_t"] and not foul["MBG-B.tripped"]
    assert foul["MBG-B.flow"] < before["MBG-B.flow"]
    w.hand("wash_cooler", "MBG-B2C")
    after(w, 2)
    assert w.well()


def test_liquid_at_the_inlet_trips_every_train_and_none_starts_until_it_is_gone() -> None:
    w = world()
    w.go_wrong("liquid_carries_over", "MBG-V", per_minute=4)
    heard = after(w, 0.5)
    assert heard["MBG-V.level"] > 90 and all(heard[f"{t}.tripped"] for t in TRAINS)
    with pytest.raises(Refused, match="there is liquid"):
        w.order("train.start", "MBG-A")
    w.hand("free_drain", "MBG-V")
    after(w, 0.1)
    for train in TRAINS:
        w.order("train.start", train)
    after(w, 3)
    assert w.well()


def test_without_methanol_a_gas_line_blocks_and_with_it_the_line_opens_again() -> None:
    w = world()
    gas = [n for n in WELLS if REGISTER[n]["parent"] == "WP-4"]
    before = after(w, 1)
    w.go_wrong("doser_stops", "WP-4-MP")
    assert not after(w, 0.2)["WP-4-MP.running"]
    blocked = after(w, 3)
    assert sum(float(blocked[f"{n}.gas"]) for n in gas) < 0.2 * sum(float(before[f"{n}.gas"]) for n in gas)
    w.hand("fix_doser", "WP-4-MP")
    after(w, 3)
    assert w.well()


@pytest.mark.parametrize("satellite", ["SAT-1", "SAT-2"])
def test_a_satellite_that_shuts_stops_the_platforms_behind_it_those_by_way_of_a_neighbor_too(satellite: str) -> None:
    w = world()
    w.go_wrong("valves_shut", satellite)
    heard = after(w, 1)
    shut = {t.removesuffix(".open") for t, v in heard.items() if t.endswith(".open") and not v}
    behind = {n for n, e in REGISTER.items() if e["kept_open_by"] == satellite}
    assert shut == {satellite} | behind and any(REGISTER[n]["flows_to"] != satellite for n in behind)
    w.order("platform.open", satellite)
    after(w, 3)
    assert w.well()


def test_a_meter_that_drifts_loses_no_oil_and_the_lines_pressure_says_so() -> None:
    w, same = world(), world()
    w.go_wrong("meter_drifts", "MBP-OM", per_hour=2)
    heard, other = after(w, 2), after(same, 2)
    assert float(heard["MBP-OM.apart"]) > 3 and heard["SHORE-OM.flow"] == other["SHORE-OM.flow"]
    assert heard["XO.pressure"] == other["XO.pressure"]
    w.hand("prove_meter", "MBP-OM")
    assert w.well()


# -- the register --------------------------------------------------------------------------------------------------------
def test_the_field_fits_its_ontology_and_its_world() -> None:
    onto, source = onboard.Site(BAY).register() or ({}, {})
    assert tags_of(source) == set(KIND.tags) and onto["strict"]


def test_what_every_producer_makes_finds_its_way_to_shore() -> None:
    for name in WELLS:
        if REGISTER[name]["water_from"]:  # it takes water in, and makes nothing
            continue
        way = [name]
        while onward := REGISTER[way[-1]]["flows_to"]:
            assert onward not in way
            way.append(onward)
        assert REGISTER[way[-1]]["kind"] == "meter", way


def test_the_register_in_the_folder_is_what_grow_writes(tmp_path: Path) -> None:
    write(tmp_path, 8)
    for name in ("elements.csv", "attributes.csv", "details.csv", "places.geojson"):
        assert (tmp_path / name).read_text() == (BAY / "register" / name).read_text()


def test_a_field_of_twenty_platforms_has_the_first_eight_as_they_were_and_stays_well(tmp_path: Path) -> None:
    big = tmp_path / "big"
    shutil.copytree(BAY, big, ignore=shutil.ignore_patterns("__pycache__"))
    write(big / "register", 20)
    kind = load(big)
    things = {e["element"]: e for e in csv.DictReader((big / "register" / "elements.csv").open(newline=""))}
    assert sum(e["kind"] == "well" for e in things.values()) == 100 and REGISTER.keys() <= things.keys()
    onto, source = onboard.Site(big).register() or ({}, {})
    assert tags_of(source) == set(kind.tags) and onto["strict"]
    w = kind("1", START)
    list(w.until(START + DAY))
    assert w.well()


def test_everything_has_a_place_of_its_own_on_the_map_and_what_is_on_a_deck_says_which(tmp_path: Path) -> None:
    plot = grow.register(20)
    write(tmp_path, 20)
    at = {n: g["coordinates"] for n, g in register.places(tmp_path / "places.geojson").items()}
    things = {e["element"]: e for e in plot.things}
    nowhere = {n for n, e in things.items() if e["kind"] in ("stage", "cooler")}  # they are where their train is
    assert things.keys() - at.keys() == {"OIL"} | nowhere
    decks = {r["element"] for r in csv.DictReader((tmp_path / "details.csv").open(newline="")) if r["detail"] == "deck_height"}
    aboard = {n for n, e in things.items() if e.get("parent") in {"MBP", "MBG"}}
    assert aboard and aboard <= decks


def test_a_field_has_eight_to_twenty_platforms() -> None:
    for platforms in (7, 21):
        with pytest.raises(ValueError, match="8 to 20"):
            grow.register(platforms)


# -- the folder ----------------------------------------------------------------------------------------------------------
def test_every_upset_is_one_that_the_world_the_process_and_the_register_know() -> None:
    dispatch = read("setup/dispatch.yaml")
    options = [o for p in dispatch["processes"].values() for s in p["steps"] for o in s.get("decision", {}).get("options", [])]
    upsets = read("upsets.yaml")["upsets"]
    for u in upsets:
        things = u["thing"] if isinstance(u["thing"], list) else [u["thing"]]
        assert u["does"] in {*KIND.upsets, QUIET} and set(things) <= set(REGISTER)
        assert u["key"]["first"] in [*options, "decline"] and u["key"]["who"] in dispatch["on_call"]["rotas"]
        assert all(a in KIND.orders for c in u["key"]["commands"] for a in c)
    assert {u["does"] for u in upsets} == {*KIND.upsets, QUIET}  # and each that the world has is tried
    steps = [s for k in read("crew.yaml")["knows"] for s in [*k["does"], *k.get("otherwise", [])]]
    assert {s["decide"] for s in steps if "decide" in s} <= set(options)
    assert {s["hand"] for s in steps if "hand" in s} <= {*KIND.by_hand, FIND}
    assert {s["ask"] for s in steps if "ask" in s} <= set(KIND.orders)


def test_every_limit_is_on_a_reading_there_is_and_every_alarm_means_something_to_the_crew() -> None:
    roles = {(REGISTER[t.rpartition(".")[0]]["kind"], t.rpartition(".")[2]) for t in KIND.tags}
    for asset in read("sigint/assets.yaml")["assets"]:
        kind = asset["select"]["kind"] if "select" in asset else REGISTER[asset["entity"].partition("/")[2]]["kind"]
        assert all(isinstance(role, str) and (kind, role) in roles for role in asset["limits"]), asset  # a bare off is no text
    knows = read("crew.yaml")["knows"]
    for record in read("sigint/alarms.yaml")["records"]:
        if record.get("response"):
            assert any(re.search(k["says"], record["summary"]) for k in knows), record["id"]


def test_everyone_on_a_rota_has_a_phone_and_the_same_role_in_dispatch_and_helm() -> None:
    crew, dispatch, helm = read("crew.yaml")["people"], read("setup/dispatch.yaml"), read("setup/helm.yaml")
    assert dispatch["roles"] == helm["roles"] == {who: [p["role"]] for who, p in crew.items()}
    assert set(read("site.yaml")["taking_part"]) == set(crew) == set(read("simulator.yaml")["people"])
    pager = next(b for b in read("config/relay.yaml")["bridges"] if b["name"] == "pager")
    assert pager["people"] == {who: [{"crew": p["phone"]}] for who, p in crew.items()}


def test_every_name_the_field_adds_is_its_own() -> None:
    """Names are shared by the whole node (#454), so these must not meet another site's."""
    dispatch, helm = read("setup/dispatch.yaml"), read("setup/helm.yaml")
    names = [*dispatch["processes"], *dispatch["on_call"]["rotas"], *dispatch["paging"]["escalation"]]
    names += [x["name"] for x in [*dispatch["triggers"], *dispatch["paging"]["events"], *helm["policies"]]]
    assert all(n.startswith("bay-") for n in names), names


def test_its_relay_reads_the_control_system_that_the_kit_starts() -> None:
    [bridge] = [b for b in read("config/relay-leaf.yaml")["bridges"] if b["type"] == "opcua"]
    assert bridge["url"].endswith(f":{read('simulator.yaml')['ports']['opcua']}/field")
    assert [n["under"] for n in bridge["nodes"]] == [f"nsu={URI};s=Field"]  # by another name it reads nothing


def test_nothing_on_the_test_setup_can_reach_anything_but_this_machine() -> None:
    for file in [*(BAY / "config").glob("*.yaml"), BAY / "simulator.yaml"]:
        hosts = re.findall(r"\w[\w+.-]*://([^/:\s\"]+)", re.sub(r"sqlite:\S+|(?m:#.*$)", "", file.read_text()))
        assert set(hosts) <= {"127.0.0.1"}, (file, hosts)
    assert {a["type"] for a in read("config/helm.yaml")["adapters"].values()} == {"sim_control"}


def test_what_is_late_never_goes_to_the_only_role_that_approves() -> None:
    """Whoever takes a case over asks Helm for the command, and nobody approves what they asked for."""
    dispatch = read("setup/dispatch.yaml")
    later = {s["escalate_to"] for p in dispatch["processes"].values() for s in p["steps"] if "escalate_to" in s}
    later |= {to["to"] for rungs in dispatch["paging"]["escalation"].values() for to in rungs}
    for policy in read("setup/helm.yaml")["policies"]:
        assert all(set(policy["approvers"]) - {role} for role in later), policy["name"]
    assert not {e["to"] for e in dispatch["paging"]["events"]} & later
