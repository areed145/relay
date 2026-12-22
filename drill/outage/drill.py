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
3. 00:40 the fiber modem's battery runs out: the link drops. hewie keeps watching and keeps every alert in its own
   stream; the lake sees nothing, and Adam's next command goes nowhere.
4. 03:40 the power comes back, and the internet at 03:52: everything hewie kept reaches the lake at once. Sigint named
   the outage in each alert, so they join its case, and nobody is paged again.
5. The case lists what the outage set off, and for how long it was behind the dead link.
6. The house recovers: every alert closes, and with the last one the case.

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
from drillkit import Stack, args, kpis, never, note, section, step, until  # noqa: E402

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

    # -- 2. the power goes out -----------------------------------------------------------------------------------------
    section("00:10 the power goes out at hewie")
    new = sg.replay(data, None, at(14))
    assert [e.asset for e in new] == ["hewie-panel"], [(e.asset, e.monitor) for e in new]
    power = new[0]
    step(f"Sigint at hewie opened alert {power.id[:12]} ({power.monitor})")
    pc = s.case_for(power.id, 30)
    page = until("the page", lambda: pager.about(pc["id"]), 15)
    step(f"It crossed the link: the lake's Dispatch opened '{pc['title']}' ({pc['priority']}) and paged {page['service']}")
    s.act("accept_case", pc["id"], "adam").raise_for_status()
    if _labelled(sg, power.id, "true"):
        step("Adam accepted it in Conn; the label crossed back, and Sigint at hewie marked the alert true")
    else:
        note(
            "Adam accepted it in Conn, but the label never reached Sigint at hewie: Sigint's triage consumer reads its "
            "own site's stream (SITE_HEWIE), and work.lake.case.triaged lives at the hub. A Sigint at a leaf never "
            "learns from triage, so its alarm KPIs stay unlabelled"
        )
        report["labels_reach_leaf"] = False
    brief = s.task(pc["id"], "brief", "done")
    if s.lessons["hewie-outage"] in ((brief.get("result") or {}).get("lessons") or []):
        step("Seer briefed it from the lesson: backup sump pump first; expect the house to go quiet in half an hour")
    pump = s.entity("element=hewie/BACKUP-PUMP")
    cmd = s.request(pump, "switch.turn_on", "adam", "power out at hewie: backup sump pump on", s.case(pc["id"]))
    cmd = s.settled(cmd["id"])
    step(f"Adam turned on the backup sump pump through Helm: {cmd['state']} on '{cmd['adapter']}'")
    assert not sg.replay(data, at(14), at(LINK_DOWN)), "nothing else alarms before the link drops"

    # -- 3. the link drops ---------------------------------------------------------------------------------------------
    section("00:40 the fiber modem's battery runs out: hewie is cut off")
    s.link.down()
    time.sleep(3)
    cases_before, pages_before = len(s.cases()), len(pager.pages)
    hub_sources = http.get(f"{s.url('relay')}/api/sources").json()
    hewie_seen = [x for x in hub_sources if x.get("site") == "hewie"]
    step(f"The lake's Relay lists {len(hub_sources)} source(s), {len(hewie_seen)} at hewie")
    note(
        "Nothing at the lake says hewie went dark: the hub's liveness covers its own bridges, not its leaves, and "
        "the power-out case still reads as one accepted alarm. Silence from a house reads as all clear"
    )
    cmd2 = s.request(pump, "switch.turn_on", "adam", "check the backup sump pump is still on", s.case(pc["id"]))
    cmd2 = s.settled(cmd2["id"])
    note(
        f"Helm {cmd2['state']} a command to hewie while hewie is unreachable: nothing in Helm knows which site a "
        f"target is at, or that the site is offline (the log adapter makes it plain; a real adapter would time out)"
    )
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
    report["catch_up_s"] = round(t_catch, 1)
    assert {a["id"] for a in held["alerts"] if a["joined"] == "grouped"} == {e.id for e in offline}, held["alerts"]
    assert len(s.cases()) == cases_before, [c["title"] for c in s.cases()]
    step(f"The lake caught up in {t_catch:.0f} s: the {len(offline)} alerts hewie kept joined the power-out case")
    # one page per root, and none for an alarm that cleared behind the dead link
    never("a page for a knock-on of an outage Adam already has", lambda: len(pager.pages) > pages_before, 8)
    step("Adam's phone stayed quiet: the outage was one page, at 00:12")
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
    kpis(s)
    print("The outage drill works.")
    return 0


def _labelled(sg: Any, eid: str, want: str, wait: float = 10.0) -> bool:
    end = time.time() + wait
    while time.time() < end:
        if sg.label(eid) == want:
            return True
        time.sleep(0.3)
    return False


if __name__ == "__main__":
    sys.exit(main())
