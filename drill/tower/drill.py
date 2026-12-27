"""The tower drill: a glide slope fails in an arrival push, the controller is relieved mid-fault, and a second
fault goes unanswered past its time limit.

    sigint/.venv/bin/python relay/drill/tower/drill.py        # starts the stack, onboards it, runs, stops

It starts Harbor tower's stack from nothing (drill/kit) and onboards it: every piece's kinds to Relay, the airfield
ontology and facilities register to Lattice (runways, the ILS localizers and glide slopes and the edge light
regulators that serve them, the monitor readings on each), a lesson about GS-28R to Seer, and the facilities' limits
and alarm records to Sigint. Then it replays 22 minutes of monitor readings (``data/historian.csv.gz``) shifted so
they end now, in stages, because a tower's time limits are minutes and the drill waits for them in real time.

What a tower asks of Ops OS that a house and a field didn't: pages to a position rather than a person, a hand-off
between controllers in the middle of a fault, time limits of a minute or two that must hold, and no action without
a person's approval, ever.

1. Sigint reads the navaids and lighting from Lattice; Lattice knows which runway each one serves.
2. 00:05 GS-28R walks out of tolerance: an alarm, a case, a page to the local control position, all within seconds.
   ana accepts it; Seer briefs it from the lesson; the respond step is ana's.
3. ana asks Helm to transfer GS-28R to its standby transmitter; tech ops is paged to approve. Seer can't approve.
4. ben relieves ana at local control: she offers the position her work with a briefing, and he accepts it, the
   waiting transfer included.
5. Tech ops doesn't answer within the one-minute window: Helm expires the command.
6. 00:09 CCR-28L's edge lights dim while local control is busy: nobody triages it within its minute, and Dispatch
   escalates it to the controller in charge.
7. ben asks again; tech ops approves in Conn; the command runs. Helm refuses an agent's approval of a lighting step
   change the CIC asked for, and ana gives hers.
8. The standby transmitter takes over and the lights are fixed: Sigint closes both alerts, Dispatch both cases.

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
from drillkit import Stack, args, ended, kpis, measured, section, step, until  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    with Stack(HERE, args(__doc__, argv)) as s:
        s.onboard()
        return drill(s)


def drill(s: Stack) -> int:
    assert s.sigint
    sg, http, pager, report = s.sigint, s.http, s.pager, s.report
    helm = s.url("helm")
    data, _ = s.history()

    def at(minutes: float) -> pd.Timestamp:
        return pd.Timestamp(data.index[0] + pd.Timedelta(minutes=minutes))

    # -- 1. the airfield, from Lattice ---------------------------------------------------------------------------------
    section("Sigint reads the airfield from Lattice")
    gs, ccr = sg.assets["gs-28r"], sg.assets["ccr-28l"]
    step(f"{len(sg.assets)} facilities: {', '.join(sorted(sg.assets))}")
    rwy = s.entity("element=harbor/RWY-28R")
    served = sorted(e["name"].split("/", 1)[-1] for e in s.neighbors(rwy, "serves"))
    step(f"Lattice: RWY-28R is served by {', '.join(served)}")

    # -- 2. the glide slope --------------------------------------------------------------------------------------------
    section("00:05 GS-28R's glide slope walks out of tolerance")
    t0 = time.time()
    new = sg.replay(data, None, at(7))
    assert [e.asset for e in new] == ["gs-28r"], [(e.asset, e.monitor) for e in new]
    gs_alert = new[0]
    step(f"Sigint opened alert {gs_alert.id[:12]} on {gs_alert.asset} {gs_alert.monitor}")
    case = s.case_for(gs_alert.id, 15)
    t_case = time.time() - t0
    page = until("the page to local control", lambda: pager.about(case["id"]), 15)
    t_page = page["at"] - t0
    step(
        f"Dispatch opened '{case['title']}' ({case['priority']}) {t_case:.1f} s after the readings; "
        f"paged {page['service']} at {t_page:.1f} s"
    )
    report |= {"alert_to_case_s": round(t_case, 1), "alert_to_page_s": round(t_page, 1)}
    triage = s.task(case["id"], "triage")
    sla_s = (pd.Timestamp(triage["due"]) - pd.Timestamp(triage["created"])).total_seconds()
    respond_by = _respond_by(case, 120)  # #112: the glide slope's record gives a controller 2 minutes
    step(f"The case is due by its alarm's time to respond, 2 min after it opened; triage keeps its own {sla_s:.0f} s")
    report["triage_sla_s"] = sla_s

    t1 = time.time()
    r = s.act("accept_case", case["id"], "ana")
    r.raise_for_status()
    until("Sigint's label", lambda: sg.label(gs_alert.id) == "true")
    step("ana accepted it in Conn; Sigint labelled the alert true")
    brief = s.task(case["id"], "brief", "done", 30)
    res = brief.get("result") or {}
    report["brief_s"] = round(time.time() - t1, 1)
    cites = s.lessons["gs-rain"] in (res.get("lessons") or [])
    step(
        f"Seer briefed it {report['brief_s']} s after ana accepted it"
        + (", citing the lesson about GS-28R in rain" if cites else "")
    )
    respond = s.task(case["id"], "respond")
    assert respond["assignee"] == "ana", respond
    assert pd.Timestamp(respond["due"]) == respond_by, (respond["due"], respond_by)
    step(f"The respond step is ana's ({respond['state']}), due in {_left(respond)}")

    # -- 3. a command that needs a person ------------------------------------------------------------------------------
    section("ana asks tech ops to transfer GS-28R to its standby transmitter")
    n = len(pager.pages)
    detail = s.case(case["id"])
    cmd = s.request(
        gs.entity, "navaid.transfer", "ana", "GS-28R out of tolerance; ILS 28R approaches stopped", detail, to="standby"
    )
    assert cmd["state"] == "pending", cmd
    pg = until("the approval page", lambda: pager.about(cmd["id"], n), 15)
    assert "GS-28R" in pg["message"] and gs.entity not in pg["message"], pg  # by its name (dispatch#120)
    step(f"Helm holds {cmd['id']} for tech ops, until {cmd['expires'][11:19]}; paged {pg['service']}")
    r = http.post(f"{helm}/commands/{cmd['id']}/approve", json={"by": "agent:seer"})
    assert r.status_code == 409, r.text
    step(f"Helm refused agent:seer's approval: {r.json().get('detail')}")

    # -- 4. the relief -------------------------------------------------------------------------------------------------
    section("ben relieves ana at local control")
    assert s.on_call("local-control") == ["ana"], s.on_call("local-control")
    s.put_on("local-control", "ben")
    step("Dispatch has ben on local control from now: the position's queue and pages are his")
    mine = [t["id"] for t in s.work("ana")]
    assert respond["id"] in mine, mine
    step(f"ana's work: {len(mine)} task(s), the glide slope's respond step among them")
    said = {"summary": "GS-28R is out and ILS 28R is closed", "watch": "The transfer to standby needs tech ops", "unusual": ""}
    r = s.act("offer_handover", "", "ana", role="local-control", note=said)  # to the position, not to a name
    r.raise_for_status()
    relief = r.json()["id"]
    assert respond["id"] in [t["id"] for t in s.work("ana")], "ana has it until ben accepts"
    took = s.act("accept_handover", relief, "ben").json()
    assert took["state"] == "accepted" and [c["id"] for c in took["commands"]] == [cmd["id"]], took
    until("the transfer to move", lambda: s.command(cmd["id"])["owner"] == "ben", 15)  # at once, or with the next sweep
    moved = next(t for t in s.work("ben") if t["id"] == respond["id"])
    assert moved["assignee"] == "ben", moved
    step(f"ana offered the position her work, briefed, and ben accepted it in Conn; it is still due at {moved['due'][11:19]}")
    until("the briefing on the case", lambda: _said(s, case["id"], said["summary"]), 15)
    held = s.command(cmd["id"])
    assert held["owner"] == "ben" and held["requested_by"] == "ana" and held["state"] == "pending", held
    r = http.post(f"{helm}/commands/{cmd['id']}/cancel", json={"by": "ana"})
    assert r.status_code == 409 and "only its owner, ben" in r.text, r.text
    step(f"The briefing is on the case, and the transfer ana asked for is ben's to follow: '{_detail(r)}'")
    report["handoff_note_kept"] = True

    # -- 5. the time limit on approval ---------------------------------------------------------------------------------
    section("Tech ops doesn't answer within the minute")
    n = len(pager.pages)
    t2 = time.time()
    gone = until("Helm to expire the command", lambda: (c := s.command(cmd["id"]))["state"] != "pending" and c, 100, 1)
    assert gone["state"] == "expired", gone
    late = (pd.Timestamp.now(tz="UTC") - pd.Timestamp(gone["expires"])).total_seconds()
    step(f"Helm expired it {late:.0f} s after its window closed (waited {time.time() - t2:.0f} s)")
    report["expiry_late_s"] = round(late)
    # relay#113: a missed deadline reaches whoever can act on it, and says what it is about
    told = until("the page that the window closed", lambda: pager.about("Not approved in time", n), 15)
    assert told["service"] == "local_control" and "navaid.transfer" in told["title"], told
    assert case["title"] in told["message"], told
    row = next(t for t in s.work("ben") if t["id"] == respond["id"])
    assert "navaid.transfer was not approved in time" in (row["mark"] or ""), row
    page = next(p for p in s.case(case["id"])["pages"] if p["reason"] == "event" and p["task_id"])
    assert page["paged"] == ["ben"], page
    step(f"ben is told: '{told['title']}', and his respond step says '{row['mark']}'")

    # -- 6. a second fault, past its time limit --------------------------------------------------------------------
    section("00:09 CCR-28L's edge lights dim while local control is busy")
    n = len(pager.pages)
    new = sg.replay(data, at(7), at(11))
    assert [e.asset for e in new] == ["ccr-28l"], [(e.asset, e.monitor) for e in new]
    lights = new[0]
    c2 = s.case_for(lights.id, 15)
    pg = until("the page", lambda: pager.about(c2["id"], n), 15)
    step(f"Dispatch opened '{c2['title']}' ({c2['priority']}); paged {pg['service']}")
    _respond_by(c2, 900)  # the edge lights' record gives 15 minutes
    step("Its time to respond is the edge lights' 15 min, not the glide slope's 2")
    tri = s.task(c2["id"], "triage")
    esc = until(
        "the escalation",
        lambda: next((t for t in s.case(c2["id"])["tasks"] if t["id"] == tri["id"] and t["escalated"]), None),
        100,
        1,
    )
    late = (pd.Timestamp.now(tz="UTC") - pd.Timestamp(tri["due"])).total_seconds()
    step(
        f"Nobody triaged it in {sla_s:.0f} s: Dispatch escalated it to the {esc['queue']} queue ({esc['priority']}), "
        f"{late:.1f} s past due (the sweep runs every 5 s)"
    )
    report["escalation_late_s"] = round(late, 1)
    # The glide slope's respond step can run late in the same sweep: then the CIC gets one page naming both.
    cic = until(
        "the page to the CIC",
        lambda: next((p for p in pager.since(n) if _overdue(p, c2["title"])), None),
        15,
    )
    step(f"Paged {cic['service']}: '{cic['title']}' -> {(cic.get('data') or {}).get('url')}")
    assert cic["service"] == "cic_desk", cic  # relay#113: the page names the alarm, and reaches who can act
    assert [p["paged"] for p in s.case(c2["id"])["pages"]] == [["ben"], ["cat"]], s.case(c2["id"])["pages"]
    s.act("accept_case", c2["id"], "cat").raise_for_status()
    step("cat (the CIC) accepted it in Conn")

    # -- 7. ask again; approve; and an agent's approval ----------------------------------------------------------------
    section("ben asks again, and tech ops approves in Conn")
    cmd2 = s.request(
        gs.entity,
        "navaid.transfer",
        "ben",
        "GS-28R still out of tolerance; transfer to standby",
        s.case(case["id"]),
        to="standby",
    )
    r = s.act("approve_command", cmd2["id"], "dee", note="monitor shows main transmitter drift")
    r.raise_for_status()
    done = s.settled(cmd2["id"])
    assert done["state"] == "succeeded", done
    step(f"dee approved {cmd2['id']} in Conn; Helm ran it on '{done['adapter']}': {done['state']}")
    cmd3 = s.request(
        ccr.entity, "lighting.step", "cat", "28L edge lights dim: raise the regulator to step 5", s.case(c2["id"]), step=5
    )
    r = http.post(f"{helm}/commands/{cmd3['id']}/approve", json={"by": "agent:seer"})
    # any second person may approve this one, but an agent is not a person, whatever the policy says (#111)
    assert r.status_code == 409 and "only a person can approve" in r.text, r.text
    assert s.command(cmd3["id"])["state"] == "pending"
    step(f"Helm refused agent:seer's approval: {_detail(r)}")
    r = s.act("approve_command", cmd3["id"], "ana", note="step 5 is within the regulator's range")
    r.raise_for_status()
    done3 = s.settled(cmd3["id"])
    assert done3["state"] == "succeeded", done3
    step(f"ana approved it instead; Helm ran it on '{done3['adapter']}': {done3['state']}")

    # -- 8. recovery ---------------------------------------------------------------------------------------------------
    section("The standby transmitter takes over; the lights are fixed")
    t = at(11)
    while t < data.index[-1]:
        sg.replay(data, t, t + pd.Timedelta(minutes=1))
        t += pd.Timedelta(minutes=1)
    sg.replay(data, t, None)
    assert not sg.open(), [e.asset for e in sg.open()]
    step("Sigint closed both alerts")
    for c in (case, c2):
        closed = until(f"{c['id']} to close", lambda c=c: (x := s.case(c["id"]))["state"] != "open" and x)
        step(f"'{c['title']}' is {closed['state']} ({closed.get('outcome')})")
    kinds = s.chain(case["id"])
    step(f"Conn's page for the glide slope shows one chain: {', '.join(kinds)}")
    report["chain_kinds"] = kinds
    ended(s)
    measured(s)
    kpis(s)
    print("The tower drill works.")
    return 0


def _overdue(page: dict[str, Any], title: str) -> bool:
    """A page saying the case ran late, alone or among others."""
    return "overdue" in page["title"].lower() and title in f"{page['title']} {page['message']}"


def _respond_by(case: dict[str, Any], within_s: float) -> pd.Timestamp:
    """The case carries its alarm's time to respond: due ``within_s`` after it opened (#112)."""
    r = (case.get("data") or {}).get("_respond") or {}
    assert r.get("within_s") == within_s, r
    by = pd.Timestamp(r["by"])
    assert by - pd.Timestamp(case["opened"]) == pd.Timedelta(seconds=within_s), (r, case["opened"])
    return by


def _left(task: dict[str, object]) -> str:
    secs = (pd.Timestamp(str(task["due"])) - pd.Timestamp.now(tz="UTC")).total_seconds()
    return f"{secs / 60:.1f} min"


def _said(s: Stack, case_id: str, text: str) -> bool:
    """Whether a case's timeline in Conn says this."""
    v = s.http.get(f"{s.url('conn')}/api/case/{case_id}").json()
    return any(text in str(x.get("what")) for x in v.get("timeline", []))


def _detail(r: object) -> str:
    try:
        d = r.json()  # type: ignore[attr-defined]
        return str(d.get("detail") or d.get("error") or d)
    except ValueError:
        return str(r.text)[:200]  # type: ignore[attr-defined]


if __name__ == "__main__":
    sys.exit(main())
