"""The outage drill: the power goes out at the other house, its freezer, sump and internet go with it, and the house
falls silent for three hours.

    sigint/.venv/bin/python relay/drill/outage/drill.py        # starts the stack, onboards it, runs, stops

It starts two sites from nothing (drill/kit): the lake hub (NATS, Lattice, Relay, Dispatch, Helm, Seer, Conn) and
hewie, a leaf with its own NATS and Relay, linked to the hub through an uplink the drill can cut. It onboards them
(every piece's kinds to both Relays, the house ontology and hewie's equipment register to Lattice, a lesson about
outages at hewie to Seer, the assets and alarm records to Sigint), and runs Sigint at hewie, beside its leaf node.
Then it replays 4 h 40 min of hewie's readings (``data/historian.csv.gz``), shifted so they end now.

What a multi-fault at home asks of Ops OS: one cause (the power) raising alarms on several things at once (the same
flood as the field, at a house's scale), and the site going dark at the same time, so the hub has to tell "nothing is
wrong" from "nothing can reach me".

1. Sigint at hewie reads the house from Lattice; Lattice knows what each thing is powered by.
2. 00:10 the power goes out: an alarm crosses the link, a case and a page at the lake; Adam accepts it, Seer briefs
   it, and Adam turns on the backup sump pump through Helm.
3. 00:40 the fiber modem's battery runs out: the link drops. The lake misses a heartbeat, says hewie is quiet, and
   pages Adam. hewie keeps watching and keeps every alert in its own stream; Helm refuses Adam's next command to the house.
4. 03:40 the power comes back, and the internet at 03:52: the quiet case closes, and everything hewie kept reaches the
   lake at once. Sigint named the outage in each alert, so they join its case, and nobody is paged again.
5. The case lists what the outage set off, and for how long it was behind the dead link.
6. The house recovers: every alert closes, and with the last one the case.
7. It was a big case, so Dispatch asks Adam what he learned. He says it in Conn, with one thing left to do, and Seer
   remembers the lesson. The quiet house's case was a small one, and asks for nothing.
8. Someone opens another case about the panel. Conn shows Adam's lesson on it, and Seer puts that and what he decided
   this time among its facts.
9. A pipe leaks, and the case brings the fix with it: its step asks Helm to shut the water off. Dispatch crashes before Adam
   answers; he says yes in Conn, and the command there is runs, once. The next time he says no, and the case sends him out.

Exit 0 when every step passed; lines marked ``!`` are findings.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kit"))
from drillkit import Stack, args, ended, kpis, measured, never, section, step, until  # noqa: E402

LINK_DOWN, POWER_BACK, LINK_UP = 40, 220, 232  # minutes into the history


def main(argv: list[str] | None = None) -> int:
    with Stack(HERE, args(__doc__, argv)) as s:
        s.onboard()
        return drill(s)


def drill(s: Stack) -> int:
    assert s.sigint and s.link
    sg, http, pager, report = s.sigint, s.http, s.pager, s.report
    leaf_relay = f"http://127.0.0.1:{s.spec['leaf']['relay']}"
    data, _ = s.history()

    def at(minutes: float) -> pd.Timestamp:
        return pd.Timestamp(data.index[0] + pd.Timedelta(minutes=minutes))

    # -- 1. the house, from Lattice ------------------------------------------------------------------------------------
    section("Sigint at hewie reads the house from Lattice")
    step(f"{len(sg.assets)} assets: {', '.join(sorted(sg.assets))}; Sigint publishes as site {sg.site}, on hewie's NATS")
    panel, ups = s.entity("element=hewie/PANEL"), s.entity("element=hewie/UPS")
    on_panel = sorted(e["name"].split("/", 1)[-1] for e in s.neighbors(panel, "powered_by"))
    on_ups = sorted(e["name"].split("/", 1)[-1] for e in s.neighbors(ups, "powered_by"))
    step(f"Lattice: the panel powers {', '.join(on_panel)}; the UPS powers {', '.join(on_ups)}")
    report["powered_by_panel"] = on_panel
    # conn#13: one piece's answer, such as Lattice's plain-text health, never empties the whole screen
    r = http.get(f"{s.url('conn')}/api/overview")
    assert r.status_code == 200, f"Conn's overview answered {r.status_code}: {r.text[:200]}"
    panels = {p["name"]: p for p in r.json()}
    assert not (errors := {name: p["error"] for name, p in panels.items() if p["error"]}), errors
    assert not (unwell := [x for x in panels["health"]["rows"] if not x["ok"]]), unwell
    step(f"Conn draws all {len(panels)} panels, and says all {len(panels['health']['rows'])} pieces it reads are well")

    # -- 2. the power goes out -----------------------------------------------------------------------------------------
    section("00:10 the power goes out at hewie")
    new = sg.replay(data, None, at(14))
    assert [e.asset for e in new] == ["hewie-panel"], [(e.asset, e.monitor) for e in new]
    power = new[0]
    step(f"Sigint at hewie opened alert {power.id[:12]} ({power.monitor})")
    pc = s.case_for(power.id, 30)
    page = until("the page", lambda: pager.about(pc["id"]), 15)
    step(f"It crossed the link: the lake's Dispatch opened '{pc['title']}' ({pc['priority']}) and paged {page['service']}")
    rung = len(pager.pages)
    s.act("accept_case", pc["id"], "adam").raise_for_status()
    # relay#109: hewie's Relay keeps the lake's triage decisions too, so Sigint at a leaf hears them
    assert _labelled(sg, power.id, "true"), "the triage label never reached Sigint at hewie"
    step("Adam accepted it in Conn; the label crossed back, and Sigint at hewie marked the alert true")
    brief = s.task(pc["id"], "brief", "done")
    if s.lessons["hewie-outage"] in ((brief.get("result") or {}).get("lessons") or []):
        step("Seer briefed it from the lesson: backup sump pump first; expect the house to go quiet in half an hour")
    # relay#317: it waits a few seconds when the alert was slow to cross the link, and it isn't news from the house gone quiet
    until("the page that the next step is Adam's", lambda: pager.about(pc["id"], rung), 15)
    # relay#67: Seer looked into the case as it opened, with nobody asking, and Conn shows what it found
    found = _looked_into(s, pc["id"])
    facts = {e["kind"]: e for e in found["evidence"]}
    assert s.lessons["hewie-outage"] == facts["lesson"]["ref"], found["evidence"]
    assert facts["other case"]["ref"] is None and facts["command"]["ref"] is None, found["evidence"]
    assert set(found["unread"]) <= {"mode changes"}, found["unread"]  # neither house has a mode here
    assert not found["hypotheses"] and found["note"], found  # no model in the drill: the facts, and that nobody weighed them
    step(f"Seer looked into the case by itself: {len(found['evidence'])} facts on its page in Conn, and no command before it")
    pump = s.entity("element=hewie/BACKUP-PUMP")
    cmd = s.request(pump, "switchable.turn_on", "adam", "power out at hewie: backup sump pump on", s.case(pc["id"]))
    cmd = s.settled(cmd["id"])
    # relay#81: he asks for what a pump can do, and Helm's catalog knows that it is a plug
    assert (cmd["state"], cmd["policy"], cmd["call"]) == ("succeeded", "house-switches", "switch.turn_on"), cmd
    wrong = s.settled(s.request(pump, "switchable.toggle", "adam", "a verb no pump has")["id"])
    assert wrong["state"] == "blocked" and wrong["reasons"] == [
        "switchable has no action 'toggle': it has turn_on and turn_off"
    ], wrong
    step(f"Adam turned on the backup sump pump through Helm: {cmd['state']} on '{cmd['adapter']}', as {cmd['call']}")
    # relay#52: what he chose is kept, with what he had to go by
    said = {"decided": "Run the backup sump pump", "why": "The main pump is on the panel", "options": ["Wait for the power"]}
    s.act("decide_case", pc["id"], "adam", **said).raise_for_status()
    [made] = s.case(pc["id"])["decisions"]
    assert {"alert", "answer"} <= {e["kind"] for e in made["evidence"]}, made
    step(f"Adam's decision is on the case: '{made['decided']}', going by {len(made['evidence'])} things, Seer's brief among them")
    assert not sg.replay(data, at(14), at(LINK_DOWN)), "nothing else alarms before the link drops"

    # -- 3. the link drops ---------------------------------------------------------------------------------------------
    section("00:40 the fiber modem's battery runs out: hewie is cut off")
    beat = next(x for x in http.get(f"{s.url('relay')}/api/sites").json() if x["site"] == "hewie")
    assert beat["status"] == "online", beat
    pages_at_cut = len(pager.pages)
    t_cut = time.time()
    s.link.down()
    # relay#110: silence from a house is an alarm of its own
    qc = until("a case for hewie going quiet", lambda: _quiet_case(s), 30, 0.1)
    quiet_after = time.time() - t_cut
    limit = (beat["grace"] + 0.5) * beat["interval_s"]
    assert quiet_after <= limit, f"the quiet case took {quiet_after:.1f} s; one missed heartbeat is {limit:.1f} s"
    page = until("the page", lambda: pager.about(qc["id"], pages_at_cut), 15)
    hewie = next(x for x in http.get(f"{s.url('relay')}/api/sites").json() if x["site"] == "hewie")
    assert hewie["status"] == "quiet", hewie
    step(
        f"One missed heartbeat later ({quiet_after:.0f} s, at {beat['interval_s']:.0f} s a beat) the lake's Relay called "
        f"hewie quiet; Dispatch opened '{qc['title']}' ({qc['priority']}) and paged {page['service']}"
    )
    report["quiet_case_s"] = round(quiet_after, 1)
    facts_q = {e["ref"]: e for e in _looked_into(s, qc["id"])["evidence"]}
    assert facts_q[pc["id"]]["kind"] == "other case" and facts_q[cmd["id"]]["kind"] == "command", facts_q
    step(f"Seer put two facts beside the quiet: '{facts_q[pc['id']]['text']}', and Adam's command to the pump")
    cases_before, pages_before = len(s.cases()), len(pager.pages)
    rows = {r["id"]: r for r in http.get(f"{s.url('conn')}/api/panels/cases").json()["rows"]}
    assert rows[pc["id"]].get("no_news_since") == hewie["last_seen"], rows[pc["id"]]
    assert "no_news_since" not in rows[qc["id"]], "the quiet case is the lake's own news"
    no_news = http.get(f"{s.url('conn')}/api/case/{pc['id']}").json()["no_news"]
    assert no_news == {"site": "hewie", "since": hewie["last_seen"]}, no_news
    step("Conn marks the power-out case: no news from hewie since it was last heard")
    cmd2 = s.request(pump, "switchable.turn_on", "adam", "check the backup sump pump is still on", s.case(pc["id"]))
    cmd2 = s.settled(cmd2["id"])
    # relay#102: Helm finds the target's house in Lattice and asks Relay whether it is being heard
    assert cmd2["state"] == "blocked" and "site hewie is not reachable" in cmd2["reasons"][0], cmd2
    step(f"Helm refused a command to hewie: {cmd2['reasons'][0]}")
    report["command_while_offline"] = cmd2["state"]

    offline: list[Any] = []
    t = at(LINK_DOWN)
    while t < at(LINK_UP):  # the history while the link is down, in half-hour runs
        offline += sg.replay(data, t, min(t + pd.Timedelta(minutes=30), at(LINK_UP)))
        t += pd.Timedelta(minutes=30)
    opened = [e.asset for e in offline]
    closed_offline = sorted(e.asset for e in sg.log.all() if not e.open)
    step(
        f"Sigint at hewie opened {len(offline)} alerts while cut off ({', '.join(opened)}) and closed "
        f"{len(closed_offline)} ({', '.join(closed_offline)}) as the power came back at 03:40"
    )
    kept = http.get(f"{leaf_relay}/api/streams").json()
    kept_n = next((x.get("messages") for x in kept if x.get("name") == "SITE_HEWIE"), None)
    step(f"hewie kept them: SITE_HEWIE holds {kept_n} messages")
    time.sleep(2)
    leaked = [c["title"] for c in s.cases()][: len(s.cases()) - cases_before]
    assert len(s.cases()) == cases_before and len(pager.pages) == pages_before, (leaked, pager.since(pages_before))
    step("The lake saw none of it: no new case, no page")
    report |= {"alerts_while_offline": opened, "closed_while_offline": closed_offline}

    # -- 4. the link comes back ----------------------------------------------------------------------------------------
    section("03:52 the internet is back: hewie's backlog reaches the lake")
    t_up = time.time()
    s.link.up()
    held = until("hewie's alerts to join the power-out case", lambda: (c := s.case(pc["id"])) and len(c["alerts"]) == 4 and c, 90)
    t_catch = time.time() - t_up
    until("the quiet case to close", lambda: s.case(qc["id"])["state"] != "open", 30)
    cmd3 = s.settled(s.request(pump, "switchable.turn_on", "adam", "backup sump pump on, now hewie is back")["id"])
    assert cmd3["state"] == "succeeded", cmd3
    report["catch_up_s"] = round(t_catch, 1)
    assert {a["id"] for a in held["alerts"] if a["joined"] == "grouped"} == {e.id for e in offline}, held["alerts"]
    assert len(s.cases()) == cases_before, [c["title"] for c in s.cases()]
    step(f"The lake caught up in {t_catch:.0f} s: the {len(offline)} alerts hewie kept joined the power-out case")
    step("hewie's heartbeat is back, so the quiet case closed, and Helm reaches the house again")
    # one page per root, and none for an alarm that cleared behind the dead link
    never("a page for a knock-on of an outage Adam already has", lambda: pager.rings(pages_before), 8)
    # relay#121: nobody had answered the quiet house's page when the house came back
    [cleared] = pager.since(pages_before)
    assert cleared["title"].startswith("Cleared: hewie") and cleared["data"]["tag"] == qc["id"], cleared
    step("Adam's phone stayed quiet: one page for the outage, one for the quiet house, none for the backlog")
    step(f"The quiet house's page was replaced, without a sound, by '{cleared['title']}'")
    report |= {"pages_after_link": 0, "stale_pages": 0}

    # -- 5. what the case says -----------------------------------------------------------------------------------------
    section("What the outage's case says")
    view = http.get(f"{s.url('conn')}/api/case/{pc['id']}").json()
    knock_on = [a for a in view["case"]["alerts"] if a["joined"] == "grouped"]
    assert len(knock_on) == len(offline) and all(a["title"] for a in knock_on), knock_on
    step("Conn lists what it set off: " + "; ".join(f"{a['title']} ({a['state']})" for a in knock_on))
    reached = {x["name"].split("/", 1)[-1] for x in view["case"]["impact"]}
    assert set(on_panel) | set(on_ups) <= reached, reached
    step(f"And what the panel affects, from Lattice: {', '.join(sorted(reached))}")

    # -- 6. recovery ---------------------------------------------------------------------------------------------------
    section("The house recovers")
    sg.replay(data, at(LINK_UP), None)
    assert not sg.open(), [e.asset for e in sg.open()]
    step("Sigint at hewie closed every alert")
    # relay#108: an alert's open and close are one stream, read in order, so the case isn't left open after the backlog
    done = until("the outage's case to close", lambda: (c := s.case(pc["id"]))["state"] != "open" and c, 30)
    assert {a["state"] for a in done["alerts"]} == {"cleared"}, done["alerts"]
    still = [c["title"] for c in s.cases(state="open")]
    assert not still, still
    step(f"The outage's case is {done['state']} ({done.get('outcome')}), with the last of its {len(done['alerts'])} alerts")
    report["cases_stuck_open"] = []

    # -- 7. looking back ------------------------------------------------------------------------------------------------
    section("It was a big case: what did Adam learn?")  # relay#59
    owed = http.get(f"{s.url('conn')}/api/panels/retrospectives").json()["rows"]
    assert [r["id"] for r in owed] == [pc["id"]], owed  # the case that hewie went quiet was over sooner, and held one alert
    assert "it held 4 alerts" in done["retrospective_because"], done["retrospective_because"]
    step(f"Dispatch asks {done['retrospective_owed_by']} about the outage, because {', '.join(done['retrospective_because'])}")
    told = [f["text"] for f in http.get(f"{s.url('conn')}/api/case/{pc['id']}").json()["case"]["facts"]]
    assert any("adam accepted it" in f for f in told) and any("Run the backup sump pump" in f for f in told), told
    step("What happened is written already: " + "; ".join(told))
    lesson = {"lesson": "Turn on the backup sump pump before the modem's battery runs out", "why": "A tree took the line down"}
    s.act("write_retrospective", pc["id"], "adam", **lesson, follow_ups=["Put the modem on the UPS"]).raise_for_status()
    [left] = [c for c in s.cases(state="open") if c["title"] == "Put the modem on the UPS"]
    assert http.get(f"{s.url('conn')}/api/panels/retrospectives").json()["rows"] == []
    step("Adam said it in Conn, and what is left to do is a case of his own")
    known = until(
        "Seer to remember it",
        lambda: next((x for x in http.get(f"{s.url('seer')}/lessons").json() if x["source"] == pc["id"]), None),
        20,
    )
    http.patch(f"{s.url('dispatch')}/cases/{left['id']}", json={"actor": "adam", "close": "done"}).raise_for_status()
    step(f"Seer remembers it: '{known['body'].splitlines()[0]}'")

    # -- 8. the next time ----------------------------------------------------------------------------------------------
    section("The panel again: what was learned and decided last time")
    body = {"process": "house-alarm", "title": "The panel at hewie hums", "entities": [panel], "actor": "adam"}
    r = http.post(f"{s.url('dispatch')}/cases", json=body)
    r.raise_for_status()
    nxt = r.json()
    found = _looked_into(s, nxt["id"])["evidence"]
    past = [e for e in found if e["kind"] == "past decision"]
    assert [e["ref"] for e in past] == [pc["id"]] and "Run the backup sump pump" in past[0]["text"], past
    step(f"Seer put it beside the new case: '{past[0]['text']}'")
    assert known["id"] in [e["ref"] for e in found if e["kind"] == "lesson"], found
    shown = http.get(f"{s.url('conn')}/api/case/{nxt['id']}").json()["lessons"]
    [mine] = [x for x in shown if x["id"] == known["id"]]
    step(f"Conn shows the lesson on it, because {mine['why']}: '{mine['body'].splitlines()[0]}'")
    http.patch(f"{s.url('dispatch')}/cases/{nxt['id']}", json={"actor": "adam", "close": "tightened a screw"}).raise_for_status()

    # -- 9. a case that brings its own fix -----------------------------------------------------------------------------
    section("A leak: the case asks for the water to be shut off")  # relay#225
    lc, asked = _leak(s, pump, "Water on the floor by the sump")
    assert (asked["state"], asked["requested_by"], asked["case_id"]) == ("pending", "service:dispatch", lc["id"]), asked
    shown = http.get(f"{s.url('conn')}/api/case/{lc['id']}").json()["asked"]
    assert shown["id"] == asked["id"] and shown["state"] == "pending", shown
    step(f"The case asked Helm by itself, and Conn shows it on the case: '{asked['reason']}'")
    start_again = s.kill("dispatch")
    s.act("approve_command", asked["id"], "adam").raise_for_status()
    start_again()
    over = until("the leak's case to close", lambda: (c := s.case(lc["id"]))["state"] != "open" and c, 30)
    assert over["outcome"] == "the water is off", over["outcome"]
    ours = [c for c in http.get(f"{s.url('helm')}/commands").json() if c["case_id"] == lc["id"]]
    assert [(c["id"], c["state"]) for c in ours] == [(asked["id"], "succeeded")], ours
    step("Dispatch crashed, and Adam said yes in Conn. It came back, found the one command, and closed the case")
    chain = s.chain(lc["id"])
    assert {"work.case.opened", "control.command.approved", "control.command.succeeded", "work.case.closed"} <= set(chain), chain
    step("From case to valve is one chain in Conn: " + ", ".join(chain))
    lc, asked = _leak(s, pump, "Water by the sump again")
    rung = len(pager.pages)
    s.act("reject_command", asked["id"], "adam", note="It's the hose I left on").raise_for_status()
    go = s.task(lc["id"], "go", "ready")
    assert "It's the hose I left on" in go["mark"] and s.case(lc["id"])["state"] == "open", go
    until("the page to go there", lambda: pager.about(lc["id"], rung), 15)
    step(f"The next time Adam said no, and the case sent him out: {go['mark']}")
    lc2, asked = _leak(s, pump, "Water by the sump, and then not")
    http.patch(f"{s.url('dispatch')}/cases/{lc2['id']}", json={"actor": "adam", "close": "it was rain"}).raise_for_status()
    until("Helm to hear that nobody needs it", lambda: s.command(asked["id"])["state"] == "cancelled", 20)
    step("A case that ended before anyone answered took its command back")
    s.act("complete_task", go["id"], "adam").raise_for_status()
    ended(s)
    measured(s)
    kpis(s)
    print("The outage drill works.")
    return 0


def _looked_into(s: Stack, case_id: str) -> dict[str, Any]:
    """What Seer found about a case, as Conn shows it."""
    url = f"{s.url('conn')}/api/case/{case_id}"
    return dict(
        until(
            "Seer to look into the case", lambda: (v := s.http.get(url).json()["investigation"]) and not v["weighing"] and v, 20
        )
    )


def _leak(s: Stack, entity: str, title: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """A leak's case, and the command its first step asked Helm for."""
    body = {"process": "water-leak", "title": title, "entities": [entity], "actor": "sigint"}
    r = s.http.post(f"{s.url('dispatch')}/cases", json=body)
    r.raise_for_status()
    case = r.json()
    step_ = until("its step to reach Helm", lambda: (t := s.task(case["id"], "shut"))["command"]["id"] and t, 15)
    return case, s.command(step_["command"]["id"])


def _quiet_case(s: Stack) -> dict[str, Any] | None:
    """The case Relay's word that hewie went quiet opened: an alert at hewie says it is about hewie too."""
    return next((c for c in s.cases(state="open") if _about_quiet(c.get("data") or {})), None)


def _about_quiet(data: dict[str, Any]) -> bool:
    return data.get("site") == "hewie" and (data.get("_source") or {}).get("kind") == "relay.site.quiet"


def _labelled(sg: Any, eid: str, want: str, wait: float = 10.0) -> bool:
    end = time.time() + wait
    while time.time() < end:
        if sg.label(eid) == want:
            return True
        time.sleep(0.3)
    return False


if __name__ == "__main__":
    sys.exit(main())
