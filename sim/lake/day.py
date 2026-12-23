"""A day at the lake with weeks' worth of trouble in it, and what the phone must and must not get.

``TROUBLE`` is the day. Each entry is something that goes wrong in the house and comes right again, with what should come
of it: an ``Alarm`` (the phone rings in time, one case, closed soon after it is over), a ``Note`` (one page without a
sound and no case), or nothing, for the near misses. The person answers an alarm as its entry says. At the end every page
and every case must belong to an entry: one that belongs to none fails the day, as a missing one does.

The person's delays, the alarms' own limits and every wait are simulated time. Exit 0 when the day passed.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import httpx
from inside import MINUTE, SIGINT, act, cases, get, pages, quiet, ready, step, tell

HOUR = 60 * MINUTE
LOOKS = 5 * MINUTE  # how often Sigint looks: compose.yaml's --every
REPORTS = 4 * MINUTE  # how often a thermometer reports: house.py's DRIFT_S
STEADY = 30 * MINUTE  # how long a thermometer may have said nothing before it died: Home Assistant passes on only changes
SLACK = 3 * MINUTE  # for the messages between the pieces, on a clock where a real second is many
ANSWERS = 2 * MINUTE  # how long the person takes to pick up the phone
REPEATS, OVERDUE = 5 * MINUTE, 15 * MINUTE  # when an alarm nobody answers rings again: dispatch.lake.yaml

KITCHEN, FRIDGE = "sensor.kitchen_temperature", "sensor.kitchen_fridge_temperature"
BEDROOM, OUTSIDE = "sensor.bedroom_temperature", "sensor.outdoor_temperature"
DOOR, UPS = "binary_sensor.front_door", "sensor.ups_status_data"


@dataclass(frozen=True)
class Alarm:
    title: str
    after: float  # its limit's delay in sigint/assets.yaml: it may not ring before
    answer: str = "accept"  # or decline, or ignore
    early: float = 0  # how much before its delay it may come: for silence, which began with the last thing said


@dataclass(frozen=True)
class Note:
    title: str
    after: float = 0
    early: float = 0  # as in Alarm
    over: bool = False  # it says that the trouble is over, and is due then


@dataclass
class Trouble:
    at: float  # hours into the day
    lasts: float  # minutes
    thing: str
    wrong: dict[str, Any]
    right: dict[str, Any]
    expect: list[Alarm | Note] = field(default_factory=list)
    began: float = 0
    ended: float = 0


def cold(at: float, lasts: float, *expect: Alarm | Note, degrees: float = 56) -> Trouble:
    return Trouble(at, lasts, KITCHEN, {"around": degrees}, {"around": None}, list(expect))


def warm(at: float, lasts: float, *expect: Alarm | Note) -> Trouble:
    return Trouble(at, lasts, FRIDGE, {"around": 10}, {"around": None}, list(expect))


def door(at: float, lasts: float, *expect: Alarm | Note) -> Trouble:
    notes = [Note("Front Door opened"), Note("Front Door closed", over=True)]
    return Trouble(at, lasts, DOOR, {"state": "on"}, {"state": "off"}, [*notes, *expect])


def power(at: float, lasts: float, *expect: Alarm | Note) -> Trouble:
    return Trouble(at, lasts, UPS, {"state": "OB DISCHRG"}, {"state": "OL"}, list(expect))


def silent(at: float, lasts: float, thing: str, *expect: Alarm | Note) -> Trouble:
    return Trouble(at, lasts, thing, {"silent": True}, {"silent": False, "around": None}, list(expect))


def kitchen(answer: str = "accept") -> Alarm:
    return Alarm("Kitchen is below 60 °F", 15 * MINUTE, answer)


def fridge(answer: str = "accept") -> Alarm:
    return Alarm("Kitchen Fridge is warm", 20 * MINUTE, answer)


def left_open(answer: str = "accept") -> Alarm:
    return Alarm("Front Door has been left open", 10 * MINUTE, answer)


def outage(answer: str = "accept") -> Alarm:
    return Alarm("The power is out: the UPS is on battery", 2 * MINUTE, answer)


TROUBLE = [
    cold(1, 9),  # a dip shorter than its limit's 15 minutes
    door(1.2, 1),
    door(1.5, 35, left_open()),
    warm(1.6, 12),
    Trouble(2, 240, OUTSIDE, {"around": 30}, {"around": None}, [Note("Cold outside at lake", 30 * MINUTE)]),
    cold(2.2, 70, kitchen()),
    power(2.5, 1),  # a flicker
    door(3, 8),  # shut just in time
    power(3.5, 25, outage()),
    door(3.6, 30, left_open("decline")),  # while the power is out
    warm(4, 80, fridge()),
    cold(4.5, 60, kitchen("decline")),
    *[door(6 + i / 20, 1) for i in range(10)],  # in and out with the shopping: ten times in half an hour
    cold(7, 75, kitchen("ignore")),
    silent(7, 420, BEDROOM, Note("A sensor went quiet at lake", 6 * HOUR, early=STEADY)),
    warm(8.5, 60, fridge("decline")),
    Trouble(9, 60, DOOR, {"state": "unavailable"}, {"state": "off"}),  # its battery is changed
    silent(9.5, 420, KITCHEN, Alarm("Kitchen sensor has stopped reporting", 6 * HOUR, early=STEADY)),
    power(11, 40, outage("ignore")),
    door(12, 45, left_open("ignore")),
    door(14, 25, left_open()),
    door(14.75, 25, left_open()),  # again within the hour
    warm(15, 60, fridge("ignore")),
    *[cold(18 + i / 6, 5) for i in range(8)],  # in and out of the limit for over an hour
    # all at once
    power(20, 90, outage()),
    cold(20.1, 80, kitchen()),
    warm(20.1, 80, fridge()),
    door(20.2, 60, left_open()),
    power(22, 2 / 3),
    door(22.2, 2),
]


@dataclass
class Seen:
    """What came of one alarm that was expected."""

    trouble: Trouble
    alarm: Alarm
    case: str
    page: dict[str, Any]


def when(page: dict[str, Any]) -> float:
    return datetime.fromisoformat(page["at"]).timestamp()


def case_of(page: dict[str, Any]) -> str | None:
    link = str((page.get("data") or {}).get("url") or "")
    return link.rsplit("/", 1)[-1] if "/case/" in link else None


class Person:
    """Whoever has the phone. A ringing page is answered two minutes later, as the day says."""

    def __init__(self, trouble: list[Trouble]) -> None:
        self.trouble = trouble
        self.read = 0
        self.seen: dict[str, Seen] = {}
        self.todo: list[tuple[float, str, str]] = []
        self.strange: list[str] = []
        self.unheard: set[str] = set()  # answered, and Sigint hasn't been told yet
        self.heard: dict[str, str] = {}  # what it was told, by case

    def look(self) -> None:
        self.listen()
        got = pages()
        for page in got[self.read :]:
            print(f"    {clock(when(page))}  {'quiet' if quiet(page) else 'RINGS'}  {page['title']}", flush=True)
            case = case_of(page)
            if case is None or case in self.seen or quiet(page):
                continue
            match = self.expected(page)
            if match is None:
                self.strange.append(f"{clock(when(page))} the phone rang for nothing on the day's list: '{page['title']}'")
                self.seen[case] = Seen(Trouble(0, 0, "", {}, {}), Alarm(page["title"], 0), case, page)
                continue
            self.seen[case] = Seen(*match, case, page)
            if (answer := match[1].answer) != "ignore":
                self.todo.append((when(page) + ANSWERS, f"{answer}_case", case))
        self.read = len(got)
        for due, action, case in list(self.todo):
            if time.time() >= due:
                self.todo.remove((due, action, case))
                try:
                    act(action, case, **({"reason": "it was meant to be"} if action == "decline_case" else {}))
                    self.unheard.add(case)
                except httpx.HTTPStatusError as e:
                    self.strange.append(f"{clock(time.time())} Conn refused {action} on {case}: {e.response.text[:200]}")

    def listen(self) -> None:
        """Whether Sigint has heard the answers. Looked for at once, since trouble that is back within the hour is the same
        event to Sigint, and its label then names the later case."""
        for e in get(f"{SIGINT}/ops/events", limit=500) if self.unheard else []:
            for case in [c for c in self.unheard if c in (e["label_note"] or "")]:
                self.unheard.remove(case)
                self.heard[case] = e["label"]

    def expected(self, page: dict[str, Any]) -> tuple[Trouble, Alarm] | None:
        taken = [(s.trouble, s.alarm) for s in self.seen.values()]
        for t in self.trouble:
            for x in t.expect:
                if isinstance(x, Alarm) and x.title == page["title"] and (t, x) not in taken and t.began:
                    if -x.early <= when(page) - t.began - x.after <= slack(t):
                        return t, x
        return None


def slack(t: Trouble) -> float:
    """How late what comes of it may be: until Sigint looks, and before that until a thermometer reports."""
    return LOOKS + SLACK + (REPORTS if t.thing in (KITCHEN, FRIDGE, BEDROOM, OUTSIDE) else 0)


def clock(at: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(at))


def live(trouble: list[Trouble], person: Person) -> None:
    """Let the day happen."""
    start = time.time()
    todo: list[tuple[float, int, Trouble, bool]] = []
    for i, t in enumerate(trouble):
        todo += [(start + t.at * HOUR, i, t, True), (start + t.at * HOUR + t.lasts * MINUTE, i, t, False)]
    todo.sort(key=lambda x: x[:2])
    end = todo[-1][0] + 40 * MINUTE
    while time.time() < end:
        while todo and time.time() >= todo[0][0]:
            _, _, t, starts = todo.pop(0)
            at = tell(t.thing, **(t.wrong if starts else t.right))
            if starts:
                t.began = at
            else:
                t.ended = at
        person.look()
        time.sleep(10)


def judge(trouble: list[Trouble], person: Person) -> list[str]:
    """What went wrong with the day; nothing, if it passed."""
    wrong = list(person.strange)
    got, kept = pages(), {c["id"]: c for c in cases()}
    unclaimed = [p for p in got if not (case_of(p) and case_of(p) in person.seen)]
    for t in trouble:
        for x in t.expect:
            what = f"{clock(t.began)} '{x.title}'"
            if isinstance(x, Note):
                late = SLACK if t.thing == DOOR else slack(t)  # a door that opens is told at once, without Sigint
                due = (t.ended if x.over else t.began) + x.after
                hit = next((p for p in unclaimed if p["title"] == x.title and -x.early - 5 <= when(p) - due <= late), None)
                if hit is None:
                    wrong.append(f"{what}: no page, or not in time")
                    continue
                unclaimed.remove(hit)
                if not quiet(hit):
                    wrong.append(f"{what}: it made a sound, and is only a note")
                continue
            seen = next((s for s in person.seen.values() if s.trouble is t and s.alarm is x), None)
            if seen is None:
                wrong.append(f"{what}: the phone never rang, or not in time")
                continue
            wrong += [f"{what}: {w}" for w in answered(seen, kept.get(seen.case), got, person.heard.get(seen.case))]
    wrong += [f"{clock(when(p))} a page for nothing on the day's list: '{p['title']}'" for p in unclaimed]
    wrong += [f"a case for nothing on the day's list: '{c['title']}'" for c in kept.values() if c["id"] not in person.seen]
    return wrong


def answered(s: Seen, case: dict[str, Any] | None, got: list[dict[str, Any]], heard: str | None) -> list[str]:
    """What went wrong after the phone rang: with its other pages, with what Sigint heard, and with its case."""
    wrong = []
    title, answer, first = s.alarm.title, s.alarm.answer, when(s.page)
    mine = [p for p in got if case_of(p) == s.case]
    rings, notes = [p for p in mine if not quiet(p)], [p["title"] for p in mine if quiet(p)]
    if answer == "ignore":
        due = {title: 0.0, f"Unanswered: {title}": REPEATS, f"Overdue: {title}": OVERDUE}
        if [p["title"] for p in rings] != list(due):
            wrong.append(f"nobody answered, and it rang as {[p['title'] for p in rings]}")
        elif late := [p["title"] for p in rings if not -5 <= when(p) - first - due[p["title"]] <= LOOKS + SLACK]:
            wrong.append(f"nobody answered, and these rang at the wrong time: {late}")
        if notes != [f"Cleared: {title}"]:
            wrong.append(f"nobody answered, and once it was over the phone should have said so once, not {notes}")
    else:
        if len(rings) != 1:
            wrong.append(f"it rang {len(rings)} times, though it was answered after {ANSWERS / MINUTE:.0f} minutes")
        if notes:
            wrong.append(f"it was answered, and still left {notes}")
        label = "true" if answer == "accept" else "false"
        if heard != label:
            wrong.append(f"Sigint should have heard that it was {label}, and heard {heard or 'nothing'}")
    if case is None or not case.get("closed"):
        wrong.append("its case is still open")
    elif answer != "decline":  # declining closes it at once
        took = datetime.fromisoformat(case["closed"]).timestamp() - s.trouble.ended
        if took < -5:
            wrong.append(f"its case closed {-took / MINUTE:.0f} minutes before it was over")
        elif took > slack(s.trouble):
            wrong.append(f"its case closed {took / MINUTE:.0f} minutes after it was over")
    return wrong


def main() -> int:
    ready()
    step("Sigint is watching the house, and nothing has paged")
    person = Person(TROUBLE)
    live(TROUBLE, person)
    wrong = judge(TROUBLE, person)
    got = pages()
    want = [x for t in TROUBLE for x in t.expect]
    counts: Callable[[type], int] = lambda kind: sum(isinstance(x, kind) for x in want)  # noqa: E731
    step(f"the day is over: {len(TROUBLE)} things went wrong, which should give {counts(Alarm)} alarms and {counts(Note)} notes")
    step(f"the phone got {len(got)} pages, {sum(not quiet(p) for p in got)} of them with a sound, for {len(cases())} cases")
    for w in wrong:
        print(f"  ✗ {w}", flush=True)
    if not wrong:
        step("every alarm reached the phone in time and its case closed, every note was quiet, and nothing else paged")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
