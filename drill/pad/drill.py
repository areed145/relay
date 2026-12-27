"""The pad drill: a well pad that works alone. Its link to the field's hub drops in the middle of a fault, and the pad goes
on finding problems, opening cases and paging people; when the link is back the hub has all of it, once.

    sigint/.venv/bin/python relay/drill/pad/drill.py        # starts the stack, onboards it, runs, stops

It starts two sites from nothing (drill/kit): the field's hub (NATS, Lattice, Relay, Dispatch, Seer, Conn) and pad7, a
leaf with its own NATS, Relay, Sigint and Dispatch, linked through an uplink the drill can cut. Then it replays 2 h 30 min
of the pad's readings (``data/historian.csv.gz``), shifted so they end now.

1. 00:10 the transfer pump trips. The pad's Dispatch opens the case and the pad's Relay pages Jo. The hub shows a copy:
   Jo accepts it in the hub's Conn, the pad does it, and Seer, at the hub, briefs it.
2. The hub puts Sam on call, and Sam chooses a new phone in the hub's Conn. The pad hears of both.
3. 00:30 the link drops. The hub pages Sam that the pad is quiet, and refuses an answer to the pad's case.
4. Cut off, the pad joins the filling tank to the pump's case and rings Jo, who has it. It opens a case for the
   generator's fuel, pages Sam from its own Relay, and goes on without Seer. Sam answers at the pad, and both cases
   close as the readings recover.
5. 02:10 the link is back: the hub's copies are what the pad has, with nothing twice and no page again.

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

LINK_DOWN, LINK_UP = 30, 130  # minutes into the history
PAD = "dispatch-leaf"


def main(argv: list[str] | None = None) -> int:
    with Stack(HERE, args(__doc__, argv)) as s:
        s.onboard()
        return drill(s)


def drill(s: Stack) -> int:
    assert s.sigint and s.link and s.leaf_pager
    sg, http, hub_pager, pad_pager, report = s.sigint, s.http, s.pager, s.leaf_pager, s.report
    data, _ = s.history()

    def at(minutes: float) -> pd.Timestamp:
        return pd.Timestamp(data.index[0] + pd.Timedelta(minutes=minutes))

    # -- 1. a fault with the link up -----------------------------------------------------------------------------------
    section("00:10 the transfer pump trips at pad 7")
    [pump] = sg.replay(data, None, at(14))
    own = s.case_for(pump.id, dispatch=PAD)
    page = until("the pad's page", lambda: pad_pager.about(own["id"]), 15)
    assert own["copied"] is None and page["service"] == "mobile_app_jos_phone", (own, page)
    step(f"The pad's own Dispatch opened '{own['title']}', and the pad's own Relay paged {page['service']}")
    copy = s.case_for(pump.id)
    assert copy["id"] == own["id"] and copy["copied"]["site"] == "pad7" and copy["copied"]["reachable"], copy
    step("The hub shows a copy of it: the same case, worked at pad7")
    s.act("accept_case", own["id"], "jo").raise_for_status()
    assert s.case(own["id"], PAD)["triage"] == "accepted" == s.case(own["id"])["triage"]
    until("the pad's Sigint to hear it", lambda: sg.label(pump.id) == "true", 10)
    step("Jo accepted it in the hub's Conn; the pad did it, and the pad's Sigint marked the alert true")
    brief = s.task(own["id"], "brief", "done", dispatch=PAD)
    assert s.lessons["pump-breaker"] in brief["result"]["lessons"], brief
    step("Seer, at the hub, briefed the pad's case from its lesson")

    # -- 2. who is on call ---------------------------------------------------------------------------------------------
    section("The hub puts Sam on call")
    s.put_on("on-call", "sam")
    until("the pad to know", lambda: _on_call(s) == ["sam"], 10)
    step("The pad pages Sam from now on too")
    ways = {"ways": [{"channel": "homeassistant", "address": "mobile_app_sams_new_phone", "when": "always"}]}
    s.act("save_reach", "sam", "sam", reach=ways, version=0).raise_for_status()
    until("the pad to know Sam's new phone", lambda: _reached(s, "sam")[0] == "mobile_app_sams_new_phone", 25)
    step("Sam chose a new phone in the hub's Conn, and the pad's Relay knows it")

    # -- 3. the link drops ---------------------------------------------------------------------------------------------
    section("00:30 the link drops")
    assert not sg.replay(data, at(14), at(LINK_DOWN)), "nothing else alarms before the link drops"
    pad_pages = len(pad_pager.pages)
    assert not hub_pager.pages, hub_pager.pages
    s.link.down()
    quiet = until("a case for the quiet pad", lambda: next((c for c in s.cases(state="open") if c["site"] == "field"), None), 30)
    page = until("the page", lambda: hub_pager.about(quiet["id"]), 15)
    assert page["service"] == "mobile_app_sams_new_phone", page
    step(f"The hub opened '{quiet['title']}' and paged {page['service']}")
    copy = until("the hub to say so", lambda: (c := s.case(own["id"])) and not c["copied"]["reachable"] and c, 15)
    r = http.post(f"{s.url('dispatch')}/cases/{own['id']}/decisions", json={"by": "sam", "decided": "Shut in", "why": "Tank"})
    assert r.status_code == 503 and "nothing was changed" in r.json()["detail"], (r.status_code, r.text)
    assert not s.case(own["id"], PAD)["decisions"]
    step(f"The hub shows the pump's case as it last was, and takes no answer to it: '{r.json()['detail']}'")

    # -- 4. the pad alone ----------------------------------------------------------------------------------------------
    section("Cut off, the pad goes on")
    before = {c["id"] for c in s.cases()}
    [tank] = sg.replay(data, at(LINK_DOWN), at(50))
    held = until("the tank to join", lambda: (c := s.case(own["id"], PAD)) and len(c["alerts"]) == 2 and c, 20)
    assert {a["joined"] for a in held["alerts"]} == {"opened", "grouped"}, held["alerts"]
    step(f"00:46 the oil tank fills ({tank.monitor}): it joined the pump's case, as the pump empties the tank")
    full = "TANK is filling"
    rang = until("the page about the tank", lambda: [p for p in pad_pager.rings(pad_pages) if p["title"] == full], 15)
    assert [p["service"] for p in rang] == ["mobile_app_jos_phone"], rang
    pad_pages = len(pad_pager.pages)
    step(f"It is more urgent than the pump, so the pad rang Jo, who has the case, though Sam is on call: '{full}'")
    [fuel] = sg.replay(data, at(50), at(65))
    alone = s.case_for(fuel.id, dispatch=PAD)
    t = time.time()
    page = until("the pad's page", lambda: pad_pager.about(alone["id"], pad_pages), 15)
    assert page["service"] == "mobile_app_sams_new_phone", page
    step(f"00:59 '{alone['title']}': a case at the pad, and a page to {page['service']} with no hub ({time.time() - t:.0f} s)")
    base = f"{s.url(PAD)}/cases/{alone['id']}"
    http.post(f"{base}/accept", json={"person": "sam"}).raise_for_status()
    passed = s.task(alone["id"], "brief", "done", 45, PAD)
    assert "passed_over" in passed["result"], passed
    step("Sam accepted it at the pad. Seer can't be reached, so the pad went on without its brief")
    decided = {"by": "sam", "decided": "Sent the fuel truck", "why": "An hour of fuel is left"}
    http.post(f"{base}/decisions", json=decided).raise_for_status()
    respond = s.task(alone["id"], "respond", dispatch=PAD)
    done = http.post(f"{s.url(PAD)}/tasks/{respond['id']}/complete", json={"by": "sam", "result": {"note": "The truck is there"}})
    done.raise_for_status()
    assert not sg.replay(data, at(65), at(LINK_UP)), "nothing new"
    assert not sg.open(), [e.asset for e in sg.open()]
    until("both cases to close", lambda: not s.cases(PAD, state="open"), 30)
    step("The truck and the pump's reset cleared all three alarms, and both cases closed at the pad")
    assert {c["id"] for c in s.cases()} == before and s.case(own["id"])["state"] == "open"
    assert len(hub_pager.pages) == 1, hub_pager.pages
    step("The hub knew none of it")

    # -- 5. the link is back -------------------------------------------------------------------------------------------
    section("02:10 the link is back")
    pad_pages, hub_pages = len(pad_pager.pages), len(hub_pager.pages)
    t = time.time()
    s.link.up()
    until("the hub to have what the pad has", lambda: _seen(s, "dispatch") == _seen(s, PAD), 60)
    report["catch_up_s"] = round(time.time() - t, 1)
    until("the quiet case to close", lambda: s.case(quiet["id"])["state"] != "open", 30)
    step(f"In {report['catch_up_s']:.0f} s the hub had both cases as the pad has them, and the quiet pad's case closed")
    never("a page again", lambda: hub_pager.rings(hub_pages) or pad_pager.rings(pad_pages), 10)
    assert _seen(s, "dispatch") == _seen(s, PAD) and len(s.cases()) == 3, [c["title"] for c in s.cases()]
    [kept] = s.case(alone["id"])["decisions"]
    assert kept["decided"] == decided["decided"], kept
    assert not s.case(own["id"], PAD)["decisions"], "the answer that was refused was kept, and done later"
    step("Its backlog opened no second case and rang no phone again; what Sam decided is at the hub")
    s.put_on("on-call", "jo")
    until("the pad to know", lambda: _on_call(s) == ["jo"], 10)
    step("The hub put Jo back on call, and the pad knows")
    rung = [[(x["service"].split("_")[2], x["title"]) for x in p.rings()] for p in (hub_pager, pad_pager)]
    yours = "For you: Do what the alarm's response says"
    want = [("jos", own["title"]), ("jos", yours), ("jos", full), ("sams", alone["title"]), ("sams", yours)]
    assert rung == [[("sams", quiet["title"])], want], rung
    report["pages"] = 6
    step("Six pages rang in all: each alarm once, each step that became someone's once, and the quiet pad once")
    ended(s)
    measured(s)
    kpis(s)
    print("The pad drill works.")
    return 0


def _reached(s: Stack, person: str) -> list[str]:
    """Where the pad's own Relay would page someone, in order."""
    return [w["address"] for w in s.http.get(f"http://127.0.0.1:{s.spec['leaf']['relay']}/api/reach/{person}").json()["ways"]]


def _on_call(s: Stack) -> list[str]:
    [now] = s.http.get(f"{s.url(PAD)}/api/on-call", params={"role": "on-call"}).json()
    people: list[str] = now["people"]
    return people


def _seen(s: Stack, dispatch: str) -> dict[str, dict[str, Any]]:
    """The pad's cases whole, as one of the two Dispatches has them. A copy says whose it is, and not what Relay has yet."""
    out = {}
    for c in s.cases(dispatch):
        if c["site"] == "pad7":
            case = s.case(c["id"], dispatch) | {"copied": None}
            case["history"] = [{k: v for k, v in h.items() if k != "sent"} for h in case["history"]]
            out[c["id"]] = case
    return out


if __name__ == "__main__":
    sys.exit(main())
