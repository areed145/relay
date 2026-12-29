"""Beginning a synthetic site anew (sim/kit/anew.py) loses nothing of what it was, and touches no other site."""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

import httpx
import pytest

KIT = Path(__file__).resolve().parents[1] / "sim" / "kit"
sys.path.insert(0, str(KIT))
import anew  # noqa: E402

NOW = 1_798_500_000.0
OLD = {(NOW - 3 * 86400 + n * 3600, "northfield"): 1.0 for n in range(72)}
OTHERS = {(NOW - 7200, "harbor"): 5.0}


class Influx:
    """As much of an InfluxDB 2 as it asks for."""

    def __init__(self) -> None:
        self.buckets: dict[str, dict[tuple[float, str], float]] = {"readings": OLD | OTHERS}
        self.loses = 0  # how many of a day's readings a copy leaves out

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, body = request.url.path, json.loads(request.content or b"null")
        if path == "/metrics":
            return httpx.Response(200, text='storage_cache_inuse_bytes{bucket="b1",id="1"} 4.2e+06')
        if path == "/api/v2/orgs":
            return httpx.Response(200, json={"orgs": [{"id": "o1"}]})
        if path == "/api/v2/buckets" and request.method == "GET":
            name = request.url.params["name"]
            return httpx.Response(200, json={"buckets": [name]}) if name in self.buckets else httpx.Response(404, json={})
        if path == "/api/v2/buckets":
            assert body["retentionRules"] == [], "what is kept must not expire"
            self.buckets[body["name"]] = {}
            return httpx.Response(201, json={})
        if path == "/api/v2/delete":
            [site] = re.findall(r'^site="(\w+)"$', body["predicate"])
            kept = self.buckets[request.url.params["bucket"]]
            for row in self.within(request.url.params["bucket"], body["start"], body["stop"], site, also_stop=True):
                del kept[row]
            return httpx.Response(204)
        flux = body["query"]
        [(bucket, start, stop, site)] = re.findall(
            r'from\(bucket: "(.+?)"\).*start: (\S+), stop: (\S+)\).*r\.site == "(\w+)"', flux
        )
        rows = self.within(bucket, start, stop, site)
        if to := re.search(r'to\(bucket: "(.+?)"', flux):
            self.buckets[to[1]] |= {r: self.buckets[bucket][r] for r in rows[self.loses :]}
        says = sum(self.buckets[bucket][r] for r in rows) if "sum() |> group()" in flux else len(rows)
        return httpx.Response(200, text=f",result,table,_value\r\n,_result,0,{says}\r\n\r\n" if rows else "\r\n")

    def within(self, bucket: str, start: str, stop: str, site: str, also_stop: bool = False) -> list[tuple[float, str]]:
        """A query leaves out the moment it stops at, and a delete takes that one too."""
        a, b = (datetime.fromisoformat(t).timestamp() for t in (start, stop))
        return [r for r in self.buckets[bucket] if r[1] == site and (a <= r[0] < b or (also_stop and r[0] == b))]


@pytest.fixture
def influx() -> Influx:
    return Influx()


@pytest.fixture
def readings(influx: Influx) -> anew.Readings:
    return anew.Readings(httpx.Client(base_url="http://h", transport=httpx.MockTransport(influx)), "home", "northfield")


@pytest.fixture
def state(tmp_path: Path) -> Path:
    (tmp_path / "scores").mkdir()
    (tmp_path / "scores" / "000-unit-trips.json").write_text("{}")
    (tmp_path / "state.json").write_text("the oilfield")
    return tmp_path


def test_a_site_begins_anew_and_what_it_was_comes_back(influx: Influx, readings: anew.Readings, state: Path) -> None:
    assert anew.keep(readings, "readings", "oilfield", state, NOW) == 72
    assert influx.buckets == {"readings": OTHERS, "northfield-oilfield": OLD}
    assert [p.name for p in state.iterdir()] == ["old"], "so the simulator writes a new month"

    new = {(NOW - 86400, "northfield"): 9.0}  # the same moment as one of before, with another value
    influx.buckets["readings"] |= new
    (state / "state.json").write_text("the gas field")
    with pytest.raises(anew.Trouble, match="keep that one first"):
        anew.back(readings, "readings", "oilfield", state, NOW)
    anew.keep(readings, "readings", "gasfield", state, NOW)
    assert anew.back(readings, "readings", "oilfield", state, NOW) == 72
    assert influx.buckets == {"readings": OLD | OTHERS, "northfield-oilfield": OLD, "northfield-gasfield": new}
    assert (state / "state.json").read_text() == "the oilfield" and (state / "scores" / "000-unit-trips.json").exists()
    assert (state / "old" / "oilfield" / "state.json").exists(), "it can be brought back again"


def test_nothing_is_taken_away_unless_all_of_it_was_copied(influx: Influx, readings: anew.Readings, state: Path) -> None:
    influx.loses = 1
    with pytest.raises(anew.Trouble, match="Nothing was taken out of readings"):
        anew.keep(readings, "readings", "oilfield", state, NOW)
    assert influx.buckets["readings"] == OLD | OTHERS and (state / "state.json").exists()
    influx.loses = 0
    assert anew.keep(readings, "readings", "oilfield", state, NOW) == 72, "and it can be run again"


def test_a_name_is_used_once_and_an_unknown_one_brings_nothing_back(readings: anew.Readings, state: Path) -> None:
    with pytest.raises(anew.Trouble, match="nothing was kept as gasfield"):
        anew.back(readings, "readings", "gasfield", state, NOW)
    anew.keep(readings, "readings", "oilfield", state, NOW)
    with pytest.raises(anew.Trouble, match="nothing here to keep"):
        anew.keep(readings, "readings", "oilfield", state, NOW)
    (state / "state.json").write_text("the gas field")
    with pytest.raises(anew.Trouble, match="choose another name"):
        anew.keep(readings, "readings", "oilfield", state, NOW)


def test_bringing_it_back_takes_the_place_of_a_month_that_was_only_half_written(
    influx: Influx, readings: anew.Readings, state: Path
) -> None:
    anew.keep(readings, "readings", "oilfield", state, NOW)
    [first, *_, last] = OLD
    influx.buckets["readings"] |= {first: 7.0, last: 7.0, (NOW - 9 * 86400, "northfield"): 7.0}  # and no state.json yet
    anew.back(readings, "readings", "oilfield", state, NOW)
    assert influx.buckets["readings"] == OLD | OTHERS


def _half_a_month(influx: Influx, readings: anew.Readings, state: Path) -> dict[tuple[float, str], float]:
    """What was kept has a reading at every midnight, and a new month was begun over it."""
    midnight = NOW - NOW % anew.DAY
    was = OLD | {(midnight - n * anew.DAY, "northfield"): 2.0 for n in range(3)}
    influx.buckets["readings"] = was | OTHERS
    anew.keep(readings, "readings", "oilfield", state, NOW)
    influx.buckets["readings"] |= dict.fromkeys(was, 7.0)
    return was


def test_a_reading_at_midnight_comes_back_too(influx: Influx, readings: anew.Readings, state: Path) -> None:
    """#711: clearing a day took the first moment of the next one, which had been brought back already."""
    was = _half_a_month(influx, readings, state)
    assert anew.back(readings, "readings", "oilfield", state, NOW) == len(was)
    assert influx.buckets["readings"] == was | OTHERS


def test_it_does_not_say_that_all_are_back_when_a_later_step_lost_one(
    influx: Influx, readings: anew.Readings, state: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    was, clear = _half_a_month(influx, readings, state), anew.Readings.clear

    def takes_too_much(self: anew.Readings, bucket: str, start: float, stop: float) -> None:
        clear(self, bucket, start, stop + 1)

    monkeypatch.setattr(anew.Readings, "clear", takes_too_much)
    with pytest.raises(anew.Trouble, match="Run it again"):
        anew.back(readings, "readings", "oilfield", state, NOW)
    assert not (state / "state.json").exists(), "so it can be run again"
    monkeypatch.setattr(anew.Readings, "clear", clear)
    anew.back(readings, "readings", "oilfield", state, NOW)
    assert influx.buckets["readings"] == was | OTHERS


def test_what_is_there_already_is_not_copied_again_and_the_newest_day_goes_first(
    influx: Influx, readings: anew.Readings, state: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    copied: list[float] = []
    was = anew.Readings.copy

    def copy(self: anew.Readings, source: str, to: str, start: float, stop: float) -> None:
        if len(copied) == 2:
            copied.clear()
            raise anew.Trouble("the historian went away")
        copied.append(start)
        was(self, source, to, start, stop)

    monkeypatch.setattr(anew.Readings, "copy", copy)
    with pytest.raises(anew.Trouble, match="went away"):
        anew.keep(readings, "readings", "oilfield", state, NOW)
    first = max(at for at, _ in influx.buckets["northfield-oilfield"])
    assert first == max(at for at, _ in OLD) and influx.buckets["readings"] == OLD | OTHERS
    monkeypatch.setattr(anew.Readings, "copy", lambda *a: (copied.append(a[3]), was(*a)))
    assert anew.keep(readings, "readings", "oilfield", state, NOW) == 72
    assert len(copied) == 2 and influx.buckets["northfield-oilfield"] == OLD


def test_an_answer_that_ends_in_an_error_counts_as_one() -> None:
    said = httpx.MockTransport(
        lambda r: httpx.Response(200, text=",result,table,_value\r\n\r\n,error,reference\r\n,out of memory,\r\n")
    )
    with pytest.raises(anew.Trouble, match="out of memory"):
        anew.Readings(httpx.Client(base_url="http://h", transport=said), "home", "northfield").count("readings", NOW - 60, NOW)
