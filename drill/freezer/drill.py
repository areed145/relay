"""The freezer drill (Release 1, issue #13): a warm freezer at the lake house, end to end.

    sigint/.venv/bin/python relay/drill/freezer/drill.py        # starts the stack, onboards it, runs, stops

It starts the lake house's stack from nothing (drill/kit): NATS, Lattice, Relay, Dispatch and Conn. Then it onboards
it: every piece's kinds to Relay, the home ontology and the house's Home Assistant registry (``sample/ha-lake``) to
Lattice, and the freezer's limits and alarm records to Sigint. What it checks, in order, twice (once accepted, once
declined):

1. Sigint reads the freezer from Lattice (an HA device and the entities that are part of it) and its limit.
2. The freezer warms past -10 °C for longer than the limit's delay: Sigint opens an alert and publishes it on Relay
   as ``sigint.lake.alert.opened``, an alarm by its record (``sigint/alarms.yaml``).
3. Dispatch's trigger opens a triage case for it, and Relay's pager posts to Home Assistant's notify service (here a
   stand-in) with a link to the case on Conn's phone page.
4. The case's page in Conn shows the chain: the alert and the case share one correlation.
5. The person accepts it (or declines it as a false alarm) through Conn; Dispatch tells Sigint, which labels the
   alert's event ``true`` (or ``false``).
6. The freezer cools: Sigint closes the alert, and Dispatch closes the case.

At the end the alarm KPIs show one true and one false alarm on the freezer's record. Exit 0 when every step passed.
To drill the real house, open the freezer lid for ten minutes (``README.md``).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kit"))
from drillkit import Stack, args, section, step, until  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    with Stack(HERE, args(__doc__, argv)) as s:
        s.onboard()
        return drill(s)


def drill(s: Stack) -> int:
    assert s.sigint
    sg, http, PAGES = s.sigint, s.http, s.pager.pages
    section("Sigint reads the freezer from Lattice")
    fz = sg.la.registry.get("lake-chest-freezer")
    assert fz is not None and fz.status == "active"
    tag = fz.tags["temperature"]
    step(f"lake-chest-freezer is {fz.entity} ({fz.name}); its temperature is {tag}")
    log = sg.log
    t0 = pd.Timestamp.now().floor("min") - pd.Timedelta(hours=8)

    def run(minutes: list[tuple[int, float]], start: pd.Timestamp) -> None:
        vals = np.concatenate([np.full(n, v) for n, v in minutes])
        idx = pd.date_range(start, periods=len(vals), freq="1min")
        sg.replay(pd.DataFrame({tag: vals}, index=idx), None, None)

    def drill(n: int, decide: str, start: pd.Timestamp) -> str:
        section(f"Drill {n}: the freezer warms, and the page is {decide}")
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
                    for c in http.get(f"{s.url('dispatch')}/cases", params={"triage": "pending"}).json()
                    if (c.get("data") or {}).get("alert_id") == ev.id
                ),
                None,
            ),
        )
        step(f"Dispatch opened case {case['id']} '{case['title']}' ({case['priority']}), waiting for triage")

        page = until("the page to the phone", lambda: next((x for x in PAGES if case["id"] in json.dumps(x)), None))
        link = (page.get("data") or {}).get("url") or (page.get("data") or {}).get("clickAction")
        step(f"Paged {page['service']}: '{page.get('title')}' -> {link}")

        view = until(
            "the case in Conn",
            lambda: (v := http.get(f"{s.url('conn')}/api/case/{case['id']}").json()) and len(v.get("timeline", [])) >= 2 and v,
        )
        kinds = [m["kind"] for m in view["timeline"]]
        assert kinds[0] == "sigint.alert.opened" and "work.case.opened" in kinds, kinds
        assert http.get(f"{s.url('conn')}/m/").status_code == 200
        step(f"Conn shows the case with its chain: {', '.join(kinds)}")

        if decide == "accepted":
            r = http.post(f"{s.url('conn')}/api/act", json={"action": "accept_case", "target": case["id"], "viewer": "adam"})
        else:
            r = http.post(
                f"{s.url('conn')}/api/act",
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
            lambda: (c := http.get(f"{s.url('dispatch')}/cases/{case['id']}").json()) and c["state"] != "open" and c,
        )
        step(f"Dispatch's case is {closed['state']} ({closed.get('outcome') or closed.get('triage')})")
        return str(case["id"])

    drill(1, "accepted", t0)
    drill(2, "declined", t0 + pd.Timedelta(hours=3))

    section("Alarm KPIs")
    k = sg.kpis()
    fw = next(r for r in k["records"] if r["record"] == "freezer-warm")
    assert (fw["true"], fw["false"]) == (1, 1), fw
    step(
        f"freezer-warm: {fw['events']} alarms, {fw['true']} true, {fw['false']} false "
        f"(false-alarm rate {fw['false_alarm_rate']:.0%})"
    )
    print("The thin loop works.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
