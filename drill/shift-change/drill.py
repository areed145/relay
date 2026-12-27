"""The shift-change drill: a gas well loads up slowly overnight, and its case crosses the 06:00 handover.

    sigint/.venv/bin/python relay/drill/shift-change/drill.py        # starts the stack, onboards it, runs, stops

It starts an operations center's stack from nothing (drill/kit) and onboards it: every piece's kinds to Relay, the
wells ontology and six gas wells with their sales line to Lattice, a lesson about MW-04 to Seer, the wells' limits
and alarm record to Sigint. Then it replays 18 hours of SCADA readings (``data/historian.csv.gz``), shifted so they
end now. A night is minutes here, so MW-04's four hours to respond is 90 seconds (the trigger's ``sla_from`` scale).

What an operations center asks of Ops OS that a single alarm didn't: a problem that builds for hours before it
crosses a limit, a case that outlives the shift that opened it, and a handover of everything in flight (the case, the
step, a command waiting for approval, an escalation) from the night shift to the day shift.

1. From 21:00 MW-04's gas rate falls; Sigint's forecast sees where it is heading and alarms before midnight, hours
   before the limit is crossed.
2. The alarm: a case and a page to the operator's console; kim (nights) accepts it; Seer briefs it from the lesson.
3. kim asks Helm to shut MW-04 in for an hour; the supervisor's phone is paged; ned (nights) leaves it for the day.
   The rate crosses its limit at about 03:30: the same problem, so it joins the case and pages nobody.
4. 06:00 handover: kim offers it all to lee (days) with a note; lee accepts, and the case, the respond step and the
   waiting command are lee's; Seer is asked what happened, on the case.
5. The respond step runs past its time: Dispatch escalates it to the supervisor on call.
6. sue (days) approves kim's shut-in; Helm runs it; the well unloads; the alert and the case close after the shift
   that opened them has gone home.

Exit 0 when every step passed; lines marked ``!`` are findings.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kit"))
from drillkit import Stack, args, ended, kpis, measured, never, section, step, until  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    with Stack(HERE, args(__doc__, argv)) as s:
        s.onboard()
        return drill(s)


def drill(s: Stack) -> int:
    assert s.sigint
    sg, http, pager, report = s.sigint, s.http, s.pager, s.report
    data, shift = s.history()
    evening = (data.index[0] - shift).normalize()  # the recorded day the history starts, by the plant's own clock

    def at(clock: str, day: int = 1) -> pd.Timestamp:
        """A plant time by its recorded clock (day 0 the evening the history starts, day 1 the morning after), in the
        shifted history. Never by the shifted clock: that one depends on the time of day the drill runs (#117)."""
        return pd.Timestamp(evening + pd.Timedelta(days=day) + pd.Timedelta(clock + ":00") + shift)

    section("Sigint reads the wells from Lattice")
    sales = s.entity("element=mesa/SALES")
    wells = sorted(e["name"].split("/", 1)[-1] for e in s.neighbors(sales, "flows_to"))
    step(f"{len(sg.assets)} wells, flowing to the sales line: {', '.join(wells)}")
    mw04 = sg.assets["mw-04"]

    # -- 1. the slow part ----------------------------------------------------------------------------------------------
    section("From 21:00: MW-04 loads up")
    rate = data["MW-04.gas_rate"]
    hourly = rate.resample("1h", origin="start").mean()  # hours from the recorded 18:00, whatever the run's clock
    start = hourly[hourly < hourly.iloc[0] * 0.95].index[0]
    s.put_on("operator", "kim")  # the plant's clock isn't this machine's: each shift comes on by hand
    s.put_on("supervisor", "ned")
    new, t = [], data.index[0]
    while not new and t < at("06:00"):  # as it runs on site: the last quarter hour's readings, every quarter hour
        new = sg.replay(data, t, t + pd.Timedelta("15min"))
        t += pd.Timedelta("15min")
    raised = t
    step(f"MW-04's gas rate fell from {hourly.iloc[0]:.0f} to {rate.loc[:raised].iloc[-1]:.0f} Mscf/d by {raised - shift:%H:%M}")

    # -- 2. the alarm --------------------------------------------------------------------------------------------------
    section("The alarm, while the night shift can still act on it")
    assert [(e.asset, e.monitor) for e in new] == [("mw-04", "forecast:gas_rate")], [(e.asset, e.monitor) for e in new]
    assert raised < at("00:00"), f"the alarm opened at {raised - shift:%H:%M}, not before midnight"  # #114
    assert raised - start <= pd.Timedelta("1h"), f"{raised - start} from a plain decline to its alarm"
    alert = new[0]
    opened = _naive(alert.start)
    left = alert.time_to_threshold_s / 3600
    step(f"Sigint alarmed at {raised - shift:%H:%M} ({alert.monitor}): {left:.1f} h until the rate crosses its limit")
    report["hours_from_decline_to_alarm"] = round((raised - start).total_seconds() / 3600, 1)
    case = s.case_for(alert.id)
    page = until("the page", lambda: pager.about(case["id"]), 15)
    step(f"Dispatch opened '{case['title']}' ({case['priority']}); paged {page['service']}")
    assert page["service"] == "kims_phone", page  # relay#49: whoever is on shift
    s.act("accept_case", case["id"], "kim").raise_for_status()
    until("the label", lambda: sg.label(alert.id) == "true")
    brief = s.task(case["id"], "brief", "done")
    cited = s.lessons["mw04-loading"] in ((brief.get("result") or {}).get("lessons") or [])
    step("kim accepted it in Conn; Seer briefed it" + (" from the lesson: shut it in an hour to unload it" if cited else ""))
    respond = s.task(case["id"], "respond")
    assert respond["assignee"] == "kim"
    r = case["data"].get("_respond") or {}  # #112: due by MW-04's time to respond, counted from the alarm's case
    assert r.get("within_s") == 90 and pd.Timestamp(respond["due"]) == pd.Timestamp(r["by"]), (r, respond["due"])
    step("The respond step is due by MW-04's time to respond (4 h, 90 s here), from when the case opened")

    # -- 3. a command for the morning ----------------------------------------------------------------------------------
    section("kim asks for a shut-in; the night supervisor leaves it for the day")
    n = len(pager.pages)
    cmd = s.request(
        mw04.entity,
        "well.shut_in",
        "kim",
        "MW-04 loading up: shut in 60 min to build casing pressure",
        s.case(case["id"]),
        minutes=60,
    )
    assert cmd["state"] == "pending", cmd
    pg = until("the approval page", lambda: pager.about(cmd["id"], n), 15)
    assert pg["service"] == "neds_phone", pg
    assert "MW-04" in pg["message"] and mw04.entity not in pg["message"], pg  # by its name (dispatch#120)
    step(f"Helm holds {cmd['id']} for a supervisor; paged {pg['service']}")

    # -- the limit, foretold -------------------------------------------------------------------------------------------
    n = len(pager.pages)
    new = sg.replay(data, raised, at("04:30"))
    assert [(e.asset, e.monitor, e.consequence_of) for e in new] == [("mw-04", "limits:gas_rate", alert.id)], new
    crossed = _naive(new[0].start)
    until(
        "the limit's alarm to join the forecast's case",
        lambda: any(a["id"] == new[0].id and a["joined"] == "grouped" for a in s.case(case["id"])["alerts"]),
    )
    never("a page for the limit", lambda: pager.about(case["id"], n), 3)
    report["hours_of_warning"] = round((crossed - raised).total_seconds() / 3600, 1)
    step(
        f"The rate crossed its limit at {crossed - shift:%H:%M}, {report['hours_of_warning']} h after the alarm: it joined "
        f"the same case and paged nobody"
    )

    # -- 4. the handover -----------------------------------------------------------------------------------------------
    section("06:00 handover: the night shift goes home")
    assert not sg.replay(data, at("04:30"), at("06:00"))
    s.put_on("operator", "lee")
    s.put_on("supervisor", "sue")
    step("lee and sue are on: Dispatch's queues and pages are theirs")
    offer = s.http.get(f"{s.url('conn')}/api/handover", params={"viewer": "kim"}).json()["draft"]
    assert [c["id"] for c in offer["cases"]] == [case["id"]], offer
    assert [t["id"] for t in offer["tasks"]] == [respond["id"]] and [c["id"] for c in offer["commands"]] == [cmd["id"]], offer
    assert offer["next"] == ["lee"], offer
    step("Conn lists what kim leaves in flight (the case, its respond step, the shut-in) and that lee is next")
    n = len(pager.pages)
    said = {
        "summary": "MW-04 is loading up. Shut-in asked for; sue has to approve it.",
        "watch": "Casing pressure once it is shut in",
        "unusual": "ned left the approval for the day crew",
    }
    r = s.act("offer_handover", "", "kim", person="lee", note=said)
    r.raise_for_status()
    ho = r.json()
    pg = until("the page about the handover", lambda: pager.about(ho["id"], n), 15)
    assert pg["service"] == "lees_phone", pg
    still = s.case(case["id"])
    assert still["data"]["assignee"] == "kim", still
    assert next(t for t in still["tasks"] if t["id"] == respond["id"])["assignee"] == "kim"
    assert s.command(cmd["id"])["owner"] == "kim"
    step(f"kim offered it all to lee with a note; paged {pg['service']}. Until lee accepts, it is still kim's")
    seen = s.http.get(f"{s.url('conn')}/api/handover/{ho['id']}").json()["handover"]
    assert seen["note"] == said, seen
    took = s.act("accept_handover", ho["id"], "lee").json()
    assert took["state"] == "accepted" and took["settled_by"] == "lee" and not took["skipped"], took
    until("the shut-in to move", lambda: s.command(cmd["id"])["owner"] == "lee", 15)  # at once, or with the next sweep
    assert s.case(case["id"])["data"]["assignee"] == "lee" and not s.work("kim"), s.work("kim")
    assert [t["id"] for t in s.work("lee") if t["assignee"] == "lee"] == [respond["id"]], s.work("lee")
    now = s.command(cmd["id"])
    assert now["owner"] == "lee" and now["requested_by"] == "kim" and now["state"] == "pending", now
    assert now["audit"][-1]["event"] == "reassigned" and http.get(f"{s.url('helm')}/audit/verify").json()["ok"], now["audit"]
    for who, why in (("kim", "own command"), ("lee", "handed to them")):  # moving it lets neither of them approve it
        r = s.act("approve_command", cmd["id"], who)
        assert r.status_code == 409 and why in r.text, (who, r.text)
    step("lee accepted it in Conn with the note in view: the case, the step and the waiting shut-in are lee's, by name")
    note_kept = until(
        "the note on the case", lambda: any(said["summary"] in str(x["what"]) for x in _timeline(s, case["id"])), 15
    )
    n = len(pager.pages)  # before the escalation, however long Seer takes
    question = "What happened on MW-04 overnight, and what is still open?"
    seer_q = s.act("ask", "", "lee", question=question, entities=[mw04.entity], case_id=case["id"])
    seer_q.raise_for_status()
    ans = seer_q.json()
    on_case = http.get(f"{s.url('seer')}/answers", params={"case_id": case["id"]}).json()
    assert ans["id"] in [a["id"] for a in on_case], on_case
    step(f"lee asked Seer in Conn, and the answer is on the case: '{(ans.get('text') or '').splitlines()[0][:90]}'")
    report |= {"commands_handed_over": len(took["commands"]), "handover_note_kept": note_kept}

    # -- 5. the escalation ---------------------------------------------------------------------------------------------
    section("The respond step runs past its time")
    esc = until(
        "the escalation",
        lambda: next((t for t in s.case(case["id"])["tasks"] if t["id"] == respond["id"] and t["escalated"]), None),
        150,
        1,
    )
    step(
        f"Dispatch escalated it to the '{esc['queue']}' queue ({esc['priority']}); its assignee is now "
        f"{esc['assignee'] or 'nobody'}"
    )
    pg = until("the supervisor's page", lambda: pager.about("Overdue: ", n), 15)
    assert pg["service"] == "sues_phone" and pg["title"] == f"Overdue: {case['title']}", pg  # relay#49, relay#113
    # what they can get is the old page taken away, since the step isn't kim's any more (dispatch#82)
    nights = [p for p in pager.since(n) if p["service"] in ("kims_phone", "neds_phone")]
    assert all(p.get("message") == "clear_notification" for p in nights), pager.since(n)
    step(f"Paged {pg['service']}: '{pg['title']}'; the night shift's phones stayed quiet")
    who = [p for p in ("ned", "sue", "lee") if any(t["id"] == respond["id"] for t in s.work(p))]
    assert who == ["sue"], who
    step("The escalation is in sue's work and not in ned's, who went home at 06:00")
    report["escalation_seen_by"] = who

    # -- 6. the day shift finishes it ----------------------------------------------------------------------------------
    section("sue approves the shut-in; the well unloads")
    s.act("approve_command", cmd["id"], "sue", note="day crew on site; go ahead").raise_for_status()
    done = s.settled(cmd["id"])
    assert done["state"] == "succeeded", done
    step(
        f"sue approved it in Conn; Helm ran {done['action']} on '{done['adapter']}' for {done['requested_by']}, "
        f"and it is {done['owner']}'s to follow"
    )
    assert done["owner"] == "lee", done
    s.act("handoff_task", respond["id"], "sue", person="lee", note="The shut-in is running; see it through").raise_for_status()
    for who in ("sue", "lee"):  # relay#51: a hand-off waits for its receiver, in both people's work
        [row] = [t for t in s.work(who) if t["id"] == respond["id"]]
        assert row["assignee"] is None and row["offer"]["person"] == "lee", row
    s.act("claim_task", respond["id"], "lee").raise_for_status()
    assert [t["assignee"] for t in s.work("lee") if t["id"] == respond["id"]] == ["lee"] and not s.work("sue")
    one = s.http.get(f"{s.url('conn')}/api/handover/{row['offer']['handover_id']}").json()["handover"]
    assert one["state"] == "accepted" and one["settled_by"] == "lee", one  # claiming it accepted the offer
    step("sue handed the respond step back to lee: it was in both their work until lee took it")
    t = at("06:00")
    closed_at = None
    while t < data.index[-1]:
        sg.replay(data, t, t + pd.Timedelta(hours=1))
        t += pd.Timedelta(hours=1)
        e = sg.get(alert.id)
        if closed_at is None and not e.open:
            closed_at = _naive(e.end)
    sg.replay(data, t, None)
    assert closed_at is not None
    c = until("the case to close", lambda: (x := s.case(case["id"]))["state"] != "open" and x, 30)
    step(
        f"MW-04 unloaded: Sigint closed the alert at {closed_at - shift:%H:%M} and Dispatch the case ({c['state']}, "
        f"{c.get('outcome')}), {(closed_at - opened).total_seconds() / 3600:.1f} h after it opened, on the next shift"
    )
    actors = sorted({str(x["by"]) for x in _timeline(s, case["id"]) if x.get("by") in ("kim", "ned", "lee", "sue")})
    step(f"Conn's case page holds both shifts: {', '.join(actors)} on one chain")
    report |= {"case_hours": round((closed_at - opened).total_seconds() / 3600, 1), "actors": actors}
    ended(s)
    measured(s)
    kpis(s)
    print("The shift-change drill works.")
    return 0


def _naive(t: object) -> pd.Timestamp:
    """Sigint's times are UTC; the replayed history is naive, in the machine's time."""
    ts = pd.Timestamp(str(t))
    return ts.tz_convert(None) if ts.tzinfo else ts


def _timeline(s: Stack, case_id: str) -> list[dict[str, object]]:
    v = s.http.get(f"{s.url('conn')}/api/case/{case_id}").json()
    out: list[dict[str, object]] = v.get("timeline", [])
    return out


if __name__ == "__main__":
    sys.exit(main())
