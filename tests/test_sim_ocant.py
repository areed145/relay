"""Ocant, the synthetic offshore field (sim/ocant): that its world does what a field at sea does, and that its folder is whole."""

from __future__ import annotations

import csv
import json
import re
import sqlite3
import subprocess
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
KIT, OCANT = ROOT / "sim" / "kit", ROOT / "sim" / "ocant"
sys.path[:0] = [str(KIT), str(ROOT / "tools"), str(ROOT / "drill" / "kit")]
import onboard  # noqa: E402
import records  # noqa: E402
import register  # noqa: E402
from scada_sim import URI  # noqa: E402
from world import FIND, QUIET, Reading, Refused, World, load  # noqa: E402

START = 1_790_000_040.0
HOUR, DAY = 3600, 86400
KIND = load(OCANT)
REGISTER = {e["element"]: e for e in csv.DictReader((OCANT / "register" / "elements.csv").open(newline=""))}
TRAINS = [n for n, e in REGISTER.items() if e["kind"] == "train"]


def tags_of(source: dict[str, Any]) -> set[str]:
    found = [r["identifiers"].get("tag") or [] for r in source["records"]]
    return {t for tag in found for t in ([tag] if isinstance(tag, str) else tag)}


def read(name: str) -> Any:
    return yaml.safe_load((OCANT / name).read_text())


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
    return sum(float(v) for t, v in heard.items() if t.endswith(".glir"))


def test_a_field_that_was_stopped_goes_on_as_it_would_have() -> None:
    whole, part, again = KIND("1", START), KIND("1", START), KIND("1", START)
    want = list(whole.until(START + DAY))
    got = list(part.until(START + DAY / 3))
    again.restore(json.loads(json.dumps(part.kept())))
    assert got + list(again.until(START + DAY)) == want


def test_everything_in_the_register_is_heard_and_three_quiet_days_stay_well() -> None:
    w = KIND("1", START)
    said = [r for _, r in w.until(START + 3 * DAY)]
    assert set().union(*said) == set(KIND.tags) and w.well()
    assert not any(v for r in said for t, v in r.items() if t.endswith(".tripped"))
    assert all(r["25-FT-4003.flow"] < 2000 for r in said)


def test_when_all_is_well_every_instrument_says_what_ocants_own_says() -> None:
    usual = {
        r["tag"]: (float(r["normal"]), float(r["width"])) for r in csv.DictReader((OCANT / "register" / "normal.csv").open())
    }
    heard = after(world(), 1)
    off = {t: (v, heard[t]) for t, (v, width) in usual.items() if abs(float(heard[t]) - v) > max(4 * width, 0.01 * abs(v), 0.01)}
    assert not off and usual.keys() < heard.keys()


def test_a_bearing_that_nobody_sees_to_trips_its_train_and_every_well_on_lift_gets_less() -> None:
    w = world()
    before = after(w, 1)
    w.go_wrong("bearing_wears", "20-K-2100A", hours=5)
    warned = after(w, 3.5)
    assert 0.177 < float(warned["20-K-2100A.vibration"]) < 0.28 and not warned["GGCP-TRAIN-A.tripped"]
    late = after(w, 3.5)
    assert late["GGCP-TRAIN-A.tripped"] and not late["GGCP-TRAIN-B.tripped"] and late["25-FT-4003.flow"] > 5000
    assert late["LG-HDR-GGCP.pressure"] < 1207 and lifted(late) < 0.6 * lifted(before) and late["OCANT-OIL.of_plan"] < 97
    with pytest.raises(Refused, match="bearing is worn"):
        w.order("train.start", "GGCP-TRAIN-A")
    w.hand("change_bearing", "20-K-2100A")
    w.order("train.start", "20-K-2100A")
    assert after(w, 4)["25-FT-4003.flow"] < 2000 and w.well()


def test_a_train_that_is_stopped_for_its_bearing_has_not_tripped() -> None:
    w = world()
    w.go_wrong("bearing_wears", "20-K-2200B", hours=5)
    after(w, 3)
    with pytest.raises(Refused, match="is running"):
        w.hand("change_bearing", "20-K-2200B")
    w.order("train.stop", "20-K-2200B")
    heard = after(w, 0.5)
    assert not heard["GGCP-TRAIN-B.running"] and not heard["GGCP-TRAIN-B.tripped"] and heard["20-K-2100B.vibration"] < 0.02
    w.hand("change_bearing", "20-K-2200B")
    w.order("train.start", "20-K-2200B")
    after(w, 3)
    assert w.well()


def test_a_foul_cooler_warms_the_gas_and_its_train_takes_less() -> None:
    w = world()
    before = after(w, 0.5)
    w.go_wrong("cooler_fouls", "20-E-2150A", hours=6)
    foul = after(w, 6)
    assert foul["20-E-2150A.outlet_temperature"] > 119.1 > foul["20-E-2250A.outlet_temperature"]
    assert foul["20-K-2100A.flow"] < before["20-K-2100A.flow"] and not foul["GGCP-TRAIN-A.tripped"]
    w.hand("wash_cooler", "20-E-2150A")
    after(w, 2)
    assert w.well()


def test_liquid_at_the_inlet_trips_every_train_and_none_starts_until_it_is_gone() -> None:
    w = world()
    w.go_wrong("liquid_carries_over", "20-V-2001", per_minute=3)
    heard = after(w, 0.5)
    assert heard["20-V-2001.liquid_level"] > 82.1 and all(heard[f"{t}.tripped"] for t in TRAINS)
    with pytest.raises(Refused, match="there is liquid"):
        w.order("train.start", "GGCP-TRAIN-A")
    w.hand("free_drain", "20-V-2001")
    after(w, 0.1)
    for train in TRAINS:
        w.order("train.start", train)
    after(w, 3)
    assert w.well()


@pytest.mark.parametrize(("well", "low"), [("OK-NWP-G2", True), ("OK-NWP-G1", False)])
def test_only_the_largest_gas_well_is_missed_by_the_header_when_its_line_blocks(well: str, low: bool) -> None:
    w = world()
    w.go_wrong("hydrates_form", well)
    early = after(w, 0.5)
    assert early[f"{well}.whp"] > 1566 and early["LG-HDR-GGCP.pressure"] > 1207
    blocked = after(w, 3)
    assert blocked[f"{well}.qgas"] < 2000 and (blocked["LG-HDR-GGCP.pressure"] < 1207) is low
    w.hand("inject_methanol", well)
    after(w, 3)
    assert w.well()


@pytest.mark.parametrize("jacket", ["OKJ-01", "OKJ-07", "OKJ-18"])
def test_a_jacket_that_shuts_stops_those_that_send_their_oil_by_way_of_it(jacket: str) -> None:
    w = world()
    w.go_wrong("valve_shuts", jacket)
    heard = after(w, 1)
    shut = {t.removesuffix(".esdv") for t, v in heard.items() if t.endswith(".esdv") and not v}
    behind = {jacket}
    while more := {n for n, e in REGISTER.items() if e["kept_open_by"] in behind} - behind:
        behind |= more
    assert shut == behind and len(behind) > 1
    w.order("jacket.open", jacket)
    after(w, 3)
    assert w.well()


def test_a_meter_that_drifts_loses_no_oil_and_the_pumps_pressure_says_so() -> None:
    w, same = world(), world()
    w.go_wrong("meter_drifts", "10-FT-3001", per_hour=2)
    heard, other = after(w, 2), after(same, 2)
    assert float(heard["10-FT-3001.apart"]) > 3 and heard["ESCRAVOS.flow"] == other["ESCRAVOS.flow"]
    assert heard["10-P-1001A.discharge_pressure"] == other["10-P-1001A.discharge_pressure"]
    w.hand("prove_meter", "10-FT-3001")
    assert w.well()


# -- the register and the records -------------------------------------------------------------------------------------------
def test_the_field_fits_its_ontology_and_its_world() -> None:
    onto, source = onboard.Site(OCANT).register() or ({}, {})
    assert tags_of(source) == set(KIND.tags) and onto["strict"]


def test_a_thing_has_the_names_that_the_maintenance_system_and_the_control_system_give_it() -> None:
    _, source = onboard.Site(OCANT).register() or ({}, {})
    ids = {r["key"]: r["identifiers"] for r in source["records"]}
    assert ids["element/20-K-2200B"] == {"element": "ocant/20-K-2200B", "floc": "OCANT-20-K2200B"}
    assert ids["tag/20-K-2200B.vibration"] == {"tag": "20-K-2200B.vibration", "point": "OK_GGCP:20-VT-2200B.PV"}
    assert not any(r["type"].startswith("id:") for r in source["relations"])


def test_everything_that_is_somewhere_is_on_the_map_or_in_something_that_is() -> None:
    at = register.places(OCANT / "register" / "places.geojson").keys()
    nowhere = {n for n, e in REGISTER.items() if n not in at and e["parent"] not in at}
    assert {REGISTER[n]["kind"] for n in nowhere} <= {
        "area",
        "system",
        "production",
        "compressor",
        "cooler",
        "turbine",
        "separator",
        "loop",
        "header",
    }
    assert {n for n, e in REGISTER.items() if e["kind"] in ("well", "jacket", "line", "platform", "satellite", "terminal")} <= at


def _inside(place: str) -> set[str]:
    return {m for n, e in REGISTER.items() if e["parent"] == place for m in {n} | _inside(n)}


def test_the_field_breaks_down_as_its_platforms_do_and_no_level_is_a_long_list() -> None:
    of = Counter(e["parent"] for e in REGISTER.values())
    assert of[""] == 8 and max(of.values()) == 13  # the most is a jacket: its ten wells, two lines and a camera
    for number, platform in {
        "10": "OKA_PP",
        "2": "OK_GGCP",
        "26": "OKA_FLJ",
        "30": "OKA_ST1",
        "40": "OKA_ST2",
        "50": "OKA_NWP",
    }.items():
        aboard = {n for n in REGISTER if n[:2].isdigit() and n.startswith(number) and (number != "2" or n[:2] != "26")}
        assert aboard and aboard <= _inside(platform), "a hold on a platform holds all that is numbered as its own"
    for e in REGISTER.values():
        if e["kind"] == "camera":
            assert e["parent"] == e["sees"].split(";")[0]
        if e["kept_open_by"]:
            assert e["parent"] == REGISTER[e["kept_open_by"]]["parent"], "a jacket is in the area its oil goes by way of"
    ours = {n for n, e in REGISTER.items() if e["parent"] == "OKJ-09"}
    assert {n for n in ours if REGISTER[n]["kind"] == "line"} == {"OK-PL-017", "OK-PL-018", "OK-PL-059"}


def test_the_records_move_to_the_day_the_exercise_begins_and_what_isnt_a_date_stays(tmp_path: Path) -> None:
    db = tmp_path / "records.db"

    def rows(day: date) -> tuple[int, list[Any], list[Any]]:
        moved = records.make(OCANT, db, day)
        with sqlite3.connect(db) as c:
            started = c.execute("SELECT started FROM work_orders WHERE started <> '' ORDER BY number").fetchall()
            return moved, [s[0][:10] for s in started], c.execute("SELECT entry, said FROM log_book ORDER BY entry").fetchall()

    days, was, said = rows(date(2027, 1, 1))
    later, now, still = rows(date(2027, 1, 31))
    assert later == days + 30 and said == still
    assert {(date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(was, now, strict=True)} == {30}


def test_everything_the_records_are_about_is_in_the_register(tmp_path: Path) -> None:
    records.make(OCANT, tmp_path / "records.db", date(2027, 1, 1))
    with sqlite3.connect(tmp_path / "records.db") as c:
        for source in read("documents.yaml")["sources"][1]["tables"]:
            [column] = source["names"]
            cells = {r[0] for r in c.execute(f"SELECT DISTINCT {column} FROM {source['table']} WHERE {column} IS NOT NULL")}
            named = {n for cell in cells for n in cell.split("; ")}
            assert named and named <= REGISTER.keys(), source["table"]


def test_every_word_on_a_card_is_a_column_of_its_table(tmp_path: Path) -> None:
    records.make(OCANT, tmp_path / "records.db", date(2027, 1, 1))
    with sqlite3.connect(tmp_path / "records.db") as c:
        for source in read("documents.yaml")["sources"][1]["tables"]:
            there = {r[1] for r in c.execute(f"PRAGMA table_info({source['table']})")}
            for card in source.get("cards", []):
                noted = {x for n in card.get("note", []) for x in re.findall(r"{(.+?)}", n) or [n]}
                named = {card[k] for k in ("text", "label", "at") if k in card}
                assert noted | named | set(card.get("where", {})) <= there, card["title"]


def test_a_date_moves_only_when_it_is_the_whole_value() -> None:
    assert records.move("2026-12-30", 3) == "2027-01-02" and records.move("2026-12-30 06:15", 3) == "2027-01-02 06:15"
    assert records.move("due 2026-12-30", 3) == "due 2026-12-30" and records.move(20261230, 3) == 20261230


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
    assert all(n.startswith("offshore-") for n in names), names


def test_its_relay_reads_the_control_system_that_the_kit_starts() -> None:
    [bridge] = [b for b in read("config/relay-leaf.yaml")["bridges"] if b["type"] == "opcua"]
    assert bridge["url"].endswith(f":{read('simulator.yaml')['ports']['opcua']}/field")
    assert [n["under"] for n in bridge["nodes"]] == [f"nsu={URI};s=Field"]  # by another name it reads nothing


def test_nothing_on_the_test_setup_can_reach_anything_but_this_machine() -> None:
    for file in [*(OCANT / "config").glob("*.yaml"), OCANT / "simulator.yaml"]:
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


def test_a_copy_without_seer_waits_for_no_agent(tmp_path: Path) -> None:
    subprocess.run([sys.executable, str(KIT / "lean.py"), str(OCANT), "--to", str(tmp_path / "lean")], check=True)
    site = onboard.Site(tmp_path / "lean")
    steps = yaml.safe_load((tmp_path / "lean" / "setup" / "dispatch.yaml").read_text())["processes"]
    assert not site.has("seer") and site.has("badge")
    assert [s["name"] for s in steps["offshore-alarm"]["steps"]] == ["triage", "look", "respond"]
    assert not any("agent" in s for p in steps.values() for s in p["steps"])
