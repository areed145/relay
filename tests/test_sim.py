"""The lake house, simulated (sim/lake): the clock keeps its word, and the files it adds fit the lake's own."""

from __future__ import annotations

import importlib
import os
import re
import runpy
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest
import yaml

from relay.bridges.channels import HomeAssistant, Page

ROOT = Path(__file__).resolve().parents[1]
SIM = ROOT / "sim" / "lake"
DAY = 86400

WAITS = """
import asyncio, datetime, threading, time
def took(wait):
    a, b = time.monotonic(), time.time()
    wait()
    return time.monotonic() - a, time.time() - b
lock = threading.Lock(); lock.acquire()
for wait in (
    lambda: time.sleep(30),
    lambda: threading.Event().wait(30),
    lambda: lock.acquire(timeout=30),
    lambda: asyncio.run(asyncio.sleep(30)),
):
    for s in took(wait):
        assert 30 <= s < 40, s
print(time.time(), datetime.datetime.now(datetime.timezone.utc).timestamp())
"""


@pytest.fixture(scope="module")
def clock(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if sys.platform != "linux" or not shutil.which("cc"):
        pytest.skip("the clock is built for Linux with a C compiler")
    out = tmp_path_factory.mktemp("clock") / "fastclock.so"
    subprocess.run(["cc", "-shared", "-fPIC", "-Wall", "-Wextra", "-Werror", "-o", out, SIM / "fastclock.c", "-ldl"], check=True)
    return out


def test_every_wait_ends_when_the_simulated_clock_says(clock: Path) -> None:
    real = int(time.time())
    env = {"LD_PRELOAD": str(clock), "FASTCLOCK_RATE": "60", "FASTCLOCK_REAL": str(real), "FASTCLOCK_SIM": str(real - DAY)}
    began = time.time()
    r = subprocess.run([sys.executable, "-c", WAITS], env=os.environ | env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert time.time() - began < 15  # two minutes of waiting, at 60 times
    for said in map(float, r.stdout.split()):
        assert abs(said - (real - DAY + (time.time() - real) * 60)) < 60


def test_the_clock_says_what_it_is_missing(clock: Path) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("FASTCLOCK_")} | {"LD_PRELOAD": str(clock)}
    r = subprocess.run([sys.executable, "-c", ""], env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 78 and "FASTCLOCK_RATE" in r.stderr


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor(
    "!", lambda ld, tag, node: (tag, ld.construct_sequence(node) if node.value and node.value != "null" else None)
)


def test_it_only_ever_removes_its_own_containers_and_volumes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "the-real-one")
    compose = runpy.run_path(str(SIM / "sim.py"))["COMPOSE"]
    assert compose[:4] == ["docker", "compose", "-p", "ops-os-sim"]


def test_nothing_in_it_can_be_reached_or_reach_out() -> None:
    top = yaml.load((SIM / "compose.yaml").read_text(), _Loader)  # noqa: S506 - a SafeLoader
    assert top["networks"] == {"default": {"internal": True}}
    for ours, theirs in (("hub.yaml", "deploy/docker-compose.hub.yml"), ("home.yaml", "drill/freezer/compose.yaml")):
        text = (SIM / ours).read_text()
        for block in re.findall(r"^x-.*\n(?: .*\n)*", text, re.MULTILINE):
            assert "!" not in block, f"{ours}: Compose before v5 ignores a !reset or !override that comes from an anchor"
        changed = yaml.load(text, _Loader)["services"]  # noqa: S506
        for name, service in yaml.safe_load((ROOT / theirs).read_text())["services"].items():
            assert name in changed, f"{ours} says nothing about {name}, new in {theirs}"
            if not isinstance(changed[name], dict):  # !reset null: not in the simulation
                continue
            for key in ("ports", "extra_hosts"):
                assert key not in service or changed[name][key][0] == "reset", f"{ours} leaves {name}'s {key}"
            assert "env_file" not in service or changed[name]["env_file"][0] == "override", (
                f"{ours} leaves {name} the lake's secrets"
            )


@pytest.fixture
def day(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    for name in ("LAKE_HA_TOKEN", "DISPATCH_TOKEN", "CONN_TOKEN"):
        monkeypatch.setenv(name, "x")
    monkeypatch.syspath_prepend(str(SIM))
    for name in ("inside", "day"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    return importlib.import_module("day")


SILENT = (502, "dispatch did not answer: ReadTimeout")


@pytest.mark.parametrize(
    ("said", "triage", "taken"),
    [
        ([SILENT], "declined", True),
        ([SILENT, (409, "case c1 is not in triage (declined)")], "declined", True),
        ([SILENT], "pending", False),
        ([SILENT], "accepted", False),
        ([(502, "dispatch answered 500: oops")], "declined", False),
        ([(409, "case c1 is not in triage (declined)")], "declined", False),
    ],
)
def test_an_answer_counts_when_conn_heard_nothing_back_and_dispatch_took_it(
    day: ModuleType, monkeypatch: pytest.MonkeyPatch, said: list[tuple[int, str]], triage: str, taken: bool
) -> None:
    """Each time but the last, Dispatch has it only once the look is over."""
    left = list(said)

    def answer(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/act":
            status, detail = left.pop(0)
            return httpx.Response(status, json={"detail": detail})
        return httpx.Response(200, json={"id": "c1", "triage": "pending" if left else triage})

    monkeypatch.setattr(sys.modules["inside"], "HTTP", httpx.Client(transport=httpx.MockTransport(answer)))
    for _ in said[1:]:
        with pytest.raises(httpx.HTTPStatusError):
            day.act("decline_case", "c1")
    if taken:
        assert day.act("decline_case", "c1")
    else:
        with pytest.raises(httpx.HTTPStatusError):
            day.act("decline_case", "c1")


def back(case: str, at: float) -> dict[str, Any]:
    """What Relay has Home Assistant do to take a page off a phone."""
    page = Page(title="x", message="y", link="", tag=case, priority="high", withdraw=True)
    body = HomeAssistant.body(None, page)  # type: ignore[arg-type]
    return body | {"at": datetime.fromtimestamp(at, UTC).isoformat()}


def lived(day: ModuleType, monkeypatch: pytest.MonkeyPatch, spoil: str = "") -> list[str]:
    """What the day's judge says of three faults that all went as they should, but for ``spoil``."""
    start = time.time() - DAY
    trouble = [day.door(1, 30, day.left_open()), day.power(3, 25, day.outage("ignore")), day.cold(5, 60, day.kitchen("decline"))]
    pages: list[dict[str, Any]] = []
    cases: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []

    def page(title: str, at: float, case: str = "", soft: bool = False) -> None:
        data = ({"url": f"https://conn/case/{case}"} if case else {}) | (
            {"push": {"interruption-level": "passive"}} if soft or not case else {}
        )
        pages.append({"title": title, "at": datetime.fromtimestamp(at, UTC).isoformat(), "data": data})

    for i, t in enumerate(trouble):
        t.began = start + t.at * day.HOUR
        t.ended = t.began + t.lasts * day.MINUTE
        for x in t.expect:
            at = (
                (14 * day.MINUTE if spoil == "a late page" and i == 1 and isinstance(x, day.Alarm) else 0)
                + (t.ended if isinstance(x, day.Note) and x.over else t.began)
                + x.after
                + 60
            )
            if isinstance(x, day.Note):
                page(x.title, at)
                continue
            if spoil == "no page" and i == 1:
                continue
            page(x.title, at, f"c{i}")
            if x.answer == "ignore":
                page(f"Unanswered: {x.title}", at + (6 * 60 if spoil == "a repeat hours late" else 5) * day.MINUTE, f"c{i}")
                page(f"Overdue: {x.title}", at + 15 * day.MINUTE, f"c{i}")
                page(
                    f"Cleared: {x.title}",
                    t.ended + (40 if spoil == "told late that it is over" else 1) * day.MINUTE,
                    f"c{i}",
                    soft=True,
                )
                if spoil == "rings on after it is over":
                    page(f"Unanswered: {x.title}", t.ended + 30 * day.MINUTE, f"c{i}")
            elif spoil == "rings though answered" and i == 0:
                page(f"Unanswered: {x.title}", at + 5 * day.MINUTE, f"c{i}")
            off = {"closed while it lasts": -10, "closed late": 30}.get(spoil, 1) if i == 0 else 1
            closed = datetime.fromtimestamp(t.ended + off * day.MINUTE, UTC).isoformat()
            opened = datetime.fromtimestamp(at, UTC).isoformat()
            cases.append({"id": f"c{i}", "title": x.title, "state": "completed", "opened": opened, "closed": closed})
            if x.answer != "ignore":
                events.append({"id": f"e{i}", "label": "true" if x.answer == "accept" else "false", "label_note": f"case c{i}"})
    if spoil == "a page for nothing":
        page("Kitchen Fridge is warm", start + 8 * day.HOUR, "c9")
    if spoil == "an open case":
        cases[0] = {"id": "c0", "title": cases[0]["title"], "state": "open"}
    if spoil == "a lost answer":
        events = events[1:]
    if spoil == "a wrong answer":
        events[0]["label"] = "false"
    if spoil == "a loud note":
        pages[0]["data"] = {}
    if spoil == "taken back unanswered":
        pages.append(back("c1", start + 3.1 * day.HOUR))
    pages.append(back("c0", start + 2 * day.HOUR))  # it was answered, so it goes from the phone
    did: list[tuple[str, str]] = []

    def get(url: str, *_: Any, **__: Any) -> list[dict[str, Any]]:
        if url.endswith("/sim/pages"):
            return pages
        raise httpx.ConnectError("away")

    monkeypatch.setattr(sys.modules["inside"], "get", get)
    monkeypatch.setattr(day, "cases", lambda: cases)
    monkeypatch.setattr(day, "get", lambda *a, **k: events)
    monkeypatch.setattr(day, "act", lambda action, case, **fields: did.append((action, case)))
    person = day.Person(trouble)
    person.look()
    person.look()
    assert did == [("accept_case", "c0"), ("decline_case", "c2")]
    wrong: list[str] = day.judge(trouble, person)
    return wrong


def test_a_day_where_everything_was_handled_passes(day: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    assert lived(day, monkeypatch) == []


@pytest.mark.parametrize(
    ("spoil", "said"),
    [
        ("no page", "'The power is out: the UPS is on battery': the phone never rang, or not in time"),
        ("a page for nothing", "the phone rang for nothing on the day's list: 'Kitchen Fridge is warm'"),
        ("an open case", "'Front Door has been left open': its case is still open"),
        ("a repeat hours late", "at the wrong time: ['Unanswered: The power is out: the UPS is on battery']"),
        (
            "told late that it is over",
            "'The power is out: the UPS is on battery': the phone said it was over 40 minutes after it was",
        ),
        ("rings though answered", "'Front Door has been left open': it rang 2 times, though it was answered after 2 minutes"),
        ("closed while it lasts", "'Front Door has been left open': its case closed 10 minutes before it was over"),
        ("closed late", "'Front Door has been left open': its case closed 30 minutes after it was over"),
        ("a lost answer", "Sigint should have heard that it was true, and heard nothing"),
        ("a wrong answer", "Sigint should have heard that it was true, and heard false"),
        (
            "taken back unanswered",
            "'The power is out: the UPS is on battery': it was taken back, though nobody answered",
        ),
        ("a loud note", "'Front Door opened': it made a sound, and is only a note"),
    ],
)
def test_one_thing_left_unhandled_fails_the_day(day: ModuleType, monkeypatch: pytest.MonkeyPatch, spoil: str, said: str) -> None:
    wrong = lived(day, monkeypatch, spoil)
    assert len(wrong) == 1 and wrong[0].endswith(said), wrong


@pytest.mark.parametrize("spoil", ["rings on after it is over", "a late page"])
def test_a_page_at_the_wrong_time_fails_the_day(day: ModuleType, monkeypatch: pytest.MonkeyPatch, spoil: str) -> None:
    assert any("The power is out" in w for w in lived(day, monkeypatch, spoil))


def test_the_day_fits_before_the_simulated_clock_reaches_the_present(day: ModuleType) -> None:
    assert max(t.at + t.lasts / 60 for t in day.TROUBLE + day.OUTAGES) < 23.5


def test_an_answer_counts_only_for_the_case_it_was_given_on(day: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    person = day.Person([])
    person.unheard = {"c1", "c2"}
    monkeypatch.setattr(day, "get", lambda *a, **k: [{"id": "e", "label": "true", "label_note": "accepted in case c2"}])
    person.listen()
    assert person.heard == {"c2": "true"} and person.unheard == {"c1"}


def test_what_was_down_excuses_only_what_it_explains(day: ModuleType) -> None:
    """Late to ring is no excuse to close late, and the other way around. Both come from what is down at that moment."""
    down = [(t.at * 60, t.at * 60 + t.lasts) for t in day.OUTAGES if t.thing[0] in "@!"]
    for t in day.OUTAGES:
        for x in t.expect:
            if isinstance(x, day.Alarm):
                due, over = t.at * 60 + x.after / day.MINUTE, t.at * 60 + t.lasts
                for at, excuse in ((due, x.late), (over, x.slow)):
                    assert not excuse or any(a <= at <= b + 5 for a, b in down), (t, x)


def test_a_watched_piece_is_away_for_clearly_longer_than_it_takes_to_page(day: ModuleType) -> None:
    """Relay pages after STOPS. One away for about that long pages on some runs and not on others."""
    watched = yaml.safe_load((ROOT / "deploy/relay.hub.yaml").read_text())["pieces"]["watch"]
    for t in day.OUTAGES:
        gone = t.thing[1:].split() if t.thing[0] == "@" else []
        for piece in gone:
            if piece in watched and "relay" not in gone:  # with Relay away too, nobody is watching
                assert t.lasts * day.MINUTE >= day.STOPS + 5 * day.MINUTE and t.expect, piece


def test_an_alarm_that_rings_on_after_its_answer_fails(day: ModuleType) -> None:
    t = day.power(1, 50, day.replace(day.outage(), again=True))
    t.began, t.ended = 1000.0, 4000.0

    def page(at: float) -> dict[str, Any]:
        said = datetime.fromtimestamp(at, UTC).isoformat()
        return {"title": t.expect[0].title, "at": said, "data": {"url": "https://conn/case/c"}}

    got = [page(1200), page(1500)]
    person = day.Person([t])
    person.done, person.heard = {"c": 1800.0}, {"c": "true"}
    seen = day.Seen(t, t.expect[0], "c", got[0])
    case = {"closed": datetime.fromtimestamp(4060, UTC).isoformat()}
    assert day.answered(seen, case, got, person) == []
    assert day.answered(seen, case, [*got, page(2100)], person) == ["it rang 1 more times once it was answered"]


def test_an_overdue_page_is_timed_from_when_the_case_opened(day: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    """Dispatch counts the time to respond from there, so a first page held up a moment doesn't make a right one early."""
    monkeypatch.setattr(day, "taken_back", list)
    t = day.warm(1, 60, day.Alarm("Kitchen Fridge is warm", 20 * day.MINUTE, answer="ignore"))
    t.began, t.ended = 1000.0, 5000.0
    title = t.expect[0].title

    def iso(at: float) -> str:
        return datetime.fromtimestamp(at, UTC).isoformat()

    def page(at: float, title: str, soft: bool = False) -> dict[str, Any]:
        return {
            "title": title,
            "at": iso(at),
            "data": {"url": "https://conn/case/c"} | ({"push": {"interruption-level": "passive"}} if soft else {}),
        }

    case = {"opened": iso(2400), "closed": iso(5060)}

    def judged(overdue: float) -> list[str]:
        first = page(2430, title)  # half a minute after the case opened
        got = [
            first,
            page(2731, f"Unanswered: {title}"),
            page(overdue, f"Overdue: {title}"),
            page(5060, f"Cleared: {title}", True),
        ]
        return list(day.answered(day.Seen(t, t.expect[0], "c", first), case, got, day.Person([t])))

    assert judged(3314) == []
    assert judged(3200) == [f"nobody answered, and these rang at the wrong time: ['Overdue: {title}']"]
    assert len(judged(4500)) == 1


def test_a_step_left_undone_rings_once_and_in_time(day: ModuleType) -> None:
    t = day.door(1, 60, day.left_open(forgets=10))
    t.began, t.ended = 1000.0, 5000.0
    alarm = t.expect[-1]

    def page(at: float, title: str) -> dict[str, Any]:
        said = datetime.fromtimestamp(at, UTC).isoformat()
        return {"title": title, "at": said, "data": {"url": "https://conn/case/c"}}

    first, late = page(1700, alarm.title), f"Overdue: {alarm.title}"
    person = day.Person([t])
    person.done, person.heard = {"c": 1820.0}, {"c": "true"}
    case = {"closed": datetime.fromtimestamp(5060, UTC).isoformat()}

    def judged(*after: dict[str, Any]) -> int:
        return len(day.answered(day.Seen(t, alarm, "c", first), case, [first, *after], person))

    assert judged(page(2430, late)) == 0
    assert judged() == 1  # nobody was reminded
    assert judged(page(3600, late)) == 1  # half an hour late
    assert judged(page(2430, late), page(2730, late)) == 1
    assert judged(page(2430, f"Unanswered: {alarm.title}")) == 1


@pytest.mark.parametrize(
    ("open_step", "asks", "minutes", "sent"),
    [
        ("look", None, 4, {}),
        ("go", {"options": ["Drive out", "Stay"]}, 4, {"decision": {"decided": "Drive out"}}),
        ("look", None, 2, None),  # they are still at it
        ("watch", {"options": []}, 60, None),  # the last one waits for the alarm to clear
    ],
)
def test_the_person_does_each_step_but_the_last(
    day: ModuleType, monkeypatch: pytest.MonkeyPatch, open_step: str, asks: dict[str, Any] | None, minutes: float, sent: Any
) -> None:
    inside = sys.modules["inside"]
    opened = datetime.fromtimestamp(time.time() - minutes * 60, UTC).isoformat()
    task = {"id": "t2", "step": open_step, "state": "claimed", "title": "Do it", "created": opened, "decision": asks}
    case = {
        "steps": [{"name": n} for n in ("triage", "look", "go", "watch")],
        "tasks": [task | {"id": "t1", "step": "triage", "state": "done"}, task],
    }
    said: list[Any] = []

    def post(url: str, json: dict[str, Any], **_: Any) -> httpx.Response:
        said.append((json["action"], json["target"], json["fields"]))
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(inside, "get", lambda *a, **k: case)
    monkeypatch.setattr(inside.HTTP, "post", post)
    assert inside.do_step("c", 180) == (None if sent is None else "Do it")
    assert said == ([] if sent is None else [("complete_task", "t2", sent)])


def test_a_repeat_may_come_first_only_while_something_is_broken(day: ModuleType) -> None:
    for late, title, counts in ((0, "Unanswered: ", False), (20, "Unanswered: ", True), (20, "Cleared: ", False), (0, "", True)):
        alarm = day.left_open(late=late)
        assert (title + alarm.title in day.titles(alarm)) is counts


def test_the_script_inside_asks_for_a_piece_to_go_down(day: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    cut = day.down(1, 10, "nats", "relay")
    day.change(cut, True)
    day.change(cut, False)
    assert capsys.readouterr().out == "@kill nats relay\n@start nats relay\n"
