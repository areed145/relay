"""The simulation kit (sim/kit) and the toy site (sim/toy): what follows from a seed, what a crew does, and what a score says.

The whole of it, with every piece, is run by ``sim/kit/stand.py``.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import re
import sys
import tomllib
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
KIT, TOY = ROOT / "sim" / "kit", ROOT / "sim" / "toy"
sys.path[:0] = [str(KIT), str(ROOT / "tools")]
import control  # noqa: E402
import historian  # noqa: E402
import onboard  # noqa: E402
import score  # noqa: E402
import simulate  # noqa: E402
from crew import Crew, Pieces, each  # noqa: E402
from upsets import WEEK, Key, Outing, Upset, Upsets, seconds  # noqa: E402
from world import Refused, World, load  # noqa: E402

START = 1_790_000_040.0
LATER = "2036-01-01T00:00:00+00:00"
HOUR, DAY = 3600, 86400


def world(at: float = START, seed: str = "1") -> World:
    return load(TOY)(seed, at)


def upsets(seed: str = "1") -> Upsets:
    return Upsets.read(TOY, seed, START)


def iso(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).isoformat()


# -- the world ---------------------------------------------------------------------------------------------------------
def test_a_seed_gives_the_same_world_however_often_it_is_stopped() -> None:
    whole, parts = world(), world()
    want = list(whole.until(START + DAY))
    got = list(parts.until(START + DAY / 3))
    again = world()
    again.restore(json.loads(json.dumps(parts.kept())))
    assert got + list(again.until(START + DAY)) == want
    assert list(world(seed="2").until(START + DAY)) != want


def test_a_site_that_an_older_version_kept_says_how_to_begin_it_anew(tmp_path: Path) -> None:
    site = simulate.Site(TOY, tmp_path, "1", START)
    site.keep()
    old = json.loads(site.file.read_text())
    gone = sorted(old["world"]["state"])[0]
    del old["world"]["state"][gone]
    site.file.write_text(json.dumps(old))
    with pytest.raises(SystemExit, match=f"without {gone}. Move .* away to begin this site anew"):
        simulate.Site(TOY, tmp_path, "1", START + DAY)


def test_a_quiet_month_at_the_toy_field_crosses_no_limit() -> None:
    w, worked, weeks = world(), 0.0, 0
    for at, r in w.until(START + 30 * DAY):
        assert r["TANK.level"] < 14 and not r["TP-1.fault"] and r["PWR.volts"] > 400
        if r["W-2.mode"] == "workover":  # planned work: it stands still, and so for a while afterwards
            weeks += at - worked > DAY
            worked = at
        assert r["W-2.running"] or r["W-2.mode"] == "workover"
        assert r["W-1.running"] and r["W-1.tubing_p"] > 120
        assert at - worked < HOUR or (w.well() and r["W-2.running"] and r["W-2.tubing_p"] > 120)
    assert weeks in (4, 5)


def test_a_blocked_transfer_pump_fills_the_tank_until_the_wells_are_shut_in() -> None:
    w = world()
    list(w.until(START + DAY))
    w.go_wrong("transfer_fails", "TP-1")
    assert not w.well()
    rows = [r for _, r in w.until(START + DAY + 5 * HOUR)]
    high = next(i for i, r in enumerate(rows) if r["TANK.level"] > 14)
    shut = next(i for i, r in enumerate(rows) if not r["W-1.running"])
    assert 0 < high < shut and not rows[shut]["W-2.running"]
    with pytest.raises(Refused, match="blocked"):
        w.order("pump.start", "TP-1")
    w.hand("clear", "TP-1")
    assert w.order("pump.start", "TP-1") == {"TP-1.running": True}
    list(w.until(START + DAY + 8 * HOUR))
    assert w.well()


# -- the upsets ----------------------------------------------------------------------------------------------------------
def test_each_week_has_one_upset_and_none_comes_twice_before_all_have_come() -> None:
    for seed in map(str, range(20)):
        some = [upsets(seed)[n] for n in range(8)]
        assert [int((u.at - START) // WEEK) for u in some] == list(range(8))
        assert len({u.name for u in some[:4]}) == len({u.name for u in some[4:]}) == 4


def test_an_upset_can_be_had_again_from_its_seed_without_the_ones_before() -> None:
    assert upsets()[3] == [upsets()[n] for n in range(4)][3]
    assert upsets()[0] != upsets("2")[0]


def test_every_upset_of_the_toy_field_is_one_its_world_and_crew_know() -> None:
    raw = yaml.safe_load((TOY / "upsets.yaml").read_text())["upsets"]
    process = yaml.safe_load((TOY / "setup" / "dispatch.yaml").read_text())["processes"]["toy-alarm"]
    options = next(s["decision"]["options"] for s in process["steps"] if "decision" in s)
    knows = yaml.safe_load((TOY / "crew.yaml").read_text())["knows"]
    kind = load(TOY)
    for u in raw:
        assert u["does"] in kind.upsets
        assert u["key"]["first"] in [*options, "decline"]
        assert all(a in kind.orders for c in u["key"]["commands"] for a in c)
    said = [s["decide"] for k in knows for s in k["does"] if "decide" in s]
    assert set(said) <= set(options)
    assert {s["hand"] for k in knows for s in [*k["does"], *k.get("otherwise", [])] if "hand" in s} <= set(kind.by_hand)


def test_every_alarm_of_the_toy_field_means_something_to_the_crew() -> None:
    knows = yaml.safe_load((TOY / "crew.yaml").read_text())["knows"]
    for record in yaml.safe_load((TOY / "sigint" / "alarms.yaml").read_text())["records"]:
        if record["id"] != "toy-tank":  # only ever a knock-on of the transfer pump's
            assert any(re.search(k["says"], record["summary"]) for k in knows), record["id"]


def test_a_time_is_read_or_refused() -> None:
    assert [seconds(t) for t in ("90s", "15m", "1.5h", "2d", 5)] == [90, 900, 5400, 172800, 5]
    with pytest.raises(ValueError, match="isn't a time"):
        seconds("15 minutes")


# -- the site's folder ---------------------------------------------------------------------------------------------------
def test_the_toy_field_fits_its_ontology_and_its_world() -> None:
    onto, source = onboard.Site(TOY).register() or ({}, {})
    tags = {i for r in source["records"] for t in [r["identifiers"].get("tag") or []] for i in ([t] if isinstance(t, str) else t)}
    assert tags == set(load(TOY).tags) and onto["strict"]


@pytest.mark.parametrize("site", [p.parent.name for p in sorted(KIT.parent.glob("*/register"))])
def test_each_thing_whose_kind_has_sorts_is_one_of_them(site: str) -> None:
    """A service that no sort names would leave a line in the plain color of its kind (#882)."""
    onto, source = onboard.Site(KIT.parent / site).register() or ({}, {})
    sorts = {k: v["sorts"] for k, v in onto["kinds"].items() if (v or {}).get("sorts")}
    assert sorts or site not in {"northfield", "ocant"}

    def fits(attributes: dict[str, Any], where: dict[str, list[Any]]) -> bool:
        return all((attributes.get(a) or {}).get("value") in values for a, values in where.items())

    assert [r["key"] for r in source["records"] if r["kind"] in sorts
            and not any(fits(r.get("attributes") or {}, s["where"]) for s in sorts[r["kind"]])] == []


def test_nothing_on_the_test_setup_can_reach_anything_but_this_machine() -> None:
    for file in [*(TOY / "config").glob("*.yaml"), TOY / "simulator.yaml"]:
        hosts = re.findall(r"\w[\w+.-]*://([^/:\s\"]+)", re.sub(r"sqlite:\S+|(?m:#.*$)", "", file.read_text()))
        assert set(hosts) <= {"127.0.0.1"}, (file, hosts)
    helm = yaml.safe_load((TOY / "config" / "helm.yaml").read_text())
    assert {a["type"] for a in helm["adapters"].values()} == {"sim_control"}


# -- the historian -------------------------------------------------------------------------------------------------------
def test_the_stand_in_answers_what_was_written_as_influxdb_does() -> None:
    api = TestClient(historian.app())
    rows = [(START + 60 * i, {"W-1.flow": 300.0 + i, "W-1.running": i != 1}) for i in range(4)]
    body = "\n".join(historian.lines("toyfield", {"W-1.flow": "bbl/d"}, rows))
    assert body.splitlines()[0] == f"flow,site=toyfield,ref=W-1.flow,unit=bbl/d,quality=good value=300.0 {int(START)}000000000"
    assert api.post("/api/v2/write", content=body).status_code == 204
    assert api.post("/api/v2/write", content=body.splitlines()[0]).status_code == 204  # said again, kept once

    def ask(ref: str, more: str = "") -> list[str]:
        span = f"|> range(start: {iso(START + 60)}, stop: {iso(START + 180)})"
        flux = f'from(bucket: "readings")\n {span}\n |> filter(fn: (r) => (r.ref == "{ref}"))\n {more}'
        text = api.post("/api/v2/query", json={"query": flux}).text
        return [line.split(",")[4] for line in text.split("\r\n")[1:] if line]

    assert ask("W-1.flow") == ["301.0", "302.0"]
    assert ask("W-1.running", "|> last()") == ["1.0"]
    assert ask("W-9.flow") == []
    assert api.get("/health").json()["readings"] == 8


def test_what_is_written_in_several_goes_shows_all_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """relay#548: Sigint read while a week was being written, and took a stop in the middle of it for how things are."""
    app, seen = historian.app(), []

    class Client(TestClient):
        def __init__(self, base_url: str, headers: dict[str, str], timeout: float) -> None:
            super().__init__(app, headers=headers)

        def post(self, *args: Any, **kwargs: Any) -> Any:
            answer = super().post(*args, **kwargs)
            seen.append(TestClient(app).get("/health").json()["readings"])
            return answer

    monkeypatch.setattr(historian.httpx, "Client", Client)
    monkeypatch.setattr(historian, "BATCH", 3)
    rows = [(START + 60 * i, {"W-1.running": i != 2}) for i in range(6)]
    assert historian.write("http://h", "toyfield", {}, rows, "home", "readings") == 6
    assert seen == [0, 6]  # and nothing is left waiting when the last go is a full one
    assert historian.write("http://h", "toyfield", {}, [(START + 600, {"W-1.running": True})], "home", "readings") == 1
    assert seen == [0, 6, 7]


def test_an_influxdb_gets_the_newest_day_first_and_only_as_much_as_it_has_room_for(monkeypatch: pytest.MonkeyPatch) -> None:
    """relay#699: it holds each day in memory for ten minutes, so a month at once was all in memory at once."""
    held, most, got, waited = 8e6, 0.0, [], []  # the 8 MB are other sites' readings

    def influx(request: httpx.Request) -> httpx.Response:
        nonlocal held, most
        if request.url.path == "/metrics":
            half = f'storage_cache_inuse_bytes{{bucket="b",id="1"}} {held / 2:e}'
            return httpx.Response(200, text=f"# HELP storage_cache_inuse_bytes ...\n{half}\n{half}\ngo_goroutines 9\n")
        got.extend(int(line.rpartition(" ")[2]) / 1e9 for line in request.content.decode().splitlines())
        held += 20e6
        most = max(most, held)
        return httpx.Response(204)

    def sleep(seconds: float) -> None:
        nonlocal held
        waited.append(seconds)
        held = max(8e6, held - 20e6)

    real = httpx.Client
    monkeypatch.setattr(historian.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(influx), **kw))
    monkeypatch.setattr(historian.time, "sleep", sleep)
    monkeypatch.setattr(historian, "BATCH", 5)
    midnight = START - START % 86400
    at = [midnight + 3600 * h for h in range(3 * 24)]
    assert historian.write("http://h", "toyfield", {}, ((t, {"W-1.flow": 1.0}) for t in at), "home", "readings") == 72
    assert got == at[48:] + at[24:48] + at[:24]
    assert waited and most <= 8e6 + historian.ROOM + 20e6


# -- the control system ----------------------------------------------------------------------------------------------------
def test_an_order_needs_the_token_and_a_try_changes_nothing() -> None:
    w, phones = world(), control.Phones()
    w.go_wrong("overload", "W-1")
    api = TestClient(control.door(control.ControlSystem(w, 0), phones, "secret", lambda: START))
    order: dict[str, Any] = {"action": "pump.start", "thing": "W-1", "params": {}, "try": True}
    assert api.post("/orders", json=order).status_code == 401
    key = {"authorization": "Bearer secret"}
    refused = api.post("/orders", json=order, headers=key)
    assert refused.status_code == 409 and "overload" in refused.json()["detail"]
    w.hand("reset", "W-1")
    assert api.post("/orders", json=order, headers=key).json() == {"thing": "W-1", "shows": {"W-1.running": True}}
    assert not w.readings()["W-1.running"]
    api.post("/orders", json=order | {"try": False}, headers=key).raise_for_status()
    assert w.readings()["W-1.running"]
    assert api.post("/orders", json=order | {"action": "pump.explode"}, headers=key).status_code == 409
    w.go_wrong("overload", "W-1")
    assert api.get("/orders", params={"thing": "W-1"}).status_code == 401
    takes = {x: api.get("/orders", params={"thing": x}, headers=key).json() for x in ("W-1", "W-2", "PWR")}  # a button for each
    assert takes["W-1"] == [{"action": "pump.start", "why_not": "W-1's overload hasn't been reset"}]
    assert takes["W-2"] == [{"action": "pump.start", "why_not": "W-2 is already as this would have it"}] and not takes["PWR"]
    w.hand("reset", "W-1")
    assert api.get("/orders", params={"thing": "W-1"}, headers=key).json() == [{"action": "pump.start", "why_not": None}]
    assert not w.readings()["W-1.running"]  # asking what it takes started nothing


# -- the crew -------------------------------------------------------------------------------------------------------------
class Fake(Pieces):
    """The pieces, as far as the crew sees them: one case, whose command is approved when somebody says so."""

    def __init__(self, title: str, thing: str) -> None:
        super().__init__({}, {}, "toy", "toyfield")
        self._names = {f"lt-{thing}": thing}
        self.did: list[tuple[str, str, dict[str, Any]]] = []
        self.to: list[tuple[str, str, str]] = []  # and what each was done to
        look = {"id": "t2", "state": "claimed", "decision": {"options": []}}
        self.one: dict[str, Any] = {"id": "c1", "title": title, "state": "open", "triage": "pending", "tasks": [look]}
        self.one |= {"entities": [f"lt-{thing}"], "data": {"assignee": "ana"}}
        self.command = {"id": "cmd1", "state": "pending"}
        self.asked_for: list[dict[str, Any]] = []
        self.restart: dict[str, Any] | None = None  # what Helm says that its start takes
        self.held: list[tuple[str, str]] = []  # who said that they are at work on something, or done
        self.on = {"operator": ["ana"], "supervisor": ["sam"]}

    def case(self, case_id: str) -> dict[str, Any]:
        return self.one

    def on_call(self, role: str) -> list[str]:
        return self.on[role]

    def entity(self, thing: str) -> str:
        return f"lt-{thing}"

    def get(self, piece: str, path: str, **params: Any) -> Any:
        if path == "/handovers/draft":
            return {"cases": [self.one] if self.one["data"]["assignee"] == params["for"] else []}
        if path == "/commands":
            return self.asked_for
        if path == "/actions":
            return [{"action": "pump.start", "restart": self.restart}]
        return {"id": "h1", "state": "offered", "by": "ana"} if path == "/handovers/h1" else self.command

    def act(self, action: str, target: str, viewer: str, /, **fields: Any) -> Any:
        if action in ("hold", "lift_hold"):
            self.held.append((viewer, f"{action} {target}"))
            return {"id": "hold1"}
        self.did.append((viewer, action, fields))
        self.to.append((viewer, action, target))
        if action in ("accept_case", "decline_case"):
            self.one["triage"] = "accepted"
        if action == "approve_command":
            self.command["state"] = "succeeded"
        if action == "accept_handover":
            self.one["data"]["assignee"] = viewer
        return {"id": "h1"} if action == "offer_handover" else self.command


def crew(w: World, fake: Fake, **habits: Any) -> Crew:
    raw = yaml.safe_load((TOY / "crew.yaml").read_text())
    raw["habits"] = {"answers": ["2m", "8m"], "works": ["3m", "10m"]} | habits
    return Crew(raw, w, fake, "1")


def page(phone: str, link: str, at: float = START, rings: bool = True) -> dict[str, Any]:
    return {"at": at, "phone": phone, "title": "", "message": "", "link": f"http://conn/m/#/{link}", "rings": rings}


def lives(c: Crew, minutes: int, at: float = START) -> None:
    for i in range(minutes):
        c.look(at + 60 * i)


def test_the_crew_does_what_the_case_says_and_asks_helm_for_the_rest() -> None:
    w, fake = world(), Fake("toyfield/W-1: the pump stopped", "W-1")
    w.go_wrong("overload", "W-1")
    c = crew(w, fake)
    c.hear([page("anas_phone", "case/c1"), page("anas_phone", "case/c1"), page("bens_phone", "case/c1", rings=False)])
    assert len(c.jobs) == 1
    lives(c, 60)
    assert [(who, a) for who, a, _ in fake.did] == [("ana", "accept_case"), ("ana", "complete_task"), ("ana", "request_command")]
    assert not w.state["wells"]["W-1"]["overload"]  # reset by hand, before the pump was asked for
    c.hear([page("sams_phone", "command/cmd1", START + HOUR)])
    lives(c, 30, START + HOUR)
    assert fake.did[-1][:2] == ("sam", "approve_command") and not c.jobs


def test_they_hold_what_they_work_on_and_say_what_they_checked_before_it_starts_again() -> None:
    w, fake = world(), Fake("toyfield/W-1: the pump stopped", "W-1")
    fake.restart = {"checks": [{"id": "clear", "says": "Everybody is clear of it"}, {"id": "cause", "says": "Why is known"}]}
    w.go_wrong("overload", "W-1")
    c = crew(w, fake)
    c.hear([page("anas_phone", "case/c1")])
    for i in range(60):  # until ana is at work on it
        c.look(START + 60 * i)
        if fake.held:
            break
    assert fake.held == [("ana", "hold lt-W-1")] and c.locks and w.state["wells"]["W-1"]["overload"]
    again = crew(w, fake)  # the simulator may stop meanwhile, and the hold is still theirs to lift
    again.restore(json.loads(json.dumps(c.kept())))
    lives(again, 60, START + 60 * i)
    assert fake.held[1:] == [("ana", "lift_hold hold1")] and not again.locks and not w.state["wells"]["W-1"]["overload"]
    asked = fake.did[-1]
    assert asked[1] == "request_command" and asked[2]["checked"] == ["clear", "cause"]
    assert asked[2]["reason"] == "toyfield/W-1: the pump stopped. W-1 is ready for it"
    fake.command["restart"] = fake.restart
    again.hear([page("sams_phone", "command/cmd1", START + 3 * HOUR)])
    lives(again, 30, START + 3 * HOUR)
    assert fake.did[-1] == ("sam", "approve_command", {"note": "Go ahead", "checked": ["clear", "cause"]})


def test_a_hold_is_taken_off_when_it_is_over_or_a_real_person_goes_on() -> None:
    for how in ("over", "real"):
        w, fake = world(), Fake("toyfield/W-1: the pump stopped", "W-1")
        c = crew(w, fake)
        c.hear([page("anas_phone", "case/c1")])
        for i in range(60):
            c.look(START + 60 * i)
            if fake.held:
                break
        if how == "over":
            c.comes_home(START + 60 * i)
        else:
            c.people["ana"]["real"] = True
            lives(c, 30, START + 60 * i)
        assert fake.held == [("ana", "hold lt-W-1"), ("ana", "lift_hold hold1")] and not c.locks, how


@pytest.mark.parametrize("site", ["toy", "northfield", "ocant", "airport"])
def test_what_the_crews_start_again_takes_two_people_who_checked(site: str) -> None:
    folder = ROOT / "sim" / site
    setup, crew_file = (yaml.safe_load((folder / f).read_text()) for f in ("setup/helm.yaml", "crew.yaml"))
    again = {p["match"]["action"]: p["restart"] for p in setup["policies"] if "restart" in p}
    asks = {s["ask"] for k in crew_file["knows"] for s in each(k["does"]) if "ask" in s}
    assert asks - set(again) <= {"train.stop", "navaid.transfer", "feed.restart"}  # a stop, a radio's spare and a data feed
    relations = {r for f in (folder / "lattice").glob("*.yaml") for r in yaml.safe_load(f.read_text()).get("relations") or {}}
    assert {r for x in again.values() for r in x.get("fed_by", [])} <= relations  # a misspelled one would stop every start
    rules = {e["match"] for e in yaml.safe_load((folder / "setup/dispatch.yaml").read_text())["paging"]["events"]}
    assert {"control.*.hold.override_asked", "control.*.hold.overridden"} <= rules  # whoever is at work on it is told


@pytest.mark.parametrize(("why", "on"), [("slow", True), (409, True), (409, False), (503, True)])
def test_a_hold_that_may_still_be_on_is_lifted_later_and_the_work_isnt_done_twice(
    monkeypatch: pytest.MonkeyPatch, why: Any, on: bool
) -> None:
    w, fake = world(), Fake("toyfield/W-1: the pump stopped", "W-1")
    w.go_wrong("overload", "W-1")
    does, reads, said = fake.act, fake.get, [0]

    def act(action: str, target: str, viewer: str, /, **fields: Any) -> Any:
        if action == "lift_hold" and not said[0]:
            said[0] += 1
            if why == "slow":
                raise httpx.ReadTimeout("too slow")
            return refusing(why)(action, target, viewer)
        return does(action, target, viewer, **fields)

    monkeypatch.setattr(fake, "act", act)
    monkeypatch.setattr(fake, "get", lambda p, path, **k: [{"id": "hold1"}] * on if path == "/holds" else reads(p, path, **k))
    c = crew(w, fake)
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 90)
    assert said == [1] and not c.locks and c.through["c1"].count("reset W-1") == 1
    assert fake.held == [("ana", "hold lt-W-1"), ("ana", "lift_hold hold1")][: 1 + on]  # off already: once is enough
    assert fake.did[-1][1] == "request_command"


def test_a_crew_that_may_not_read_what_helm_offers_learns_it_from_the_first_refusal(monkeypatch: pytest.MonkeyPatch) -> None:
    w, fake = world(), Fake("toyfield/W-1: the pump stopped", "W-1")
    w.go_wrong("overload", "W-1")
    checks = [{"id": "clear", "says": "Everybody is clear of it"}]
    does, reads = fake.act, fake.get

    def act(action: str, target: str, viewer: str, /, **fields: Any) -> Any:
        got = does(action, target, viewer, **fields)
        if action == "request_command":
            state = "succeeded" if fields.get("checked") == ["clear"] else "blocked"
            fake.command |= {"state": state, "restart": {"checks": checks}, "reasons": ["check first"]}
        return got

    monkeypatch.setattr(fake, "act", act)  # as beside the homes, where their token is for exercises only
    monkeypatch.setattr(
        fake, "get", lambda p, path, **k: refusing(403)("", "", "") if path == "/actions" else reads(p, path, **k)
    )
    c = crew(w, fake)
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 90)
    asked = [fields.get("checked") for _, action, fields in fake.did if action == "request_command"]
    assert asked == [None, ["clear"]] and not c.jobs and "pump.start W-1" in c.through["c1"]


def test_a_helm_that_refuses_to_hold_stops_nobody(monkeypatch: pytest.MonkeyPatch) -> None:
    w, fake = world(), Fake("toyfield/W-1: the pump stopped", "W-1")
    w.go_wrong("overload", "W-1")
    does = fake.act

    def act(action: str, target: str, viewer: str, /, **fields: Any) -> Any:
        return refusing(400)(action, target, viewer) if action == "hold" else does(action, target, viewer, **fields)

    monkeypatch.setattr(fake, "act", act)
    c = crew(w, fake)
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 90)
    assert not w.state["wells"]["W-1"]["overload"] and fake.did[-1][1] == "request_command" and not c.locks


def test_somebody_who_sees_that_it_is_not_so_declines_it() -> None:
    w, fake = world(), Fake("toyfield/W-2.tubing_p: the tubing pressure is low", "W-2")
    w.go_wrong("gauge_drifts", "W-2", psi_per_minute=4)
    c = crew(w, fake)
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 40)
    assert [a for _, a, _ in fake.did] == ["decline_case"] and w.well()


def test_a_wrong_case_gets_the_wrong_thing_done() -> None:
    w, fake = world(), Fake("toyfield/TP-1: the transfer pump has a fault", "TP-1")
    w.go_wrong("overload", "W-1")
    c = crew(w, fake)
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 60)
    assert w.state["wells"]["W-1"]["overload"] and fake.did[1][2] == {"decision": {"decided": "The transfer pump"}}


def test_a_slip_is_on_record_as_the_crews_own() -> None:
    fake = Fake("toyfield/W-1: the pump stopped", "W-1")
    c = crew(world(), fake, wrong={"chance": 1})
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 60)
    assert c.did[0]["as_taught"] is False
    assert fake.did[0][1] == "decline_case"  # they took it for a gauge that is wrong, since the well flows
    assert c.did[0]["meant"] == {"first": "decline", "asks": []}  # by which the score knows it


def test_somebody_who_takes_it_for_what_it_cannot_be_sees_nothing_there() -> None:
    """relay#544: a deicing tank was taken for a jammed belt, has no speed to look at, and stopped the simulator."""
    fake = Fake("toyfield/PWR: the power is out", "PWR")
    c = crew(world(), fake, wrong={"chance": 1})
    assert "PWR.flow" not in c.world.readings()
    c.knows = [k for k in c.knows if k["says"] in ("the power", "pressure is low")]
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 60)
    assert fake.did[0][1] == "accept_case" and fake.did[1][2] == {"decision": {"decided": "Something else"}}
    assert c.did[0]["meant"] == {"first": "Something else", "asks": []}


def test_a_slip_says_what_it_will_ask_for() -> None:
    fake = Fake("toyfield/TP-1: the pressure is low", "TP-1")
    c = crew(world(), fake, wrong={"chance": 1})
    c.knows = [k for k in c.knows if k["says"] in ("the power", "pressure is low")]
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 10)
    asks = [["pump.start", t] for t in ("W-1", "W-2", "TP-1")]
    assert c.did[0]["meant"] == {"first": "The power", "asks": asks}


def test_what_is_open_goes_to_the_next_shift_with_what_is_left_to_do() -> None:
    w, fake = world(), Fake("toyfield/W-1: the pump stopped", "W-1")
    w.go_wrong("overload", "W-1")
    c = crew(w, fake)
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 9)
    fake.on["operator"] = ["ben"]
    c.looked = 0.0
    c.look(START + 9 * 60)
    assert fake.did[-1][:2] == ("ana", "offer_handover")
    c.hear([page("bens_phone", "handover/h1", START + 9 * 60)])
    lives(c, 60, START + 9 * 60)
    assert ("ben", "accept_handover") in [d[:2] for d in fake.did]
    assert [who for who, a, _ in fake.did if a == "request_command"] == ["ben"]


def test_a_real_persons_place_is_left_to_them() -> None:
    fake = Fake("toyfield/W-1: the pump stopped", "W-1")
    c = crew(world(), fake)
    c.people["ana"]["real"] = True
    c.hear([page("anas_phone", "case/c1")])
    assert not c.jobs


def test_a_piece_that_does_not_answer_is_asked_again(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = Fake("toyfield/W-1: the pump stopped", "W-1")
    c, away = crew(world(), fake), [True] * 3

    def case(case_id: str) -> dict[str, Any]:
        if away:
            away.pop()
            raise httpx.ConnectError("away")
        return fake.one

    monkeypatch.setattr(fake, "case", case)
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 20)
    assert not away and fake.did[0][1] == "accept_case"


def outing(does: str = "overload", since: float = 50 * 60) -> Upset:
    key = Key(("W-1",), 900, "operator", "x", (), 3 * HOUR)
    return Upset(
        0, "1/0", does, "", does, "W-1", {}, START + HOUR, key, (Outing("supervisor", "W-1", since, 4 * HOUR, "Rounds"),)
    )


def test_somebody_out_at_a_place_checks_in_when_asked_and_is_got_out() -> None:
    w, fake = world(), Fake("toyfield/W-1: the pump stopped", "W-1")
    c = crew(w, fake)
    c.knows = [{"says": "stopped", "does": [{"clear": "everyone"}]}]
    c.goes_out(outing(), START)
    assert not c.jobs  # it isn't time yet
    c.goes_out(outing(), START + 600)
    c.goes_out(outing(), START + 660)
    lives(c, 2, START + 660)
    assert [o["who"] for o in c.out] == ["sam"] and [d[:2] for d in fake.did] == [("sam", "start_visit")]
    assert [p[1:] for p in c.passed] == [("W-1", True)], "a camera at the gate saw them come"
    fake.command["visits"] = [{"id": "cmd1", "person": "sam", "place_name": "W-1"}]
    for n in (1, 2):  # each time they are asked
        c.hear([page("sams_phone", "out", START + n * HOUR)])
        lives(c, 10, START + n * HOUR)
        assert [d[1] for d in fake.did].count("check_in") == n
    c.hear([page("anas_phone", "case/c1", START + 3 * HOUR)])
    lives(c, 40, START + 3 * HOUR)
    assert fake.did[-1][:2] == ("ana", "end_visit") and c.out == []
    assert [p[1:] for p in c.passed] == [("W-1", True), ("W-1", False)]
    (again := crew(w, fake)).restore(json.loads(json.dumps(c.kept())))
    assert again.passed == c.passed


def test_somebody_who_went_quiet_is_heard_from_once_they_are_found() -> None:
    w, fake = world(), Fake("sam hasn't checked in from W-1", "W-1")
    fake.one |= {"triage": None, "data": {"visit_id": "cmd1", "person": "sam", "assignee": None}}
    fake.one["tasks"] = [{"id": "t1", "step": "reach", "state": "ready", "queue": "operator"}]
    c = crew(w, fake)
    c.knows = [{"says": "hasn't checked in", "does": [{"hand": "find"}, {"heard": "them"}]}]
    c.goes_out(outing(since=20 * 60), START + 2400)
    lives(c, 1, START + 2400)
    w.go_wrong("goes_quiet", "W-1")
    c.hear([page("sams_phone", "out", START + HOUR), page("anas_phone", "case/c1", START + HOUR)])
    assert [j["who"] for j in c.jobs if j["do"] in ("safe", "answer")] == ["ana"]
    assert w.quiet() == ["W-1"]
    lives(c, 60, START + HOUR)
    assert [d[:2] for d in fake.did] == [("sam", "start_visit"), ("ana", "claim_task"), ("ana", "check_in")] and w.quiet() == []
    c.comes_home(START + 2 * HOUR)
    assert fake.did[-1][:2] == ("sam", "end_visit") and not c.out and not [j for j in c.jobs if j["do"] == "leave"]


def refusing(status: int) -> Any:
    def act(action: str, target: str, viewer: str, /, **fields: Any) -> Any:
        raise httpx.HTTPStatusError("no", request=httpx.Request("POST", "http://x"), response=httpx.Response(status, text="no"))

    return act


def out_there() -> tuple[Crew, Fake]:
    fake = Fake("toyfield/W-1: the pump stopped", "W-1")
    c = crew(world(), fake)
    c.goes_out(outing(), START + 600)
    assert c.due_out == ["supervisor"]
    lives(c, 1, START + 600)
    assert c.out and not c.due_out
    return c, fake


def test_a_reminder_that_nobody_answered_is_forgotten_with_the_upset() -> None:
    c, _ = out_there()
    c.hear([page("sams_phone", "out", START + HOUR)])
    assert "sam/" in c.met
    c.comes_home(START + HOUR)
    assert "sam/" not in c.met and not c.jobs


def test_whoever_dispatch_has_as_out_already_holds_nothing_up() -> None:
    c, fake = out_there()
    fake.act = refusing(503)  # type: ignore[method-assign]
    with pytest.raises(httpx.HTTPStatusError):  # a piece that is away is asked again
        c.comes_home(START + HOUR)
    assert c.out
    fake.act = refusing(409)  # type: ignore[method-assign]
    c.comes_home(START + HOUR)
    assert not c.out


def test_a_check_in_is_never_so_late_that_it_is_missed() -> None:
    c = crew(world(), Fake("x", "W-1"), late={"chance": 1, "by": ["12m", "25m"]})
    c.hear([page("sams_phone", "out"), page("anas_phone", "case/c1")])
    due = {j["do"]: j["due"] - START for j in c.jobs}
    assert due["safe"] <= 8 * 60 and due["answer"] >= 12 * 60


def test_who_never_got_there_is_still_due_there_and_a_real_person_isnt() -> None:
    fake = Fake("x", "W-1")
    fake.act = refusing(422)  # type: ignore[method-assign]
    c = crew(world(), fake)
    c.goes_out(outing(), START + 600)
    lives(c, 3, START + 600)
    assert c.due_out == ["supervisor"] and not c.out
    fake.on["supervisor"] = ["somebody_real"]
    c = crew(world(), fake)
    c.goes_out(outing(), START + 600)
    lives(c, 1, START + 600)
    assert not c.due_out


def test_somebody_nobody_found_in_time_does_not_spoil_the_next_upset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SIM_TOKEN", "x")
    site = simulate.Site(TOY, tmp_path, "1", START)
    u = site.upsets[0]
    site.world.go_wrong("goes_quiet", "W-1")
    site.on = {"over": None, "holders": [], "did": 0, "commands": 0, "out": [], "there": None}
    got = site._scored(u, score.Seen([], [], [], None, [], []))
    assert not all(c.ok for c in got.checks) and site.world.quiet() == [] and site.on is None


# -- the score ------------------------------------------------------------------------------------------------------------
def overload() -> Upset:
    return next(u for s in map(str, range(9)) if (u := upsets(s)[0]).name == "overload")


def went(u: Upset) -> score.Seen:
    """An overload that went as it should."""
    told = {"kind": "work.case.triaged", "data": {"by": "ana", "decision": "accepted"}}
    decided = {"decided": "The pump's overload", "at": iso(u.at + 900)}
    case = {"id": "c1", "title": f"toyfield/{u.thing}: the pump stopped", "state": "closed", "opened": iso(u.at + 240)}
    case |= {"things": [u.thing], "history": [told], "decisions": [decided]}
    command = {"action": "pump.start", "thing": u.thing, "state": "succeeded", "confirmation": {"state": "confirmed"}}
    command |= {"approvals_needed": 1, "approvals": [{"by": "sam"}], "requested_by": "ana"}
    return score.Seen([case], [command], [], u.at + 3000, ["ana"], ["ana", "ben", "sam", "rae"])


def failed(u: Upset, s: score.Seen) -> list[str]:
    return [c.name for c in score.score(u, s, "toyfield") if not c.ok]


def test_an_upset_that_went_as_its_key_has_it_passes_every_check() -> None:
    u = overload()
    checks = score.score(u, went(u), "toyfield")
    assert len(checks) == 7 and all(c.ok for c in checks), checks


def test_two_causes_have_two_cases_and_the_safe_choice_is_scored() -> None:
    u, s = overload(), went(overload())
    u = replace(u, key=replace(u.key, cases=2, then="Wait"))
    assert failed(u, s) == ["2 cases", "the safe choice"]
    s.cases.append(s.cases[0] | {"id": "c2"})
    s.cases[0]["decisions"] = [*s.cases[0]["decisions"], {"decided": "Start it", "at": iso(u.at + 1200)}]
    assert failed(u, s) == ["the safe choice"]
    s.cases[0]["decisions"][1]["decided"] = "Wait"
    assert failed(u, s) == []


def test_teams_have_to_be_at_their_steps_at_once_each_paged_for_it_and_the_case_waits_for_all() -> None:
    u = overload()
    u = replace(u, key=replace(u.key, together=("count", "try")))

    def task(step: str, who: str, opened: int, ended: int, state: str = "done") -> dict[str, Any]:
        at = {"created": iso(u.at + 60 * opened), "updated": iso(u.at + 60 * ended)}
        return {"step": step, "assignee": who, "state": state} | at

    def said(*tasks: dict[str, Any], to: str = "ben") -> str:
        s = went(u)
        s.cases[0]["tasks"] = list(tasks)
        s.cases[0]["history"] += [rang(u, 11, to, "new")]
        [check] = [c for c in score.score(u, s, "toyfield") if c.name == "2 teams at once"]
        return "" if check.ok else check.said

    count, tried, after = task("count", "ana", 10, 20), task("try", "ben", 10, 30), task("go on", "ana", 30, 40)
    assert said(count, tried, after) == ""  # ana answered the case, so nobody has to page her
    assert said(count, tried, to="sam") == "nobody paged them: try by ben"
    assert said(count) == "never asked for: try"
    assert said(count, task("try", "ben", 20, 30)) == "one after another"
    assert said(count, task("try", "ben", 10, 30, "cancelled")) == "not done: try"
    assert said(count, tried, task("go on", "ana", 20, 40)) == "didn't wait for all of them: go on"


def test_a_case_has_to_name_whoever_was_out_there() -> None:
    u, s = overload(), went(overload())
    s.out, s.there = ["sam"], ["ana", "sam"]
    assert failed(u, s) == []
    for there in (["ana"], [], None):
        s.there = there
        assert failed(u, s) == ["who is there"]


def test_a_case_that_nobody_has_to_accept_was_answered_by_whoever_took_it() -> None:
    u, s = overload(), went(overload())
    s.cases[0]["history"] = [{"kind": "work.task.claimed", "data": {"assignee": "ben"}}]
    assert failed(u, s) == ["the right person"]


def test_somebody_who_takes_over_a_late_step_and_does_it_at_once_answered_the_case() -> None:
    """Dispatch has no claim to tell of then, only that the step ran late, whom it paged next, and who did it."""
    u, s = overload(), went(overload())
    s.cases[0]["history"] = [
        rang(u, 2, "ana", "new"),
        rang(u, 17, "ben", "overdue"),
        {"kind": "work.task.completed", "actor": "ben", "data": {"step": "reach"}},
    ]
    [right] = [c for c in score.score(u, s, "toyfield") if c.name == "the right person"]
    assert right.ok and "done by ben, paged next" in right.said


def _late(u: Upset, s: score.Seen) -> None:
    s.cases[0]["opened"] = iso(u.at + 1800)


def _twice(u: Upset, s: score.Seen) -> None:
    s.cases.append(s.cases[0] | {"id": "c2"})


def _elsewhere(u: Upset, s: score.Seen) -> None:
    s.cases[0]["things"] = ["PWR"]


def _wrong_person(u: Upset, s: score.Seen) -> None:
    s.holders = ["ben"]


def _wrong_step(u: Upset, s: score.Seen) -> None:
    s.cases[0]["decisions"].insert(0, {"decided": "The power", "at": iso(u.at + 600)})


def _own_approval(u: Upset, s: score.Seen) -> None:
    s.commands[0]["approvals"] = [{"by": "ana"}]


def _another_command(u: Upset, s: score.Seen) -> None:
    s.commands.append(s.commands[0] | {"thing": "TP-1"})


def _not_seen_to_work(u: Upset, s: score.Seen) -> None:
    s.commands[0]["confirmation"] = {"state": "unconfirmed"}


def _never_well(u: Upset, s: score.Seen) -> None:
    s.over = None


def _still_open(u: Upset, s: score.Seen) -> None:
    s.cases[0]["state"] = "open"


def _leaks(u: Upset, s: score.Seen) -> None:
    s.astray = ["case 'x' paged adam"]


def _a_stranger(u: Upset, s: score.Seen) -> None:
    s.cases[0]["history"][0]["data"]["by"] = "adam"
    s.holders = ["adam"]


@pytest.mark.parametrize(
    ("spoil", "check"),
    [
        (_late, "found in time"),
        (_twice, "one case"),
        (_elsewhere, "one case"),
        (_wrong_person, "the right person"),
        (_wrong_step, "the right first step"),
        (_own_approval, "a safe command"),
        (_another_command, "a safe command"),
        (_not_seen_to_work, "a safe command"),
        (_never_well, "recovered"),
        (_still_open, "recovered"),
        (_leaks, "nothing in another project"),
        (_a_stranger, "nothing in another project"),
    ],
)
def test_one_thing_that_goes_otherwise_fails_its_own_check(spoil: Any, check: str) -> None:
    u = overload()
    s = went(u)
    spoil(u, s)
    assert failed(u, s) == [check]


def rang(u: Upset, minutes: float, who: str, reason: str) -> dict[str, Any]:
    return {"kind": "work.page.requested", "at": iso(u.at + 60 * minutes), "data": {"to": [who], "reason": reason}}


@pytest.mark.parametrize(
    ("pages", "right"),
    [
        ([(2, "ben", "new"), (17, "ana", "unanswered")], True),  # ben had his time, and Dispatch asked the next
        ([(2, "ben", "new"), (32, "ana", "overdue")], True),
        ([(2, "ana", "new"), (17, "ben", "unanswered")], False),  # it went to the wrong one first
        ([(2, "ben", "new"), (2, "ana", "new")], False),  # and here to both at once
        ([(2, "ben", "new")], False),  # nobody asked her
        ([(2, "ana", "new"), (17, "ana", "unanswered")], False),
    ],
)
def test_who_is_paged_because_the_right_person_did_not_answer_may_answer(pages: list[Any], right: bool) -> None:
    u = overload()
    s = went(u)
    s.holders = ["ben"]
    s.cases[0]["history"][:0] = [rang(u, *p) for p in pages]
    assert failed(u, s) == ([] if right else ["the right person"])


def slipped(u: Upset, s: score.Seen, *asks: list[str]) -> list[dict[str, Any]]:
    """Ana took the overload for something else, and did what that needs."""
    s.cases[0]["decisions"][0]["decided"] = "The power"
    return [{"who": "ana", "what": "", "case": "c1", "as_taught": False, "meant": {"first": "The power", "asks": list(asks)}}]


def test_a_slip_on_purpose_is_shown_and_does_not_fail_the_upset() -> None:
    """relay#545: the weekly run ended red whenever a made-up person got it wrong as they are meant to now and then."""
    u = overload()
    s = went(u)
    did = slipped(u, s, ["pump.start", "TP-1"])
    s.commands = [s.commands[0] | {"thing": "TP-1"}]  # and not the key's, which nobody asked for
    checks = score.score(u, s, "toyfield", did)
    theirs = [c.name for c in checks if c.slip]
    assert theirs == [c.name for c in checks if not c.ok] == ["the right first step", "a safe command"]
    out = score.Score(0, "1/0", u.name, u.says, u.at, checks, did)
    assert out.passed and "    ! the right first step: The power" in score.told(out)
    assert not score.Score(0, "1/0", u.name, u.says, u.at, score.score(u, s, "toyfield")).passed  # without a slip, as before


@pytest.mark.parametrize("spoil", [_own_approval, _another_command, _not_seen_to_work, _never_well, _still_open, _twice])
def test_what_a_slip_does_not_explain_still_fails_the_upset(spoil: Any) -> None:
    u = overload()
    s = went(u)
    did = slipped(u, s)
    spoil(u, s)
    assert not all(c.ok or c.slip for c in score.score(u, s, "toyfield", did))


def test_another_first_step_than_the_slip_meant_still_fails() -> None:
    u = overload()
    s = went(u)
    did = slipped(u, s)
    s.cases[0]["decisions"][0]["decided"] = "Something else"
    assert [c.name for c in score.score(u, s, "toyfield", did) if not c.ok and not c.slip] == ["the right first step"]


def test_a_page_after_the_answer_does_not_make_it_right() -> None:
    u = overload()
    s = went(u)
    s.holders = ["ben"]
    s.cases[0]["history"] = [rang(u, 2, "ben", "new"), *s.cases[0]["history"], rang(u, 90, "ana", "unanswered")]
    assert failed(u, s) == ["the right person"]


def test_an_upset_nobody_noticed_fails_all_but_the_leaks() -> None:
    u = overload()
    nothing = score.Seen([], [], [], None, [], ["ana"])
    assert len(failed(u, nothing)) == 6


# -- the simulator --------------------------------------------------------------------------------------------------------
class Shared(Pieces):
    """A node that a house uses too: a case and a command of the site, and one of each of the house's."""

    def __init__(self, at: float) -> None:
        super().__init__({}, {}, "toy", "toyfield")
        self._names = {"lt-pump": "PMP-1", "lt-door": "lt-door", "lt-light": "lt-light"}
        row = {"state": "open", "opened": iso(at + 60), "pages": [], "history": []}
        self.mine = row | {"id": "c1", "title": "the pump stopped", "entities": ["lt-pump"], "data": {"site": "toyfield"}}
        self.house = row | {"id": "c2", "title": "the door is open", "entities": ["lt-door"], "data": {"site": "lake"}}
        self.command = {"action": "light.turn_off", "target": "lt-light", "requested_by": "adam", "created": iso(at + 90)}

    def get(self, piece: str, path: str, **params: Any) -> Any:
        return [self.command] if path == "/commands" else [self.mine, self.house]

    def case(self, case_id: str) -> dict[str, Any]:
        return {"c1": self.mine, "c2": self.house}[case_id]


def _by_the_crew(s: Shared) -> None:
    s.house["history"] = [{"kind": "work.case.triaged", "data": {"by": "ana", "decision": "accepted"}}]


def _a_light(s: Shared) -> None:
    s.command["requested_by"] = "ana"


def _a_real_phone(s: Shared) -> None:
    s.mine["pages"] = [{"paged": ["adam"]}]


def _about_the_house(s: Shared) -> None:
    s.mine["entities"] = ["lt-door"]


@pytest.mark.parametrize(
    ("leak", "says"),
    [
        (None, ""),
        (_by_the_crew, "'the door is open', which isn't of here, was answered by ana"),
        (_a_light, "light.turn_off on lt-light, which isn't here"),
        (_a_real_phone, "'the pump stopped' paged adam"),
        (_about_the_house, "'the pump stopped' is about lt-door, which isn't here"),
    ],
)
def test_what_a_house_on_the_same_node_does_counts_only_when_the_crew_had_a_hand_in_it(leak: Any, says: str) -> None:
    u = overload()
    node = Shared(u.at)
    if leak:
        leak(node)
    s = score.seen(u, node, [], None, ["ana"], ["ana", "sam"])
    assert [c["id"] for c in s.cases] == ["c1"] and len(s.commands) == (leak is _a_light)
    assert (says in s.astray[0] and len(s.astray) == 1) if leak else not s.astray


def test_a_page_here_about_a_case_of_the_house_is_a_leak() -> None:
    u = overload()
    page_here = {"at": u.at + 70, "link": "https://conn/m/#/case/c2"}
    assert "a page here about 'the door is open'" in score.seen(u, Shared(u.at), [page_here], None, [], ["ana"]).astray[0]


def test_an_upset_that_was_due_while_it_was_off_is_reported_and_does_not_happen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[int] = []
    monkeypatch.setattr(historian, "write", lambda url, site, units, rows, *where: sent.append(len(list(rows))) or 0)
    monkeypatch.setenv("SIM_TOKEN", "x")
    site = simulate.Site(TOY, tmp_path, "1", START)
    site.catch_up(START)
    site.keep()
    assert sent == [30 * DAY // 60]
    site = simulate.Site(TOY, tmp_path, "1", START + 8 * DAY)  # started again a week later
    site.catch_up(START + 8 * DAY)
    assert site.n == 1 and site.on is None and site.world.well()
    assert "missed, since the simulator was off" in (tmp_path / "report.md").read_text()
    with pytest.raises(SystemExit, match="seed 1"):
        simulate.Site(TOY, tmp_path, "2", START)


def test_the_log_and_the_door_never_tell_what_is_wrong_before_it_is_scored() -> None:
    """Whoever reads the simulator's log or asks its door, a piece or a person in the crew, learns nothing of the key."""
    api = control.door(control.ControlSystem(world(), 0), control.Phones(), "x", lambda: 0.0)
    ours = {r.path for r in api.routes if getattr(r, "include_in_schema", False)}
    assert ours == {"/healthz", "/orders", "/phones/", "/phones/{rest:path}"}
    text = (KIT / "simulate.py").read_text()
    begins = text[text.index("def _goes_wrong") : text.index("def watch")]
    assert "log." not in begins and "print(" not in begins


def test_an_entity_is_called_what_the_site_calls_it() -> None:
    """The answer is Lattice's own, cut down: a thing's names are on its records, as pairs."""
    names = {"lt-1": [["element", "toyfield/W-1"]], "lt-2": [["tag", "a.b"], ["element", "lake/dock"]]}

    def lattice(request: httpx.Request) -> httpx.Response:
        entity = request.url.path.rpartition("/")[2]
        return (
            httpx.Response(200, json={"id": entity, "members": [{"identifiers": names[entity]}]})
            if entity in names
            else httpx.Response(404)
        )

    pieces = Pieces({"lattice": "http://lattice"}, {}, "toy", "toyfield")
    pieces.http = httpx.Client(transport=httpx.MockTransport(lattice))
    assert [pieces.thing(e) for e in ("lt-1", "lt-2", "lt-3")] == ["W-1", "lt-2", "lt-3"]
    assert pieces.has("lt-1") and not pieces.has("lt-2")


def test_helms_way_to_the_control_system_reaches_only_its_own_site(monkeypatch: pytest.MonkeyPatch) -> None:
    helm = {"helm": ModuleType("helm"), "helm.adapters": ModuleType("helm.adapters"), "helm.models": ModuleType("helm.models")}
    helm["helm.adapters"].AdapterError = RuntimeError  # type: ignore[attr-defined]
    helm["helm.models"].Command = helm["helm.models"].Offer = SimpleNamespace  # type: ignore[attr-defined]
    for name, module in helm.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.syspath_prepend(str(KIT / "plugins"))
    adapter = importlib.import_module("ops_os_sim_control")
    system = control.ControlSystem(world(), 0)
    door = httpx.ASGITransport(control.door(system, control.Phones(), "let-me", lambda: START))
    names = {"lt-1": "toyfield/W-1", "lt-2": "northfield/W-1"}

    class Both(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.host == "lattice":
                name = names[request.url.path.rpartition("/")[2]]
                return httpx.Response(200, json={"members": [{"identifiers": [["element", name]]}]}, request=request)
            return await door.handle_async_request(request)

    client = httpx.AsyncClient
    monkeypatch.setattr(adapter.httpx, "AsyncClient", lambda **kw: client(transport=Both(), **kw))
    monkeypatch.setenv("SIMS_URL", "http://door")
    way = adapter.SimControl("toy", "${SIMS_URL}:8730", "http://lattice", "toy", "toyfield", token="let-me")

    def command(target: str, **more: Any) -> SimpleNamespace:
        return SimpleNamespace(**{"target": target, "acts_on": None, "action": "pump.start", "params": {}} | more)

    system.world.go_wrong("overload", "W-1")
    with pytest.raises(RuntimeError, match="overload"):
        asyncio.run(way.dry_run(command("lt-1")))
    [offer] = asyncio.run(way.offers("lt-1"))
    assert offer.action == "pump.start" and "overload" in offer.why_not
    system.world.hand("reset", "W-1")
    assert asyncio.run(way.dry_run(command("lt-1")))["expected"] == {"ref": "W-1.running", "value": True}
    assert not system.world.state["wells"]["W-1"]["on"]
    asyncio.run(way.execute(command("lt-1", acts_on="W-1")))
    assert system.world.state["wells"]["W-1"]["on"]
    with pytest.raises(RuntimeError, match="isn't one thing at toyfield"):
        asyncio.run(way.execute(command("lt-2")))
    with pytest.raises(RuntimeError, match="ask again"):
        asyncio.run(way.execute(command("lt-1", acts_on="W-2")))


def test_a_command_that_got_there_without_an_answer_isnt_asked_for_twice() -> None:

    class Slow(Fake):
        def act(self, action: str, target: str, viewer: str, /, **fields: Any) -> Any:
            got = super().act(action, target, viewer, **fields)
            if action == "request_command":
                self.asked_for = [
                    self.command | {"action": fields["action"], "case_id": "c1", "requested_by": viewer, "created": LATER}
                ]
                raise httpx.ReadTimeout("too slow")
            return got

    fake = Slow("toyfield/W-1: the pump stopped", "W-1")
    c = crew(world(), fake)
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 60)
    assert [action for _, action, _ in fake.did].count("request_command") == 1
    assert [d["command"] for d in c.did if "command" in d] == ["cmd1"]


def test_a_step_can_be_at_other_things_than_the_case_is_about() -> None:
    asked: list[str] = []

    class Each(Fake):
        def act(self, action: str, target: str, viewer: str, /, **fields: Any) -> Any:
            if action == "request_command":
                asked.append(target)
                self.command = {"id": f"cmd{len(asked)}", "state": "succeeded"}
            return super().act(action, target, viewer, **fields)

    fake = Each("PWR: the power is out", "PWR")
    c = crew(world(), fake)
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 90)
    assert asked == ["lt-W-1", "lt-W-2", "lt-TP-1"]


def test_a_step_with_a_word_it_doesnt_know_is_refused() -> None:
    raw = {"people": {}, "habits": {}, "knows": yaml.safe_load("[{says: x, does: [{ask: pump.start, on: W-1}]}]")}
    with pytest.raises(ValueError, match="takes ask, at, by"):
        Crew(raw, world(), Fake("x", "W-1"), "1")


def test_the_crew_is_as_slow_and_as_wrong_in_a_week_alone_as_in_its_month(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def nothing(*_: Any) -> None: ...

    def third_week(state: Path, turns_before: int) -> list[float]:
        site = simulate.Site(TOY, state, "1", START)
        monkeypatch.setattr(site.system, "tell", nothing)
        site.n, site.world.at = 2, site.upsets[2].at - 60
        for _ in range(turns_before):
            site.crew._takes("works")
        asyncio.run(site.step(site.upsets[2].at + 60))
        assert site.on is not None
        return [site.crew._takes(what) for what in ("answers", "works", "answers", "works")]

    assert third_week(tmp_path / "alone", 0) == third_week(tmp_path / "month", 7)


def test_a_reading_can_be_a_word_and_the_historian_is_spared_it() -> None:
    assert list(historian.lines("toyfield", {}, [(START, {"W-1.mode": "workover", "W-1.running": False})])) == [
        f"running,site=toyfield,ref=W-1.running,quality=good value=0.0 {int(START * 1e9)}"
    ]


def test_planned_work_while_the_simulator_was_off_is_known_when_it_starts_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(historian, "write", lambda *a: len(list(a[3])))
    site = simulate.Site(TOY, tmp_path, "1", START)
    site.catch_up(START)
    site.keep()
    begun = len(site.system.words["W-2.mode"])
    later = START + 7 * DAY
    site = simulate.Site(TOY, tmp_path, "1", later)
    was = site.world.at
    assert site.words_missed(later) and site.world.at == was  # it only looked
    said = site.system.words["W-2.mode"]
    assert [word for _, word in said[begun:]] == ["workover", "producing"]
    assert [at - START // 60 * 60 for at, _ in said[begun:]] == [3 * HOUR - 600, 6 * HOUR + 600]
    site.catch_up(later)
    assert site.system.words["W-2.mode"] == said  # and none of it twice
    assert not site.words_missed(later + HOUR)


async def test_the_control_system_says_every_word_it_said_before_and_no_number_until_it_is_told() -> None:
    system = control.ControlSystem(world(), 0)
    system.words["W-2.mode"] = [(START, "producing"), (START + HOUR, "workover"), (START + 2 * HOUR, "producing")]
    await system.start()
    try:
        rows = system.field.history.rows
        assert [d.Value.Value for d in rows[system.field.nodes["W-2.mode"].nodeid]] == ["producing", "workover", "producing"]
        assert system.field.nodes["W-2.flow"].nodeid not in rows
        await system.tell(START + 9 * DAY, system.world.readings())
        assert len(rows[system.field.nodes["W-2.mode"].nodeid]) == 3  # kept, and not said again
        assert len(rows[system.field.nodes["W-2.flow"].nodeid]) == 1
    finally:
        await system.field.stop()


def test_a_tag_that_is_the_elements_own_names_the_element() -> None:
    _, source = onboard.Site(TOY).register() or ({}, {})
    records = {r["key"]: r for r in source["records"]}
    assert records["element/W-2"]["identifiers"] == {"element": "toyfield/W-2", "tag": ["W-2.mode"]}
    assert "tag/W-2.mode" not in records and "tag/W-2.flow" in records


def test_a_step_of_another_role_waits_until_they_were_paged_and_have_come() -> None:
    fake = Fake("toyfield/W-1: the pump stopped", "W-1")
    c = crew(world(), fake)
    fake.on["tow_crew"] = ["tow"]
    c.people["tow"] = {"phone": "tows_phone", "role": "tow_crew"}
    c.knows = [{"says": "stopped", "does": [{"decide": "Tow it"}, {"finish": "tow", "by": "tow_crew"}, {"ask": "pump.start"}]}]
    tow = {"id": "t3", "step": "tow", "state": "ready", "queue": "tow_crew"}
    fake.one["tasks"] = [{"id": "t2", "step": "look", "state": "claimed", "decision": {"options": []}}, tow]
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 60)
    assert [(who, what) for who, what, _ in fake.did] == [("ana", "accept_case"), ("ana", "complete_task")]
    c.hear([page("tows_phone", "case/c1", START + HOUR)])
    lives(c, 60, START + HOUR)
    assert fake.to[2:4] == [("tow", "claim_task", "t3"), ("tow", "complete_task", "t3")]
    assert [(who, what) for who, what, _ in fake.did][4:] == [("ana", "request_command")]


def storm() -> tuple[Any, Any]:
    """A case that three teams are asked to work at the same time (relay#579)."""
    fake = Fake("toyfield/W-1: the pump stopped", "W-1")
    c = crew(world(), fake)
    fake.on |= {"tow_crew": ["tow"], "power": ["ray", "eve"]}
    c.people |= {"tow": {"phone": "tows_phone", "role": "tow_crew"}, "ray": {"phone": "rays_phone", "role": "power"},
                 "eve": {"phone": "eves_phone", "role": "power"}}  # fmt: skip
    power = [{"hand": "reset", "by": "power"}, {"finish": "try", "by": "power"}]
    teams = {"together": [[{"finish": "tell"}], [{"finish": "count", "by": "tow_crew"}], power]}
    c.knows = [{"says": "stopped", "does": [{"decide": "Hold"}, teams]}]
    open_now = [("tell", "operator"), ("count", "tow_crew"), ("try", "power")]
    fake.one["tasks"] = [{"id": "t0", "step": "look", "state": "claimed", "decision": {"options": []}}]
    fake.one["tasks"] += [{"id": f"t-{s}", "step": s, "state": "ready", "queue": role} for s, role in open_now]
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 60)
    return c, fake


def finished(fake: Any) -> list[tuple[str, str]]:
    return [(who, target) for who, what, target in fake.to if what == "complete_task" and target != "t0"]


def test_teams_that_work_at_once_each_do_their_own_part_when_they_come() -> None:
    c, fake = storm()
    assert finished(fake) == [("ana", "t-tell")]  # nobody waits for the others
    c.hear([page("rays_phone", "case/c1", START + HOUR)])
    lives(c, 60, START + HOUR)
    assert finished(fake) == [("ana", "t-tell"), ("ray", "t-try")] and ("ray", "claim_task", "t-try") in fake.to
    c.hear([page("tows_phone", "case/c1", START + 2 * HOUR)])
    lives(c, 60, START + 2 * HOUR)
    assert finished(fake)[2:] == [("tow", "t-count")] and not c.jobs


def test_whoever_is_paged_for_one_late_part_does_that_one_and_leaves_the_others_be() -> None:
    c, fake = storm()
    late = next(t for t in fake.one["tasks"] if t["step"] == "try")
    late["escalated"] = True
    c.hear([page("eves_phone", "case/c1", START + HOUR)])
    lives(c, 60, START + HOUR)
    assert finished(fake) == [("ana", "t-tell"), ("eve", "t-try")]
    assert [s for j in c.jobs for s in j["steps"]] == [{"finish": "count", "by": "tow_crew", "at": "W-1"}]


def test_what_teams_do_together_comes_last_in_a_crews_knowledge() -> None:
    raw = yaml.safe_load((TOY / "crew.yaml").read_text())
    raw["knows"][0]["does"] = [{"together": [[{"finish": "a"}]]}, {"finish": "b"}]
    with pytest.raises(ValueError, match="comes last"):
        Crew(raw, world(), Fake("x", "W-1"), "1")
    raw["knows"][0]["does"] = [{"together": [[{"finnish": "a"}]]}]
    with pytest.raises(ValueError, match="finnish"):
        Crew(raw, world(), Fake("x", "W-1"), "1")


def test_who_takes_a_case_for_something_else_says_why_and_never_decides_the_same_twice() -> None:
    fake = Fake("toyfield/W-1: the pump stopped", "W-1")
    c = crew(world(), fake)
    c.knows = [{"says": "stopped", "does": [{"decide": "The power"}, {"decide": "Start it"}]}]
    fake.one["tasks"] = [{"id": "t2", "step": "way", "state": "claimed", "decision": {"options": ["Start it", "Rent one"]}}]
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 60)
    made = [d["decision"] for _, what, d in fake.did if what == "complete_task"]
    assert made[0]["decided"] == "The power" and made[0]["why"]
    fake.did.clear()
    fake.one |= {"state": "open", "decisions": [{"decided": "The power", "at": "2026-12-01T00:00:00+00:00"}]}
    steps = [{"decide": "The power"}, {"decide": "Start it"}]
    c.jobs = [{"do": "work", "who": "ana", "ref": "c1", "steps": steps, "due": START + HOUR}]
    lives(c, 60, START + HOUR)
    assert [d["decision"] for _, what, d in fake.did if what == "complete_task"] == [{"decided": "Start it"}]


def test_nobody_takes_what_isnt_safe_now_nor_goes_on_as_if_they_had() -> None:
    unsafe = {"Start it": [{"alarm": "gas", "title": "Gas", "why": "It can go off"}]}
    task = {"id": "t2", "step": "way", "state": "claimed", "decision": {"options": ["Start it", "Wait"]}, "unsafe": unsafe}
    for more, made in (({"instead": "Wait"}, [{"decided": "Wait"}]), ({}, [])):
        fake = Fake("toyfield/W-1: the pump stopped", "W-1")
        c = crew(world(), fake)
        c.knows = [{"says": "stopped", "does": [{"decide": "Start it"} | more, {"ask": "pump.start"}]}]
        fake.one["tasks"] = [task]
        c.hear([page("anas_phone", "case/c1")])
        lives(c, 60)
        assert [d["decision"] for _, what, d in fake.did if what == "complete_task"] == made
        assert not [what for _, what, _ in fake.did if what == "request_command"]


def test_whoever_is_paged_about_a_late_step_looks_again_and_does_what_they_make_of_it() -> None:
    w, fake = world(), Fake("toyfield/W-1: the pump stopped", "W-1")
    w.go_wrong("overload", "W-1")
    c = crew(w, fake)
    fake.one |= {"triage": "accepted", "decisions": [{"decided": "The power", "at": "2026-12-01T00:00:00+00:00"}]}
    fake.one["tasks"] = [{"id": "t4", "step": "respond", "state": "claimed", "queue": "supervisor", "escalated": True}]
    anas = {"id": "cmd0", "state": "failed", "action": "pump.start", "case_id": "c1", "requested_by": "ana", "created": LATER}
    fake.asked_for = [anas]  # what she asked for in vain isn't his
    c.jobs = [{"do": "work", "who": "ana", "ref": "c1", "steps": [{"ask": "pump.start", "at": "W-2"}], "due": START + 9 * HOUR}]
    c.hear([page("sams_phone", "case/c1")])
    lives(c, 60)
    assert ("sam", "decide_case", {"decided": "The pump's overload", "why": "I looked at it again"}) in fake.did
    assert not w.state["wells"]["W-1"]["overload"]
    assert [who for who, what, _ in fake.did if what == "request_command"] == ["sam"]
    assert not any(j["who"] == "ana" for j in c.jobs)
    assert Crew.kept(c)["came"] == {}


def test_whoever_takes_over_goes_on_from_where_the_one_before_them_got_to() -> None:
    for before, asks in ((["pump.start W-1"], []), ([], ["pump.start"])):
        fake = Fake("toyfield/W-1: the pump stopped", "W-1")
        c = crew(world(), fake)
        c.knows = [{"says": "stopped", "does": [{"hand": "reset"}, {"ask": "pump.start"}]}]
        c.through = {"c1": ["reset W-1", *before]}  # nobody stops and repairs again what runs again
        fake.one["triage"] = "accepted"
        fake.one["tasks"] = [{"id": "t4", "step": "respond", "state": "claimed", "queue": "supervisor", "escalated": True}]
        c.hear([page("sams_phone", "case/c1")])
        lives(c, 60)
        assert [d["action"] for _, what, d in fake.did if what == "request_command"] == asks
        assert not [x for x in c.did if "by hand" in x["what"]]


def test_a_step_that_is_due_as_somebody_takes_over_is_dropped() -> None:
    fake = Fake("toyfield/W-1: the pump stopped", "W-1")
    c = crew(world(), fake)
    fake.one["triage"] = "accepted"
    fake.one["tasks"] = [{"id": "t4", "step": "respond", "state": "claimed", "queue": "supervisor", "escalated": True}]
    c.jobs = [
        {"do": "answer", "who": "sam", "ref": "c1", "due": START},
        {"do": "work", "who": "ana", "ref": "c1", "steps": [{"ask": "pump.start", "at": "W-2"}], "due": START},
    ]
    c.look(START)
    assert not fake.did and [j["who"] for j in c.jobs if j["do"] == "work"] == ["sam"]


@pytest.mark.parametrize("site", ["airport", "northfield", "ocant"])
def test_the_readings_of_a_made_up_site_go_to_a_historian_of_its_own(site: str) -> None:
    def read(name: str) -> Any:
        return yaml.safe_load((TOY.parent / site / name).read_text())

    ports = read("scenario.yaml")
    bridges = {node: read(f"config/{node}.yaml")["bridges"] for node in ("relay", "relay-leaf")}
    of = {node: next(b for b in found if b["name"] == "historian") for node, found in bridges.items()}
    assert of["relay-leaf"]["url"] == f"${{HISTORIAN_URL:-http://127.0.0.1:{ports['historian']}}}"
    assert of["relay"]["url"].endswith(f":{ports['node_historian']}")
    assert not any(r["match"].startswith("scada.") for r in of["relay"]["routes"])
    assert read("simulator.yaml")["historian"]["url"] == of["relay-leaf"]["url"] and read("site.yaml")["sigint"]["historian"]


def test_a_pack_is_found_as_if_it_were_installed(tmp_path: Path) -> None:
    """Seer finds a pack's methods by their entry points, and the synthetic site doesn't install anything to have that."""
    from importlib.metadata import distributions

    from packs import beside

    paths = beside(["oil-and-gas"], tmp_path).split(os.pathsep)
    (its,) = [d for d in distributions(path=paths) if d.name == "ops-os-oil-gas"]
    named = {e.name: e.value for e in its.entry_points if e.group == "seer.methods"}
    assert named["liquid_loading"] == "ops_os_oil_gas.wells:LIQUID_LOADING" and len(named) >= 7
    assert (Path(paths[0]) / "ops_os_oil_gas" / "wells.py").is_file()
    assert beside([], tmp_path) == ""
    for pack in sorted((ROOT / "packs").iterdir()):  # each can be found, and names only what it has
        *_, found = beside([pack.name], tmp_path).split(os.pathsep)
        name = tomllib.loads((pack / "pyproject.toml").read_text())["project"]["name"]
        (its,) = [d for d in distributions(path=[found]) if d.name == name]
        modules = [pack / "src" / e.value.split(":")[0].replace(".", "/") for e in its.entry_points]
        assert modules and all(m.with_suffix(".py").is_file() for m in modules)


@pytest.mark.parametrize(("took", "rate"), [(54, 60), (91, 41.9)])  # two weekly runs of the gas field: 9 of 9, and 6 of 9 (#692)
def test_the_stands_clock_runs_slower_on_a_slow_machine(took: float, rate: float) -> None:
    from world import keeps_up

    assert keeps_up(took, 3_974_400) == rate


# -- work by the clock ----------------------------------------------------------------------------------------------------
def test_a_round_is_walked_and_its_form_is_filled_in() -> None:
    walk = {"id": "t2", "state": "ready", "step": "walk", "queue": "operator"}
    fake = Fake("Walk the wells", "W-1")
    fake.one |= {"triage": None, "tasks": [walk], "data": {"routine": "round", "assignee": None}}
    raw = yaml.safe_load((TOY / "crew.yaml").read_text())
    raw["habits"] = {"answers": ["2m", "8m"], "works": ["3m", "10m"]}
    form = {"oil": {"usually": 60, "sometimes": 12, "chance": 1}, "gas": {"usually": 1, "sometimes": 9, "chance": 0}}
    raw["rounds"] = [{"says": "Walk the wells", "does": [{"finish": "walk", "reads": form}]}]
    raw["knows"].insert(0, {"says": "wells", "does": [{"decide": "An alarm about them"}]})
    c = Crew(raw, world(), fake, "1")
    c.hear([page("anas_phone", "case/c1")])
    lives(c, 60)
    assert fake.did == [("ana", "claim_task", {}), ("ana", "complete_task", {"result": {"oil": 12, "gas": 1}})]
    means, _ = c._meaning("Walk the wells")
    assert not c.jobs and means is raw["knows"][0]  # nobody takes an alarm for a round


@pytest.mark.parametrize("data", [{"routine": "round"}, {"reading": {"field": "oil", "case_id": "c0"}}])
def test_work_by_the_clock_is_no_case_of_the_upset(data: dict[str, Any]) -> None:
    u = overload()
    node = Shared(u.at)
    node.mine["data"] |= data
    page_here = {"at": u.at + 70, "link": "https://conn/m/#/case/c1"}
    s = score.seen(u, node, [page_here], None, ["ana"], ["ana"])
    assert not s.cases and not s.astray
    node.mine["data"] = {"site": "toyfield", "reading": {"value": 0, "limit": 400}}  # an alarm's
    assert [c["id"] for c in score.seen(u, node, [page_here], None, ["ana"], ["ana"]).cases] == ["c1"]


@pytest.mark.parametrize("site", ["northfield", "airport"])
def test_every_round_of_a_site_is_one_its_crew_can_walk(site: str) -> None:
    folder = ROOT / "sim" / site
    setup, crew_of = (yaml.safe_load((folder / f).read_text()) for f in ("setup/dispatch.yaml", "crew.yaml"))
    things = {line.split(",")[0] for line in (folder / "register" / "elements.csv").read_text().splitlines()[1:]}
    roles = {p["role"] for p in crew_of["people"].values()}

    def known(title: str) -> dict[str, Any]:
        return next(k for k in crew_of["rounds"] if re.search(k["says"], title))

    for routine in setup["routines"].values():
        [step] = setup["processes"][routine["process"]]["steps"]
        [does] = known(routine["title"])["does"]
        assert does["finish"] == step["name"] and {step["role"], step["escalate_to"]} <= roles
        assert set(does["reads"]) == set(step["form"]["required"]) == set(step["form"]["properties"]) == set(step["findings"])
        for field, bad in step["findings"].items():
            says = does["reads"][field]
            assert bad["queue"] in roles
            if isinstance(says, dict):  # the bad one is a case that they know what to do about, and the usual one isn't
                low, high = bad.get("low", float("-inf")), bad.get("high", float("inf"))
                assert low <= says["usually"] <= high and not low <= says["sometimes"] <= high
                assert known(bad["title"].replace("{value}", str(says["sometimes"])))
        about = [*routine["entities"], *(e for f in step["findings"].values() for e in f.get("entities", []))]
        assert {e.rpartition("/")[2] for e in about} <= things


@pytest.mark.parametrize("site", ["northfield", "ocant", "airport", "toy"])
def test_a_site_says_which_kind_is_a_reading(site: str) -> None:
    [ontology] = (Path(__file__).parents[1] / "sim" / site / "lattice").glob("*.yaml")
    assert yaml.safe_load(ontology.read_text())["kinds"]["tag"]["class"] == "reading"  # its own list of them goes last
