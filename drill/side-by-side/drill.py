"""The side-by-side drill: a house, an oilfield and an airport on one set of pieces, and nothing of one reaches another.

    sigint/.venv/bin/python relay/drill/side-by-side/drill.py        # starts the stack, onboards all three, runs, stops

The house is real. The oilfield and the airport are exercises, onboarded from the gas lift and tower drills' own folders, and ana
at the tower is a real person taking part. Every other drill has the pieces to itself, so none sees what one project does to
another.

1. An exercise in the house's own project is refused before anything is sent.
2. An alarm in each project opens one case, under its own project's process.
3. Adam's phone rings for the house and nothing else. The airport's page rings ana and says "Exercise:". The oilfield's people
   are made up, so their page rings nobody: not the phone for everyone either.
4. People sign in to Conn and Helm, and the made-up ones come with a token of their own. None of them can act as anybody else,
   take the house's case or turn on its light. Adam can do both, and take a case at the airport too.
5. ana's command at the airport is pending under the airport's policy, and nobody of the oilfield's or the house's may approve it.
   The oilfield's crew works its case from the page to the approval, each with their own token.
6. Every piece lists the three projects, and each alert, case, command and answer is in exactly one.
7. The oilfield's alarm clears and it is taken away. The house and the airport are as they were, and the house's next
   alarm rings Adam.

Exit 0 when every step passed.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kit"))
from drillkit import ONBOARD, TOKEN, Sigint, Stack, args, ended, onboard, section, step, until  # noqa: E402

FIELD, TOWER = HERE.parent / "gas-lift", HERE.parent / "tower"


class Exercise(onboard.Site):
    """Another drill's site, said to be an exercise as its ``site.yaml`` would say it."""

    def __init__(self, folder: Path, taking_part: list[str]) -> None:
        super().__init__(folder)
        self.spec |= {"exercise": True, "taking_part": taking_part}
        self._exercise()

    def setup(self, piece: str) -> dict[str, Any]:
        """Its names, made the node's only ones: two projects can't yet use the same one (relay#454)."""
        body = super().setup(piece)
        if piece == "helm":  # the house calls a site by another scheme
            return {"place": f"site={self.site}"} | body
        if piece != "dispatch":
            return body
        for rule in [*body["triggers"], *body["paging"]["events"]]:
            rule["name"] = f"{self.site}-{rule['name']}"
        renamed: dict[str, Any] = _rename(body, "on-call", f"{self.site}-on-call")
        return renamed


def _rename(value: Any, old: str, new: str) -> Any:
    if isinstance(value, dict):
        return {_rename(k, old, new): _rename(v, old, new) for k, v in value.items()}
    if isinstance(value, list):
        return [_rename(v, old, new) for v in value]
    return new if value == old else value


def main(argv: list[str] | None = None) -> int:
    with Stack(HERE, args(__doc__, argv)) as s:
        s.onboard()
        return drill(s)


def _send(s: Stack, site: onboard.Site) -> None:
    urls = {p: s.url(p) for p in ("relay", "lattice", "dispatch", "helm", "sigint", "seer")}
    done = onboard.Onboarding(site, urls, {"helm": ONBOARD, "sigint": TOKEN}, lambda line: None).run()
    assert not done.warnings, done.warnings
    step(f"{site.site} is onboarded as an exercise, in the project {site.ns}")


def _one(found: list[Any], asset: str) -> Any:
    assert [e.asset for e in found] == [asset], [(e.asset, e.monitor) for e in found]
    return found[0]


def _setups(s: Stack, piece: str) -> dict[str, Any]:
    return {x["site"]: x for x in s.http.get(f"{s.url(piece)}{'/ops' if piece == 'sigint' else '/api'}/setups").json()}


def drill(s: Stack) -> int:
    http, pager, report = s.http, s.pager, s.report
    assert s.sigint
    s.sigint.close()  # it is opened again below, once Sigint knows all three sites' things

    # -- 1. three projects ---------------------------------------------------------------------------------------------
    section("An oilfield and an airport beside the house")
    field, tower = Exercise(FIELD, []), Exercise(TOWER, ["ana"])
    tokens = {"helm": ONBOARD, "sigint": TOKEN}
    shares = Exercise(TOWER, [])
    shares.ns = s.ns
    try:
        onboard.Onboarding(shares, {p: s.url(p) for p in onboard.PIECES if p in s.ports}, tokens, lambda line: None).run()
    except onboard.OnboardError as e:
        step(f"An exercise in the house's own project is refused: {e}")
    else:
        raise AssertionError("an exercise was let into the house's project")
    _send(s, field)
    _send(s, tower)
    assert set(http.get(f"{s.url('dispatch')}/api/info").json()["setups"]) == {"lake", "northfield", "harbor"}
    sg = s.sigint = Sigint(s)

    # -- 2. an alarm in each -------------------------------------------------------------------------------------------
    section("One alarm in each project")
    now = pd.Timestamp.now().floor("min") - pd.Timedelta(hours=2)  # the last alarm comes after it
    kitchen = sg.registry.get("lake-kitchen")
    assert kitchen is not None

    def cold(start: pd.Timestamp) -> Any:
        """The house's kitchen, warm and then below 60 °F for longer than the alarm waits."""
        times = pd.date_range(start, periods=95, freq="1min")
        frame = pd.DataFrame({kitchen.tags["temperature"]: [68.0] * 70 + [57.0] * 25}, index=times)
        sg.replay(frame.iloc[:70], None, None)  # more than an hour warm, or Sigint takes it for the same alarm
        return _one(sg.replay(frame.iloc[70:], None, None), "lake-kitchen")

    lake = cold(now - pd.Timedelta(hours=6))
    span = pd.date_range(now - pd.Timedelta(minutes=50), periods=45, freq="1min")
    well = _one(sg.replay(pd.DataFrame({"GL-16.casing_p": 700.0}, index=span), None, None), "gl-16")
    airport = Stack(TOWER, argparse.Namespace(state=str(s.state / "tower"), clock=None, keep=False, report=None)).history(now)[0]
    slope = _one(sg.replay(airport, None, airport.index[0] + pd.Timedelta(minutes=7)), "gs-28r")
    cases = {e.id: s.case_for(e.id) for e in (lake, well, slope)}
    time.sleep(5)  # anything another project's rules made of these would be here by now
    everything = s.cases()
    assert len(everything) == 3, [(c["title"], c["process"]) for c in everything]
    assert cases[well.id]["process"] == "lift-gas-alarm" and cases[slope.id]["process"] == "facility-alarm", cases
    assert cases[lake.id]["process"] in ("alarm", "kitchen-cold"), cases[lake.id]["process"]
    step("Three alarms, three cases, each under its own project's process: " + "; ".join(c["title"] for c in cases.values()))
    marked = {eid: bool(s.case(c["id"])["exercise"]) for eid, c in cases.items()}
    assert marked == {lake.id: False, well.id: True, slope.id: True}, marked
    step("The oilfield's and the airport's say they are exercises, and the house's doesn't")
    shown = {r["id"]: r["title"] for r in http.get(f"{s.url('conn')}/api/panels/cases", params={"viewer": "adam"}).json()["rows"]}
    says = {eid: shown[c["id"]].startswith("Exercise: ") for eid, c in cases.items()}
    assert says == marked, shown
    at = {eid: http.get(f"{s.url('conn')}/api/case/{c['id']}").json()["case"]["site"] for eid, c in cases.items()}
    assert at == {lake.id: "lake", well.id: "northfield", slope.id: "harbor"}, at
    order = [r["id"] for r in http.get(f"{s.url('conn')}/api/panels/cases", params={"viewer": "adam"}).json()["rows"]]
    assert order[0] == cases[lake.id]["id"], order
    step("Conn shows it: " + "; ".join(shown[c["id"]] for c in cases.values()))
    step("Each names its own site there, and the house's is listed first")

    # -- 3. who heard --------------------------------------------------------------------------------------------------
    section("Whose phone rang")
    until("Adam's page", lambda: pager.about(cases[lake.id]["id"]), 15)
    until("ana's page", lambda: pager.about(cases[slope.id]["id"]), 15)
    heard = {p["service"]: p for p in pager.pages}
    assert set(heard) == {"adams_phone", "anas_phone"}, [(p["service"], p["title"]) for p in pager.pages]
    assert all(cases[lake.id]["id"] in str(p) for p in pager.pages if p["service"] == "adams_phone"), pager.pages
    assert not heard["adams_phone"]["title"].startswith("Exercise"), heard["adams_phone"]
    assert heard["anas_phone"]["title"].startswith("Exercise: ") and not heard["anas_phone"]["quiet"], heard["anas_phone"]
    step(f"Adam's, for '{heard['adams_phone']['title']}'; ana's, for '{heard['anas_phone']['title']}'")
    step("The oilfield's page went to nobody: its people are made up, and the phone for everyone stayed quiet")

    # -- 4. who may touch what ------------------------------------------------------------------------------------------
    section("Made-up people keep to what is made up")
    for viewer in ("adam", "sam"):
        body = {"action": "accept_case", "target": cases[well.id]["id"], "viewer": viewer, "fields": {}}
        r = http.post(f"{s.url('conn')}/api/act", json=body, headers={"Authorization": f"Bearer {s.people['jo']}"})
        assert r.status_code == 403 and "you are signed in as jo" in r.text, (viewer, r.status_code, r.text)
    r = http.post(f"{s.url('conn')}/api/act", json=body)
    assert r.status_code == 403, (r.status_code, r.text)
    step("jo comes to Conn with a token of jo's own, and can't act as Adam or as sam. Without anybody's token nothing is done")
    mine, light = cases[lake.id]["id"], s.entity("ha_entity=lake/light.kitchen")
    later = {"until": (pd.Timestamp.now(tz="UTC") + pd.Timedelta(hours=1)).isoformat(), "reason": "Noise"}
    why = {"decided": "Leave it", "why": "It is fine"}
    for action, fields in (("accept_case", {}), ("decline_case", {}), ("shelve_case", later), ("decide_case", why)):
        r = s.act(action, mine, "sam", **fields)
        assert r.status_code == 409 and "sam is made up for the exercise at northfield" in r.text, (action, r.status_code, r.text)
    assert s.case(mine)["triage"] == "pending", s.case(mine)
    step(f"sam can't accept, decline, shelve or decide the house's case: '{r.json()['detail']}'")
    asked = s.act("request_command", light, "sam", action="light.turn_on", reason="a mistake").json()
    assert asked["state"] == "blocked" and "sam is made up" in asked["reasons"][0], asked
    step(f"Nor turn on its light: '{asked['reasons'][0]}'")
    asked = s.act("request_command", light, "jean", action="light.turn_on", reason="It is dark").json()
    assert asked["state"] == "pending" and asked["policy"] == "house-light", asked
    r = s.act("approve_command", asked["id"], "sam")
    assert r.status_code == 409 and "sam is made up" in r.text, (r.status_code, r.text)
    s.act("approve_command", asked["id"], "adam").raise_for_status()
    assert (done := s.settled(asked["id"]))["state"] == "succeeded", done
    step("jean, a real person whom no setup names, asks for it. sam can't approve that. Adam, an owner by sign-in, does")
    s.act("accept_case", mine, "adam").raise_for_status()
    s.act("accept_case", cases[slope.id]["id"], "adam").raise_for_status()
    step("Adam signs in and takes the house's case, and one at the airport to help out there")

    # -- 5. a command at the airport -----------------------------------------------------------------------------------
    section("A command at the airport")
    r = http.get(f"{s.url('lattice')}/api/ns/airfield/lookup", params={"ref": "element=harbor/GS-28R"})
    cmd = s.request(r.json()["entities"][0], "navaid.transfer", "ana", "the glide slope walked", cases[slope.id], to="standby")
    assert cmd["state"] == "pending" and cmd["policy"] == "navaid-transfer" and cmd["site"] == "harbor", cmd
    step(f"ana's transfer waits for the airport's tech ops, under '{cmd['policy']}'")
    [asked] = http.get(f"{s.url('conn')}/api/panels/commands").json()["rows"]
    assert asked["name"].startswith("Exercise: "), asked
    step(f"In Conn it is '{asked['name']}'")
    for outsider in ("sam", "adam"):  # the oilfield's control room supervisor, and who has every role at the house
        r = s.act("approve_command", cmd["id"], outsider)
        assert r.status_code >= 400 and s.command(cmd["id"])["state"] == "pending", (outsider, r.status_code, r.text)
    step("Neither the oilfield's supervisor nor Adam may approve it")
    s.act("approve_command", cmd["id"], "dee").raise_for_status()
    assert (done := s.settled(cmd["id"]))["state"] == "succeeded", done
    step("dee, the airport's tech ops, approves it, and it runs on the exercise's own adapter")

    section("A command at the oilfield")
    r = http.get(f"{s.url('lattice')}/api/ns/field/lookup", params={"ref": "af_element=northfield/GLC-C"})
    s.act("accept_case", cases[well.id]["id"], "jo").raise_for_status()
    cmd = s.request(r.json()["entities"][0], "compressor.start", "jo", "tripped", cases[well.id], checked=["clear", "cause"])
    assert cmd["state"] == "pending" and cmd["policy"] == "compressor-start" and cmd["site"] == "northfield", cmd
    step("jo's start of a compressor waits for the oilfield's control room, though its equipment is on routes as well")
    s.act("approve_command", cmd["id"], "sam", note="go ahead", checked=["clear", "cause"]).raise_for_status()
    assert (done := s.settled(cmd["id"]))["state"] == "succeeded", done
    step("jo took the case and asked, and sam approved, each with their own token")

    # -- 6. one project at a time --------------------------------------------------------------------------------------
    section("One project at a time")
    named = {"home": light}
    for ns, ref in (("field", "af_element=northfield/GLC-C"), ("airfield", "element=harbor/GS-28R")):
        found = http.get(f"{s.url('lattice')}/api/ns/{ns}/lookup", params={"ref": ref}).json()
        named[ns] = found["entities"][0]
    for project, thing in named.items():
        body = {"question": f"What is it, at {project}?", "entities": [thing]}
        http.post(f"{s.url('seer')}/ask", json=body).raise_for_status()
    ops = {"X-API-Key": TOKEN}
    owner = {"Authorization": f"Bearer {ONBOARD}"}
    lists: dict[str, tuple[str, dict[str, str], tuple[str, ...]]] = {
        "sigint": ("/ops/projects", ops, ("/ops/events",)),
        "dispatch": ("/api/projects", {}, ("/cases",)),
        "helm": ("/api/projects", owner, ("/commands",)),
        "seer": ("/api/projects", {}, ("/answers",)),
        "conn": ("/api/projects", {}, ("/api/panels/cases?viewer=adam",)),
    }
    for piece, (path, headers, its) in lists.items():
        rows = http.get(f"{s.url(piece)}{path}", headers=headers).raise_for_status().json()
        assert {r["name"]: r["exercise"] for r in rows} == {"home": False, "field": True, "airfield": True}, (piece, rows)
        assert rows[0]["name"] == "home" and rows[0]["own"], (piece, rows)
        for its_path in its:

            def ids(project: str | None, url: str = f"{s.url(piece)}{its_path}", head: dict[str, str] = headers) -> set[str]:
                got = http.get(url, params={"project": project} if project else {}, headers=head).raise_for_status().json()
                return {str(r["id"]) for r in (got["rows"] if isinstance(got, dict) else got)}

            parts = [ids(p) for p in ("home", "field", "airfield")]
            assert all(parts) and sum(map(len, parts)) == len(ids(None)) == len(set().union(*parts)), (piece, its_path, parts)
    step("Sigint, Dispatch, Helm, Seer and Conn each name all three, the house's first, and say which are exercises")
    step("Alerts, cases, commands and answers: each is in exactly one of them")

    # -- 7. one is taken away ------------------------------------------------------------------------------------------
    section("The oilfield is taken away")
    r = httpx.delete(f"{s.url('dispatch')}/api/setups/northfield", timeout=30)
    assert r.status_code == 409, r.text
    step("Dispatch won't let go of it while its case is open")
    fine = pd.date_range(span[-1] + pd.Timedelta(minutes=1), now, freq="1min")
    sg.replay(pd.DataFrame({"GL-16.casing_p": 1150.0}, index=fine), None, None)
    until("the well's case to close", lambda: s.case(cases[well.id]["id"])["state"] == "closed", 20)
    step("GL-16's pressure comes back, and its case closes")
    before = {p: _setups(s, p) for p in ("dispatch", "helm")}
    for piece, path, two, headers in (  # with the onboarding tool's tokens, which may
        ("sigint", "/ops", "/ops", {"X-API-Key": TOKEN}),
        ("dispatch", "/api", "", {}),
        ("helm", "/api", None, {"Authorization": f"Bearer {ONBOARD}"}),
    ):
        why = {"why": "The test is over"} | ({"by": "jo"} if two is not None else {})  # Helm takes only the tool's own name
        r = httpx.delete(f"{s.url(piece)}{path}/setups/northfield", params=why, headers=headers, timeout=30).raise_for_status()
        if two is None:  # the oilfield lists nothing in Helm
            continue
        assert r.status_code == 202 and "northfield" in _setups(s, piece), (piece, r.text)
        [waits] = httpx.get(f"{s.url(piece)}{two}/waiting-changes", headers=headers).raise_for_status().json()
        agree = f"{s.url(piece)}{two}/waiting-changes/{waits['id']}/agree"
        assert httpx.post(agree, json={"by": "jo"}, headers=headers, timeout=30).status_code >= 400
        httpx.post(agree, json={"by": "sam"}, headers=headers, timeout=30).raise_for_status()
        assert "northfield" not in _setups(s, piece)
    step("It lists an alarm that takes two people, so Sigint and Dispatch kept it until sam wanted it gone too, and not only jo")
    for piece, had in before.items():
        assert _setups(s, piece) == {k: v for k, v in had.items() if k != "northfield"}, piece
    n = len(pager.pages)
    sg.reread()
    again = cold(now + pd.Timedelta(minutes=10))
    case = s.case_for(again.id)
    until("Adam's page", lambda: pager.about(case["id"], n), 15)
    assert {p["service"] for p in pager.pages[n:]} == {"adams_phone"}, pager.pages[n:]
    step("The house and the airport kept their setups as they were, and the house's next alarm rang Adam and nobody else")

    report["cases"] = len(s.cases())
    ended(s)
    print("The side-by-side drill works.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
