"""The lake house drill (Release 1, issue #13): a cold kitchen at the lake house, end to end.

    sigint/.venv/bin/python relay/drill/freezer/drill.py        # starts the stack, onboards it, runs, stops

It starts the lake house's stack from nothing (drill/kit): NATS, Lattice, Relay, Dispatch and Conn. Then it onboards
it: every piece's kinds to Relay, the home ontology and the house's Home Assistant registry (``sample/ha-lake``) to
Lattice, and the kitchen's limits and alarm records to Sigint. What it checks, in order, twice (once accepted, once
declined):

1. Sigint asks Lattice for the kitchen's temperature sensor (the one Home Assistant names, not the fridge's).
2. The kitchen drops below 60 °F: a short dip opens nothing, and once it lasts longer than the limit's delay Sigint
   opens an alert and publishes it on Relay as ``sigint.lake.alert.opened``, an alarm by its record (``sigint/alarms.yaml``).
3. Dispatch's trigger opens a triage case for it, and Relay's pager posts to Home Assistant's notify service (here a
   stand-in) with a link to the case on Conn's phone page.
4. The case's page in Conn shows the chain: the alert and the case share one correlation.
5. The person accepts it (or declines it as a false alarm) through Conn; Dispatch tells Sigint, which labels the
   alert's event ``true`` (or ``false``).
6. The kitchen warms up: Sigint closes the alert, and Dispatch closes the case.
7. Nobody could close the accepted case by hand without saying what they decided, and once it closed by itself Conn asks
   the person who had it. The declined one is a decision already.

Between the two, the kitchen gets cold again within an hour of warming up, which opens a second case and pages again.

Then the kitchen's sensor goes silent: after six hours without a reading Sigint opens an alert that pages like any
other, and closes it when readings return. The new sensor takes a while to come, so the person puts the repair off, with a
limit to keep until then: the alarm is out of service, a handover says so, and on its day the repair is late and pages.

Then the sensor is swapped in Home Assistant's registry, and the alarm follows it with no change to Sigint's files: a
second sensor changes nothing until it is named as the area's temperature sensor, and then the kitchen, still the same
Lattice entity, alarms on the new one.

Then the front door: opened and closed, each is one quiet page with no case, and a sensor that drops out and returns
sends nothing. Left open, with not one more reading, it alarms after ten minutes and clears when it shuts. The UPS on
battery alarms the same way. Shelved for a while, that alarm pages nobody, and comes back by itself when the time is
up. Two things on wall power that stop answering for 5 minutes, while the router on batteries still does, are an
alarm; one of them, or all three, is not. The door's sensor unavailable for a day is a quiet page, though a door
unused for as long is none. A cold night outside is a quiet page with no case, and so is the bedroom's sensor going
silent, because no alarm reads it.

Then a person makes an alarm in Conn, for the chest freezer, with no file edited and nothing restarted. On trial it goes
off and nobody is told. Turned on, it pages the role they chose when the freezer warms up, and once they take it away it
says nothing more.

At the end the alarm KPIs show one true and one false alarm on the kitchen's record. Exit 0 when every step passed.
To drill the real house, raise the limit above the room's temperature for a while (``README.md``).
"""

from __future__ import annotations

import copy
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "kit"))
from drillkit import Stack, args, ended, load_module, measured, section, step, until  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    with Stack(HERE, args(__doc__, argv)) as s:
        s.onboard()
        return drill(s)


def drill(s: Stack) -> int:
    assert s.sigint
    sg, http, PAGES = s.sigint, s.http, s.pager.pages
    section("Sigint reads the kitchen from Lattice")
    room = sg.registry.get("lake-kitchen")
    assert room is not None and room.status == "active"
    tag = room.tags["temperature"]
    step(f"lake-kitchen is the area {room.entity} ({room.name}); its temperature is {tag}")
    has = {
        i["name"]: {e["name"] for e in s.lattice("entities", interface=i["name"])["entities"]}
        for i in s.lattice("interfaces")["interfaces"]
    }
    assert has == {"lockable": {"lake/Front Door Lock"}, "switchable": {"lake/Kitchen Light", "lake/Sump Pump"}}, has
    step(f"Lattice: {', '.join(sorted(has['lockable']))} can be locked; {', '.join(sorted(has['switchable']))} can be switched")
    log = sg.log
    t0 = pd.Timestamp.now().floor("min") - pd.Timedelta(hours=18)

    def run(minutes: list[tuple[int, float]], start: pd.Timestamp, tag: str = tag) -> None:
        vals = np.concatenate([np.full(n, v) for n, v in minutes])
        idx = pd.date_range(start, periods=len(vals), freq="1min")
        sg.replay(pd.DataFrame({tag: vals}, index=idx), None, None)

    def drill(n: int, decide: str, start: pd.Timestamp) -> str:
        section(f"Drill {n}: the kitchen gets cold, and the page is {decide}")
        before = {e.id for e in log.all()}
        run([(20, 68.0), (25, 57.0)], start)  # 25 minutes below 60 °F, past the 15 minute delay, still cold
        ev = next(e for e in log.all() if e.id not in before)
        assert ev.open and ev.entity == room.entity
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
        said = str(page.get("message"))
        assert "57 °F" in said and "below 60 since" in said and "normal" not in said.lower(), said
        step(f"Paged {page['service']}: '{page.get('title')}', '{said}' -> {link}")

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
                    "fields": {"reason": "the window was open on purpose"},
                },
            )
        r.raise_for_status()
        want = "true" if decide == "accepted" else "false"
        until(f"Sigint's label {want}", lambda: (e := log.get(ev.id)) is not None and e.label == want)
        step(f"{decide} in Conn; Sigint labelled the alert {want}: {log.get(ev.id).label_note}")

        if decide == "accepted":  # relay#52: a home case takes a decision to close
            r = http.patch(f"{s.url('dispatch')}/cases/{case['id']}", json={"actor": "adam", "close": "fine"})
            assert r.status_code == 409 and "decided" in r.text, r.text
            step(f"Dispatch won't let adam close it yet: {r.json()['detail']}")

        run([(30, 68.0)], start + pd.Timedelta(minutes=45))
        step("the kitchen is warm again: Sigint closed the alert")
        closed = until(
            "Dispatch to close the case",
            lambda: (c := http.get(f"{s.url('dispatch')}/cases/{case['id']}").json()) and c["state"] != "open" and c,
        )
        step(f"Dispatch's case is {closed['state']} ({closed.get('outcome') or closed.get('triage')})")

        def undecided() -> list[str]:
            return [r["id"] for r in http.get(f"{s.url('conn')}/api/panels/undecided").json()["rows"]]

        if decide == "accepted":
            assert undecided() == [case["id"]]
            said = {"decided": "Stay home and watch it", "why": "The heat was on and it warmed up"}
            s.act("decide_case", case["id"], "adam", **said).raise_for_status()
            assert not undecided()
        [made] = http.get(f"{s.url('conn')}/api/case/{case['id']}").json()["case"]["decisions"]
        assert made["by"] == "adam" and ev.id in {e["ref"] for e in made["evidence"]}, made
        step(f"The record says what adam decided, '{made['decided']}', and why: {made['why']}")
        return str(case["id"])

    section("The edges of the limit: 60 °F itself, and a short dip")
    run([(20, 68.0), (30, 60.0), (10, 57.0), (20, 68.0)], t0)
    assert not log.all(), [e.id for e in log.all()]
    step("30 minutes at exactly 60 °F and 10 minutes at 57 °F open no alert")

    first = drill(1, "accepted", t0 + pd.Timedelta(hours=2))

    section("The kitchen gets cold again, within an hour of warming up")
    run([(25, 57.0)], t0 + pd.Timedelta(hours=3, minutes=15))
    again = until(
        "a second case",
        lambda: next(
            (c for c in http.get(f"{s.url('dispatch')}/cases").json() if c["state"] == "open" and c["id"] != first), None
        ),
    )
    page = until("its page", lambda: next((x for x in PAGES if again["id"] in json.dumps(x)), None))
    step(f"Sigint opened the alert again, Dispatch case {again['id']}, and the phone got '{page['title']}'")
    run([(30, 68.0)], t0 + pd.Timedelta(hours=3, minutes=40))
    until("the case to close", lambda: http.get(f"{s.url('dispatch')}/cases/{again['id']}").json()["state"] != "open")
    step("warm again: Sigint closed the alert, and Dispatch the case")

    drill(2, "declined", t0 + pd.Timedelta(hours=5))

    section("The kitchen's sensor goes silent")
    from sigint.assets import check_silence

    def silence(hours: float) -> list[str]:  # what Sigint's runner does on every pass
        return list(check_silence(sg.registry.get("lake-kitchen"), t0 + pd.Timedelta(hours=hours), log))

    before = {e.id for e in log.all()}
    assert silence(12) == [] and silence(12.5) == ["temperature"]  # the last reading was at 6h14
    ev = next(e for e in log.all() if e.id not in before)
    case = until(
        "the silent sensor's case",
        lambda: next(
            (c for c in http.get(f"{s.url('dispatch')}/cases").json() if (c.get("data") or {}).get("alert_id") == ev.id), None
        ),
    )
    page = until("its page", lambda: next((x for x in PAGES if case["id"] in json.dumps(x)), None))
    step(f"six hours without a reading: Sigint opened {ev.monitor}, and the phone got '{page['title']}'")

    section("Its repair is put off until the part comes")  # relay#68: 14 days are 25 seconds here
    s.act("accept_case", case["id"], "adam").raise_for_status()
    s.task(case["id"], "respond")
    why, limit = "The new sensor comes next week", "Look at the kitchen's thermometer every day"
    n, due = len(PAGES), datetime.now(UTC) + timedelta(seconds=25)
    s.act("defer_case", case["id"], "adam", due=due.isoformat(), reason=why, limits=[limit]).raise_for_status()
    aside = http.get(f"{s.url('conn')}/api/aside").json()
    [out] = aside["shelved"]
    assert (out["alarm"], out["reason"], out["case_id"]) == ("sensor-silent", why, case["id"]), out
    [told] = http.get(f"{s.url('conn')}/api/handover", params={"viewer": "adam"}).json()["draft"]["aside"]
    assert (told["kind"], told["case_id"], told["limits"]) == ("deferred", case["id"], [limit]), told
    step("adam put it off in Conn: the sensor's alarm is out of service with that reason, and a handover says so, with the limit")
    run([(10, 68.0)], t0 + pd.Timedelta(hours=13))
    assert silence(13.2) == []
    until("the alert to clear", lambda: [a["state"] for a in s.case(case["id"])["alerts"]] == ["cleared"])
    assert s.case(case["id"])["state"] == "open" and datetime.now(UTC) < due
    step("readings return: Sigint closed the alert, and the case stays open, for the repair is still to do")
    late = until("the repair to be late", lambda: next((t for t in s.case(case["id"])["tasks"] if t["escalated"]), None), 45)
    assert datetime.now(UTC) >= due and why in late["mark"], late
    until("its page", lambda: next((x for x in PAGES[n:] if x.get("title") == f"Overdue: {case['title']}"), None))
    aside = http.get(f"{s.url('conn')}/api/aside").json()
    assert aside["shelved"] == aside["deferrals"] == [], aside
    step(f"on its day the deferral ended by itself: '{late['title']}' is late, and the phone said so")
    while task := next((t for t in s.case(case["id"])["tasks"] if t["state"] in ("ready", "claimed")), None):
        said = {"decision": {"decided": "Replaced the sensor"}} if task["decision"] else {}
        s.act("complete_task", task["id"], "adam", **said).raise_for_status()
    until("the case to close", lambda: s.case(case["id"])["state"] != "open")
    step("adam replaced it, and closed the case")
    owed = http.get(f"{s.url('conn')}/api/panels/retrospectives").json()
    assert not owed["error"] and owed["rows"] == [], owed  # relay#59
    step("none of these was a big case, so nobody is asked what they learned from it")

    section("The kitchen's sensor is swapped")
    ha = load_module(HERE / "ha_registry.py")
    reg = copy.deepcopy(ha.read_dir(HERE / "sample" / "ha-lake"))

    def sync_registry() -> str:
        src = ha.records("lake", reg)
        s.http.post(f"{s.url('lattice')}/api/ns/{s.ns}/sync", json={"sources": [src]}, timeout=60).raise_for_status()
        row = next(r for r in sg.sync() if r.get("asset") == "lake-kitchen")
        assert row["entity"] == room.entity and "note" not in row, row
        return str(sg.registry.get("lake-kitchen").tags["temperature"])

    old = next(d for d in reg["device_registry"] if d["name"] == "Kitchen Sensor")
    reg["device_registry"].append({**old, "id": "new-sensor", "name": "New Sensor", "identifiers": [["ecobee", "new"]]})
    ent = next(e for e in reg["entity_registry"] if e["entity_id"] == "sensor.kitchen_temperature")
    reg["entity_registry"].append({**ent, "entity_id": "sensor.new_temperature", "device_id": "new-sensor", "unique_id": "new"})
    assert sync_registry() == tag
    step("a second temperature sensor in the kitchen changes nothing: Sigint keeps the one it reads")
    next(a for a in reg["area_registry"] if a["area_id"] == "kitchen")["temperature_entity_id"] = "sensor.new_temperature"
    new = sync_registry()
    assert new == "lake/sensor.new_temperature", new
    step(f"named as the area's temperature sensor in Home Assistant, it takes over: lake-kitchen reads {new}")
    before = {e.id for e in log.all()}
    run([(20, 68.0), (25, 57.0)], t0 + pd.Timedelta(hours=14), new)
    ev = next(e for e in log.all() if e.id not in before)
    assert ev.open and ev.asset == "lake-kitchen" and ev.entity == room.entity
    swapped = s.case_for(ev.id)
    until("its page", lambda: next((x for x in PAGES if swapped["id"] in json.dumps(x)), None))
    step("the kitchen gets cold again: the same alarm opens, on the same Lattice entity")

    section("The front door opens and closes")
    n = len(PAGES)

    def says(old: str, new: str) -> None:  # what Relay's Home Assistant bridge publishes
        attrs = {"device_class": "door", "friendly_name": "Front Door"}
        data = {
            "entity_id": "binary_sensor.front_door",
            "old_state": {"state": old},
            "new_state": {"state": new, "attributes": attrs},
            "component": "door",
            "quality": "bad" if new == "unavailable" else "good",
        }
        http.post(f"{s.url('relay')}/api/publish", json={"kind": "ha.state.changed", "data": data}).raise_for_status()

    def quiet(title: str) -> dict[str, Any]:
        page = until(f"'{title}'", lambda: next((x for x in PAGES[n:] if x.get("title") == title), None))
        assert page["data"]["push"] == {"interruption-level": "passive"}, page
        return dict(page)

    opened = len(http.get(f"{s.url('dispatch')}/cases").json())
    for old, new in (("off", "unavailable"), ("unavailable", "off"), ("off", "on"), ("on", "off")):
        says(old, new)
    first_page, last_page = quiet("Front Door opened"), quiet("Front Door closed")
    assert first_page["data"]["tag"] != last_page["data"]["tag"]  # the second doesn't replace the first
    assert len(PAGES) == n + 2 and len(http.get(f"{s.url('dispatch')}/cases").json()) == opened
    step("one quiet page each and no case; the sensor dropping out and coming back sent nothing")

    from sigint.assets import check_conditions, check_held

    def left(asset: str, tag: str, away: float, back: float, hours: float, minutes: int) -> str:
        """The tag says ``away`` once and no more; its alarm opens after ``minutes``, and closes when it says ``back``."""
        t = t0 + pd.Timedelta(hours=hours)
        have = len(PAGES)
        before = {e.id for e in log.all()}
        sg.replay(pd.DataFrame({tag: [back, away]}, index=[t - pd.Timedelta(hours=1), t]), None, None)

        def later(m: float) -> None:  # what Sigint's runner does on every pass
            a = sg.registry.get(asset)
            check_held(a, t + pd.Timedelta(minutes=m), log)
            sg.registry.put(a)

        later(minutes - 1)
        assert not [e for e in log.all() if e.id not in before]
        later(minutes + 1)
        ev = next(e for e in log.all() if e.id not in before)
        case = s.case_for(ev.id)
        page = until("its page", lambda: next((x for x in PAGES[have:] if case["id"] in json.dumps(x)), None))
        assert page["data"]["push"]["interruption-level"] != "passive", page
        sg.replay(pd.DataFrame({tag: [back]}, index=[t + pd.Timedelta(minutes=minutes + 5)]), None, None)
        until("the case to close", lambda: http.get(f"{s.url('dispatch')}/cases/{case['id']}").json()["state"] != "open")
        return str(page["title"])

    title = left("lake-front-door", "lake/binary_sensor.front_door", 1, 0, 15, 10)
    step(f"left open, with no other reading: after 10 minutes the phone rang with '{title}', and shutting it closed the case")

    section("The power goes out")
    title = left("lake-ups", "lake/sensor.ups_status_data", 0, 1, 15, 2)
    step(f"on battery for 2 minutes: the phone rang with '{title}', and power coming back closed the case")
    n, cut, before = len(PAGES), t0 + pd.Timedelta(hours=17), {e.id for e in log.all()}  # relay#54
    until_ = datetime.now(UTC) + timedelta(seconds=20)
    s.act("shelve_alarm", "power-out", "adam", until=until_.isoformat(), reason="Testing the breaker").raise_for_status()
    ups = "lake/sensor.ups_status_data"
    sg.replay(pd.DataFrame({ups: [1, 0]}, index=[cut - pd.Timedelta(minutes=10), cut]), None, None)
    a = sg.registry.get("lake-ups")
    check_held(a, cut + pd.Timedelta(minutes=3), log)
    sg.registry.put(a)
    ev = next(e for e in log.all() if e.id not in before)
    until("the shelf to hear it", lambda: any(x["on"] for x in http.get(f"{s.url('conn')}/api/aside").json()["shelved"]), 15)
    rang = s.pager.rings(n)  # not the last page being taken away, which comes just after its case closed
    assert not rang and not [c for c in s.cases() if (c.get("data") or {}).get("alert_id") == ev.id], rang
    step("the alarm is shelved while adam tests the breaker: Sigint opened it, and nobody was paged")
    back = s.case_for(ev.id, 45)
    assert datetime.now(UTC) >= until_ and http.get(f"{s.url('conn')}/api/aside").json()["shelved"] == []
    until("its page", lambda: next((x for x in PAGES[n:] if back["id"] in json.dumps(x)), None))
    step("its time was up with the power still out: it came back by itself, opened its case and rang")
    sg.replay(pd.DataFrame({ups: [1]}, index=[cut + pd.Timedelta(minutes=5)]), None, None)
    until("the case to close", lambda: s.case(back["id"])["state"] != "open")

    section("The wall power goes out, and the UPS is on a power station that hides it")
    ping = "lake/binary_sensor.ping_"
    by = {"speaker": f"{ping}bedroom_homepod", "thermostat": f"{ping}downstairs_thermostat", "router": f"{ping}eero"}
    cut, n, had = t0 + pd.Timedelta(hours=16), len(PAGES), {e.id for e in log.all()}

    def pings(minute: float, looks: float, **says: float) -> list[Any]:
        """What the pings say at ``minute``, if anything, then Sigint looking at ``looks``. Returns the alarm's events."""
        if says:
            sg.replay(pd.DataFrame({by[k]: [v] for k, v in says.items()}, index=[cut + pd.Timedelta(minutes=minute)]), None, None)
        a = sg.registry.get("lake-wall-power")
        check_conditions(a, cut + pd.Timedelta(minutes=looks), log)
        sg.registry.put(a)
        return [e for e in log.all() if e.id not in had and e.asset == "lake-wall-power"]

    assert not pings(-60, -55, speaker=1, thermostat=1, router=1)
    # all restart, and the two find the Wi-Fi again 4 minutes after the router is back
    assert not pings(0, 1, speaker=0, thermostat=0, router=0) and not pings(3, 6.9, router=1)
    assert not pings(7, 9, speaker=1, thermostat=1)
    step("the router restarting, and the two on wall power slow to come back, said nothing")
    assert not pings(10, 30, speaker=0) and not pings(30, 31, speaker=1)
    assert not pings(32, 52, thermostat=0) and not pings(52, 53, thermostat=1)
    step("either of the two down on its own for 20 minutes said nothing")
    assert not pings(60, 64.9, speaker=0, thermostat=0)
    [ev] = pings(60, 65.1)
    assert ev.open, ev
    case = s.case_for(ev.id)
    page = until("its page", lambda: next((x for x in PAGES[n:] if case["id"] in json.dumps(x)), None))
    assert "probably" in page["title"] and page["data"]["push"]["interruption-level"] != "passive", page
    assert page["title"] == "The wall power is probably out", page
    [ev] = pings(90, 91, thermostat=1)
    assert not ev.open
    until("the case to close", lambda: s.case(case["id"])["state"] != "open")
    step(f"both down for 5 minutes: the phone rang with '{page['title']}', and one coming back closed the case")
    untold = SimpleNamespace(record=lambda *a, **k: None)  # a door's silence is drilled below, page and all
    for asset, at in {"lake-bedroom-speaker": 60, "lake-downstairs-thermostat": 90, "lake-main-router": 3}.items():
        a, heard = sg.registry.get(asset), cut + pd.Timedelta(minutes=at)  # each heard within the hour, then not for a day
        assert check_silence(a, heard + pd.Timedelta(hours=23.9), untold) == [], asset
        assert check_silence(a, heard + pd.Timedelta(hours=24.1), untold) == ["connectivity"], asset
    step("any of the three unheard for a day is noticed, since without it the alarm can't go off")

    section("The fridge warms up and settles")
    title = left("lake-kitchen-fridge", "lake/sensor.kitchen_fridge_temperature", 10, 3, 15, 20)
    said = next(str(x["message"]) for x in reversed(PAGES) if x.get("title") == title)
    assert said.startswith("10 °") and "above 7 since" in said, said
    step(f"at 10 with no other reading: after 20 minutes the phone rang with '{title}', '{said}'")

    section("The front door's sensor stops working")
    n = len(PAGES)
    door, last = "lake/binary_sensor.front_door", t0 + pd.Timedelta(hours=40)

    def door_silence(hours: float) -> list[str]:
        return list(check_silence(sg.registry.get("lake-front-door"), last + pd.Timedelta(hours=hours), log))

    # shut and unused for a day: Relay still reads it each hour, so nothing is wrong
    sg.replay(pd.DataFrame({door: 0}, index=pd.date_range(last - pd.Timedelta(hours=24), last, freq="1h")), None, None)
    assert door_silence(0.9) == [] and door_silence(23.9) == []
    assert door_silence(24.1) == ["door"]  # unavailable since: Relay's historian bridge has nothing to write
    page = quiet("A sensor went quiet at lake")
    assert "Front Door" in page["message"], page
    ev = next(e for e in log.all() if e.asset == "lake-front-door" and e.monitor == "silent:door")
    assert door_silence(30) == ["door"]
    assert not [c for c in http.get(f"{s.url('dispatch')}/cases").json() if (c.get("data") or {}).get("alert_id") == ev.id]
    sg.replay(pd.DataFrame({door: [0]}, index=[last + pd.Timedelta(hours=31)]), None, None)
    assert door_silence(31.1) == [] and not log.get(ev.id).open
    said = [x["title"] for x in PAGES[n:] if x.get("title") == page["title"]]
    assert len(said) == 1, said
    step(f"unused for a day it says nothing; unavailable for a day, one quiet page and no case: '{page['message']}'")

    section("A cold night outside")
    n = len(PAGES)
    run([(20, 45.0), (40, 38.0)], t0 + pd.Timedelta(hours=16), "lake/sensor.outdoor_temperature")
    page = quiet("Cold outside at lake")
    ev = next(e for e in log.all() if e.asset == "lake-outside")
    assert not [c for c in http.get(f"{s.url('dispatch')}/cases").json() if (c.get("data") or {}).get("alert_id") == ev.id]
    step(f"one quiet page and no case: '{page['message']}'")

    section("The bedroom's sensor goes silent")
    n = len(PAGES)
    bedroom = sg.registry.get("lake-bedroom")
    began = pd.Timestamp(bedroom.watched_since or bedroom.created, unit="s", tz="UTC")  # it never had a reading
    assert check_silence(bedroom, began + pd.Timedelta(hours=5.5), log) == []
    assert check_silence(bedroom, began + pd.Timedelta(hours=6.1), log) == ["temperature"]
    page = quiet("A sensor went quiet at lake")
    ev = next(e for e in log.all() if e.asset == "lake-bedroom")
    assert not [c for c in http.get(f"{s.url('dispatch')}/cases").json() if (c.get("data") or {}).get("alert_id") == ev.id]
    step(f"no alarm reads it, so one quiet page and no case: '{page['message']}'")

    section("A person makes an alarm in Conn")
    conn = s.url("conn")

    def asks(path: str, **q: str) -> Any:
        r = http.get(f"{conn}/api/{path}", params=q)
        assert r.status_code == 200, r.text
        return r.json()

    def saves(action: str, to: str = "freezer-warm-by-hand", **fields: Any) -> dict[str, Any]:
        r = s.act(action, to, "adam", **fields)
        assert r.status_code == 200, r.text
        return dict(r.json())

    thing = next(x for x in asks("things", q="chest freezer") if x["kind"] == "device")
    has = asks("readings", entity=thing["id"], namespace=thing["namespace"])
    reading = next(x for x in has["readings"] if x["role"] == "temperature")
    hears = asks("hears", site=has["site"])
    assert "eng" in [r["role"] for r in hears["roles"]], hears
    rule = {"trigger": hears["triggers"][0]["name"], "to": "eng", "quiet": False}
    alarm = {k: has[k] for k in ("entity", "namespace", "tag_scheme", "role_attribute")} | {
        "role": "temperature", "limit": {"high": 10, "on_delay": "10min"}, "summary": "The chest freezer is warming up",
        "consequence": "The food spoils", "response": "Check that the lid is shut", "severity": "major", "respond_within": "2h",
    }  # fmt: skip
    trial = alarm | {"stage": "trial", "trial_until": f"{pd.Timestamp.now(tz='UTC') + pd.Timedelta(days=7):%Y-%m-%dT%H:%M:%SZ}"}
    for dry_run in (True, False):  # as the page does: both checked, then who hears, then the alarm
        told = saves("save_recipient", rule=rule, dry_run=dry_run)
        saved = saves("save_alarm", alarm=trial, dry_run=dry_run)
    sg.reread()
    n, before, cases = len(PAGES), {e.id for e in log.all()}, len(http.get(f"{s.url('dispatch')}/cases").json())
    warm = t0 + pd.Timedelta(hours=17)
    run([(20, -4.0), (15, 14.0)], warm - pd.Timedelta(hours=2), reading["tag"])
    [ev] = [e for e in log.all() if e.id not in before]
    assert not ev.sent and [t["event"] for t in asks("alarms/freezer-warm-by-hand")["alarm"]["times"]] == [ev.id]
    run([(20, -4.0)], warm - pd.Timedelta(minutes=85), reading["tag"])

    saved = saves("save_alarm", alarm=alarm, version=saved["version"])
    assert (saved["status"], saved["class"], saved["stage"]) == ("active", "alarm", "on"), saved
    sg.reread()
    step(f"{thing['name']}: {reading['tag']} above 10 °F for 10 minutes pages eng, with no file edited and nothing restarted")

    before = {e.id for e in log.all()}
    run([(20, -4.0), (15, 14.0)], warm, reading["tag"])
    [ev] = [e for e in log.all() if e.id not in before]
    case = s.case_for(ev.id)
    assert case["title"] == alarm["summary"] and [t["queue"] for t in s.case(case["id"])["tasks"]] == ["eng"], s.case(case["id"])
    page = until("its page", lambda: next((x for x in PAGES[n:] if case["id"] in json.dumps(x)), None))
    # the trial's would have come first, so by now it would be here
    assert len(PAGES) == n + 1 and len(http.get(f"{s.url('dispatch')}/cases").json()) == cases + 1, PAGES[n:]
    step("on trial it would have gone off once, which Conn lists and nobody was told")
    step(f"it went off: one case in eng's queue, and the phone rang with '{page['title']}'")
    run([(20, -4.0)], warm + pd.Timedelta(minutes=35), reading["tag"])
    until("the case to close", lambda: s.case(case["id"])["state"] != "open")

    saves("remove_alarm", version=saved["version"])
    saves("remove_recipient", version=told["version"])
    assert asks("alarms") == {"alarms": [], "errors": {}}
    rules = http.get(f"{s.url('dispatch')}/api/recipients")
    assert rules.status_code == 200 and rules.json() == [], rules.text  # one would speak for the next alarm with that id
    before = {e.id for e in log.all()}
    run([(15, 14.0)], warm + pd.Timedelta(hours=2), reading["tag"])
    assert not [e for e in log.all() if e.id not in before]
    step("cold again: the case closed. Taken away in Conn, the alarm says nothing more")

    section("A person finds what the site came with, and changes it")
    note, cold = "page:cold-night", "lake-outside:limits:temperature"
    listed = asks("site-alarms")
    assert listed["errors"] == {}
    rows = {r["id"]: r for r in listed["site"] + listed["rules"]}
    known = {note, "page:door-opened", "trigger:sigint-alarms", cold, "lake-front-door:limits:door", "lake-wall-power:conditions"}
    assert known <= set(rows), sorted(rows)
    outside, night = "lake/sensor.outdoor_temperature", t0 + pd.Timedelta(hours=17)

    def cold_spell(hours: float) -> list[Any]:
        """Warm for long enough to close the last one, then 38 °F for 40 minutes, then warm: what that opens."""
        before = {e.id for e in log.all()}
        run([(90, 45.0), (40, 38.0), (60, 45.0)], night + pd.Timedelta(hours=hours), outside)
        return [e for e in log.all() if e.id not in before]

    n = len(PAGES)
    off = saves("change_rule", note, change={"on": False}, version=rows[note]["version"])["rule"]
    assert not off["on"] and len(cold_spell(0)) == 1
    time.sleep(3)  # Dispatch goes by the rule as it is when it reads the alert, so let it read this one
    assert not [x for x in PAGES[n:] if x.get("title") == "Cold outside at lake"], PAGES[n:]
    assert saves("restore_rule", note, version=off["version"])["rule"]["on"]
    lower = saves("change_alarm", cold, change={"low": 30, "summary": "It is below 30 outside"}, version=rows[cold]["version"])
    sg.reread()
    assert lower["settings"]["low"] == 30 and cold_spell(4) == []
    onboard = next(r for r in asks("site-alarms")["site"] if r["id"] == cold)
    assert (onboard["own"]["low"], onboard["settings"]["low"], onboard["by"]) == (40, 30, "adam"), onboard
    assert saves("restore_alarm", cold, version=lower["version"])["settings"]["low"] == 40
    sg.reread()
    assert len(cold_spell(8)) == 1
    quiet("Cold outside at lake")
    assert len([x for x in PAGES[n:] if x.get("title") == "Cold outside at lake"]) == 1, PAGES[n:]
    step("the note was off for one cold spell and the limit lower for the next, so only the third sent a page")

    section("A person changes how they are reached")

    def doubts() -> set[str]:
        return {r["warning"] for r in asks("on-call") if r["warning"]}

    old, new = "mobile_app_adams_phone", "mobile_app_adams_new_phone"
    assert [(w["address"], w["state"]) for w in asks("reach")["ways"]] == [(old, "untested")]
    until("Conn to doubt that pages arrive", lambda: doubts() == {"adam: no test page has arrived yet"})

    def mine(action: str, **fields: Any) -> dict[str, Any]:
        r = s.act(action, "adam", "adam", **fields)
        assert r.status_code == 200, r.text
        return dict(r.json())

    kept = mine("save_reach", reach={"ways": [{"channel": "homeassistant", "address": new}]}, version=0)
    n = len(PAGES)
    sent = mine("test_reach", channel="homeassistant", address=new)
    [page] = [p for p in PAGES[n:] if sent["test"] in json.dumps(p)]  # a note about the last case may come between
    assert sent["sent"] and page["service"] == new and page["data"]["url"].endswith(f"/m/#/reach/{sent['test']}"), page
    assert asks("reach")["reached"] == "untested"  # the service took it, which nobody has seen yet
    mine("confirm_reach", test=sent["test"])
    assert asks("reach")["reached"] == "confirmed"
    until("Conn's warning to go", lambda: not doubts())
    step("a test page rang the new phone, and saying it arrived took Conn's warning away")
    n = len(PAGES)
    title = left("lake-ups", "lake/sensor.ups_status_data", 0, 1, 20, 2)
    # a note that the case before it cleared may still go to the old phone, which rang for it
    assert {p["service"] for p in PAGES[n:] if title in p["title"]} == {new}, PAGES[n:]
    step(f"'{title}' rang only the new phone, with no file edited and nothing restarted")
    mine("clear_reach", version=kept["version"])
    assert asks("reach")["ways"][0]["address"] == old

    section("A person makes an alarm on two things, unless a third")

    def reads(q: str, role: str) -> tuple[dict[str, Any], str]:
        """The thing Lattice has for ``q``, as a condition names it, and the tag its ``role`` is read from."""
        for thing in asks("things", q=q):
            has = asks("readings", entity=thing["id"], namespace=thing["namespace"])
            if got := [x["tag"] for x in has["readings"] if x["role"] == role]:
                return {k: has[k] for k in ("entity", "namespace", "tag_scheme", "role_attribute")}, got[0]
        raise AssertionError(f"nothing called {q} has a {role}")

    (front, door_tag), (outside, cold_tag) = reads("front door", "door"), reads("outdoor temperature", "temperature")
    ups_tag = sg.registry.get("lake-ups").tags
    ups_role, ups_tag = next((r, t) for r, t in ups_tag.items() if t == "lake/sensor.ups_status_data")
    ups = sg.registry.get("lake-ups").entity
    both = {"all": [
        {"entity": front["entity"], "role": "door", "high": 0.5, "holds": True, "on_delay": "3min"},
        {"entity": outside["entity"], "role": "temperature", "low": 32, "on_delay": "5min"},
        {"not": {"entity": ups, "role": ups_role, "low": 0.5, "holds": True}},
    ]}  # fmt: skip
    alarm = {k: v for k, v in front.items() if k != "entity"} | {
        "conditions": both, "summary": "The door is open and it is freezing", "response": "Shut it", "respond_within": "1h",
    }  # fmt: skip
    name = "door-open-and-freezing"
    told = saves("save_recipient", name, rule=rule)
    saved = saves("save_alarm", name, alarm=alarm)
    assert (saved["status"], saved["entity"]) == ("active", front["entity"]), saved
    sg.reread()
    n, before, start = len(PAGES), {e.id for e in log.all()}, t0 + pd.Timedelta(hours=75)

    def hears_of(**tags: list[tuple[float, float]]) -> list[Any]:
        """Readings as ``(minute, value)``, each at its own time. Returns the alarm's events."""
        by = {"door": door_tag, "cold": cold_tag, "ups": ups_tag}
        cols = {by[k]: pd.Series({start + pd.Timedelta(minutes=m): v for m, v in x}) for k, x in tags.items()}
        sg.replay(pd.DataFrame(cols).sort_index(), None, None)
        return [e for e in log.all() if e.id not in before and e.asset == saved["asset"]]

    # freezing for 5 minutes at 5, and the door open for 3 at 5, but the house is on battery until 6
    assert not hears_of(door=[(-10, 0), (2, 1)], cold=[(-10, 45.0), (0, 30.0), (5.5, 30.0)], ups=[(-10, 1), (4.5, 0)])
    [ev] = hears_of(cold=[(7, 30.0)], ups=[(6, 1)])
    assert ev.open and pd.Timestamp(ev.start) == start.tz_localize("UTC") + pd.Timedelta(minutes=6), ev
    assert [(c["true"], c["met"]) for c in ev.conditions] == [(True, True), (True, True), (False, True)], ev.conditions
    case = s.case_for(ev.id)
    page = until("its page", lambda: next((x for x in PAGES[n:] if case["id"] in json.dumps(x)), None))
    said = http.get(f"{s.url('relay')}/api/messages", params={"subject": "sigint.*.alert.opened", "limit": 1000}).json()
    [sent] = [m["data"] for m in said if m["data"]["alert_id"] == ev.id]
    assert [(c["name"], c["met"]) for c in sent["conditions"]] == [(c["name"], True) for c in ev.conditions], sent
    [ev] = hears_of(door=[(9, 0)])
    assert not ev.open
    until("the case to close", lambda: s.case(case["id"])["state"] != "open")
    step(f"it went off once both had lasted and the power was back: '{page['title']}', and shutting the door closed the case")
    # five hours on the door opens again, and nothing has said how cold it is since
    [ev] = hears_of(door=[(300, 1)], ups=[(300, 1), (306, 1)])
    now = asks(f"alarms/{name}")["alarm"]
    assert not ev.open and now["unsure"] and [c["true"] for c in now["conditions"]] == [True, None, False], now
    hears_of(door=[(307, 0)])
    step(f"with the thermometer silent it opens nothing, and Conn says why: '{now['note']}'")
    saves("remove_alarm", name, version=saved["version"])
    saves("remove_recipient", name, version=told["version"])

    section("The house goes from home to away")

    began = pd.Timestamp.now(tz="UTC").floor("min") - pd.Timedelta(hours=5)  # every minute here is one that was
    clock, sigints = {"minute": 0.0}, sg.runner.modes.now

    def reaches(minute: float) -> None:
        """For Sigint it is at least this minute now."""
        clock["minute"] = max(clock["minute"], minute)

    sg.runner.modes.now = lambda: began + pd.Timedelta(minutes=clock["minute"])

    def house(mode: str, minute: float) -> dict[str, Any]:
        """What Relay's Home Assistant bridge publishes when a person picks a mode."""
        reaches(minute)
        new = {"state": mode, "attributes": {"options": ["home", "away", "asleep"]}}
        data = {"entity_id": "input_select.house_mode", "old_state": None, "new_state": new}
        data |= {"component": "input_select", "quality": "good"}
        said = {"kind": "ha.state.changed", "data": data, "time": (began + pd.Timedelta(minutes=minute)).isoformat()}
        http.post(f"{s.url('relay')}/api/publish", json=said).raise_for_status()
        return dict(until(f"mode {mode}", lambda: next((m for m in asks("modes") if m["mode"] == mode), None)))

    def door(*x: tuple[float, float]) -> dict[str, Any]:
        """The door says each ``(minute, value)``. Returns the newest event of each of the alarms."""
        reaches(x[-1][0])
        sg.replay(pd.DataFrame({door_tag: {began.tz_localize(None) + pd.Timedelta(minutes=m): v for m, v in x}}), None, None)
        return {a: next(iter(log.query(asset=made[a][1]["asset"])), None) for a in made}

    def goes(ev: dict[str, Any], *names: str) -> dict[str, dict[str, Any]]:
        """The case of each, once it was paged, those of one moment in one page. No other alarm has told anybody of its event."""
        cases = {n: s.case_for(ev[n].id) for n in names}
        for c in cases.values():
            until("its page", lambda c=c: any(p["state"] == "sent" for p in s.case(c["id"])["pages"]))
        assert {n for n, e in ev.items() if e is not None and e.open and not e.held} == set(names), ev
        return cases

    def closed(cases: dict[str, dict[str, Any]]) -> None:
        for c in cases.values():
            until("the case to close", lambda c=c: s.case(c["id"])["state"] != "open")

    assert house("home", 0)["modes"] == ["home", "away", "asleep"]
    made: dict[str, tuple[Any, Any]] = {}
    for name, modes, summary in (("open-while-home", ["home"], "Someone left the front door open"),
                                 ("open-while-away", ["away"], "The front door is open and nobody is home"),
                                 ("open-always", [], "The front door is open")):  # fmt: skip
        alarm = front | {"role": "door", "limit": {"high": 0.5, "holds": True, "on_delay": "3min"}, "modes": modes,
                         "summary": summary, "response": "See who it is", "respond_within": "30min"}  # fmt: skip
        told = saves("save_recipient", name, rule=rule)
        made[name] = told, saves("save_alarm", name, alarm=alarm)
        asset = sg.registry.get(made[name][1]["asset"])
        asset.watched_since = began.timestamp()  # it was there all along
        sg.registry.put(asset)
    sg.reread()
    shown = {a["id"]: a.get("suppressed") for a in asks("alarms")["alarms"]}
    assert shown["open-while-home"] is None and shown["open-while-away"]["mode"] == "home", shown
    door((5, 0), (10, 1), (12, 1))
    ev = door((14, 1))
    at_home = goes(ev, "open-while-home", "open-always")
    step(f"at home the open door pages '{at_home['open-while-home']['title']}', and the alarm for an empty house tells nobody")

    house("away", 15)
    ev = {a: until("it to be told", lambda e=e: (r := log.get(e.id)) and not r.held and r) for a, e in ev.items()}
    late = goes(ev, *ev)  # somebody was told of the first already, and it is still open
    step(f"everyone leaves with the door still open: '{late['open-while-away']['title']}' pages at that moment")
    door((16, 0))
    closed(late)
    ev = door((100, 0), (110, 1), (114, 1))
    away = goes(ev, "open-while-away", "open-always")
    assert ev["open-while-home"].held and away["open-while-away"]["id"] != late["open-while-away"]["id"], ev
    step("while away it is the other way around, and the alarm for every mode paged both times")
    door((120, 0))
    closed(away)

    house("home", 220)  # before Sigint looks again
    ev = door((200, 0), (205, 1), (210, 0))
    brief = s.case_for(ev["open-while-away"].id)
    assert not ev["open-while-away"].open and brief["id"] != away["open-while-away"]["id"], ev
    until("the case to close", lambda: s.case(brief["id"])["state"] != "open")
    said = http.get(f"{s.url('relay')}/api/messages", params={"subject": "relay.*.mode.changed"}).json()
    assert [(m["data"]["was"], m["data"]["mode"]) for m in said] == [(None, "home"), ("home", "away"), ("away", "home")], said
    sg.runner.modes.now = sigints
    step("the door opened while they were away and somebody is home before Sigint looks: that is told all the same")
    for name, (told, saved) in made.items():
        saves("remove_alarm", name, version=saved["version"])
        saves("remove_recipient", name, version=told["version"])

    section("Alarm KPIs")
    k = sg.kpis()
    kc = next(r for r in k["records"] if r["record"] == "kitchen-cold")
    assert (kc["true"], kc["false"]) == (1, 1), kc
    step(
        f"kitchen-cold: {kc['events']} alarms, {kc['true']} true, {kc['false']} false "
        f"(false-alarm rate {kc['false_alarm_rate']:.0%})"
    )
    section("A cold kitchen starts its own steps, and a person adds one")

    def alarm_process() -> dict[str, Any]:
        return dict(asks("processes/kitchen-cold")["process"])

    def changes(action: str, **fields: Any) -> dict[str, Any]:
        r = s.act(action, "kitchen-cold", "adam", **fields)
        assert r.status_code == 200, r.text
        return dict(r.json())

    def goes_off(hours: float) -> dict[str, Any]:
        """The kitchen gets cold, and its case is accepted."""
        before = {e.id for e in log.all()}
        run([(20, 68.0), (25, 57.0)], t0 + pd.Timedelta(hours=hours), "lake/sensor.new_temperature")
        ev = next(e for e in log.all() if e.id not in before)
        case = dict(s.case_for(ev.id))
        s.act("accept_case", case["id"], "adam").raise_for_status()
        return case

    def finishes(case: dict[str, Any]) -> list[str]:
        """The steps a case goes through after it was accepted, each done by adam."""
        while (now := s.case(case["id"]))["state"] == "open":
            task = next(t for t in now["tasks"] if t["state"] in ("ready", "claimed"))
            asked = task["decision"]
            if asked:
                r = s.act("complete_task", task["id"], "adam")
                assert r.status_code == 409 and "decided" in r.text, r.text
            said = {"decision": {"decided": asked["options"][0]}} if asked else {}
            s.act("complete_task", task["id"], "adam", **said).raise_for_status()
        return [t["step"] for t in now["tasks"]]

    run([(30, 68.0)], t0 + pd.Timedelta(hours=21), "lake/sensor.new_temperature")
    until("the kitchen's last case to close", lambda: s.case(swapped["id"])["state"] != "open")
    was = alarm_process()
    assert [p["name"] for p in asks("processes")] == ["alarm", "kitchen-cold", "triage"]
    assert [x["name"] for x in was["steps"]] == ["triage", "heat", "watch"]
    assert [t["alarms"] for t in was["started_by"]] == [["kitchen-cold"]], was
    [trigger] = [r for r in asks("site-alarms")["rules"] if r["id"] == "trigger:sigint-alarms"]
    assert trigger["process"] == "alarm" and trigger["alarms"]["kitchen-cold"]["process"] == "kitchen-cold", trigger
    begun = goes_off(22)
    seen = asks(f"case/{begun['id']}")["case"]
    assert (seen["process"], seen["about"]) == ("kitchen-cold", "Keep the pipes from freezing"), seen
    assert [x["name"] for x in seen["steps"]] == ["triage", "heat", "watch"], seen
    step("the cold kitchen's case has its own steps, all of them on Conn's case page, and Conn says which alarm starts them")
    check = {"name": "check-the-house", "title": "Check the house", "role": "ops", "sla": "1h", "escalate_to": "eng"}
    drafted = [*was["steps"][:2], check, was["steps"][2]]
    kept = changes("save_process", process={"steps": drafted, "stage": "draft"}, version=was["version"])
    assert not kept["problems"] and [x["name"] for x in alarm_process()["steps"]] == ["triage", "heat", "watch"], kept
    lost = [*was["steps"][:2], check | {"role": "opps"}, was["steps"][2]]
    r = s.act("save_process", "kitchen-cold", "adam", process={"steps": lost, "stage": "on"}, version=kept["version"])
    assert r.status_code == 422 and "nobody holds 'opps'" in r.text, r.text
    on = changes("save_process", process={"steps": drafted, "stage": "on"}, version=kept["version"])
    now_on = alarm_process()
    assert (now_on["changed"]["by"], now_on["draft"]) == ("adam", None)
    step("'Check the house' was kept as a draft in Conn, then turned on, with no file edited and nothing restarted")
    assert finishes(begun) == ["triage", "heat", "watch"]
    run([(30, 68.0)], t0 + pd.Timedelta(hours=22, minutes=45), "lake/sensor.new_temperature")
    then = goes_off(25)
    assert finishes(then) == ["triage", "heat", "check-the-house", "watch"]
    step("the case that was open kept its three steps, and the next one went through all four")
    past = http.get(f"{s.url('dispatch')}/decisions", params={"entity": room.entity}).json()
    latest = [(d["decided"], (d["rule"] or {}).get("followed")) for d in past[:2]]
    assert latest == [("Drive out", True)] * 2 and len(past) == 4, past
    step(f"Dispatch lists the {len(past)} decisions about the kitchen, and that the last two followed the playbook")
    run([(30, 68.0)], t0 + pd.Timedelta(hours=25, minutes=45), "lake/sensor.new_temperature")
    changes("restore_process", version=on["version"])
    back = alarm_process()
    assert back["steps"] == was["steps"] and back["changed"] is None

    section("The fridge is taken away while its alarm is on")  # relay#381
    fridge = sg.registry.get("lake-kitchen-fridge")
    warm = pd.date_range(end=pd.Timestamp.now("UTC").floor("min"), periods=60, freq="1min")
    before = {e.id for e in log.all()}
    s.sigint_watches(pd.DataFrame({fridge.tags["temperature"]: [4.0] * 25 + [12.0] * 35}, index=warm))

    def alerts() -> list[dict[str, Any]]:
        got = http.get(f"{s.url('relay')}/api/messages", params={"subject": "sigint.*.alert.*", "limit": 100}).json()
        return [m for m in got if fridge.entity in m["entities"] and m["data"]["alert_id"] not in before]

    ev = until("the warm fridge's alert", lambda: next((m for m in alerts() if m["kind"] == "sigint.alert.opened"), None))
    case = s.case_for(ev["data"]["alert_id"])
    s.act("accept_case", case["id"], "adam").raise_for_status()
    step(f"Sigint, reading the historian on its own schedule, opened '{case['title']}', and adam accepted the case")
    began = time.time()
    r = http.post(
        f"{s.url('lattice')}/api/ns/{s.ns}/edits",
        json={"changes": [{"do": "retire", "thing": fridge.entity}], "by": "adam", "why": "Sold it"},
    )
    r.raise_for_status()
    over = until("the alert to close", lambda: next((m for m in alerts() if m["kind"] == "sigint.alert.closed"), None))
    took = time.time() - began
    assert over["data"]["reason"] == "retired" and took < 30, (over, took)
    watched = {a["id"]: a["status"] for a in http.get(f"{s.url('sigint')}/ops/assets").json()}
    assert watched["lake-kitchen-fridge"] == "paused" and watched["lake-kitchen"] == "active", watched
    step(f"adam retired it in Lattice: {took:.0f} s later Sigint no longer watched it, and closed the alert as retired")
    until("its alert to be over", lambda: [a["state"] for a in s.case(case["id"])["alerts"]] == ["cleared"])

    def shown() -> dict[str, Any]:
        return dict(http.get(f"{s.url('conn')}/api/case/{case['id']}").json()["case"])

    until("Conn to say that it is gone", lambda: shown()["retired"])  # Lattice's word and Sigint's come each on their own
    seen = shown()
    [gone] = seen["retired"]
    assert seen["state"] == "open" and (gone["id"], gone["by"], gone["why"]) == (fridge.entity, "adam", "Sold it"), seen
    step(f"the case stays open for a person, and Conn says on it that {gone['name']} was retired by adam: '{gone['why']}'")
    while task := next((t for t in s.case(case["id"])["tasks"] if t["state"] in ("ready", "claimed")), None):
        s.act("complete_task", task["id"], "adam").raise_for_status()
    until("the case to close", lambda: s.case(case["id"])["state"] == "closed")
    step("adam closed it")

    ended(s)
    measured(s)
    print("The thin loop works.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
