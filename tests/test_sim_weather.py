"""The made-up weather office, and whether people saw in Conn what it said (relay#581)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim" / "kit"))
import score  # noqa: E402
import weather  # noqa: E402
from crew import Pieces  # noqa: E402
from upsets import Upset, Upsets  # noqa: E402

from relay.bridges.nws import period_of  # noqa: E402

START, HOUR = 1_795_996_800.0, 3600
SITES = {"airport": "harbor", "northfield": "northfield"}


def foretold(site: str) -> list[tuple[Upsets, Upset]]:
    all_of = Upsets.read(ROOT / "sim" / site, "1", START)
    return [(all_of, u) for n in range(len(all_of.raw)) if (u := all_of[n]).foretold]


@pytest.mark.parametrize("site", SITES)
def test_the_weather_is_foretold_and_follows_the_forecast(site: str) -> None:
    found = foretold(site)
    assert found
    for upsets, u in found:
        assert u.foretold
        assert not weather.alerts_json(upsets, u.n, u.at - u.foretold.ahead - 60)["features"]
        for at in (u.at - 6 * HOUR, u.at):
            [f] = weather.alerts_json(upsets, u.n, at)["features"]
            got = period_of(f, "exercise")  # as Relay's bridge reads it
            assert got and got["what"] == u.foretold.what and "{" not in got["says"]
            assert abs(score.when(got["from"]) - u.at) <= weather.OFF + 900
            assert period_of(f, "actual") is None  # and it never passes for real weather
        assert not weather.alerts_json(upsets, u.n, u.at + u.foretold.lasts + HOUR)["features"]


def test_the_office_says_nothing_of_what_no_office_could_know() -> None:
    every = Upsets.read(ROOT / "sim" / "airport", "1", START)
    for u in (every[n] for n in range(len(every.raw))):
        if not u.foretold:
            assert weather.warning(u, u.at) is None and weather.warning(u, u.at - HOUR) is None


@pytest.mark.parametrize("site", SITES)
def test_the_sites_own_relay_reads_it_as_an_exercise(site: str) -> None:
    leaf, sim = (yaml.safe_load((ROOT / "sim" / site / f).read_text()) for f in ("config/relay-leaf.yaml", "simulator.yaml"))
    [b] = [b for b in leaf["bridges"] if b["type"] == "nws"]
    assert sim["weather"] and b["status"] == "exercise"
    assert b["url"] == f"http://127.0.0.1:{sim['ports']['door']}/weather/alerts/active"


@pytest.mark.parametrize(
    ("coming", "ok"),
    [(["outlook", "Hard Freeze Warning", "shift", "x"], True), (["shift", "x"], False), ([], False), (None, None)],
)
def test_the_score_asks_whether_it_was_seen_coming(coming: list[str] | None, ok: bool | None) -> None:
    [(_, u)] = foretold("northfield")
    checks = {c.name: c.ok for c in score.score(u, score.Seen([], [], [], None, [], [], coming=coming), "northfield")}
    assert checks.get("seen coming") is ok


def test_somebody_looks_ahead_as_themselves_and_only_where_they_may() -> None:
    asked: list[httpx.Request] = []

    def conn(r: httpx.Request) -> httpx.Response:
        asked.append(r)
        rows: list[dict[str, Any]] = [{"kind": "outlook", "what": "Hard Freeze Warning"}, {"kind": "shift", "what": "x"}]
        return httpx.Response(403) if len(asked) > 1 else httpx.Response(200, content=json.dumps({"rows": rows}))

    pieces = Pieces({"conn": "http://conn"}, {}, "field", "northfield", {"nia": "hers"})
    pieces.http = httpx.Client(transport=httpx.MockTransport(conn))
    assert pieces.ahead("nia") == ["outlook", "Hard Freeze Warning", "shift", "x"]
    assert asked[0].headers["authorization"] == "Bearer hers" and asked[0].url.params["project"] == "field"
    assert pieces.ahead("nia") is None
