"""The gas lift drill: a lift gas compressor trips and every well on its header loses lift, end to end.

    sigint/.venv/bin/python relay/drill/gas-lift/drill.py        # starts the stack, onboards it, runs, stops

It starts the field's stack from nothing (drill/kit), onboards it (every piece's kinds to Relay, the field's ontology
and asset register to Lattice, the lesson about GLC trips to Seer, the assets and alarm records to Sigint), then
replays the field's recorded history (``data/historian.csv.gz``: 24 wells polled every ~15 minutes and a three-unit
compression station) through the real pieces, shifted so that it ends now. The field's own control system runs beside it,
simulated, and raises alarms of its own, which Relay reads over OPC UA. Compressor unit B trips for four hours;
the injection header loses pressure, and every well on it loses casing pressure. GL-07 already has a fault of its own
(an unloading valve stuck open since the day before), so one well alarm is real and must not be swept up.

What it checks, in order:

1. Sigint reads the station, its three units and the 24 wells from Lattice, with their historian tags; Lattice also
   says which way a failure travels: a unit takes its station down, and the station the wells it lifts.
2. Before the trip: GL-07's low casing pressure opens an alarm, a case, a page; kim, the pumper who has the north route
   that Lattice says GL-07 is on, accepts it in Conn and Seer briefs it, without the lesson about trips, because nothing upstream
   is wrong.
3. The trip, which the control system raises: unit B, the header and 23 more wells alarm. Sigint names the trip in the other
   24, so Dispatch opens one case, sends one page, and lists the 24 on it. GL-07's alarm is older than the trip and keeps its
   own case. Sigint sees unit B stop too, and the control system has alarms at GL-07 and GL-08 too: each is the same alarm
   again, in the case that has it, and rings nobody.
4. The operator accepts the trip in Conn; nobody merges anything. Sigint labels the trip ``true`` and counts the rest
   as consequential. Conn's case page lists the 24 in one block and one line of the timeline.
5. Seer briefs the trip from the field's lessons, on the trip's chain, and Conn shows what it answered.
6. The operator asks Helm to start unit B; the pager asks the control room to approve; the operator can't approve
   their own command, and the supervisor approves it in Conn. The command runs (on the "log" adapter) on the trip's
   correlation, so Conn's case page shows alert, case, answer and command as one chain.
7. The header recovers: Sigint closes the alerts, Dispatch closes the trip's case after the last one, and GL-07's
   stays open.
8. Relay reads the control system's 153 tags over OPC UA, with their unit, quality and time.
   GL-20's radio fails and sends what it had stored when it is back; the link to the whole control system drops and catches up,
   each value once and at its own time. Nothing asked the control system to change anything.
9. GL-14 is in workover and loses pressure with two others: they ring, and its alarm is held back until the workover ends.
   The three have one priority, and Conn lists the well that makes the most first.
10. The field lists the header's alarm as one that takes two people to turn off. jo asks, and it stays on until sam agrees. Then
   it says who did it, why and until when, in Conn, and comes back by itself. Shelving it in Dispatch goes the same way.
11. A well is added to the south route in the register: its first alarm rings lee, and nobody touched Dispatch. Then
   Lattice stops: an alarm at a well on the north route rings jo, who is always there.
12. jo asks for the header's alarm to be off once more: it rings the control room, and when sam ends it sooner, jo is told.

It ends with the flood's numbers and the alarm KPIs. Exit 0 when every step passed; lines marked ``!`` are findings.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "kit"), str(HERE)]
import af_register  # noqa: E402
from drillkit import Stack, args, ended, kpis, measured, never, section, step, until  # noqa: E402

from relay.bridges.influxdb import HistorianRoute  # noqa: E402

TRIP_UNIT = "glc-b"
OWN_FAULT = "gl-07"  # the well with a fault of its own (an unloading valve stuck open)
BOTH = "GL-08"  # a well on the header at which the control system has an alarm too
TRIP_TAG = "GLC.unit_B_trip"


def main(argv: list[str] | None = None) -> int:
    with Stack(HERE, args(__doc__, argv)) as s:
        s.onboard()
        s.control_system()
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
    step(f"Lattice: {len(fed)} wells take their lift gas from GLC ({glc})")
    report["wells_on_header"] = len(fed)
    has = {i["name"]: i for i in s.lattice("interfaces")["interfaces"]}
    lifted = has["gas_lifted"]
    assert lifted["entities"] == len(wells) and has["startable"]["entities"] == 3, has
    assert not lifted["missing"] and not has["startable"]["missing"], has
    gl03 = s.lattice(f"entities/{s.entity('af_element=northfield/GL-03')}")
    casing = gl03["signals"]["gas_lifted"]["casing_pressure"]
    assert [t["name"] for t in casing] == ["northfield/GL-03.casing_p"], casing
    step(f"Lattice: {lifted['entities']} wells are gas lifted, each with its casing pressure, tubing pressure and injection rate")
    lesson_id = s.lessons["glc-trip"]

    # -- the replay ----------------------------------------------------------------------------------------------------
    data, shift = s.history()
    at = {k: pd.Timestamp(v) + shift for k, v in {"trip": "2026-02-10 07:00", "after": "2026-02-10 09:30"}.items()}
    log = sg.log

    known = pd.read_csv(s.dir / "register" / "attributes.csv")
    alarm_tags = sorted(known[known["measurement"] == "alarm"]["tag"])

    def alarms_say(*rows: tuple[str, bool, pd.Timestamp]) -> None:
        """The control system raises or clears its own alarms, and Relay carries them."""
        s.tags_say(*({"tag": t, "value": on, "at": when.tz_localize("UTC").isoformat()} for t, on, when in rows))
        want = {(t, on) for t, on, _ in rows}
        until("Relay to carry the control system's alarms", lambda: want <= {(t, on) for t, on, _ in alarms_carried()}, 60)

    def alarms_carried() -> list[tuple[str, bool, pd.Timestamp]]:
        """What Relay carried of the control system's alarms, each at the time it changed there."""
        q = {"subject": "scada.northfield.tag.changed", "limit": 1000}
        rows = [m["data"] for m in http.get(f"{s.url('relay')}/api/messages", params=q).json()]
        said = {(d["tag"], d["value"], d["changed"]) for d in rows if d["tag"] in alarm_tags and d["value"] is not None}
        return [(t, on, pd.Timestamp(when).tz_convert("UTC").tz_localize(None)) for t, on, when in said]

    def replay(start: pd.Timestamp | None, end: pd.Timestamp | None) -> list[Any]:
        """The recorded readings, and the control system's alarms as Relay's historian bridge would have written them."""
        route = HistorianRoute("scada.*.tag.changed", value="value")
        told = pd.DataFrame([(t, route.number(on), when) for t, on, when in alarms_carried()], columns=["tag", "value", "time"])
        wide = told.pivot_table(index="time", columns="tag", values="value", aggfunc="last")
        return sg.replay(data.join(wide, how="outer"), start, end)

    alarm_records = yaml.safe_load((HERE / "sigint" / "alarms.yaml").read_text())["records"]
    wells = next(r for r in alarm_records if r["id"] == "well-lift-low")

    def makes(well: str) -> float:
        """What a well makes, by its asset id, as its alarm record says."""
        return float(wells["loss"]["each"].get(well, wells["loss"]["value"]))

    alarms_say(*((t, False, data.index[0]) for t in alarm_tags))
    step(f"Relay reads {len(alarm_tags)} alarms of the field's own control system, all off, and writes nothing there")

    # -- 2. before the trip: GL-07's own fault ------------------------------------------------------------------------
    section("Before the trip: GL-07's unloading valve is stuck open")
    s.pager.down.add("/ntfy")  # relay#36: the field's pager is down as the first alarm comes
    new = replay(None, at["trip"])
    assert [e.asset for e in new] == [OWN_FAULT], [(e.asset, e.monitor) for e in new]
    gl07 = new[0]
    step(f"Sigint opened alert {gl07.id[:12]} on {gl07.asset} {gl07.monitor}")
    gl07_case = case_for(gl07.id)
    step(f"Dispatch opened case {gl07_case['id']} '{gl07_case['title']}' ({gl07_case['priority']}), in triage")
    page = until("GL-07's page", lambda: next((x for x in PAGES if gl07_case["id"] in json.dumps(x)), None))
    assert page["service"] == "kim@field.example" and page["title"] == gl07_case["title"], page
    step(f"The field's ntfy was down, so the page went by email to {page['service']}: '{page['title']}'")
    s.pager.down.clear()
    phone = until(
        "the phone's page once ntfy is back", lambda: next((x for x in PAGES if x["service"] == "north_pumper"), None), 60
    )
    assert gl07_case["id"] in phone["data"]["url"] and not phone["quiet"], phone
    step(f"ntfy came back, and the same page rang {phone['service']}")
    area = s.case(gl07_case["id"])["area"]
    assert area["role"] == "north-pumper" and area["name"] == "northfield/NORTH", area
    astray = [p for p in PAGES if gl07_case["id"] in json.dumps(p) and p["service"] in ("field_operator", "jo@field.example")]
    assert not astray, astray
    step(f"It rang kim and not jo, who is on call: Lattice says GL-07 is on {area['name']}")
    conn_act("accept_case", gl07_case["id"], "kim").raise_for_status()
    until("GL-07's label", lambda: (e := log.get(gl07.id)) is not None and e.label == "true")
    step("kim accepted it in Conn; Sigint labelled the alert true")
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
    assert not cited, f"relay#104: nothing upstream of GL-07 is wrong, so the lesson about trips doesn't apply: {cited}"
    step("It cites no lesson: the one about GLC trips waits for a trip")
    report["gl07_brief_cites_trip_lesson"] = False

    # -- 3. the trip ----------------------------------------------------------------------------------------------------
    section("The trip: unit B stops, the header falls, the wells lose lift")
    pages_before = len(PAGES)

    def rang() -> list[dict[str, Any]]:
        """What rang since, apart from kim's own step on GL-07, which opened as Seer finished and may still be on its way."""
        return [p for p in s.pager.rings(pages_before) if gl07_case["id"] not in json.dumps(p)]

    speed, casing = data["GLC.unit_B_speed"].dropna(), data[f"{BOTH}.casing_p"].dropna()
    stopped = speed[(speed.index >= at["trip"]) & (speed < 300)].index
    low_at = casing[(casing.index >= at["trip"]) & (casing < 920)].index
    alarms_say((TRIP_TAG, True, stopped[0]), (f"{BOTH}.casing_low", True, low_at[0]), ("GL-07.casing_low", True, low_at[0]))
    step(f"The control system raised unit B's trip, and later low casing at {BOTH} and GL-07; Relay carried all three")
    t_flood = time.time()
    new = replay(at["trip"], at["after"])
    again = {(e.asset, e.monitor): e for e in new if e.same_as}  # one alarm, seen a second way
    opened = sorted((e for e in new if not e.same_as), key=lambda e: pd.Timestamp(e.start))
    by_asset = {e.asset: e for e in opened}
    assert len(by_asset) == len(opened), [(e.asset, e.monitor) for e in opened]
    assert TRIP_UNIT in by_asset and "glc" in by_asset, sorted(by_asset)
    swept = sorted(k for k in by_asset if k.startswith("gl-"))
    assert OWN_FAULT not in by_asset, "GL-07's alert was already open: it carries on, it doesn't open again"
    first, last = pd.Timestamp(opened[0].start), pd.Timestamp(opened[-1].start)
    step(
        f"Sigint opened {len(opened)} alerts in {(last - first).total_seconds() / 60:.0f} minutes of plant time: "
        f"{TRIP_UNIT}, glc and {len(swept)} wells (GL-07's stays open as it was)"
    )
    per10 = pd.Series(1.0, index=sorted(pd.Timestamp(e.start) for e in opened)).rolling("10min").sum()
    trip_alert = by_asset[TRIP_UNIT]
    # This run judges a limit that holds first; Sigint's service judges it last, so there the speed may open the case and the trip
    # join it. Either way it is one case, which the tests of Sigint and Dispatch check in both orders.
    assert trip_alert.monitor == "limits:trip", trip_alert.monitor
    step("The trip's alert is the control system's own alarm")
    knock_on = {k: e for k, e in by_asset.items() if k != TRIP_UNIT}
    assert len(knock_on) == 24, sorted(knock_on)
    assert trip_alert.consequence_of is None, trip_alert.consequence_of
    astray = {k: e.consequence_of for k, e in knock_on.items() if e.consequence_of != trip_alert.id}
    assert not astray, f"relay#98: alerts that don't name the trip: {astray}"
    assert log.get(gl07.id).consequence_of is None, "GL-07's fault is older than the trip"
    step(f"The other {len(knock_on)} name the trip in consequence_of; GL-07's doesn't")
    twice = {a: next(e for (x, _), e in again.items() if x == a) for a in (TRIP_UNIT, BOTH.lower(), OWN_FAULT)}
    assert len(again) == 3, sorted(again)
    assert [e.same_as for e in twice.values()] == [trip_alert.id, by_asset[BOTH.lower()].id, gl07.id]
    assert twice[OWN_FAULT].consequence_of == gl07.id, "GL-07's fault isn't the trip's, whoever sees it"
    step(f"Unit B, {BOTH} and GL-07 were seen by both systems: the second alert of each says it is the same alarm")
    trip = case_for(trip_alert.id, 60)

    def trip_case() -> dict[str, Any]:
        return s.case(trip["id"])

    held = until("the knock-ons to join the trip's case", lambda: (c := trip_case()) and len(c["alerts"]) == 27 and c, 60)
    assert {a["id"] for a in held["alerts"] if a["joined"] == "grouped"} == {e.id for e in knock_on.values()}
    assert {a["id"] for a in held["alerts"] if a["joined"] == "same"} == {twice[TRIP_UNIT].id, twice[BOTH.lower()].id}
    own = until("GL-07's second alert to join its case", lambda: (c := s.case(gl07_case["id"])) and len(c["alerts"]) == 2 and c)
    assert [(a["id"], a["joined"]) for a in own["alerts"]] == [(gl07.id, "opened"), (twice[OWN_FAULT].id, "same")]
    new_cases = [c for c in cases() if c["id"] != gl07_case["id"]]
    assert [c["id"] for c in new_cases] == [trip["id"]], [c["title"] for c in new_cases]
    step(
        f"Dispatch opened one case, '{trip['title']}', and the other {len(knock_on)} alarms joined it, "
        "with what was seen twice; GL-07's second alert is in GL-07's own case"
    )
    want = sum(makes(w) for w in swept)
    assert held["loss"] == {"value": want, "unit": "bbl/d"}, held["loss"]
    assert s.case(gl07_case["id"])["loss"]["value"] == makes(OWN_FAULT)  # its own case counts it, once for both alerts
    step(f"The trip's case is losing {want:,.0f} bbl/d, the sum of its {len(swept)} wells; GL-07's counts its own")
    report["trip_loses_bbl_d"] = want
    reached = [x["name"] for x in held["impact"]]
    fed_names = {e["name"] for e in fed}
    assert fed_names <= set(reached), reached
    step(f"It says what the trip affects, from Lattice: {reached[0]} and {len(fed_names)} wells")
    until("the trip's page", rang, 30)
    update = until("the trip's page to count its knock-ons", lambda: s.pager.about("24 knock-on alarms", pages_before), 30)
    never("a second page for one trip", lambda: len(rang()) > 1, 5)
    flood_pages = rang()
    assert trip["id"] in json.dumps(flood_pages[0]) and flood_pages[0]["service"] == "field_operator", flood_pages[0]
    assert update["data"]["tag"] == flood_pages[0]["data"]["tag"], update  # it replaces the page, without a sound
    assert held["area"].get("why") == "it is in no area", held["area"]
    step(f"One page rang {flood_pages[0]['service']}: '{flood_pages[0]['title']}'; it now says '{update['message']}'")
    report["pages"] = len(flood_pages)
    report |= {
        "alerts": len(opened),
        "seen_by_both_systems": len(again),
        "cases": len(new_cases),
        "worst_10min_alarms": int(per10.max()),
        "plant_minutes_first_to_last": round((last - first).total_seconds() / 60),
        "replay_seconds": round(time.time() - t_flood, 1),
    }
    step(
        f"ISA-18.2 calls more than 10 alarms in 10 minutes a flood: the worst 10 minutes here had {int(per10.max())}, "
        f"and the operator got one"
    )

    # -- 4. triage: accept the trip, and nothing else -------------------------------------------------------------------
    section("Triage in Conn: one cause, one case")
    conn_act("accept_case", trip["id"], "jo").raise_for_status()
    step(f"jo accepted '{trip['title']}' ({trip['priority']})")
    until("the trip's label", lambda: (e := log.get(trip_alert.id)) is not None and e.label == "true")
    records = sg.kpis()["records"]
    consequential = sum(rec["consequential"] for rec in records)
    assert consequential == len(knock_on), {rec["record"]: rec["consequential"] for rec in records if rec["events"]}
    step(f"Sigint labelled the trip true and counts the {consequential} others as consequential; nobody merged a case")
    report["merges_by_hand"] = 0
    tc = trip_case()
    assert tc["occurrences"] == len(knock_on) + 3, tc["occurrences"]
    g7 = http.get(f"{s.url('dispatch')}/cases/{gl07_case['id']}").json()
    assert g7["state"] == "open" and g7["triage"] == "accepted" and len(g7["alerts"]) == 2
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
    assert res["lessons"][0] == lesson_id, res["lessons"]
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
    late = pd.Timestamp(respond["due"]) - pd.Timestamp(trip["opened"])
    assert late == pd.Timedelta("15min"), f"the trip's record gives 15 min to respond, and the step is due after {late}"
    step("It is due when the trip's own time to respond is over, 15 min after the case opened")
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
            "checked": ["clear", "cause"],
        },
    )
    r.raise_for_status()
    cmd = r.json()
    assert cmd["state"] == "pending", cmd
    step(f"Helm holds {cmd['id']} ({cmd['action']} on {cmd['target']}) for the control room's approval")
    pg = until("the approval page", lambda: next((x for x in PAGES[pages_before:] if cmd["id"] in json.dumps(x)), None))
    assert "GLC-B" in pg["message"] and unit.entity not in pg["message"], pg  # what to start, by its name (dispatch#120)
    both = {"control_room", "control_room_teams"}
    until(
        "it on the phone and in Teams", lambda: {x["service"] for x in PAGES[pages_before:] if cmd["id"] in json.dumps(x)} == both
    )
    step(f"Paged the control room, on its phone and in Teams: '{pg['title']}', '{pg['message']}' -> {pg['data']['url']}")
    assert cmd["restart"]["because"] and {c["id"] for c in cmd["restart"]["checks"]} == {"clear", "cause"}, cmd
    step(f"It is a restart, as {cmd['restart']['because']}: whoever says yes says what they checked")
    own = conn_act("approve_command", cmd["id"], "jo", checked=["clear", "cause"])
    assert own.status_code >= 400 and "own command" in own.text, own.text
    step(f"jo can't approve their own command: Conn passes on Helm's refusal, as a {own.status_code}")
    yes = {"note": "panel shows high discharge temp, fans reset", "checked": ["clear", "cause"]}
    unchecked = conn_act("approve_command", cmd["id"], "sam", note="go ahead")
    assert unchecked.status_code >= 400 and "clear of it" in unchecked.text, unchecked.text
    step("sam's yes counts for nothing until they say that everybody is clear of it and that the cause is known")
    hold = conn_act("hold", unit.entity, "jo", on="thing", for_work=True, reason="resetting the cooler fans")
    hold.raise_for_status()
    worked_on = conn_act("approve_command", cmd["id"], "sam", **yes)
    assert worked_on.status_code >= 400 and s.command(cmd["id"])["state"] == "pending", worked_on.text
    taken = conn_act("lift_hold", hold.json()["id"], "sam", reason="I see nobody there", override=True)
    assert taken.status_code < 400 and taken.json()["override_asked"]["by"] == "sam", taken.text
    assert conn_act("approve_command", cmd["id"], "sam", **yes).status_code >= 400
    told = until("jo told of it", lambda: next((x for x in PAGES[pages_before:] if "take your hold off" in x["title"]), None))
    step(f"jo is at work on it, so it can't start, and sam alone can't take jo's hold off. jo is told: '{told['title']}'")
    conn_act("lift_hold", hold.json()["id"], "jo", reason="done, and out of there").raise_for_status()
    conn_act("approve_command", cmd["id"], "sam", **yes).raise_for_status()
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
    listed = [a for a in view["case"]["alerts"] if a["joined"] == "grouped"]
    assert len(listed) == len(knock_on) and all(a["title"] for a in listed), listed
    joins = [m for m in view["timeline"] if m["kind"] == "work.case.repeated"]
    assert len(joins) <= 2 and all(m["what"] for m in joins), joins  # relay#103: it was 24 blank lines
    said = next(m["what"] for m in view["timeline"] if m["kind"] == "agents.answer.given")
    assert said == next(line.strip() for line in res["answer"].splitlines() if line.strip()), said
    step(f"It lists the {len(listed)} alarms the trip set off, in {len(joins)} timeline line(s), and Seer's answer: {said}")

    # -- 7. recovery ----------------------------------------------------------------------------------------------------
    section("The header recovers")
    runs = speed[(speed.index > stopped[-1])].index[0]
    alarms_say((TRIP_TAG, False, runs), (f"{BOTH}.casing_low", False, casing[casing.index > low_at[-1]].index[0]))
    waiting: list[str] | None = None  # the knock-ons still open when the trip itself cleared
    t = at["after"]
    while t < data.index[-1]:  # in 15 minute polls, as Sigint would read the historian
        replay(t, t + pd.Timedelta(minutes=15))
        t += pd.Timedelta(minutes=15)
        if waiting is None and not any(log.get(e.id).open for e in (trip_alert, twice[TRIP_UNIT])):
            waiting = sorted({e.asset for e in log.all() if e.open and e.asset != OWN_FAULT})
            if waiting:  # relay#99: the case holds its knock-ons and waits for the last one
                never("the trip's case to close while its wells are still low", lambda: trip_case()["state"] != "open", 3)
                step(f"Unit B runs again; the trip's case stays open for the {len(waiting)} wells still recovering")
    replay(t, None)
    still = sorted({e.asset for e in log.all() if e.open})
    assert still == [OWN_FAULT], still
    step(f"Sigint closed every alert but GL-07's: open now {still}")
    closed = until("Dispatch to close the trip's case", lambda: (c := trip_case())["state"] != "open" and c)
    alerts = (closed.get("data") or {}).get("_alerts") or {}
    assert closed["state"] == "closed" and len(alerts) == len(knock_on) + 3 and set(alerts.values()) == {"cleared"}, (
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

    # -- 8. the control system -------------------------------------------------------------------------------------------
    section("Relay reads the field's control system")
    now = pd.Timestamp.now(tz="UTC").floor("ms")
    readings = {t: float(v) for t, v in data.ffill().iloc[-1].items() if t in set(known["tag"])}  # not the facility's rates
    s.tags_say(*({"tag": t, "value": v, "at": (now - pd.Timedelta("5min")).isoformat()} for t, v in readings.items()))

    def tags() -> dict[str, dict[str, Any]]:
        """The last value of each tag on Relay."""
        rows = http.get(f"{s.url('relay')}/api/state").json()
        return {c["ref"]: c | {"entity": e["entity"]} for e in rows for c in e["components"].values() if c["source"] == "scada"}

    def said(tag: str) -> list[tuple[Any, pd.Timestamp]]:
        """What Relay carried of a tag: each value and its time, in the order they went out."""
        q = {"subject": "scada.northfield.tag.changed", "limit": 1000}
        rows = [m for m in http.get(f"{s.url('relay')}/api/messages", params=q).json() if m["data"]["tag"] == tag]
        return [(m["data"]["value"], pd.Timestamp(m["time"])) for m in sorted(rows, key=lambda m: m["id"])]

    def reads(tag: str, **want: Any) -> dict[str, Any] | None:
        has = tags().get(tag) or {}
        return has if all(has.get(k) == v for k, v in want.items()) else None

    readings |= {t: t == "GL-07.casing_low" for t in alarm_tags}  # as the control system left them
    until("every tag's last value", lambda: {t: c["value"] for t, c in tags().items()} == readings, 60)
    has = tags()
    assert all(c["quality"] == "good" and c["attributes"]["status"] == "Good" for c in has.values()), has
    casing = has["GL-20.casing_p"]
    assert casing["entity"] == s.entity("scada_tag=GL-20.casing_p"), casing
    assert casing["attributes"]["unit_of_measurement"] == "psi", casing
    step(f"{len(has)} last values, each about its Lattice entity. GL-20's casing: {casing['value']:.0f} psi, {casing['quality']}")

    def back(minutes: float) -> str:
        return (now - pd.Timedelta(minutes=minutes)).isoformat()

    well, stored = "GL-20.casing_p", [(1001.0, 3.0), (1002.0, 2.0)]
    s.tags_say({"tag": well, "value": None, "status": "BadNoCommunication", "at": back(4)})
    until("GL-20 to read as bad", lambda: reads(well, quality="bad", value=None))
    s.tags_say({"tag": well, "value": 1003.0, "at": back(1)})
    s.tags_say(*({"tag": well, "value": v, "at": back(m), "live": False} for v, m in stored))
    until("what GL-20's radio had stored", lambda: {v for v, _ in stored} <= {v for v, _ in said(well)})
    assert set(said(well)) >= {(v, pd.Timestamp(back(m))) for v, m in stored}, said(well)
    assert reads(well, quality="good", value=1003.0), tags()[well]
    step("GL-20's radio failed: no number, and quality bad. It came back with 2 stored values, which went out at their own times")

    def source() -> str:
        rows = http.get(f"{s.url('relay')}/api/sources").json()
        return str(next(x["status"] for x in rows if x["source"] == "scada"))

    assert s.radio
    s.radio.down()
    until("the control system to read as offline", lambda: source() == "offline")
    until("its values to be uncertain", lambda: reads("GLC.header_p", quality="uncertain"))
    header = [(1190.0 + i, (pd.Timestamp.now(tz="UTC") + pd.Timedelta(seconds=i - 20)).floor("ms")) for i in range(20)]
    s.tags_say(*({"tag": "GLC.header_p", "value": v, "at": t.isoformat()} for v, t in header))
    s.radio.up()
    until("the control system to be back", lambda: source() == "online", 60)
    sent = {t for _, t in header}
    got = [row for row in said("GLC.header_p") if row[1] in sent]
    assert got == header, got
    until("the header's last value", lambda: reads("GLC.header_p", quality="good", value=header[-1][0]))
    step(f"The link dropped: its values read as uncertain. All {len(header)} header pressures came once it was back, in order")
    asked = http.get(f"{s.url('scada_control')}/asked").json()
    assert asked["asked"]["HistoryRead"] and not asked["writes"], asked
    step(f"Of {sum(asked['asked'].values())} requests to the control system, none was to change anything")
    report["control_system"] = {"tags": len(has), "caught_up": len(header), "late": len(stored), "writes": 0}

    # -- 9. a well with a mode of its own -------------------------------------------------------------------------------
    def low(*wells: str) -> dict[str, Any]:
        """The events of wells whose casing pressure is low from here on."""
        at = pd.date_range(data.index[-1], periods=50, freq="1min") + pd.Timedelta("1min")
        found = sg.replay(pd.DataFrame({f"{w}.casing_p": 700.0 for w in wells}, index=at), None, None)
        return {e.asset.upper(): e for e in found}

    def well_mode(well: str, mode: str, at: pd.Timestamp | None = None) -> None:
        """What the field's control system says when someone changes a well's mode, and Sigint hears of it."""
        eid = s.entity(f"af_element=northfield/{well}")
        said: dict[str, Any] = {"kind": "scada.tag.changed", "data": {"tag": f"{well}.mode", "value": mode}, "entities": [eid]}
        if at is not None:
            said["time"] = at.isoformat()
        http.post(f"{s.url('relay')}/api/publish", json=said).raise_for_status()
        until(f"{well} in {mode}", lambda: (sg.runner.modes.thing(eid) or {}).get("mode") == mode)

    section("One well in workover")
    since = data.index[-1].tz_localize("UTC") - pd.Timedelta("1h")
    well_mode("GL-14", "workover", since)
    well_mode("GL-15", "producing", since)
    n = len(PAGES)
    events = low("GL-14", "GL-15", "GL-16")
    until("the pages of the two wells that produce", lambda: len(s.pager.rings(n)) == 2)
    held = events["GL-14"].suppressed
    assert held and (held["mode"], held["of"]) == ("workover", "GL-14"), held
    assert not events["GL-15"].held and not events["GL-16"].held  # nothing says what GL-16 is doing
    never("a page for the well in workover", lambda: len(s.pager.rings(n)) > 2 or s.pager.about("GL-14", n), 5)
    assert http.get(f"{s.url('relay')}/api/messages", params={"subject": "relay.*.mode.changed"}).json() == []  # not the site's
    step("GL-14, GL-15 and GL-16 lost pressure: GL-15 and GL-16 rang, and GL-14's alarm waits for its workover")
    well_mode("GL-14", "producing")
    until("GL-14's page", lambda: s.pager.about("GL-14", n))
    step("The workover ended with the pressure still low, and then GL-14 rang too")
    report["held_by_a_wells_mode"] = 1

    def by_cost() -> list[tuple[str, float]]:
        """The open cases of normal priority in Conn, in its order, with what each is losing."""
        rows = http.get(f"{s.url('conn')}/api/panels/cases").json()["rows"]
        return [(c["title"], c["loss"]["value"]) for c in rows if c["priority"] == "normal" and c.get("loss")]

    listed = until("Conn to list the three wells", lambda: len(got := by_cost()) >= 3 and got)
    lost = [x for _, x in listed]
    assert lost == sorted(lost, reverse=True) and listed[0] == ("GL-16 casing pressure is low", 310.0), listed
    assert listed[-1] == ("GL-14 casing pressure is low", 45.0), listed  # the newest of them
    step("Conn lists them by what they lose: " + ", ".join(f"{t.split()[0]} {x:.0f} bbl/d" for t, x in listed))

    two_people(s)

    # -- 11. whose route it is on ----------------------------------------------------------------------------------------
    section("A well added to a route, and Lattice down")
    drill_well(s, "GL-25", route="SOUTH")
    assert "gl-25" in {a["asset"] for a in sg.sync() if a["result"] == "added"}
    step("GL-25 was drilled: the register puts it on the south route, and nothing was sent to Dispatch")

    def goes_low(well: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """The case and the page of a well whose casing pressure is low from here on."""
        n = len(PAGES)
        case = case_for(low(well)[well].id)
        rung = until(f"{well}'s page", lambda: next((p for p in s.pager.rings(n) if case["id"] in json.dumps(p)), None))
        return s.case(case["id"]), rung

    case, page = goes_low("GL-25")
    assert page["service"] == "south_pumper" and case["area"]["role"] == "south-pumper", (page, case["area"])
    step(f"Its first alarm rang {page['service']}: '{page['title']}'")
    lattice_again = s.kill("lattice")
    case, page = goes_low("GL-03")
    assert page["service"] == "field_operator" and case["area"].get("why") == "Lattice didn't say where it is", page
    step(f"Lattice stopped, so GL-03's alarm rang {page['service']}, who is always there; its case says: {case['area']['why']}")
    report["areas"] = {"route_page": "south_pumper", "lattice_down_page": page["service"]}

    ended(s)
    measured(s)
    kpis(s)
    lattice_again()
    two_people_told(s)
    print("The cascade drill works.")
    return 0


def two_people(s: Stack) -> None:
    """relay#748: the header's alarm is on the field's list, so one person can't silence it, whichever way they try."""
    section("An important alarm takes two people to turn off")
    alarms = f"{s.url('sigint')}/ops/site-alarms"
    mine = next(a for a in s.http.get(alarms).raise_for_status().json() if a["second_person"])
    assert mine["id"] == "glc:limits:header_p" and mine["on"], mine

    def header() -> dict[str, Any]:
        return next(a for a in s.http.get(alarms).json() if a["id"] == mine["id"])

    def soon(seconds: float) -> str:
        return (pd.Timestamp.now(tz="UTC") + pd.Timedelta(seconds=seconds)).isoformat()

    def waiting() -> list[dict[str, Any]]:
        got = s.http.get(f"{s.url('conn')}/api/second-person").raise_for_status().json()
        assert not got["errors"], got
        return list(got["waiting"])

    def agreed(by: str, w: dict[str, Any]) -> bool:
        return s.act("agree_change", w["id"], by, owner=w["owner"]).status_code < 400

    def refused(by: str, w: dict[str, Any], why: str) -> bool:
        r = s.act("agree_change", w["id"], by, owner=w["owner"])
        assert r.status_code >= 400 and why in r.text, r.text
        return True

    off = {"on": False}
    assert s.act("change_alarm", mine["id"], "jo", version=mine["version"], change=off).status_code >= 400, "it takes a why"
    direct = s.http.put(f"{alarms}/{mine['id']}", params={"version": mine["version"], "by": "jo"}, json=off | {"why": "Gauge"})
    assert direct.status_code == 202 and direct.json()["asked"], direct.text  # around Conn, on Sigint's own API
    change = off | {"why": "The gauge is being changed", "until": soon(14)}
    s.act("change_alarm", mine["id"], "jo", version=mine["version"], change=change).raise_for_status()
    [w] = waiting()
    assert w["by"] == "jo" and w["owner"] == "sigint" and header()["on"], (w, header())
    assert refused("jo", w, "already") and refused("agent:seer", w, "only") and header()["on"]
    step(f"jo asked: '{w['title']}'. It is still on, and neither jo nor an agent can agree")
    assert agreed("sam", w)
    tag = header()["weakened"]
    assert not header()["on"] and (tag["by"], tag["agreed_by"], tag["why"]) == ("jo", ["sam"], change["why"]), header()
    shown = s.http.get(f"{s.url('conn')}/api/second-person", params={"entity": mine["entity"]}).json()["weakened"]
    assert [x["weakened"] for x in shown] == [tag], shown
    step("sam agreed in Conn, and it is off. It says so at the header: by jo, agreed by sam, why and until when")
    until("the alarm to come back", lambda: header()["on"] and not header()["weakened"], 30)
    step("At its end it came back by itself")

    shelf = f"{s.url('dispatch')}/shelved"
    s.act("shelve_alarm", "header-low", "jo", until=soon(10), reason="The gauge is being changed").raise_for_status()
    [w] = waiting()
    assert w["owner"] == "dispatch" and not s.http.get(shelf).json() and refused("jo", w, "already"), w
    assert agreed("sam", w)
    [kept] = s.http.get(shelf).json()
    assert kept["by"] == "jo" and kept["agreed_by"] == ["sam"], kept
    until("it to ring again", lambda: not s.http.get(shelf).json(), 30)
    step("Shelving it in Dispatch waited for sam too, and ended by itself")


def two_people_told(s: Stack) -> None:
    """Who is paged about it. Last, since Sigint's own service says so on Relay, and it takes the place of the drill's runner."""
    section("Who hears that an alarm waits, or is back on")
    url = f"{s.url('sigint')}/ops/site-alarms"
    times = pd.date_range(end=pd.Timestamp.now("UTC").floor("min"), periods=60, freq="1min")
    key = "glc:limits:header_p"

    def header() -> dict[str, Any]:
        return next(a for a in s.http.get(url).raise_for_status().json() if a["id"] == key)

    s.sigint_watches(pd.DataFrame({"GLC.header_p": 1180.0}, index=times))
    n = len(s.pager.pages)
    until_ = (pd.Timestamp.now(tz="UTC") + pd.Timedelta(hours=1)).isoformat()
    change = {"on": False, "why": "The gauge is being changed again", "until": until_}

    def asked() -> bool:  # its first look at the alarm also writes down that the last change is over, which is a version more
        return s.act("change_alarm", key, "jo", version=header()["version"], change=change).status_code < 300

    until("jo's change to be taken", asked, 15)
    page = until("the control room's page", lambda: s.pager.about("wants to turn off or loosen", n, "control_room"), 20)
    step(f"jo asked, and it rang the control room, who can agree: '{page['title']}'")
    [w] = s.http.get(f"{s.url('conn')}/api/second-person").json()["waiting"]
    s.act("agree_change", w["id"], "sam", owner=w["owner"]).raise_for_status()
    off = header()
    assert not off["on"]
    r = s.act("restore_alarm", key, "sam", version=off["version"])
    assert r.status_code >= 400 and not header()["on"], "it is jo's to end"
    s.act("restore_alarm", key, "sam", version=off["version"], override=True, why="The gauge is back").raise_for_status()
    page = until("jo's page", lambda: s.pager.about("that you had off", n, "field_operator"), 20)
    assert header()["on"]
    step(f"sam ended it sooner, which takes a reason, and jo was told: '{page['title']}'")


def drill_well(s: Stack, well: str, route: str) -> None:
    """Add a well like GL-24 to the register on ``route``, as the field would."""
    elements, attributes = af_register.read_dir(HERE / "register")
    elements.append(next(e for e in elements if e["element"] == "GL-24") | {"element": well, "route": route})
    like = [a for a in attributes if a["element"] == "GL-24"]
    attributes += [a | {"element": well, "tag": a["tag"].replace("GL-24", well)} for a in like]
    af_register.send(s.url("lattice"), s.ns, af_register.records(s.site, elements, attributes))


if __name__ == "__main__":
    sys.exit(main())
