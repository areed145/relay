"""Messages per second by source over the last hour: the counts, and the terminal console's graph of them."""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

import pytest
from rich.console import Console

from relay import console as C
from relay.envelope import Envelope, Source
from relay.service import HISTORY_MIN, Traffic


class Clock:
    """How long the machine has run, and the time of day on it."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.ran, self.day = 1000.0, 1_800_000_000.0
        monkeypatch.setattr(time, "monotonic", lambda: self.ran)
        monkeypatch.setattr(time, "time", lambda: self.day)

    def on(self, seconds: float) -> None:
        self.ran += seconds
        self.day += seconds


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    return Clock(monkeypatch)


def sent(traffic: Traffic, service: str, n: int) -> None:
    for _ in range(n):
        traffic.see(Envelope(source=Source(service=service, site="lake"), kind="demo.reading.taken", data={}), ok=True)


def test_each_source_has_its_rate_in_each_whole_minute(clock: Clock) -> None:
    traffic = Traffic(started=clock.ran)
    clock.on(60)
    sent(traffic, "ha", 60)
    sent(traffic, "sigint", 30)
    clock.on(120)  # a minute without a message
    sent(traffic, "sigint", 120)
    clock.on(75)
    sent(traffic, "ha", 600)  # this minute isn't over
    said = traffic.history()
    assert said["counted"] == 3 and said["minutes"] == HISTORY_MIN
    assert datetime.fromisoformat(said["until"]).timestamp() == clock.day - 15
    rates = {s["source"]: s["per_s"] for s in said["sources"]}
    assert list(rates) == ["sigint@lake", "ha@lake"]  # the busiest first
    assert rates["sigint@lake"] == [None] * (HISTORY_MIN - 3) + [0.5, 0, 2]
    assert rates["ha@lake"][-3:] == [1, 0, 0]


def test_the_first_minute_is_left_out_since_it_has_what_came_while_the_node_was_away(clock: Clock) -> None:
    traffic = Traffic(started=clock.ran)
    sent(traffic, "ha", 6000)
    assert traffic.history()["counted"] == 0
    clock.on(60)
    assert traffic.history()["counted"] == 0 and traffic.history()["sources"] == []
    sent(traffic, "ha", 60)
    clock.on(60)
    assert traffic.history()["sources"][0]["per_s"][-2:] == [None, 1]


@pytest.mark.parametrize("hours", [-1, 24 * 365])
def test_a_clock_that_is_set_changes_only_the_times(clock: Clock, hours: int) -> None:
    traffic = Traffic(started=clock.ran)
    for _ in range(5):
        sent(traffic, "ha", 60)
        clock.on(60)
    before = traffic.history()
    clock.day += hours * 3600
    after = traffic.history()
    assert after["sources"] == before["sources"] and after["counted"] == before["counted"] == 4
    assert datetime.fromisoformat(after["until"]).timestamp() == clock.day


def test_an_hour_later_a_source_is_forgotten(clock: Clock) -> None:
    traffic = Traffic(started=clock.ran)
    for _ in range(HISTORY_MIN + 5):
        sent(traffic, "ha", 6)
        clock.on(60)
    assert traffic.history()["sources"][0]["per_s"] == [0.1] * HISTORY_MIN
    assert len(traffic.minutes) <= HISTORY_MIN + 1
    clock.on(HISTORY_MIN * 60)
    assert traffic.history()["sources"] == [] and traffic.history()["counted"] == HISTORY_MIN


# -- the graph ---------------------------------------------------------------------------------------------------
def history(counted: int = 60, **rates: float) -> dict[str, Any]:
    return {
        "step_s": 60, "until": "2027-01-02T19:00:00+00:00", "minutes": 60, "counted": counted,
        "sources": [{"source": s, "per_s": [None] * (60 - counted) + [v] * counted} for s, v in rates.items()],
    }  # fmt: skip


def drawn(said: dict[str, Any], width: int = 67) -> list[str]:
    con = Console(width=width)
    with con.capture() as got:
        con.print(C.rates_view(width, said, C.lanes(said["sources"], [])))
    return got.get().splitlines()


def test_the_graph_is_as_high_as_all_of_them_together() -> None:
    lines = drawn(history(ha=1.0, sigint=0.5))
    assert lines[1].startswith("  1.5 ") and lines[8].startswith("    0 ")
    assert all(len(line[6:].rstrip()) == 60 for line in lines[1:9])  # full to the top: 1.5 a second in all
    assert lines[10].split() == ["■", "ha", "1.0", "■", "sigint", "0.50"]


@pytest.mark.parametrize("width", [40, 67, 100, 150])
def test_the_graph_fits_its_width_and_leaves_out_what_was_not_counted(width: int) -> None:
    lines = drawn(history(30, **{f"s{i}@lake": 1.0 for i in range(9)}), width)
    assert max(map(len, lines)) <= width
    bottom = lines[8][6:]
    assert not bottom[: (width - 7) // 2 - 1].strip() and bottom[(width - 7) // 2 + 1 :].strip()
    assert "3 more 3.0" in " ".join(lines)


def test_the_graph_says_why_it_is_empty() -> None:
    assert "just started" in " ".join(drawn(history(0)))
    assert "no messages in that time" in " ".join(drawn(history(60)))


def test_a_source_keeps_its_color_while_it_is_shown() -> None:
    def rows(names: str) -> list[dict[str, Any]]:
        return [{"source": n} for n in names]

    first = C.lanes(rows("abcdefgh"), [])
    assert first == list("abcdef")
    assert C.lanes(rows("gfedcba"), first) == ["g", "b", "c", "d", "e", "f"]  # only the one that left gives up its place
    assert C.lanes(rows("c"), first) == ["", "", "c", "", "", ""]


def test_a_graph_goes_up_to_a_round_number() -> None:
    assert [C.ceiling(x) for x in (0, 0.03, 1, 7, 24, 101)] == [1, pytest.approx(0.03), 1, 8, 30, 150]
    assert [C.per_second(x) for x in (0, 0.003, 0.25, 2.34, 1234)] == ["0", "<0.01", "0.25", "2.3", "1,234"]
