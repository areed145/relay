"""The field drill: a lift gas compressor trips and every well on its header loses lift, end to end.

    stack/field/run-local.sh                                     # the field stack: NATS, Lattice, Relay, Dispatch,
                                                                 # Helm, Seer and Conn on the home ports + 100
    ../sigint/.venv/bin/python stack/field/drill.py              # Sigint runs here, with relay-bus installed beside it

It replays Sigint's ``gas_lift_field`` demo (24 wells polled every ~15 minutes, a three-unit compression station)
through the real pieces, shifted so that it ends now. In the demo, compressor unit B trips for four hours; the
injection header loses pressure, and every well on it loses casing pressure. GL-07 already has a fault of its own (an
unloading valve stuck open since the day before), so one well alarm is real and must not be swept up with the rest.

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

It ends with the flood's numbers and the alarm KPIs. Exit 0 when every step passed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

HERE = Path(__file__).resolve().parent
PAGES: list[dict[str, Any]] = []
TRIP_UNIT = "glc-unit-b"
OWN_FAULT = "gl-07"  # the well with a fault of its own (an unloading valve stuck open)


class FakePager(BaseHTTPRequestHandler):
    """The pager's only target is Home Assistant's ``/api/services/notify/<service>``: this stands in for it."""

    def do_POST(self) -> None:  # noqa: N802 - the stdlib's name
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        PAGES.append({"path": self.path, "at": time.time(), **body})
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(b"[]")

    def log_message(self, *args: Any) -> None:
        pass


def step(msg: str) -> None:
    print(f"  ✓ {msg}", flush=True)


def note(msg: str) -> None:
    print(f"  ! {msg}", flush=True)


def until(what: str, check: Callable[[], Any], timeout: float = 30.0) -> Any:
    end = time.time() + timeout
    while time.time() < end:
        try:
            got = check()
        except httpx.HTTPError:
            got = None
        if got:
            return got
        time.sleep(0.3)
    raise SystemExit(f"  ✗ gave up waiting: {what}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--lattice", default="http://127.0.0.1:8195")
    p.add_argument("--relay", default="http://127.0.0.1:8196")
    p.add_argument("--nats", default="nats://127.0.0.1:4223")
    p.add_argument("--dispatch", default="http://127.0.0.1:8200")
    p.add_argument("--helm", default="http://127.0.0.1:8202")
    p.add_argument("--seer", default="http://127.0.0.1:8204")
    p.add_argument("--conn", default="http://127.0.0.1:8210")
    p.add_argument("--site", default="northfield")
    p.add_argument("--state", default=f"sqlite:///{os.environ.get('STACK_DIR', '/tmp/ops-os-field')}/sigint.db")
    p.add_argument("--no-pager", action="store_true", help="don't run the stand-in pager on :8223")
    p.add_argument("--report", help="also write the drill's numbers to this JSON file")
    a = p.parse_args(argv)

    os.environ.setdefault("LATTICE_URL", a.lattice)
    os.environ.setdefault("SIGINT_ALARMS", str(HERE / "sigint" / "alarms.yaml"))
    os.environ["SIGINT_STATE_URL"] = a.state
    from sigint.alarm_records import AlarmBook
    from sigint.assets import run_asset
    from sigint.events import EventLog
    from sigint.lattice_assets import LatticeAssets
    from sigint.relay_link import RelaySink
    from sigint.scenarios import gas_lift_field

    if not a.no_pager:
        srv = ThreadingHTTPServer(("127.0.0.1", 8223), FakePager)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    http = httpx.Client(timeout=15)
    report: dict[str, Any] = {}

    def conn_act(action: str, target: str, viewer: str, **fields: Any) -> httpx.Response:
        return http.post(f"{a.conn}/api/act", json={"action": action, "target": target, "viewer": viewer, "fields": fields})

    def cases(**q: Any) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = http.get(f"{a.dispatch}/cases", params={"limit": 500, **q}).json()
        return out

    # -- 1. the field, from Lattice ----------------------------------------------------------------------------------
    print("Sigint reads the field from Lattice")
    la = LatticeAssets.from_file(str(HERE / "sigint" / "assets.yaml"), a.state)
    rows = la.sync()
    bad = [r for r in rows if r.get("result") not in ("added", "updated", "unchanged", "resumed") or r.get("note")]
    assert not bad, bad
    assets = {x.id: x for x in la.registry.all() if x.status == "active"}
    wells = sorted(k for k in assets if k.startswith("gl-"))
    unit = assets[TRIP_UNIT]
    step(f"{len(assets)} assets: the station, 3 compressor units and {len(wells)} wells, each with its tags")
    step(f"{TRIP_UNIT} is {unit.entity} ({unit.name}); its tags: {', '.join(unit.tags.values())}")
    glc = http.get(f"{a.lattice}/api/ns/field/lookup", params={"ref": "af_element=northfield/GLC"}).json()["entities"][0]
    fed = http.get(
        f"{a.lattice}/api/ns/field/entities/{glc}/neighbors", params={"type": "lift_gas_from", "direction": "in"}
    ).json()["entities"]
    fed = [e for e in fed if e["id"] != glc]  # Lattice lists the entity itself among its neighbors
    step(f"Lattice: {len(fed)} wells take their lift gas from GLC ({glc}); nothing downstream reads that yet")
    report["wells_on_header"] = len(fed)

    # -- Seer's lesson about the station, as a person would have written it after the last trip -----------------------
    lesson = http.post(
        f"{a.seer}/lessons",
        json={
            "title": "When a GLC unit trips, every well on the header alarms within the hour",
            "body": "A trip on any of GLC's three units drops the injection header about 80 psi, and every gas lift well "
            "on it reads low casing pressure within 30 minutes. Those wells are not separate problems: merge their "
            "cases into the trip's, and restart the unit once the panel shows why it stopped. Unit B has tripped on "
            "high discharge temperature on hot afternoons; check the cooler fans before restarting it.",
            "tags": ["gas-lift", "compressor", "trip"],
            "entities": [glc, unit.entity],
            "source": "field drill",
        },
    )
    lesson.raise_for_status()
    step(f"Seer has a lesson on GLC and unit B: {lesson.json()['id']}")

    # -- the replay ----------------------------------------------------------------------------------------------------
    scn = gas_lift_field()
    data = scn.data.loc["2026-02-10 04:00":"2026-02-10 14:30"]
    shift = pd.Timestamp.now().floor("min") - pd.Timedelta(minutes=5) - data.index[-1]
    data = data.set_axis(data.index + shift)
    at = {k: pd.Timestamp(v) + shift for k, v in {"trip": "2026-02-10 07:00", "after": "2026-02-10 09:30"}.items()}

    host = a.nats.split("://", 1)[1]
    sink = RelaySink.from_url(f"relay+nats://{host}?site={a.site}")
    log = EventLog.from_url(a.state, sinks=[sink])
    sink.listen(lambda eid, lab, note_: log.set_label(eid, lab, note_, la.store))

    def replay(start: pd.Timestamp | None, end: pd.Timestamp | None) -> list[Any]:
        """Feed every asset the historian's rows in [start, end): tags polled at their own times, joined with gaps."""
        before = {e.id for e in log.all()}
        chunk = data.loc[start:end]
        if end is not None:
            chunk = chunk[chunk.index < end]
        for x in la.registry.all():
            if x.status == "active":
                run_asset(x, chunk, la.store, la.registry, events=log)
        return [e for e in log.all() if e.id not in before]

    def case_for(alert_id: str, timeout: float = 30.0) -> dict[str, Any]:
        return dict(
            until(
                f"Dispatch's case for {alert_id[:12]}",
                lambda: next((c for c in cases() if (c.get("data") or {}).get("alert_id") == alert_id), None),
                timeout,
            )
        )

    # -- 2. before the trip: GL-07's own fault ------------------------------------------------------------------------
    print("Before the trip: GL-07's unloading valve is stuck open")
    new = replay(None, at["trip"])
    assert [e.asset for e in new] == [OWN_FAULT], [(e.asset, e.monitor) for e in new]
    gl07 = new[0]
    step(f"Sigint opened alert {gl07.id[:12]} on {gl07.asset} {gl07.monitor}")
    gl07_case = case_for(gl07.id)
    step(f"Dispatch opened case {gl07_case['id']} '{gl07_case['title']}' ({gl07_case['priority']}), in triage")
    if not a.no_pager:
        page = until("GL-07's page", lambda: next((x for x in PAGES if gl07_case["id"] in json.dumps(x)), None))
        step(f"Paged {page['path'].rsplit('/', 1)[-1]}: '{page['title']}'")
    conn_act("accept_case", gl07_case["id"], "jo").raise_for_status()
    until("GL-07's label", lambda: (e := log.get(gl07.id)) is not None and e.label == "true")
    step("jo accepted it in Conn; Sigint labelled the alert true")
    brief = until(
        "Seer's brief on GL-07",
        lambda: next(
            (
                t
                for t in http.get(f"{a.dispatch}/cases/{gl07_case['id']}").json().get("tasks", [])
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
    print("The trip: unit B stops, the header falls, the wells lose lift")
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
    if not a.no_pager:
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
    print("Triage in Conn: one cause, many symptoms")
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
    tc = http.get(f"{a.dispatch}/cases/{trip['id']}").json()
    assert tc["occurrences"] == merged + 1, tc["occurrences"]
    g7 = http.get(f"{a.dispatch}/cases/{gl07_case['id']}").json()
    assert g7["state"] == "open" and g7["triage"] == "accepted"
    step(f"The trip's case counts {tc['occurrences']} occurrences; GL-07's case is still its own ({g7['state']})")

    # -- 5. Seer's brief ------------------------------------------------------------------------------------------------
    print("Seer briefs the trip")
    brief = until(
        "Seer's brief on the trip",
        lambda: next(
            (
                t
                for t in http.get(f"{a.dispatch}/cases/{trip['id']}").json().get("tasks", [])
                if t["step"] == "brief" and t["state"] == "done"
            ),
            None,
        ),
    )
    res = brief.get("result") or {}
    assert lesson.json()["id"] in (res.get("lessons") or []), res
    step(f"Seer's answer cites the lesson: {res['answer'].splitlines()[-1]}")

    # -- 6. the restart, through Helm -----------------------------------------------------------------------------------
    print("The restart: requested by the operator, approved by the control room")
    respond = until(
        "the respond task",
        lambda: next(
            (t for t in http.get(f"{a.dispatch}/cases/{trip['id']}").json().get("tasks", []) if t["step"] == "respond"), None
        ),
    )
    assert respond.get("assignee") == "jo", respond
    step(f"The respond step is {respond['state']}, for {respond['assignee']}, who accepted the trip")
    pages_before = len(PAGES)
    r = http.post(
        f"{a.helm}/commands",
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
    if not a.no_pager:
        pg = until("the approval page", lambda: next((x for x in PAGES[pages_before:] if cmd["id"] in json.dumps(x)), None))
        step(f"Paged for approval: '{pg['title']}' -> {(pg.get('data') or {}).get('url')}")
    own = conn_act("approve_command", cmd["id"], "jo")
    assert own.status_code >= 400 and "own command" in own.text, own.text
    step(f"jo can't approve their own command: Conn passes on Helm's refusal, as a {own.status_code}")
    conn_act("approve_command", cmd["id"], "sam", note="panel shows high discharge temp, fans reset").raise_for_status()
    done = until(
        "the command to run",
        lambda: (
            (c := http.get(f"{a.helm}/commands/{cmd['id']}").json()) and c["state"] in ("succeeded", "failed", "blocked") and c
        ),
    )
    assert done["state"] == "succeeded", done
    step(f"sam approved it in Conn; Helm ran it on the '{done['adapter']}' adapter: {done['state']}")
    view = until(
        "the trip's chain in Conn",
        lambda: (
            (v := http.get(f"{a.conn}/api/case/{trip['id']}").json())
            and any(m["kind"] == "control.command.succeeded" for m in v.get("timeline", []))
            and any(m["kind"].startswith("agents.") for m in v.get("timeline", []))
            and v
        ),
    )
    kinds = list(dict.fromkeys(m["kind"] for m in view["timeline"]))
    step(f"Conn's case page shows one chain: {', '.join(kinds)}")
    cv = http.get(f"{a.conn}/api/command/{cmd['id']}").json()
    assert cv["command"]["state"] == "succeeded"
    report["chain_kinds"] = kinds

    # -- 7. recovery ----------------------------------------------------------------------------------------------------
    print("The header recovers")
    closed_with: list[str] | None = None
    t = at["after"]
    while t < data.index[-1]:  # in 15 minute polls, as Sigint would read the historian
        replay(t, t + pd.Timedelta(minutes=15))
        t += pd.Timedelta(minutes=15)
        if closed_with is None and log.get(by_asset[TRIP_UNIT].id).open is False:
            until(
                "Dispatch to close the trip's case",
                lambda: http.get(f"{a.dispatch}/cases/{trip['id']}").json()["state"] != "open",
            )
            closed_with = sorted(e.asset for e in log.all() if e.open and e.asset != OWN_FAULT)
    replay(t, None)
    still = sorted(e.asset for e in log.all() if e.open)
    assert still == [OWN_FAULT], still
    step(f"Sigint closed every alert but GL-07's: open now {still}")
    closed = http.get(f"{a.dispatch}/cases/{trip['id']}").json()
    step(f"The trip's case is {closed['state']} ({closed.get('outcome')}): it closed when unit B ran again")
    if closed_with:
        note(f"...while {len(closed_with)} of the alerts merged into it were still open ({', '.join(closed_with[:4])}, ...)")
    report["open_when_trip_case_closed"] = len(closed_with or [])
    g7 = http.get(f"{a.dispatch}/cases/{gl07_case['id']}").json()
    assert g7["state"] == "open"
    step("GL-07's case is still open: its valve is still stuck")

    print("Alarm KPIs")
    k = AlarmBook.load().kpis(log.all())
    for rec in k["records"]:
        step(
            f"{rec['record']} ({rec['priority']}): {rec['events']} alarms, {rec['true']} true, "
            f"{rec['consequential']} consequential"
        )
    report["kpis"] = {r["record"]: {x: r[x] for x in ("events", "true", "false", "consequential")} for r in k["records"]}
    report["share_pct"] = k["share_pct"]
    sink.close()
    if a.report:
        Path(a.report).write_text(json.dumps(report, indent=1))
    print("The cascade drill works.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
