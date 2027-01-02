"""The synthetic airport (sim/airport): that a quiet month is quiet, that a delay comes from its cause and outlives it, and that
its folder fits together. The whole of it, with every piece, is run by ``sim/kit/stand.py``.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import yaml

from relay.bridges.asterix import records

ROOT = Path(__file__).resolve().parents[1]
AIRPORT = ROOT / "sim" / "airport"
sys.path[:0] = [str(ROOT / "sim" / "kit"), str(ROOT / "tools")]
import onboard  # noqa: E402
from crew import each  # noqa: E402
from sensors import Radar, aircraft_json, away  # noqa: E402
from world import QUIET, Refused, World, load  # noqa: E402

HOUR, DAY = 3600, 86400
START = datetime(2026, 11, 2, 6, tzinfo=UTC).timestamp()  # midnight at the airport
MORNING = 9 * HOUR


@cache
def read(name: str) -> Any:
    return yaml.safe_load((AIRPORT / name).read_text())


def world(hours: float = 0) -> World:
    """The airport as it is so long after midnight, on a day when nothing is wrong."""
    w = load(AIRPORT)("1", START)
    list(w.until(START + hours * HOUR))
    return w


def late(w: World, hours: float) -> list[float]:
    """How late the later concourse is, minute by minute from now on."""
    return [max(float(r["CON-A.behind"]), float(r["CON-B.behind"])) for _, r in w.until(w.at + hours * HOUR)]


def past_a_limit(readings: dict[str, Any]) -> set[str]:
    """What an alarm would say. A gate's limit has no alarm: it is there to say which gates are back."""
    out = set()
    for asset in read("sigint/assets.yaml")["assets"]:
        if asset["id"].startswith("airport-gate-"):
            continue
        thing = asset["entity"].partition("/")[2]
        for what, limit in asset["limits"].items():
            value = float(readings[f"{thing}.{what}"])
            if value > limit.get("high", float("inf")) or value < limit.get("low", float("-inf")):
                out.add(thing)
    return out


# -- the world ---------------------------------------------------------------------------------------------------------
def test_a_quiet_month_crosses_no_limit() -> None:
    w = world()
    limits = {
        f"{a['entity'].partition('/')[2]}.{k}": v for a in read("sigint/assets.yaml")["assets"] for k, v in a["limits"].items()
    }
    for _, r in w.until(START + 30 * DAY):
        assert w.well()
        for tag, limit in limits.items():
            assert limit.get("low", float("-inf")) < r[tag] < limit.get("high", float("inf")), tag
    assert not w.state["canceled"]


def test_flights_stay_late_long_after_the_storm_and_catch_up_in_the_end() -> None:
    w = world(9)
    w.go_wrong("storm", "WX", minutes=120)
    for what in ("hold_ramp", "count_in"):
        w.hand(what, "WX")
    minutes = late(w, 12)
    assert max(minutes[:40]) < 30 < max(minutes[:120])  # it takes a while to show
    assert min(minutes[140:180]) > 30  # the storm has been over for half an hour and more
    assert not w.well() and minutes[-1] == 0  # another team had something to do as well, which no instrument shows
    w.hand("try_standby", "WX")
    assert w.well()


def test_badge_has_the_crew_that_dispatch_gives_work_to() -> None:
    listed = set(read("setup/badge.yaml")["people"])
    assert listed == set(read("crew.yaml")["people"]) == set(read("site.yaml")["taking_part"])
    assert listed == set(read("setup/dispatch.yaml")["roles"])


def test_three_teams_are_at_a_storm_at_once_and_each_has_a_step_of_its_own() -> None:
    """relay#579. The steps that they finish are the branches of the process, each by the role that Dispatch pages for it."""
    steps = {s["name"]: s for s in read("setup/dispatch.yaml")["processes"]["airport-storm"]["steps"]}
    [storm] = [u for u in read("upsets.yaml")["upsets"] if u["does"] == "storm"]
    [known] = [k for k in read("crew.yaml")["knows"] if k["says"] == "lightning"]
    *_, last = known["does"]
    finished = [next(s for s in team if "finish" in s) for team in last["together"]]
    assert [s["finish"] for s in finished] == storm["key"]["together"] == [n for n, s in steps.items() if s.get("branch")]
    assert len({steps[s["finish"]]["branch"] for s in finished}) == len({steps[s["finish"]]["role"] for s in finished}) == 3
    assert [s.get("by", "airport-ops") for s in finished] == [steps[s["finish"]]["role"] for s in finished]


def test_a_ramp_that_nobody_held_stays_empty_until_somebody_sends_them_out() -> None:
    w = world(9)
    w.go_wrong("storm", "WX", minutes=60)
    assert max(late(w, 8)) > 90 and w.state["canceled"]
    assert past_a_limit(w.readings()) == {"RAMP", "CON-A", "CON-B"}
    for what in ("resume", "count_in", "try_standby"):
        w.hand(what, "RAMP")
    late(w, 24)
    assert w.well()
    w.go_wrong("storm", "WX", minutes=60)
    late(w, 0.5)
    with pytest.raises(Refused, match="lightning"):
        w.hand("resume", "RAMP")


@pytest.mark.parametrize(
    ("what", "thing", "how", "concourses"),
    [
        ("bag_jam", "BAG-1", {}, {"CON-A"}),
        ("power_cut", "PWR-B", {"minutes": 300}, {"CON-B"}),
        ("disabled_aircraft", "RWY-28L", {}, {"CON-A", "CON-B"}),
    ],
)
def test_what_is_left_alone_makes_the_flights_that_need_it_late(what: str, thing: str, how: Any, concourses: set[str]) -> None:
    w = world(9)
    w.go_wrong(what, thing, **how)
    first = {name: i for i, (_, r) in reversed(list(enumerate(w.until(w.at + 8 * HOUR)))) for name in past_a_limit(r)}
    assert set(first) == {thing, *concourses}
    assert all(first[thing] + 30 < first[c] for c in concourses)  # the cause is there to be found first


@pytest.mark.parametrize(
    ("what", "thing", "how", "hands", "order"),
    [
        ("disabled_aircraft", "RWY-28R", {}, ["tow", "inspect"], None),
        ("bag_jam", "BAG-2", {}, ["clear"], "conveyor.start"),
        ("dirty_eye", "BAG-1", {}, ["clean"], None),
        ("power_cut", "PWR-A", {"minutes": 300}, [], "power.transfer"),
        ("glide_slope", "GS-28R", {"ua_per_minute": 3}, [], "navaid.transfer"),
        ("feed_freezes", "FEED", {}, [], "feed.restart"),
        ("fluid_runs_short", "DEICE", {"hours": 6}, ["order_fluid"], None),
    ],
)
def test_the_right_answer_puts_it_right(what: str, thing: str, how: Any, hands: list[str], order: str | None) -> None:
    w = world(9)
    w.go_wrong(what, thing, **how)
    late(w, 3 if what == "fluid_runs_short" else 0.5)
    assert not w.well() and thing in past_a_limit(w.readings())
    for hand in hands:
        w.hand(hand, thing)
    if order:
        w.order(order, thing)
    late(w, 2)
    assert w.well() and not past_a_limit(w.readings())


def test_a_runway_nobody_inspected_stays_closed_though_no_reading_says_so() -> None:
    w = world(9)
    w.go_wrong("disabled_aircraft", "RWY-28R")
    late(w, 0.5)
    w.hand("tow", "RWY-28R")
    late(w, 1)
    assert not past_a_limit(w.readings()) and not w.well()
    w.hand("inspect", "RWY-28R")
    late(w, 2)
    assert w.well()


def test_the_board_shows_old_times_while_the_feed_is_frozen() -> None:
    w = world(9)
    w.go_wrong("feed_freezes", "FEED")
    w.go_wrong("bag_jam", "BAG-1")
    assert max(late(w, 4)) < 30 and not w.well()
    w.order("feed.restart", "FEED")
    assert max(late(w, 0.1)) > 30


def test_an_order_that_makes_no_sense_is_refused() -> None:
    w = world(9)
    with pytest.raises(Refused, match="main feeder is on"):
        w.order("power.transfer", "PWR-A")
    with pytest.raises(Refused, match="nothing is stuck"):
        w.hand("tow", "RWY-28R")
    w.go_wrong("disabled_aircraft", "RWY-28R")
    with pytest.raises(Refused, match="still on"):
        w.hand("inspect", "RWY-28R")
    w.go_wrong("bag_jam", "BAG-1")
    with pytest.raises(Refused, match="jammed"):
        w.order("conveyor.start", "BAG-1")
    with pytest.raises(Refused, match="no transmitter"):
        w.order("navaid.transfer", "CCR-28R")


# -- the site's folder ---------------------------------------------------------------------------------------------------
def test_the_register_fits_the_ontology_and_the_world() -> None:
    onto, source = onboard.Site(AIRPORT).register() or ({}, {})
    assert onto["strict"]
    assert {t for r in source["records"] if (t := r["identifiers"].get("tag"))} == set(load(AIRPORT).tags)


def test_what_the_register_says_of_the_gates_and_the_tank_is_so() -> None:
    _, source = onboard.Site(AIRPORT).register() or ({}, {})
    known = {
        r["name"].removeprefix("harbor/"): {k: v["value"] for k, v in r["attributes"].items() if "value" in v}
        for r in source["records"]
        if "element" in r["identifiers"]
    }
    w = world()
    for gate in w.state["gates"]:
        at, due = START, []
        while (at := w._after(gate, at)) < START + DAY:
            due.append(f"{datetime.fromtimestamp(at, ZoneInfo('America/Chicago')):%H:%M}")
        assert known[gate]["timetable"] == due
        w._next(gate)
        assert known[gate]["turn"] == w.state["gates"][gate]["left"]
    assert known["RWY-28L"]["takes"] + known["RWY-28R"]["takes"] == w.readings()["FEED.rate"]
    w.state["fluid"] = 100.0
    w.order_fluid("DEICE")
    list(w.until(w.at + 60 * (known["DEICE"]["delivery"] - 1)))
    before = w.state["fluid"]
    list(w.until(w.at + 60))
    assert w.state["truck"] == 0 and w.state["fluid"] - before == pytest.approx(known["DEICE"]["truck"], abs=1)
    w.state["fluid"], w.state["truck"] = 11_990.0, 1
    list(w.until(w.at + 60))
    assert w.state["fluid"] == known["DEICE"]["capacity"]


def test_everything_at_the_airport_has_a_place_on_its_map() -> None:
    _, source = onboard.Site(AIRPORT).register() or ({}, {})
    things = [r for r in source["records"] if "element" in r["identifiers"]]
    shapes = {"concourse": "Polygon", "ramp": "Polygon", "runway": "LineString", "taxiway": "LineString"}
    assert all(r["attributes"]["geometry"]["type"] == shapes.get(r["kind"], "Point") for r in things)


def test_every_alarm_reaches_a_team_that_knows_what_to_do() -> None:
    crew, setup, kind = read("crew.yaml"), read("setup/dispatch.yaml"), load(AIRPORT)
    [trigger], processes = setup["triggers"], setup["processes"]
    done = set()
    for record in read("sigint/alarms.yaml")["records"]:
        process = processes[trigger["processes"].get(record["id"], trigger["process"])]
        assert process["steps"][0]["role"] in {p["role"] for p in crew["people"].values()}
        options = next(s["decision"]["options"] for s in process["steps"] if "decision" in s)
        known = next(k for k in crew["knows"] if re.search(k["says"], record["summary"]))
        assert {s["decide"] for s in known["does"] if "decide" in s} <= set(options), record["id"]
        done |= {step[k] for step in [*each(known["does"]), *known.get("otherwise", [])] for k in ("hand", "ask") if k in step}
    assert set(trigger["processes"]) <= {r["id"] for r in read("sigint/alarms.yaml")["records"]}
    assert done == {*kind.by_hand, *kind.orders}


def test_what_makes_an_option_unsafe_is_an_alarm_of_the_airport_that_opens_cases() -> None:
    alarms = {r["id"] for r in read("sigint/alarms.yaml")["records"] if r.get("response")}
    decides = [s["decision"] for p in read("setup/dispatch.yaml")["processes"].values() for s in p["steps"] if "decision" in s]
    named = [set(why) for d in decides for why in (d.get("unsafe_while") or {}).values()]
    assert named and all(x <= alarms for x in named)


def test_a_step_of_another_team_is_one_its_process_pages_that_team_for() -> None:
    setup, crew = read("setup/dispatch.yaml"), read("crew.yaml")
    [trigger], shared = setup["triggers"], 0
    for record in read("sigint/alarms.yaml")["records"]:
        process = setup["processes"][trigger["processes"].get(record["id"], trigger["process"])]
        roles = {s["name"]: s.get("role") for s in process["steps"]}
        known = next(k for k in crew["knows"] if re.search(k["says"], record["summary"]))
        for step in (s for s in each(known["does"]) if "by" in s):
            shared += 1
            assert step["by"] in roles.values() and step["by"] in setup["paging"]["escalation"]
            assert "finish" not in step or roles[step["finish"]] == step["by"]
    assert shared


def test_every_answer_in_the_key_is_one_the_site_can_give() -> None:
    kind, processes = load(AIRPORT), read("setup/dispatch.yaml")["processes"]
    by_role: dict[str, set[str]] = {}
    for p in processes.values():
        asked = {o for s in p["steps"] for o in s.get("decision", {}).get("options", [])}
        by_role[p["steps"][0]["role"]] = by_role.get(p["steps"][0]["role"], set()) | asked
    raw = read("upsets.yaml")["upsets"]
    assert {u["does"] for u in raw} == {*kind.upsets, QUIET}
    policies = {p["match"]["action"]: p for p in read("setup/helm.yaml")["policies"]}
    assert set(policies) == set(kind.orders) and all(p["approvals"] for p in policies.values())
    for u in raw:
        assert u["key"]["first"] in by_role[u["key"]["who"]] | {"decline"}, u["name"]
        assert all(a in kind.orders for c in u["key"]["commands"] for a in c)


def test_every_name_says_that_it_is_the_airports() -> None:
    """Names of roles, rules and processes have to be unique across a node's sites (#454)."""
    setup, helm = read("setup/dispatch.yaml"), read("setup/helm.yaml")
    names = [
        *setup["on_call"]["rotas"],
        *setup["processes"],
        *(r["name"] for r in [*setup["triggers"], *setup["paging"]["events"]]),
    ]
    names += [r for roles in setup["roles"].values() for r in roles] + [p["name"] for p in helm["policies"]]
    names += [r["id"] for r in read("sigint/alarms.yaml")["records"]] + [a["id"] for a in read("sigint/assets.yaml")["assets"]]
    assert [n for n in names if not n.startswith("airport-")] == []


def test_it_says_that_it_is_not_real_and_only_its_crew_is_rung() -> None:
    site = read("site.yaml")
    assert site["exercise"] is True and set(site["taking_part"]) == set(read("crew.yaml")["people"])
    assert all(a["exercise"] is True for a in read("config/helm.yaml")["adapters"].values())
    nodes = {read(f"config/{piece}.yaml")["lattice"]["namespace"] for piece in ("dispatch", "helm")}
    assert site["lattice"]["namespace"] not in nodes  # an exercise has a namespace of its own


def test_nothing_on_the_test_setup_can_reach_anything_but_this_machine() -> None:
    for file in [*(AIRPORT / "config").glob("*.yaml"), AIRPORT / "simulator.yaml"]:
        hosts = re.findall(r"\w[\w+.-]*://([^/:\s\"]+)", re.sub(r"sqlite:\S+|(?m:#.*$)", "", file.read_text()))
        assert set(hosts) <= {"127.0.0.1"}, (file, hosts)
    assert {a["type"] for a in read("config/helm.yaml")["adapters"].values()} == {"sim_control"}


# -- the aircraft ----------------------------------------------------------------------------------------------------------
def hops(w: World, hours: float) -> list[float]:
    """How fast each aircraft went between two moments ten seconds apart, in knots."""
    out, was = [], dict[str, Any]()
    for at, _ in w.until(w.at + hours * HOUR):
        for t in range(int(at), int(at) + 60, 10):
            now = {c.address: c for c in w.moving(t)}
            out += [away((was[a].lon, was[a].lat), c.lon, c.lat)[0] * 360 for a, c in now.items() if a in was]
            was = now
    return out


def own(w: World, way: str) -> list[Any]:
    return [m for m in w.state["moves"] if m["way"] == way]


def test_aircraft_fly_all_day_and_none_jumps() -> None:
    w = world()
    speeds = hops(w, 24)
    assert len(speeds) > 20000 and max(speeds) < 520
    assert all(c.address.startswith("f8") for c in w.moving(w.at))  # no country's do


def test_each_flight_has_an_aircraft_that_comes_before_it_and_goes_after_it() -> None:
    w, came, went = world(4), set(), set()
    for _ in w.until(START + 23 * HOUR):
        came |= {m["flight"] for m in own(w, "in")}
        went |= {m["flight"] for m in own(w, "out")}
    assert went and went <= came and len(went) == 77  # all that the day has


def test_a_storm_holds_arrivals_until_they_go_elsewhere() -> None:
    w = world(9)
    w.go_wrong("storm", "WX", minutes=120)
    landed = {m["flight"] for m in own(w, "in") if m["at"] > 11}  # on their final already
    levels, left = set(), False
    for _ in w.until(w.at + 2 * HOUR - 60):
        assert {m["flight"] for m in own(w, "in") if m["at"] > 11} <= landed
        levels |= {m["level"] for m in own(w, "in") if m.get("held")}
        left = left or bool(own(w, "elsewhere"))
    assert levels and left
    assert max(hops(w, 2)) < 520


def test_nobody_uses_a_runway_with_an_aircraft_stuck_on_it() -> None:
    w = world(9)
    w.go_wrong("disabled_aircraft", "RWY-28R")
    [it] = [c for c in w.moving(w.at) if c.on_ground and c.speed_kt == 0 and abs(c.lat - 28.67) < 0.001]
    list(w.until(w.at + 10 * 60))  # whoever was on it has gone
    for at, _ in w.until(w.at + 2 * HOUR):
        assert it.address in {c.address for c in w.moving(at)}
        assert all(m["runway"] == "28L" for m in w.state["moves"] if 12 <= m["at"] < 18 and m["way"] == "in")
    w.hand("tow", "RWY-28R")
    assert it.address not in {c.address for c in w.moving(w.at)}


def test_a_world_kept_before_there_were_aircraft_goes_on() -> None:
    w = world(9)
    kept = w.kept()
    del kept["state"]["moves"], kept["state"]["used"]
    for g in kept["state"]["gates"].values():
        g.pop("came", None)
    again = load(AIRPORT)("1", START)
    again.restore(json.loads(json.dumps(kept)))
    list(again.until(again.at + 3 * HOUR))
    assert again.state["moves"] and again.moving(again.at)


def test_the_two_sensors_see_what_a_real_one_would() -> None:
    """Each has some that the other hasn't: the receiver those on the ground, the radar those that don't say where they are."""
    w, cfg = world(10), read("simulator.yaml")["sensors"]
    heard, echoes, silent = set(), 0, 0
    for at, _ in w.until(w.at + 6 * HOUR):
        air = aircraft_json(w, cfg["adsb"], at)["aircraft"]
        heard |= {a["alt_baro"] == "ground" for a in air if "lat" in a}
        silent += sum("lat" not in a for a in air)
        dish = Radar(w, tuple(cfg["radar"]["at"]), cfg["radar"]["range"])
        said = [r for d in dish.scan(at) for c, r in records(d) if c == 48]
        echoes += sum("220" not in r for r in said)
    assert heard == {True, False} and silent and echoes


def test_the_sensors_stand_where_the_register_and_the_relay_have_them() -> None:
    places = {f["properties"]["element"]: f["geometry"]["coordinates"] for f in read("register/places.geojson")["features"]}
    cfg, bridges = read("simulator.yaml"), {b["name"]: b for b in read("config/relay-leaf.yaml")["bridges"]}
    radar, sensors = bridges["harbor-radar"], cfg["sensors"]
    assert (radar["at"], radar["listen"], radar["source"]) == tuple(sensors["radar"][k] for k in ("at", "to", "source"))
    assert places["RADAR"] == radar["at"] and places["ADSB"] == sensors["adsb"]["at"]
    assert f":{cfg['ports']['door']}/adsb/" in bridges["harbor-adsb"]["url"]
