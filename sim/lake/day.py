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
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

import httpx
from inside import (
    MINUTE,
    PIECES,
    SIGINT,
    act,
    answers,
    break_house,
    cases,
    do_step,
    get,
    pages,
    quiet,
    ready,
    step,
    taken_back,
    tell,
)

HOUR = 60 * MINUTE
LOOKS = 5 * MINUTE  # how often Sigint looks: compose.yaml's --every
REPORTS = 4 * MINUTE  # how often a thermometer reports: house.py's DRIFT_S
STEADY = 30 * MINUTE  # how long a thermometer may have said nothing before it died: Home Assistant passes on only changes
SLACK = 3 * MINUTE  # for the messages between the pieces, on a clock where a real second is many
ANSWERS = 2 * MINUTE  # how long the person takes to pick up the phone
WORKS = 3 * MINUTE  # how long they take over each step of a case they accepted
STOPS = 10 * MINUTE  # how long a piece may be away: LAKE_PIECES_AFTER in sim.py
REPEATS, OVERDUE = 5 * MINUTE, 15 * MINUTE  # when an alarm nobody answers rings again: dispatch.lake.yaml

KITCHEN, FRIDGE = "sensor.kitchen_temperature", "sensor.kitchen_fridge_temperature"
BEDROOM, OUTSIDE = "sensor.bedroom_temperature", "sensor.outdoor_temperature"
DOOR, UPS = "binary_sensor.front_door", "sensor.ups_status_data"
SPEAKER, THERMOSTAT = "binary_sensor.ping_bedroom_homepod", "binary_sensor.ping_downstairs_thermostat"  # on wall power
ROUTER = "binary_sensor.ping_eero"  # on the rack's batteries


@dataclass(frozen=True)
class Alarm:
    title: str
    after: float  # its limit's delay in sigint/assets.yaml: it may not ring before
    answer: str = "accept"  # or decline, or ignore
    early: float = 0  # how much before its delay it may come: for silence, which began with the last thing said
    late: float = 0  # how much later it may ring, for what is broken when it is due. Its first page can then be a repeat
    slow: float = 0  # how much later it may close, for what is broken when it is over
    again: bool = False  # it may ring again until the answer gets through, which it can't at first
    label: bool = True  # Sigint hears the answer, since the alarm was its own
    forgets: float = 0  # accepted and then left alone: the phone rings once more, this long after, when its first step is overdue


@dataclass(frozen=True)
class Note:
    title: str
    after: float = 0
    early: float = 0  # as in Alarm
    over: bool = False  # it says that the trouble is over, and is due then
    maybe: float = 0  # it may be this much later, or lost, since what tells of it is down
    rings: bool = False  # with a sound, and still no case: Relay's own page, for when Dispatch can't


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


def opens_unheard(at: float, lasts: float, *expect: Alarm | Note) -> Trouble:
    """A door that opens while what would tell of it is down: the alarm must still come, the note that it opened may not."""
    t = door(at, lasts, *expect)
    t.expect[0] = Note("Front Door opened", maybe=20 * MINUTE)
    return t


def power(at: float, lasts: float, *expect: Alarm | Note) -> Trouble:
    return Trouble(at, lasts, UPS, {"state": "OB DISCHRG"}, {"state": "OL"}, list(expect))


def unreachable(at: float, lasts: float, thing: str, *expect: Alarm | Note) -> Trouble:
    return Trouble(at, lasts, thing, {"state": "off"}, {"state": "on"}, list(expect))


def wall_power(at: float, lasts: float, *expect: Alarm | Note) -> list[Trouble]:
    """What is on wall power is down and the router, on batteries with the UPS, is not."""
    return [unreachable(at, lasts, SPEAKER), unreachable(at, lasts, THERMOSTAT, *expect)]


def silent(at: float, lasts: float, thing: str, *expect: Alarm | Note) -> Trouble:
    return Trouble(at, lasts, thing, {"silent": True}, {"silent": False, "around": None}, list(expect))


def down(at: float, lasts: float, *pieces: str, expect: list[Alarm | Note] | None = None) -> Trouble:
    """Pieces that lose power, and start again."""
    return Trouble(at, lasts, "@" + " ".join(pieces), {}, {}, expect or [])


def stopped(title: str, answer: str = "accept") -> Alarm:
    """What Relay notices of a piece, which Dispatch pages about."""
    return Alarm(title, STOPS, answer, label=False)


def broken(at: float, lasts: float, how: str) -> Trouble:
    """Home Assistant itself, as house.py's /sim/break has it."""
    return Trouble(at, lasts, "!", {"how": how}, {"how": ""})


def kitchen(answer: str = "accept", late: float = 0, slow: float = 0) -> Alarm:
    return Alarm("The kitchen is too cold", 15 * MINUTE, answer, late=late * MINUTE, slow=slow * MINUTE)


def fridge(answer: str = "accept", late: float = 0) -> Alarm:
    return Alarm("Kitchen Fridge is warm", 20 * MINUTE, answer, late=late * MINUTE)


def left_open(answer: str = "accept", late: float = 0, forgets: float = 0) -> Alarm:
    return Alarm("Front Door has been left open", 10 * MINUTE, answer, late=late * MINUTE, forgets=forgets * MINUTE)


def outage(answer: str = "accept", late: float = 0, again: bool = False) -> Alarm:
    return Alarm("The power is out: the UPS is on battery", 2 * MINUTE, answer, late=late * MINUTE, again=again)


def wall_outage(answer: str = "accept", late: float = 0) -> Alarm:
    return Alarm("The wall power is probably out", 5 * MINUTE, answer, late=late * MINUTE)


TROUBLE = [
    cold(1, 9),  # a dip shorter than its limit's 15 minutes
    door(1.2, 1),
    door(1.5, 45, left_open(forgets=10)),  # accepted, and nobody looks at the cameras in time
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
    unreachable(12.2, 20, SPEAKER),  # it updates
    unreachable(13, 4, ROUTER),  # it restarts, and the others take 4 more minutes to find its Wi-Fi
    *wall_power(13, 8),
    *wall_power(13.25, 40, wall_outage()),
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

SERVER = ("nats", "influxdb", "lattice", "relay", "sigint", "dispatch", "conn")
OUTAGES = [
    door(1, 40, left_open()),
    broken(1.05, 1, "down"),  # the connection drops for a moment
    cold(2.5, 75, kitchen(late=15)),
    broken(2.6, 15, "down"),  # nobody can reach Home Assistant, to hear or to page
    door(4.5, 50, left_open(late=10)),
    down(4.55, 10, "relay"),
    warm(6, 80, fridge(late=15)),
    down(6.1, 20, "nats", expect=[Note("NATS stopped", STOPS, rings=True), Note("NATS is back", over=True)]),
    opens_unheard(6.15, 50, left_open(late=15)),
    door(8, 50, left_open(late=15)),
    down(8.05, 20, "sigint", expect=[stopped("Sigint stopped: no alarm can go off until it is back")]),
    power(9.5, 50, outage(late=20)),
    down(9.51, 20, "dispatch", expect=[Note("Dispatch stopped", STOPS, rings=True), Note("Dispatch is back", over=True)]),
    cold(11, 75, kitchen(late=5)),
    down(11.1, 10, "influxdb"),
    door(13, 50, left_open()),
    down(12.9, 60, "lattice", expect=[stopped("Lattice stopped: new readings may come without the name of their thing")]),
    power(14.5, 50, replace(outage(), again=True)),
    # nobody can answer without Conn, so it rings again until it is back
    down(14.51, 35, "conn", expect=[stopped("Conn stopped: pages still come, but can't be answered on the phone", "ignore")]),
    door(16, 60, left_open(late=20)),
    broken(16.1, 20, "mute"),
    warm(17.5, 100, fridge(late=25)),
    down(17.6, 30, *SERVER),  # the power is out for everything, and the fridge warms meanwhile
    down(18.65, 10, "relay"),
    *wall_power(18.7, 50, wall_outage(late=10)),  # the ping that says so is missed, and read again
    cold(20, 50, kitchen(slow=15)),
    down(20.7, 20, *SERVER),  # and it is over before the server is back
]


def change(t: Trouble, starts: bool) -> float:
    """Make it happen, or make it right again; returns when."""
    if t.thing.startswith("@"):
        print(f"@{'kill' if starts else 'start'} {t.thing[1:]}", flush=True)
        return time.time()
    if t.thing == "!":
        return break_house(**(t.wrong if starts else t.right))
    return tell(t.thing, **(t.wrong if starts else t.right))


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
    """Whoever has the phone. A ringing page is answered two minutes later, as the day says, and an accepted case's
    steps are done as they come."""

    def __init__(self, trouble: list[Trouble]) -> None:
        self.trouble = trouble
        self.read = 0
        self.seen: dict[str, Seen] = {}
        self.todo: list[tuple[float, str, str]] = []
        self.strange: list[str] = []
        self.unheard: set[str] = set()  # answered, and Sigint hasn't been told yet
        self.heard: dict[str, str] = {}  # what it was told, by case
        self.done: dict[str, float] = {}  # when an answer got through, by case
        self.busy: dict[str, float] = {}  # the cases with steps to do, and when to look at each again

    def look(self) -> None:
        self.listen()
        self.work()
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
                try:
                    act(action, case, **({"reason": "it was meant to be"} if action == "decline_case" else {}))
                    self.todo.remove((due, action, case))
                    if self.seen[case].alarm.label:
                        self.unheard.add(case)
                    self.done[case] = time.time()
                    if action == "accept_case" and not self.seen[case].alarm.forgets:
                        self.busy[case] = time.time()
                except httpx.HTTPError as e:
                    if not isinstance(e, httpx.HTTPStatusError) or e.response.status_code >= 500:
                        continue  # something is down: try again, as a person would
                    self.todo.remove((due, action, case))
                    self.strange.append(f"{clock(time.time())} Conn refused {action} on {case}: {e.response.text[:200]}")

    def work(self) -> None:
        """Do the next step of each accepted case, in Conn. A step that can't be done now is tried again a minute later, and one
        that never can is overdue in the end, which fails the day."""
        for case in [c for c, at in self.busy.items() if time.time() >= at]:
            self.busy[case] = time.time() + MINUTE
            try:
                if did := do_step(case, WORKS):
                    print(f"    {clock(time.time())}  did    {did}", flush=True)
            except httpx.HTTPError as e:
                print(f"    {clock(time.time())}  a step of {case} couldn't be done yet: {type(e).__name__}", flush=True)

    def listen(self) -> None:
        """Whether Sigint has heard the answers. Looked for at once, since trouble that is back within the hour is the same
        event to Sigint, and its label then names the later case."""
        if not self.unheard:
            return
        try:
            events = get(f"{SIGINT}/ops/events", limit=500)
        except httpx.HTTPError:  # it is down: ask again at the next look
            return
        for e in events:
            for case in [c for c in self.unheard if c in (e["label_note"] or "")]:
                self.unheard.remove(case)
                self.heard[case] = e["label"]

    def expected(self, page: dict[str, Any]) -> tuple[Trouble, Alarm] | None:
        taken = [(s.trouble, s.alarm) for s in self.seen.values()]
        for t in self.trouble:
            for x in t.expect:
                if isinstance(x, Alarm) and page["title"] in titles(x) and (t, x) not in taken and t.began:
                    if -x.early <= when(page) - t.began - x.after <= slack(t) + x.late:
                        return t, x
        return None


def titles(x: Alarm) -> list[str]:
    """What its first page may say. While something is broken that page can be lost, and the repeat gets through."""
    return [x.title, f"Unanswered: {x.title}", f"Overdue: {x.title}"] if x.late else [x.title]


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
            at = change(t, starts)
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
                late = x.maybe + (SLACK if t.thing == DOOR else slack(t))  # a door that opens is told at once, without Sigint
                due = (t.ended if x.over else t.began) + x.after
                hit = next((p for p in unclaimed if p["title"] == x.title and -x.early - 5 <= when(p) - due <= late), None)
                if hit is None and x.maybe:
                    continue
                if hit is None:
                    wrong.append(f"{what}: no page, or not in time")
                    continue
                unclaimed.remove(hit)
                if quiet(hit) == x.rings:
                    wrong.append(f"{what}: it made {'no sound' if x.rings else 'a sound, and is only a note'}")
                continue
            seen = next((s for s in person.seen.values() if s.trouble is t and s.alarm is x), None)
            if seen is None:
                wrong.append(f"{what}: the phone never rang, or not in time")
                continue
            wrong += [f"{what}: {w}" for w in answered(seen, kept.get(seen.case), got, person)]
    wrong += [f"{clock(when(p))} a page for nothing on the day's list: '{p['title']}'" for p in unclaimed]
    wrong += [f"a case for nothing on the day's list: '{c['title']}'" for c in kept.values() if c["id"] not in person.seen]
    return wrong


def answered(s: Seen, case: dict[str, Any] | None, got: list[dict[str, Any]], person: Person) -> list[str]:
    """What went wrong after the phone rang: with its other pages, with what Sigint heard, and with its case."""
    wrong = []
    title, answer, first = s.alarm.title, s.alarm.answer, when(s.page)
    mine = [p for p in got if case_of(p) == s.case]
    rings, notes = [p for p in mine if not quiet(p)], [p["title"] for p in mine if quiet(p)]
    over = [when(p) - s.trouble.ended for p in mine if quiet(p)]
    if answer == "ignore":
        if any((p.get("data") or {}).get("tag") == s.case for p in taken_back()):
            wrong.append("it was taken back, though nobody answered")
        # Dispatch counts the time to respond from when the case opened, and the first page can come a moment after that
        opened = datetime.fromisoformat(case["opened"]).timestamp() if case else first
        due = {title: first, f"Unanswered: {title}": first + REPEATS, f"Overdue: {title}": opened + OVERDUE}
        if [p["title"] for p in rings] != list(due):
            wrong.append(f"nobody answered, and it rang as {[p['title'] for p in rings]}")
        elif late := [p["title"] for p in rings if not -5 <= when(p) - due[p["title"]] <= LOOKS + SLACK]:
            wrong.append(f"nobody answered, and these rang at the wrong time: {late}")
        if notes != [f"Cleared: {title}"]:
            wrong.append(f"nobody answered, and once it was over the phone should have said so once, not {notes}")
        elif not -5 <= over[0] <= slack(s.trouble) + s.alarm.slow:
            wrong.append(f"the phone said it was over {over[0] / MINUTE:.0f} minutes after it was")
    else:
        done, heard = person.done.get(s.case), person.heard.get(s.case)
        after = [p for p in rings if done and when(p) > done + MINUTE]
        if s.alarm.forgets:
            off = [when(p) - (done or 0) - s.alarm.forgets for p in after]
            if [p["title"] for p in after] != [f"Overdue: {title}"] or not -5 <= off[0] <= SLACK:
                wrong.append(
                    f"its first step was left undone, and it then rang as {[p['title'] for p in after]}, not once in time"
                )
            rings, after = [p for p in rings if p not in after], []
        if len(rings) != 1 and not (s.alarm.again or s.alarm.late):  # a page that was held up comes with its repeat
            wrong.append(f"it rang {len(rings)} times, though it was answered after {ANSWERS / MINUTE:.0f} minutes")
        if notes:
            wrong.append(f"it was answered, and still left {notes}")
        if done is None:
            wrong.append("the answer never got through")
        elif after:
            wrong.append(f"it rang {len(after)} more times once it was answered")
        label = "true" if answer == "accept" else "false"
        if heard != label and s.alarm.label:
            wrong.append(f"Sigint should have heard that it was {label}, and heard {heard or 'nothing'}")
    if case is None or not case.get("closed"):
        wrong.append("its case is still open")
    elif answer != "decline":  # declining closes it at once
        took = datetime.fromisoformat(case["closed"]).timestamp() - s.trouble.ended
        if took < -5:
            wrong.append(f"its case closed {-took / MINUTE:.0f} minutes before it was over")
        elif took > slack(s.trouble) + s.alarm.slow:
            wrong.append(f"its case closed {took / MINUTE:.0f} minutes after it was over")
    return wrong


def main() -> int:
    day = {"trouble": TROUBLE, "outages": OUTAGES}[sys.argv[1] if len(sys.argv) > 1 else "trouble"]
    ready()
    step("Sigint is watching the house, and nothing has paged")
    person = Person(day)
    live(day, person)
    wrong = judge(day, person) + [f"{name} isn't answering at the end of the day" for name in PIECES if not answers(name)]
    got = pages()
    want = [x for t in day for x in t.expect]
    counts: Callable[[type], int] = lambda kind: sum(isinstance(x, kind) for x in want)  # noqa: E731
    step(f"the day is over: {len(day)} things went wrong, which should give {counts(Alarm)} alarms and {counts(Note)} notes")
    step(f"the phone got {len(got)} pages, {sum(not quiet(p) for p in got)} of them with a sound, for {len(cases())} cases")
    for w in wrong:
        print(f"  ✗ {w}", flush=True)
    if not wrong:
        step("every alarm reached the phone in time and its case closed, every note came as it should, and nothing else paged")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
