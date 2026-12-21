"""The Release 1 drill: a warm freezer at the lake house, end to end (issue #13).

    stack/run-local.sh                                   # NATS, Lattice, Relay, Dispatch and Conn on one machine
    ../sigint/.venv/bin/python stack/drill.py            # Sigint runs here, with relay-bus installed beside it

What it checks, in order, twice (once accepted, once declined):

1. Sigint reads the freezer from Lattice (an HA device and the entities that are part of it) and its limit.
2. The freezer warms past -10 °C for longer than the limit's delay: Sigint opens an alert and publishes it on Relay
   as ``sigint.lake.alert.opened``, an alarm by its record (``stack/sigint/alarms.yaml``).
3. Dispatch's trigger opens a triage case for it, and Relay's pager posts to Home Assistant's notify service (here a
   stand-in on :8123) with a link to the case on Conn's phone page.
4. The case's page in Conn shows the chain: the alert and the case share one correlation.
5. The person accepts it (or declines it as a false alarm) through Conn; Dispatch tells Sigint, which labels the
   alert's event ``true`` (or ``false``).
6. The freezer cools: Sigint closes the alert, and Dispatch closes the case.

At the end the alarm KPIs show one true and one false alarm on the freezer's record. Exit 0 when every step passed.
Against the real home stack, point the URLs at the NUC and leave the stand-in pager off (``--no-pager``); the page
then goes to the phone.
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
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
PAGES: list[dict[str, Any]] = []


class FakeHomeAssistant(BaseHTTPRequestHandler):
    """Home Assistant's ``/api/services/notify/<service>``, keeping what the pager sent."""

    def do_POST(self) -> None:  # noqa: N802 - the stdlib's name
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        PAGES.append({"path": self.path, "auth": self.headers.get("authorization"), **body})
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(b"[]")

    def log_message(self, *args: Any) -> None:
        pass


def step(msg: str) -> None:
    print(f"  ✓ {msg}", flush=True)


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
    p.add_argument("--lattice", default="http://127.0.0.1:8095")
    p.add_argument("--relay", default="http://127.0.0.1:8096")
    p.add_argument("--nats", default="nats://127.0.0.1:4222")
    p.add_argument("--dispatch", default="http://127.0.0.1:8100")
    p.add_argument("--conn", default="http://127.0.0.1:8110")
    p.add_argument("--state", default=f"sqlite:///{os.environ.get('STACK_DIR', '/tmp/ops-os-stack')}/sigint.db")
    p.add_argument("--no-pager", action="store_true", help="don't run the stand-in Home Assistant on :8123")
    a = p.parse_args(argv)

    os.environ.setdefault("LATTICE_URL", a.lattice)
    os.environ.setdefault("SIGINT_ALARMS", str(HERE / "sigint" / "alarms.yaml"))
    os.environ["SIGINT_STATE_URL"] = a.state
    from sigint.alarm_records import AlarmBook
    from sigint.assets import run_asset
    from sigint.events import EventLog
    from sigint.lattice_assets import LatticeAssets
    from sigint.relay_link import RelaySink

    if not a.no_pager:
        srv = ThreadingHTTPServer(("127.0.0.1", 8123), FakeHomeAssistant)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    http = httpx.Client(timeout=10)

    print("Sigint reads the freezer from Lattice")
    la = LatticeAssets.from_file(str(HERE / "sigint" / "assets.yaml"), a.state)
    rows = {r.get("asset"): r for r in la.sync()}
    fz = la.registry.get("lake-chest-freezer")
    assert fz is not None and fz.status == "active", rows
    tag = fz.tags["temperature"]
    step(f"lake-chest-freezer is {fz.entity} ({fz.name}); its temperature is {tag}")

    host = a.nats.split("://", 1)[1]
    sink = RelaySink.from_url(f"relay+nats://{host}?site=lake")
    log = EventLog.from_url(a.state, sinks=[sink])
    sink.listen(lambda eid, lab, note: log.set_label(eid, lab, note, la.store))
    t0 = pd.Timestamp.now().floor("min") - pd.Timedelta(hours=8)

    def run(minutes: list[tuple[int, float]], start: pd.Timestamp) -> None:
        vals = np.concatenate([np.full(n, v) for n, v in minutes])
        idx = pd.date_range(start, periods=len(vals), freq="1min")
        run_asset(fz, pd.DataFrame({tag: vals}, index=idx), la.store, la.registry, events=log)

    def drill(n: int, decide: str, start: pd.Timestamp) -> str:
        print(f"Drill {n}: the freezer warms, and the page is {decide}")
        before = {e.id for e in log.all()}
        run([(20, -18.0), (25, -4.0)], start)  # 25 minutes above -10 °C, past the 10 minute delay, still warm
        ev = next(e for e in log.all() if e.id not in before)
        assert ev.open and ev.entity == fz.entity
        step(f"Sigint opened alert {ev.id[:12]} on {ev.monitor}")

        case = until(
            "Dispatch's case for the alert",
            lambda: next(
                (
                    c
                    for c in http.get(f"{a.dispatch}/cases", params={"triage": "pending"}).json()
                    if (c.get("data") or {}).get("alert_id") == ev.id
                ),
                None,
            ),
        )
        step(f"Dispatch opened case {case['id']} '{case['title']}' ({case['priority']}), waiting for triage")

        if not a.no_pager:
            page = until("the page to the phone", lambda: next((x for x in PAGES if case["id"] in json.dumps(x)), None))
            link = (page.get("data") or {}).get("url") or (page.get("data") or {}).get("clickAction")
            step(f"Paged {page['path'].rsplit('/', 1)[-1]}: '{page.get('title')}' -> {link}")

        view = until(
            "the case in Conn",
            lambda: (v := http.get(f"{a.conn}/api/case/{case['id']}").json()) and len(v.get("timeline", [])) >= 2 and v,
        )
        kinds = [m["kind"] for m in view["timeline"]]
        assert kinds[0] == "sigint.alert.opened" and "work.case.opened" in kinds, kinds
        assert http.get(f"{a.conn}/m/").status_code == 200
        step(f"Conn shows the case with its chain: {', '.join(kinds)}")

        if decide == "accepted":
            r = http.post(f"{a.conn}/api/act", json={"action": "accept_case", "target": case["id"], "viewer": "adam"})
        else:
            r = http.post(
                f"{a.conn}/api/act",
                json={
                    "action": "decline_case",
                    "target": case["id"],
                    "viewer": "adam",
                    "fields": {"reason": "the lid was propped open on purpose"},
                },
            )
        r.raise_for_status()
        want = "true" if decide == "accepted" else "false"
        until(f"Sigint's label {want}", lambda: (e := log.get(ev.id)) is not None and e.label == want)
        step(f"{decide} in Conn; Sigint labelled the alert {want}: {log.get(ev.id).label_note}")

        run([(30, -18.0)], start + pd.Timedelta(minutes=45))
        step("the freezer is cold again: Sigint closed the alert")
        closed = until(
            "Dispatch to close the case",
            lambda: (c := http.get(f"{a.dispatch}/cases/{case['id']}").json()) and c["state"] != "open" and c,
        )
        step(f"Dispatch's case is {closed['state']} ({closed.get('outcome') or closed.get('triage')})")
        return str(case["id"])

    drill(1, "accepted", t0)
    drill(2, "declined", t0 + pd.Timedelta(hours=3))

    print("Alarm KPIs")
    k = AlarmBook.load().kpis(log.all())
    fw = next(r for r in k["records"] if r["record"] == "freezer-warm")
    assert (fw["true"], fw["false"]) == (1, 1), fw
    step(
        f"freezer-warm: {fw['events']} alarms, {fw['true']} true, {fw['false']} false "
        f"(false-alarm rate {fw['false_alarm_rate']:.0%})"
    )
    sink.close()
    print("The thin loop works.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
