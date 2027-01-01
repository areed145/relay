"""What a weather office says is coming: the nws bridge, and the last report in Relay's state."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from conftest import eventually, free_port
from fastapi import FastAPI

from relay.app import Runtime
from relay.bridges import available
from relay.bridges.nws import NwsBridge, period_of
from relay.config import BridgeConfig, Config, load_config

ROOT = Path(__file__).parents[1]
KINDS = ROOT / "examples" / "kinds"
FREEZE = {
    "id": "urn:oid:2.49.0.1", "event": "Freeze Warning", "status": "Actual", "messageType": "Alert", "severity": "Moderate",
    "headline": "Freeze Warning until 9 AM", "effective": "2026-12-29T12:00:00-06:00", "onset": "2026-12-30T00:00:00-06:00",
    "ends": "2026-12-30T09:00:00-06:00", "expires": "2026-12-29T20:00:00-06:00",
}  # fmt: skip


def feature(**other: Any) -> dict[str, Any]:
    return {"type": "Feature", "geometry": None, "properties": FREEZE | other}


def test_a_warning_is_a_period_from_its_onset_to_its_end() -> None:
    assert period_of(feature(), "actual") == {
        "id": FREEZE["id"], "what": "Freeze Warning", "from": "2026-12-30T00:00:00-06:00", "until": "2026-12-30T09:00:00-06:00",
        "says": "Freeze Warning until 9 AM", "severity": "moderate",
    }  # fmt: skip
    without = period_of(feature(onset=None, ends=None), "actual")
    assert without and (without["from"], without["until"]) == (FREEZE["effective"], FREEZE["expires"])


@pytest.mark.parametrize(
    "bad", [{"status": "Exercise"}, {"status": "Test"}, {"messageType": "Cancel"}, {"ends": "2026-12-01T00:00:00Z"},
            {"onset": "soon", "effective": None}, {"event": None}, {"id": None}],
)  # fmt: skip
def test_what_is_not_a_real_warning_with_a_time_is_left_out(bad: dict[str, Any]) -> None:
    assert period_of(feature(**bad), "actual") is None


def test_an_exercise_is_only_taken_by_a_site_that_asks_for_one() -> None:
    assert period_of(feature(status="Exercise"), "exercise") and not period_of(feature(), "exercise")


@pytest.mark.parametrize("wrong", [{}, {"url": "x"}, {"url": "http://x", "status": "maybe"}, {"url": "http://x", "every": "0s"}])
def test_a_wrong_setting_is_refused(wrong: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="bridge 'wx'"):
        NwsBridge(None, BridgeConfig(name="wx", type="nws", **wrong))  # type: ignore[arg-type]


class Told:
    """A Relay that keeps what it is given."""

    registry = None

    def __init__(self) -> None:
        self.source = type("S", (), {"site": "harbor"})()
        self.sent: list[Any] = []

    async def publish_envelope(self, env: Any) -> None:
        self.sent.append(env)


async def test_it_reports_what_changed_and_says_the_rest_again_once_in_a_while() -> None:
    told, answers = Told(), [[feature()], [feature()], [], [], None]
    b = NwsBridge(told, BridgeConfig(name="wx", type="nws", url="http://x", source="WX"))  # type: ignore[arg-type]

    def answer(_: httpx.Request) -> httpx.Response:
        found = answers.pop(0)
        return httpx.Response(503) if found is None else httpx.Response(200, json={"features": found})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        assert [await b.look(http) for _ in range(3)] == [True, False, True]
        b.said_at -= 3601
        assert await b.look(http)  # nothing new, said again
        with pytest.raises(httpx.HTTPStatusError):  # and one that can't be read is never a quiet one
            await b.look(http)
    assert [e.data["count"] for e in told.sent] == [1, 0, 0]
    assert told.sent[0].data["source"] == "WX"


@pytest.mark.parametrize(("house", "file"), [("lake", "relay.hub.yaml"), ("hewie", "relay.leaf.yaml")])
def test_a_house_asks_only_when_it_is_told_to_and_by_county(house: str, file: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def there() -> Any:
        cfg = load_config(ROOT / "deploy" / file)
        assert "outlook" in cfg.topology.domains
        return next(b for b in cfg.bridges if b.name == f"{house}-weather")

    assert not there().enabled  # a fresh copy tells nobody where a house is
    monkeypatch.setenv(f"{house.upper()}_WEATHER", "true")
    monkeypatch.setenv(f"{house.upper()}_WEATHER_COUNTY", "TXC321")
    on = NwsBridge(Told(), there())  # type: ignore[arg-type]
    assert on.config.enabled and on.wanted == "actual"
    assert on.url == "https://api.weather.gov/alerts/active?zone=TXC321"


async def test_the_last_report_is_the_sources_state(nats_server: Any) -> None:
    assert available()["nws"] is NwsBridge
    port, api = free_port(), FastAPI()
    api.get("/alerts/active")(lambda: {"type": "FeatureCollection", "features": [feature()]})
    http = uvicorn.Server(uvicorn.Config(api, host="127.0.0.1", port=port, log_level="warning"))
    serving = asyncio.create_task(http.serve())
    route = {"match": "outlook.*.report.issued", "ref": "source", "value": "count", "attributes": "outlook",
             "default_component": "outlook", "stale_after": "90m", "expire_after": "1d"}  # fmt: skip
    bridge = {"name": "wx", "type": "nws", "url": f"http://127.0.0.1:{port}/alerts/active", "every": "1s", "source": "WX",
              "entities": {"map": {"WX": "ent_WX"}}}  # fmt: skip
    cfg = Config.model_validate(
        {"site": "harbor", "nats": {"servers": [nats_server.url]}, "store": "memory",
         "registry": {"mode": "strict", "paths": [str(KINDS)]},
         "topology": {"domains": {"outlook": {"max_age": "7d"}}}, "state": {"routes": [route]}, "bridges": [bridge]}
    )  # fmt: skip
    rt = Runtime(cfg)
    await rt.start()
    try:

        async def came() -> bool:
            return bool(await rt.service.state.entities("harbor"))

        await eventually(came, timeout=15)
        [wx] = await rt.service.state.entities("harbor")
        said = wx["components"]["outlook"]
        assert wx["entity"] == "ent_WX" and said["value"] == 1 and said["quality"] == "good"
        assert said["attributes"]["periods"][0]["what"] == "Freeze Warning"
    finally:
        await rt.stop()
        http.should_exit = True
        await serving
