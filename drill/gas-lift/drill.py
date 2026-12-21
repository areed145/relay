"""The gas lift drill: a lift gas compressor trips and every well on its header loses lift, end to end.

    sigint/.venv/bin/python relay/drill/gas-lift/drill.py        # starts the stack, onboards it, runs, stops

It starts the field's stack from nothing (drill/kit), onboards it (every piece's kinds to Relay, the field's ontology
and asset register to Lattice, the lesson about GLC trips to Seer, the assets and alarm records to Sigint), then
replays the field's recorded history (``data/historian.csv.gz``: 24 wells polled every ~15 minutes and a three-unit
compression station) through the real pieces, shifted so that it ends now. Compressor unit B trips for four hours;
the injection header loses pressure, and every well on it loses casing pressure. GL-07 already has a fault of its own
(an unloading valve stuck open since the day before), so one well alarm is real and must not be swept up.

What it checks, in order:

1. Sigint reads the station, its three units and the 24 wells from Lattice, with their historian tags; Lattice also
   knows which station each well takes its lift gas from.
2. Before the trip: GL-07's low casing pressure opens an alarm, a case, a page; the operator accepts it in Conn and
   Seer briefs it.
3. The trip: unit B, the header and 23 more wells alarm. Each alarm is its own case and its own page (the flood).
4. Triage in Conn: the operator accepts the trip and merges the header's and the 23 wells' cases into it, one by
   one. Sigint labels the trip ``true`` and the rest ``consequential``; GL-07's case stays its own.
5. Seer briefs the trip from the field's lessons, on the trip's chain.
6. The operator asks Helm to start unit B; the pager asks the control room to approve; the operator can't approve
   their own command, and the supervisor approves it in Conn. The command runs (on the "log" adapter) on the trip's
   correlation, so Conn's case page shows alert, case, answer and command as one chain.
7. The header recovers: Sigint closes the alerts, Dispatch closes the trip's case, and GL-07's stays open.

It ends with the flood's numbers and the alarm KPIs. Exit 0 when every step passed; lines marked ``!`` are findings.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kit"))
from drillkit import Stack, args, kpis, never, note, section, step, until  # noqa: E402

TRIP_UNIT = "glc-unit-b"
OWN_FAULT = "gl-07"  # the well with a fault of its own (an unloading valve stuck open)


def main(argv: list[str] | None = None) -> int:
    with Stack(HERE, args(__doc__, argv)) as s:
        s.onboard()
        return drill(s)


def drill(s: Stack) -> int:
    assert s.sigint
    sg, http, PAGES, report = s.sigint, s.http, s.pager.pages, s.report
    conn_act, cases, case_for = s.act, s.cases, s.case_for

    # -- 1. the field, from Lattice ----------------------------------------------------------------------------------
    section("Sigint reads the field from Lattice")
    assets = sg.assets
    wells = sorted(k for k in assets if k.startswith("gl-"))
    unit = assets[TRIP_UNIT]
    step(f"{len(assets)} assets: the station, 3 compressor units and {len(wells)} wells, each with its tags")
    step(f"{TRIP_UNIT} is {unit.entity} ({unit.name}); its tags: {', '.join(unit.tags.values())}")
    glc = s.entity("af_element=northfield/GLC")
    fed = s.neighbors(glc, "lift_gas_from")
    step(f"Lattice: {len(fed)} wells take their lift gas from GLC ({glc}); nothing downstream reads that yet")
    report["wells_on_header"] = len(fed)
    lesson_id = s.lessons["glc-trip"]

    # -- the replay ----------------------------------------------------------------------------------------------------
    data, shift = s.history()
    at = {k: pd.Timestamp(v) + shift for k, v in {"trip": "2026-02-10 07:00", "after": "2026-02-10 09:30"}.items()}
    log = sg.log

    def replay(start: pd.Timestamp | None, end: pd.Timestamp | None) -> list[Any]:
        return sg.replay(data, start, end)

    # -- 2. before the trip: GL-07's own fault ------------------------------------------------------------------------
    section("Before the trip: GL-07's unloading valve is stuck open")
    new = replay(None, at["trip"])
    assert [e.asset for e in new] == [OWN_FAULT], [(e.asset, e.monitor) for e in new]
    gl07 = new[0]
    step(f"Sigint opened alert {gl07.id[:12]} on {gl07.asset} {gl07.monitor}")
    gl07_case = case_for(gl07.id)
    step(f"Dispatch opened case {gl07_case['id']} '{gl07_case['title']}' ({gl07_case['priority']}), in triage")
    page = until("GL-07's page", lambda: next((x for x in PAGES if gl07_case["id"] in json.dumps(x)), None))
    step(f"Paged {page['service']}: '{page['title']}'")
    conn_act("accept_case", gl07_case["id"], "jo").raise_for_status()
    until("GL-07's label", lambda: (e := log.get(gl07.id)) is not None and e.label == "true")
    step("jo accepted it in Conn; Sigint labelled the alert true")
    brief = until(
        "Seer's brief on GL-07",
        lambda: next(
            (
                t
                for t in http.get(f"{s.url('dispatch')}/cases/{gl07_case['id']}").json().get("tasks", [])
                if t["step"] == "brief" and t["state"] == "done"
            ),
            None,
        ),
    )
    cited = (brief.get("result") or {}).get("lessons") or []
    step(f"Seer briefed it: {(brief.get('result') or {}).get('answer', '').splitlines()[0]}")
    if cited:
        note("Seer cited the lesson about GLC trips for GL-07's own fault, before any trip: lessons match on words")
    report["gl07_brief_cites_trip_lesson"] = bool(cited)

    # -- 3. the trip ----------------------------------------------------------------------------------------------------
    section("The trip: unit B stops, the header falls, the wells lose lift")
    pages_before = len(PAGES)
    t_flood = time.time()
    new = replay(at["trip"], at["after"])
    opened = sorted(new, key=lambda e: pd.Timestamp(e.start))
    by_asset = {e.asset: e for e in opened}
    assert TRIP_UNIT in by_asset and "glc" in by_asset, sorted(by_asset)
    swept = sorted(k for k in by_asset if k.startswith("gl-"))
    assert OWN_FAULT not in by_asset, "GL-07's alert was already open: it carries on, it doesn't open again"
    first, last = pd.Timestamp(opened[0].start), pd.Timestamp(opened[-1].start)
    step(
        f"Sigint opened {len(opened)} alerts in {(last - first).total_seconds() / 60:.0f} minutes of plant time: "
        f"{TRIP_UNIT}, glc and {len(swept)} wells (GL-07's stays open as it was)"
    )
    per10 = pd.Series(1.0, index=sorted(pd.Timestamp(e.start) for e in opened)).rolling("10min").sum()
    trip_cases = {e.asset: case_for(e.id, 60) for e in opened}
    in_triage = [c for c in cases(triage="pending")]
    step(f"Dispatch opened {len(trip_cases)} cases, all waiting in triage ({len(in_triage)} in the queue)")
    until("a page per case", lambda: len(PAGES) - pages_before >= len(trip_cases), 60)
    flood_pages = PAGES[pages_before:]
    span = flood_pages[-1]["at"] - flood_pages[0]["at"]
    step(f"The pager sent {len(flood_pages)} pages to one phone in {span:.0f} s of wall time")
    report["pages"] = len(flood_pages)
    report |= {
        "alerts": len(opened),
        "cases": len(trip_cases),
        "worst_10min_alarms": int(per10.max()),
        "plant_minutes_first_to_last": round((last - first).total_seconds() / 60),
        "replay_seconds": round(time.time() - t_flood, 1),
    }
    note(
        f"ISA-18.2 calls more than 10 alarms in 10 minutes for one operator a flood: the worst 10 minutes here had "
        f"{int(per10.max())}"
    )

    # -- 4. triage: accept the trip, merge the rest into it -------------------------------------------------------------
    section("Triage in Conn: one cause, many symptoms")
    trip = trip_cases[TRIP_UNIT]
    conn_act("accept_case", trip["id"], "jo").raise_for_status()
    step(f"jo accepted '{trip['title']}' ({trip['priority']})")
    t0 = time.time()
    merged = 0
    for asset, c in trip_cases.items():
        if asset == TRIP_UNIT:
            continue
        conn_act("merge_case", c["id"], "jo", into=trip["id"]).raise_for_status()
        merged += 1
    step(f"jo merged {merged} cases into it, one tap each ({time.time() - t0:.1f} s here; on a phone, minutes)")
    report["merges_by_hand"] = merged
    until(
        "Sigint's consequential labels",
        lambda: all(
            (e := log.get(by_asset[k].id)) is not None and e.label == "consequential" for k in by_asset if k != TRIP_UNIT
        ),
    )
    until("the trip's label", lambda: (e := log.get(by_asset[TRIP_UNIT].id)) is not None and e.label == "true")
    step(f"Sigint labelled the trip true and the {merged} others consequential")
    tc = http.get(f"{s.url('dispatch')}/cases/{trip['id']}").json()
    assert tc["occurrences"] == merged + 1, tc["occurrences"]
    g7 = http.get(f"{s.url('dispatch')}/cases/{gl07_case['id']}").json()
    assert g7["state"] == "open" and g7["triage"] == "accepted"
    step(f"The trip's case counts {tc['occurrences']} occurrences; GL-07's case is still its own ({g7['state']})")

    # -- 5. Seer's brief ------------------------------------------------------------------------------------------------
    section("Seer briefs the trip")
    brief = until(
        "Seer's brief on the trip",
        lambda: next(
            (
                t
                for t in http.get(f"{s.url('dispatch')}/cases/{trip['id']}").json().get("tasks", [])
                if t["step"] == "brief" and t["state"] == "done"
            ),
            None,
        ),
    )
    res = brief.get("result") or {}
    assert lesson_id in (res.get("lessons") or []), res
    step(f"Seer's answer cites the lesson: {res['answer'].splitlines()[-1]}")

    # -- 6. the restart, through Helm -----------------------------------------------------------------------------------
    section("The restart: requested by the operator, approved by the control room")
    respond = until(
        "the respond task",
        lambda: next(
            (t for t in http.get(f"{s.url('dispatch')}/cases/{trip['id']}").json().get("tasks", []) if t["step"] == "respond"),
            None,
        ),
    )
    assert respond.get("assignee") == "jo", respond
    step(f"The respond step is {respond['state']}, for {respond['assignee']}, who accepted the trip")
    pages_before = len(PAGES)
    r = http.post(
        f"{s.url('helm')}/commands",
        json={
            "target": unit.entity,
            "action": "compressor.start",
            "params": {},
            "requested_by": "jo",
            "reason": "unit B tripped on high discharge temperature; cooler fans reset",
            "case_id": trip["id"],
            "correlation": tc["correlation"],
        },
    )
    r.raise_for_status()
    cmd = r.json()
    assert cmd["state"] == "pending", cmd
    step(f"Helm holds {cmd['id']} ({cmd['action']} on {cmd['target']}) for the control room's approval")
    pg = until("the approval page", lambda: next((x for x in PAGES[pages_before:] if cmd["id"] in json.dumps(x)), None))
    step(f"Paged for approval: '{pg['title']}' -> {(pg.get('data') or {}).get('url')}")
    own = conn_act("approve_command", cmd["id"], "jo")
    assert own.status_code >= 400 and "own command" in own.text, own.text
    step(f"jo can't approve their own command: Conn passes on Helm's refusal, as a {own.status_code}")
    conn_act("approve_command", cmd["id"], "sam", note="panel shows high discharge temp, fans reset").raise_for_status()
    done = until(
        "the command to run",
        lambda: (
            (c := http.get(f"{s.url('helm')}/commands/{cmd['id']}").json())
            and c["state"] in ("succeeded", "failed", "blocked")
            and c
        ),
    )
    assert done["state"] == "succeeded", done
    step(f"sam approved it in Conn; Helm ran it on the '{done['adapter']}' adapter: {done['state']}")
    view = until(
        "the trip's chain in Conn",
        lambda: (
            (v := http.get(f"{s.url('conn')}/api/case/{trip['id']}").json())
            and any(m["kind"] == "control.command.succeeded" for m in v.get("timeline", []))
            and any(m["kind"].startswith("agents.") for m in v.get("timeline", []))
            and v
        ),
    )
    kinds = list(dict.fromkeys(m["kind"] for m in view["timeline"]))
    step(f"Conn's case page shows one chain: {', '.join(kinds)}")
    cv = http.get(f"{s.url('conn')}/api/command/{cmd['id']}").json()
    assert cv["command"]["state"] == "succeeded"
    report["chain_kinds"] = kinds

    # -- 7. recovery ----------------------------------------------------------------------------------------------------
    section("The header recovers")

    def trip_case() -> dict[str, Any]:
        out: dict[str, Any] = http.get(f"{s.url('dispatch')}/cases/{trip['id']}").json()
        return out

    waiting: list[str] | None = None  # the merged alerts still open when the trip itself cleared
    t = at["after"]
    while t < data.index[-1]:  # in 15 minute polls, as Sigint would read the historian
        replay(t, t + pd.Timedelta(minutes=15))
        t += pd.Timedelta(minutes=15)
        if waiting is None and log.get(by_asset[TRIP_UNIT].id).open is False:
            waiting = sorted(e.asset for e in log.all() if e.open and e.asset != OWN_FAULT)
            if waiting:  # relay#99: the case holds its merged alerts and waits for the last one
                never("the trip's case to close while its wells are still low", lambda: trip_case()["state"] != "open", 3)
                step(f"Unit B runs again; the trip's case stays open for the {len(waiting)} wells still recovering")
    replay(t, None)
    still = sorted(e.asset for e in log.all() if e.open)
    assert still == [OWN_FAULT], still
    step(f"Sigint closed every alert but GL-07's: open now {still}")
    closed = until("Dispatch to close the trip's case", lambda: (c := trip_case())["state"] != "open" and c)
    alerts = (closed.get("data") or {}).get("_alerts") or {}
    assert closed["state"] == "closed" and len(alerts) == merged + 1 and set(alerts.values()) == {"cleared"}, (
        closed["state"],
        alerts,
    )
    step(
        f"The trip's case is {closed['state']} ({closed.get('outcome')}): it closed when the last of its "
        f"{len(alerts)} alerts cleared"
    )
    report["open_when_trip_case_closed"] = 0
    g7 = http.get(f"{s.url('dispatch')}/cases/{gl07_case['id']}").json()
    assert g7["state"] == "open"
    step("GL-07's case is still open: its valve is still stuck")

    kpis(s)
    print("The cascade drill works.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
