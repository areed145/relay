"""A real person's own practice at a made-up site (sim/kit/practice.py, areed145/relay#745): what they can ask, what they are told
and when, and that the crew and the weekly upsets go on around it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from test_sim_kit import DAY, HOUR, START, TOY, Fake, crew, iso, world, yaml  # isort: skip
import practice  # noqa: E402
import simulate  # noqa: E402
from upsets import WEEK  # noqa: E402

AUTH = {"Authorization": "Bearer let-me"}


class Desk(Fake):
    """The pieces as the site asks them, with Pat on call for the operator while ``seat`` is set."""

    def __init__(self) -> None:
        super().__init__("toyfield/W-1: the pump stopped", "W-1")
        self._names |= {f"lt-{t}": t for t in ("W-1", "W-2", "TP-1", "PWR", "TANK")}
        self.seat: str | None = None
        self.cases: list[dict[str, Any]] = []
        self.commands: list[dict[str, Any]] = []

    def on_call(self, role: str) -> list[str]:
        return ["pat"] if self.seat and role == "operator" else self.on[role]

    def case(self, case_id: str) -> dict[str, Any]:
        return next(c for c in self.cases if c["id"] == case_id)

    def get(self, piece: str, path: str, **params: Any) -> Any:
        if path == "/cases":
            return [c for c in self.cases if params.get("state") in (None, c["state"])]
        if path == "/commands":
            return self.commands
        if path.startswith("/cases/"):
            return self.case(path.split("/")[2]) | {"visits": []}
        return super().get(piece, path, **params)

    def act(self, action: str, target: str, viewer: str, /, **fields: Any) -> Any:
        if action == "end_on_call":
            assert viewer != "pat"
            if self.seat != target:
                raise httpx.HTTPStatusError("gone", request=httpx.Request("POST", "http://conn"), response=httpx.Response(404))
            self.seat = None
        return super().act(action, target, viewer, **fields)


class Stage:
    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("SIM_TOKEN", "x")
        self.tmp, self.now, self.desk = tmp, START + HOUR, Desk()
        self.site = simulate.Site(TOY, tmp, "1", START)
        self._wire()

    def _wire(self) -> None:
        self.site.pieces = self.site.crew.pieces = self.desk
        list(self.site.world.until(self.now))
        api = FastAPI()
        practice.doors(api, self.site.practice, "let-me", lambda: self.now)
        self.api = TestClient(api, headers=AUTH)

    def restart(self) -> None:
        self.site.keep()
        self.site = simulate.Site(TOY, self.tmp, "1", self.now)
        self._wire()

    def ask(self, **more: Any) -> httpx.Response:
        return self.api.post("/practice", json={"person": "pat", "role": "operator", **more})

    def sits(self, **more: Any) -> dict[str, Any]:
        r = self.ask(**more)
        assert r.status_code == 201, r.text
        self.desk.seat = "ovr_1"
        got = self.api.post("/practice/begin", json={"person": "pat", "override": "ovr_1"})
        assert got.status_code == 200
        return dict(got.json())

    def until(self, now: float) -> None:
        """Turns of the site, without its control system."""
        while self.now < now:
            self.now += 60
            self.site.practice.tidy(self.now)
            if self.site.on is None:
                self.site.crew.goes_out(self.site.coming_up(), self.now)
            for at, _ in self.site.world.until(self.now):
                self.site._goes_wrong(at)
            self.site.crew.look(self.now)
            self.site.practice.take_back(self.now)
            self.site.watch(self.now)

    def view(self) -> dict[str, Any]:
        return dict(self.api.get("/practice", params={"person": "pat"}).json())

    def noticed(self, thing: str, title: str) -> dict[str, Any]:
        """Dispatch opens the case, and Pat answers it."""
        rang = {"to": ["pat"], "title": title, "reason": "new"}
        paged = {"kind": "work.case.page.requested", "at": iso(self.now), "data": rang}
        told = {"kind": "work.case.triaged", "at": iso(self.now + 120), "data": {"by": "pat", "decision": "accepted"}}
        look = {"id": "t2", "step": "look", "state": "claimed", "queue": "operator", "decision": {"options": []}}
        case = {"id": "c1", "title": title, "state": "open", "triage": "accepted", "opened": iso(self.now), "tasks": [look]}
        case |= {"entities": [f"lt-{thing}"], "data": {"assignee": "pat"}, "history": [paged, told], "decisions": []}
        self.desk.cases.append(case)
        return case


@pytest.fixture
def stage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Stage:
    return Stage(tmp_path, monkeypatch)


def worked(stage: Stage, decides: str = "pat", **more: Any) -> dict[str, Any]:
    """An overload that Pat answers as the key has it."""
    stage.sits(upset="overload", **more)
    stage.until(stage.now + 8 * 60)
    upset = stage.site.coming_up()
    title = f"toyfield/{upset.thing}: the pump stopped"
    case = stage.noticed(upset.thing, title)
    stage.until(stage.now + 10 * 60)
    assert stage.api.post("/practice/hand", json={"person": "pat", "what": "reset", "thing": upset.thing}).status_code == 200
    stage.site.world.order("pump.start", upset.thing)
    command = {"action": "pump.start", "thing": upset.thing, "target": f"lt-{upset.thing}", "state": "succeeded", "id": "cmd1"}
    command |= {"created": iso(stage.now), "requested_by": "pat", "approvals": [{"by": "sam"}], "approvals_needed": 1}
    stage.desk.commands = [command | {"confirmation": {"state": "confirmed"}, "case_id": "c1"}]
    case["decisions"] = [{"by": decides, "decided": "The pump's overload", "at": iso(stage.now)}]
    case["state"] = "closed"
    stage.until(stage.now + 3 * HOUR)
    return stage.view()


def test_only_conn_can_ask_and_nobody_can_without_a_token_in_the_config(stage: Stage) -> None:
    for how in ({}, {"Authorization": "Bearer x"}, {"Authorization": "Bearer "}):
        assert TestClient(stage.api.app, headers=how).get("/practice?person=pat").status_code == 401
    assert not stage.site.cfg.get("practice")  # the toy site's config has none


def test_a_seat_is_a_role_that_an_upset_is_for(stage: Stage) -> None:
    (seat,) = stage.view()["seats"]
    assert (seat["role"], seat["name"]) == ("operator", "Operator")
    assert [u["title"] for u in seat["upsets"]] == ["Overload", "Transfer fails", "Power dip", "Gauge drifts"]
    assert stage.ask(role="supervisor").status_code == 409
    assert stage.ask(upset="earthquake").status_code == 409
    assert stage.ask(person="ana").status_code == 409  # one of the made-up crew
    assert stage.ask(seed="1/0").status_code == 422  # a week's seed would tell what is to come


def test_nothing_goes_wrong_for_somebody_who_never_went_on_call(stage: Stage) -> None:
    assert stage.ask(upset="overload").status_code == 201
    stage.until(stage.now + HOUR)
    assert stage.site.on is None and stage.site.world.well() and stage.view()["now"] is None and not stage.view()["busy"]


def test_an_upset_that_was_practiced_is_told_beside_its_key_and_the_seat_goes_back(stage: Stage) -> None:
    view = worked(stage)
    assert view["now"] is None and stage.desk.seat is None
    (done,) = view["done"]
    assert done["passed"], done["checks"]
    checks = {c["name"]: c for c in done["checks"]}
    assert checks["Found in time"]["key"] == "within 15 min"
    assert checks["Answered"]["said"] == "accepted by pat, 2 min after the page"
    assert checks["The first step"]["key"] == "The pump's overload"
    thing = done["says"].split("'")[0]
    does = ["Decide: The pump's overload", f"By hand: reset, {thing}", f"Ask for pump.start, {thing}"]
    assert [s["what"] for s in done["steps"]] == does
    assert all(s["done"] and not s["crew"] for s in done["steps"])
    assert [y["what"].split(":")[0] for y in done["yours"]] == [
        *("Paged", "Accepted the case", "By hand", "Decided"),
        f"Asked for pump.start, {thing}",
    ]
    assert stage.site.crew.through["c1"] == [f"reset {thing}", f"pump.start {thing}"]  # nobody does it again after them
    assert stage.site.n == 0 and not list((stage.tmp / "scores").glob("*")) and not (stage.tmp / "report.md").exists()
    assert stage.api.get("/practice", params={"person": "kim"}).json()["done"] == []  # nobody is shown another's


def test_the_same_seed_is_the_same_upset_again(stage: Stage) -> None:
    (first,) = worked(stage)["done"]
    stage.desk.cases, stage.desk.commands = [], []
    while stage.view()["busy"]:  # W-2 is being worked on, as every week
        stage.until(stage.now + HOUR)
    (again, _) = worked(stage, seed=first["seed"])["done"]
    assert (again["seed"], again["says"]) == (first["seed"], first["says"]) and again["at"] > first["at"]
    some = {stage.site.upsets.again("overload", f"p-{i:08x}", START).thing for i in range(9)}
    assert some == {"W-1", "W-2"}


def test_what_was_missed_is_marked_and_the_crew_takes_it_from_there(stage: Stage) -> None:
    stage.sits(upset="overload")
    stage.until(stage.now + 10 * 60)
    thing = stage.site.coming_up().thing
    case = stage.noticed(thing, f"toyfield/{thing}: the pump stopped")
    case["triage"] = "pending"
    stage.until(stage.now + 5 * 60)
    assert [c["things"] for c in stage.view()["now"]["cases"]] == [[thing]]
    view = stage.api.post("/practice/leave", json={"person": "pat"}).json()
    assert view["now"]["left"]
    assert stage.api.post("/practice/hand", json={"person": "pat", "what": "reset", "thing": thing}).status_code == 409
    stage.until(stage.now + 30 * 60)
    assert stage.desk.seat is None
    assert ("ana", "accept_case", "c1") in stage.desk.to  # by who is on call then
    stage.until(stage.now + 7 * HOUR)
    (done,) = stage.view()["done"]
    assert done["left"] and not done["passed"]
    assert "Left the seat to the crew" in [y["what"] for y in done["yours"]]


def test_leaving_before_it_goes_wrong_calls_it_off(stage: Stage) -> None:
    stage.sits(upset="overload")
    assert stage.api.post("/practice/leave", json={"person": "pat"}).json()["now"] is None
    stage.until(stage.now + HOUR)
    assert stage.desk.seat is None and stage.site.world.well() and stage.view()["done"] == []
    assert stage.api.post("/practice/leave", json={"person": "pat"}).status_code == 404


def test_nothing_tells_what_it_is_before_it_is_over(stage: Stage, caplog: pytest.LogCaptureFixture) -> None:
    """A surprise is one until the end, and the key, the thing and the time of any other are told to nobody."""
    caplog.set_level("INFO")
    asked = stage.sits()
    stage.until(stage.now + 40 * 60)
    upset = stage.site.coming_up()
    assert stage.site.on and asked["now"]["surprise"] and asked["now"]["title"] is None
    for told in (asked, stage.view()):
        now = json.dumps(told["now"])
        assert upset.name not in now and upset.says not in json.dumps(told) and upset.seed not in now and "first" not in now
    lengths = {stage.site.upsets.again(u["name"], "p-00000000", START).key.recovered for u in stage.site.upsets.raw}
    until = practice.datetime.fromisoformat(asked["now"]["until"]).timestamp() - START - HOUR
    assert until == max(lengths) + practice.LEAD + practice.SURPRISE + 3 * HOUR  # the longest's, whichever it is
    assert upset.name not in caplog.text and upset.says not in caplog.text
    assert stage.ask(person="kim").status_code == 409  # one at a time


def test_a_practice_goes_on_when_the_simulator_starts_again(stage: Stage) -> None:
    stage.sits(upset="overload")
    stage.until(stage.now + 5 * 60)
    upset, seat = stage.site.coming_up(), stage.view()["now"]["id"]
    stage.restart()
    assert stage.site.on and stage.site.coming_up() == upset and stage.view()["now"]["id"] == seat


def test_one_whose_upset_is_gone_after_an_update_is_dropped(stage: Stage) -> None:
    stage.sits(upset="overload")
    stage.site.practice.now["name"] = "earthquake"  # type: ignore[index]
    stage.site.on = {"over": None}
    stage.restart()
    assert stage.site.practice.now is None and stage.site.on is None
    stage.until(stage.now + 120)
    assert stage.desk.seat is None and not stage.site.practice.owed


def test_a_role_that_nobody_made_up_has_is_no_seat(stage: Stage) -> None:
    for p in stage.site.crew.people.values():
        p["real"] = p["role"] == "operator"
    assert stage.view()["seats"] == [] and stage.ask().status_code == 409


def test_the_crew_goes_on_with_a_round_as_a_round(stage: Stage) -> None:
    crew = stage.site.crew
    crew.rounds = [{"says": "the pump", "does": [{"finish": "walk"}]}]
    walk = {"id": "t1", "step": "walk", "state": "claimed", "queue": "operator"}
    case = {"id": "r1", "title": "Walk by the pump", "state": "open", "triage": None, "tasks": [walk], "entities": []}
    stage.desk.cases = [case | {"opened": iso(stage.now), "data": {"routine": "walk", "assignee": "pat"}}]
    crew.relieves("r1", "sam", stage.now)
    assert [j["steps"] for j in crew.jobs if j["do"] == "work"] == [[{"finish": "walk", "at": ""}]]


def test_it_says_by_when_the_first_page_comes_and_a_surprise_says_no_more(stage: Stage) -> None:
    (seat,) = stage.view()["seats"]
    page = {u["name"]: u["page_within"] for u in seat["upsets"]}
    raw = {u["name"]: u for u in stage.site.upsets.raw}
    now = stage.sits(upset="overload")["now"]
    asked = simulate.when(now["asked"])
    assert simulate.when(now["page_by"]) - asked == page["overload"]
    assert asked < stage.site.practice.now["at"] <= simulate.when(now["starts_by"])  # type: ignore[index]
    stage.api.post("/practice/leave", json={"person": "pat"})
    stage.site.practice.now, stage.site.practice.owed = None, []
    told, kinds = set(), set()
    for n in range(40):
        now = stage.ask(seed=f"p-{n:08x}").json()["now"]
        mine = stage.site.practice.now
        assert mine and mine["at"] <= mine["starts_by"]
        assert mine["at"] + practice.seconds(raw[mine["name"]]["key"]["within"]) <= mine["page_by"]
        told.add((now["starts_by"], now["page_by"], now["until"]))
        kinds.add(mine["name"])
        stage.site.practice.now = None
    assert len(told) == 1 and len(kinds) > 1  # the same whichever it is
    [(_, by, _)] = told
    assert simulate.when(by) - asked == seat["page_within"]


def test_a_surprise_is_no_slow_one_where_there_are_others(stage: Stage) -> None:
    def some(*within: str) -> list[Any]:
        return [{"name": w, "key": {"within": w}} for w in within]

    def names(*within: str) -> list[str]:
        return [u["name"] for u in stage.site.practice._surprises(some(*within))]

    assert names("15m", "45m", "3h") == ["15m", "45m"]
    assert names("15m", "2h") == ["15m", "2h"] and names("5h") == ["5h"]


def test_one_from_before_an_update_goes_on_without_the_times(stage: Stage) -> None:
    stage.sits(upset="overload")
    for k in ("starts_by", "page_by"):
        del stage.site.practice.now[k]  # type: ignore[union-attr]
    stage.restart()
    assert "page_by" not in stage.view()["now"]


def test_by_hand_only_what_the_world_knows_and_a_mistake_changes_nothing(stage: Stage) -> None:
    stage.sits(upset="overload")
    before = json.dumps(stage.site.world.state, default=str)
    for what, thing in (("reset", "W-9"), ("explode", "W-1"), ("calibrate", "TANK"), ("find", "nowhere")):
        r = stage.api.post("/practice/hand", json={"person": "pat", "what": what, "thing": thing})
        assert r.status_code == 409, (what, thing)
    assert json.dumps(stage.site.world.state, default=str) == before and stage.view()["now"]["did"] == []
    assert stage.api.post("/practice/hand", json={"person": "kim", "what": "reset", "thing": "W-1"}).status_code == 404


def test_none_is_started_that_could_run_into_the_weekly_one(stage: Stage) -> None:
    weekly = stage.site.upsets[0]
    stage.now = weekly.at - 5 * HOUR
    list(stage.site.world.until(stage.now))
    assert stage.view()["seats"] == [] and "of its own" in stage.view()["busy"] and stage.ask().status_code == 409
    stage.until(weekly.at + 120)
    assert stage.site.on and stage.site.coming_up() == weekly and stage.ask().status_code == 409
    assert weekly.at < START + WEEK


def test_what_a_real_person_does_elsewhere_is_not_looked_at() -> None:
    """Somebody who practices has a home on the same node, and may turn a light on meanwhile."""
    desk = Desk()
    upset = simulate.Upsets.read(TOY, "1", START).again("overload", "p-00000000", START)
    light = {"id": "cmd9", "action": "light.on", "target": "lt-hall", "created": iso(START + 60), "requested_by": "pat"}
    desk._names["lt-hall"] = "lt-hall"
    desk.commands = [light]
    s = practice_seen(upset, desk, None)
    assert s.commands == [] and not s.astray


def practice_seen(upset: Any, desk: Desk, over: float | None) -> Any:
    import score

    return score.seen(upset, desk, [], over, ["pat"], ["ana", "ben", "sam", "rae"], "pat")


def test_a_team_does_its_own_part_of_a_case_that_a_real_person_has() -> None:
    """Nobody made up has such a case in mind, so the tow crew's step would have waited for ever."""
    fake = Fake("toyfield/W-1: the pump stopped", "W-1")
    c = crew(world(), fake)
    fake.on["tow_crew"] = ["tow"]
    c.people["tow"] = {"phone": "tows_phone", "role": "tow_crew"}
    theirs = [{"hand": "reset", "by": "tow_crew"}, {"finish": "tow", "by": "tow_crew"}]
    c.knows = [{"says": "stopped", "does": [{"decide": "Tow it"}, *theirs]}]
    fake.one |= {"triage": "accepted", "data": {"assignee": "pat"}}
    fake.one["tasks"] = [{"id": "t3", "step": "tow", "state": "ready", "queue": "tow_crew"}]
    c.hear([{"at": START, "phone": "tows_phone", "title": "", "message": "", "link": "http://conn/m/#/case/c1", "rings": True}])
    for i in range(60):
        c.look(START + 60 * i)
    assert [(who, what, to) for who, what, to in fake.to] == [("tow", "claim_task", "t3"), ("tow", "complete_task", "t3")]
    assert c.through["c1"] == ["reset W-1"]


def test_what_the_crew_did_instead_isnt_told_as_the_persons(stage: Stage) -> None:
    (done,) = worked(stage, decides="ana")["done"]
    assert [(s["done"], s["crew"]) for s in done["steps"]] == [(True, True), (True, False), (True, False)]


@pytest.mark.parametrize("site", ["northfield", "airport", "ocant", "toy"])
def test_every_upset_of_every_site_can_be_practiced_or_is_left_out_for_a_reason(site: str) -> None:
    raw = yaml.safe_load((TOY.parent / site / "upsets.yaml").read_text())["upsets"]
    people = yaml.safe_load((TOY.parent / site / "crew.yaml").read_text())["people"]
    held = {p["role"] for p in people.values() if not p.get("real")}
    for u in raw:
        assert u["key"]["who"] in held, u["name"]  # somebody made up takes the seat back
    alone = [u["name"] for u in raw if any(o["role"] == u["key"]["who"] for o in u.get("out") or [])]
    assert len(alone) < len(raw) / 2
    assert DAY < WEEK
