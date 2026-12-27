"""HTTP API, webhooks, the MQTT and Home Assistant bridges, and the MCP server."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import Server, eventually, standalone_config

from relay import Envelope, Registry, Source
from relay.app import Runtime, create_app
from relay.bridges import available, build
from relay.bridges.homeassistant import HomeAssistantBridge, read_at
from relay.bridges.influxdb import HistorianRoute, line
from relay.bridges.webhook import WebhookBridge
from relay.config import BridgeConfig, Config, load_config
from relay.envelope import utcnow
from relay.service import RelayService

TOKEN = "t0ken"


def app_config(url: str) -> Config:
    cfg = standalone_config(url)
    cfg.http.token = TOKEN
    cfg.bridges = [BridgeConfig.model_validate({
        "name": "sensors", "type": "webhook", "kind": "demo.reading.taken", "token": "hook", "data": "reading",
        "ref": "reading.sensor", "entities": {"map": {"t1": "ent_T1"}}}),
        BridgeConfig.model_validate({
            "name": "zigbee", "type": "mqtt",
            "routes": [{"match": "zigbee2mqtt.*", "kind": "z2m.device.reported", "ref": "{1}"}],
            "outbound": [{"match": "demo.*.reading.>", "topic": "home/readings/{site}"}],
            "entities": {"map": {"front_door": ["ent_DOOR"]}}})]
    return cfg


@pytest.fixture
async def api(nats_server: Server, registry: Registry) -> AsyncIterator[tuple[httpx.AsyncClient, Runtime]]:
    registry.register("z2m.device.reported", 1, {"type": "object", "required": ["topic", "payload"]})
    cfg = app_config(nats_server.url)
    rt = Runtime(cfg, RelayService(cfg, registry))
    await rt.start()
    app = create_app(cfg, rt, start=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://relay",
                                 headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        yield client, rt
    await rt.stop()


async def test_api_needs_the_token(api: tuple[httpx.AsyncClient, Runtime]) -> None:
    client, _ = api
    assert (await client.get("/healthz", headers={"Authorization": ""})).status_code == 200
    assert (await client.get("/api/info", headers={"Authorization": "Bearer nope"})).status_code == 401
    info = (await client.get("/api/info")).json()
    assert info["site"] == "lake" and info["nats"]["connected"] is True
    assert {b["name"] for b in info["bridges"]} == {"sensors", "zigbee"}
    assert "<title>relay</title>" in (await client.get("/", headers={"Authorization": ""})).text  # the terminal console
    assert "<title>Relay</title>" in (await client.get("/web", headers={"Authorization": ""})).text
    logo = await client.get("/static/logo.svg", headers={"Authorization": ""})
    assert logo.status_code == 200 and logo.headers["content-type"] == "image/svg+xml"
    assert (await client.get("/static/console.html", headers={"Authorization": ""})).status_code == 404


async def test_without_the_terminal_console_the_web_page_is_the_console() -> None:
    cfg = Config.model_validate({"store": "memory", "http": {"console": False}})
    transport = httpx.ASGITransport(app=create_app(cfg, start=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://relay") as client:
        r = await client.get("/")
        assert r.is_redirect and r.headers["location"] == "web"
        assert (await client.get("/terminal/session")).status_code == 404


async def test_api_registry_and_publish(api: tuple[httpx.AsyncClient, Runtime]) -> None:
    client, _ = api
    kinds = {k["kind"] for k in (await client.get("/api/kinds")).json()}
    assert "ha.state.changed" in kinds
    r = await client.put("/api/kinds/demo.door.opened", json={"version": 1, "schema": {"type": "object"}})
    assert r.status_code == 200 and r.json()["latest"] == 1
    assert (await client.get("/api/kinds/nope.no.no")).status_code == 404
    r = await client.post("/api/validate", json={"kind": "demo.reading.taken", "data": {"sensor": "x"}})
    assert r.json()["ok"] is False
    r = await client.post("/api/publish", json={"kind": "demo.reading.taken", "data": {"sensor": "x"}})
    assert r.status_code == 422 and r.json()["detail"]["errors"]
    r = await client.post("/api/publish", json={"kind": "demo.door.opened", "data": {"door": "front"},
                                                "service": "script", "entities": ["ent_DOOR"]})
    assert r.status_code == 200 and r.json()["subject"] == "demo.lake.door.opened"
    msgs = (await client.get("/api/messages", params={"subject": "demo.>"})).json()
    assert msgs[-1]["source"] == {"service": "script", "site": "lake"} and msgs[-1]["entities"] == ["ent_DOOR"]
    assert (await client.get("/api/messages", params={"subject": "a.>.b"})).status_code == 422
    first = r.json()["id"]
    for door in ("back", "side"):
        await client.post("/api/publish", json={"kind": "demo.door.opened", "data": {"door": door},
                                                "correlation": first if door == "back" else None})
    chain = (await client.get("/api/messages", params={"subject": ">", "correlation": first})).json()
    assert [m["data"]["door"] for m in chain] == ["front", "back"]  # the one that started it, and what carries it
    streams = {s["name"] for s in (await client.get("/api/streams")).json()}
    assert "RELAY_DEMO" in streams
    assert isinstance((await client.get("/api/consumers")).json(), list)
    assert (await client.get("/api/traffic")).status_code == 200


async def test_webhook_bridge(api: tuple[httpx.AsyncClient, Runtime]) -> None:
    client, _ = api
    body = {"reading": {"sensor": "t1", "value": 21.5, "unit": "C"}, "noise": True}
    assert (await client.post("/hooks/sensors", json=body)).status_code == 401
    assert (await client.post("/hooks/nope?token=hook", json=body)).status_code == 404
    r = await client.post("/hooks/sensors?token=hook", json=body)
    assert r.status_code == 200, r.text
    r = await client.post("/hooks/sensors", json={"reading": {"sensor": "t1"}}, headers={"Authorization": "Bearer hook"})
    assert r.status_code == 422
    msgs = (await client.get("/api/messages", params={"subject": "demo.*.reading.taken"})).json()
    assert msgs[-1]["data"] == body["reading"] and msgs[-1]["entities"] == ["ent_T1"]
    assert msgs[-1]["source"]["service"] == "sensors"


async def test_a_webhook_takes_only_the_ready_made_messages_its_config_names(
    api: tuple[httpx.AsyncClient, Runtime], registry: Registry
) -> None:
    client, rt = api
    registry.register("demo.reading.taken_back", 1, {"type": "object"})

    def message(kind: str) -> dict[str, Any]:
        source = Source(service="sigint", site="lake")
        return Envelope(source=source, kind=kind, data={"sensor": "t1", "value": 1}).to_cloudevent()

    r = await client.post("/hooks/sensors?token=hook", json=message("demo.reading.taken"))
    assert r.status_code == 422 and "cloudevents" in r.json()["detail"]
    hook = rt.bridges["sensors"]
    assert isinstance(hook, WebhookBridge)
    hook.ready = ["demo.reading.taken"]
    r = await client.post("/hooks/sensors?token=hook", json=message("demo.reading.taken"))
    assert r.status_code == 200, r.text
    r = await client.post("/hooks/sensors?token=hook", json=message("demo.reading.taken_back"))
    assert r.status_code == 422 and "demo.reading.taken_back" in r.json()["detail"]


@pytest.mark.parametrize("value", [None, ""])
@pytest.mark.parametrize("secret", ["token_env: HOOK_TOKEN_X", 'token: "${HOOK_TOKEN_X}"'])
def test_a_webhook_whose_token_is_not_set_does_not_start(
    secret: str, value: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "relay.yaml"
    file.write_text(f"bridges:\n  - {{name: sensors, type: webhook, kind: demo.reading.taken, {secret}}}\n")
    monkeypatch.delenv("HOOK_TOKEN_X", raising=False)
    if value is not None:
        monkeypatch.setenv("HOOK_TOKEN_X", value)
    monkeypatch.setenv("RELAY_TOKEN", "the API's")  # that one is no token for a webhook
    relay: Any = None
    with pytest.raises(ValueError, match="HOOK_TOKEN_X.* isn't set"):
        build(relay, load_config(file).bridges[0])
    monkeypatch.setenv("HOOK_TOKEN_X", "t")
    hook = build(relay, load_config(file).bridges[0])
    assert isinstance(hook, WebhookBridge) and hook.authorized("t") and not hook.authorized(None)


def test_the_kinds_a_webhook_takes_ready_made_are_a_list() -> None:
    hook = BridgeConfig.model_validate({"name": "sensors", "type": "webhook", "cloudevents": "plc.*"})
    relay: Any = None
    with pytest.raises(ValueError, match="list of kinds"):  # one letter at a time, its * would take every kind
        build(relay, hook)


async def test_mqtt_bridge_both_ways(api: tuple[httpx.AsyncClient, Runtime]) -> None:
    _, rt = api
    nc = rt.service.relay.nc
    out: list[dict[str, Any]] = []

    async def on_out(msg: Any) -> None:
        out.append(json.loads(msg.data))

    await nc.subscribe("home.readings.lake", cb=on_out)
    await asyncio.sleep(0.3)  # bridges subscribe as they start
    await nc.publish("zigbee2mqtt.front_door", b'{"contact": false}')  # what an MQTT client's publish looks like

    async def arrived() -> bool:
        msgs = await rt.service.messages("z2m.>")
        return bool(msgs) and msgs[-1]["entities"] == ["ent_DOOR"]

    await eventually(arrived)
    msgs = await rt.service.messages("z2m.>")
    assert msgs[-1]["data"] == {"topic": "zigbee2mqtt/front_door", "payload": {"contact": False}}
    await rt.service.publish("demo.reading.taken", {"sensor": "a", "value": 2, "unit": "C"})
    await eventually(lambda: len(out) == 1)
    assert out[0]["type"] == "demo.reading.taken" and out[0]["source"] == "/relay/lake/http"


async def test_home_assistant_bridge(nats_server: Server, registry: Registry, monkeypatch: pytest.MonkeyPatch) -> None:
    import websockets

    events = [
        {"event_type": "state_changed", "time_fired": "2026-12-20T20:00:00+00:00", "context": {"id": "ctx1"},
         "data": {"entity_id": "binary_sensor.front_door", "old_state": {"state": "off"}, "new_state": {"state": "on"}}},
        {"event_type": "state_changed", "data": {"entity_id": "sun.sun", "new_state": {"state": "below_horizon"}}},
        {"event_type": "automation_triggered", "data": {"name": "Porch light", "entity_id": "automation.porch"}},
        {"event_type": "call_service", "data": {"domain": "light"}},
    ]
    seen_auth: list[str] = []

    async def fake_ha(ws: Any) -> None:
        await ws.send(json.dumps({"type": "auth_required"}))
        auth = json.loads(await ws.recv())
        seen_auth.append(auth["access_token"])
        await ws.send(json.dumps({"type": "auth_ok"}))
        subs = [json.loads(await ws.recv()) for _ in range(2)]
        assert {s["event_type"] for s in subs} == {"state_changed", "automation_triggered"}
        for e in events:
            await ws.send(json.dumps({"id": 1, "type": "event", "event": e}))
        await asyncio.sleep(10)

    async with websockets.serve(fake_ha, "127.0.0.1", 0) as ha:
        port = next(iter(ha.sockets)).getsockname()[1]
        monkeypatch.setenv("HA_TOKEN", "ha-secret")
        cfg = standalone_config(nats_server.url)
        svc = RelayService(cfg, registry)
        await svc.start(guard=False)
        bridge = build(svc.relay, BridgeConfig.model_validate({
            "name": "lake-ha", "type": "homeassistant", "url": f"ws://127.0.0.1:{port}",
            "events": ["state_changed", "automation_triggered"], "exclude_domains": ["sun"],
            "entities": {"map": {"binary_sensor.front_door": "ent_DOOR"}}}))
        assert isinstance(bridge, HomeAssistantBridge)
        task = asyncio.create_task(bridge.run())

        async def two() -> bool:
            return len(await svc.messages("ha.>")) == 2

        await eventually(two)
        task.cancel()
        state, fired = await svc.messages("ha.>")
        assert seen_auth == ["ha-secret"]
        assert state["kind"] == "ha.state.changed" and state["entities"] == ["ent_DOOR"]
        assert state["time"].startswith("2026-12-20T20:00:00") and state["correlation"] == "ctx1"
        assert state["source"] == {"service": "home-assistant", "site": "lake"}
        assert fired["kind"] == "ha.event.fired" and fired["data"]["event_type"] == "automation_triggered"
        await svc.stop()


async def test_home_assistant_bridge_reads_doors_again_on_each_connection(
    nats_server: Server, registry: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A door that closed while the connection was down: Home Assistant never sends that change."""
    import websockets

    def door(state: str, changed: str) -> dict[str, Any]:
        return {"entity_id": "binary_sensor.front_door", "state": state, "attributes": {"device_class": "door"},
                "last_changed": changed, "context": {"id": f"ctx-{state}"}}

    other = {"entity_id": "sensor.power", "state": "5", "attributes": {}, "last_changed": "2026-12-20T19:00:00+00:00"}
    answers = [door("on", "2026-12-20T20:00:00+00:00"), door("off", "2026-12-20T20:07:00+00:00")]

    async def fake_ha(ws: Any) -> None:
        await ws.send(json.dumps({"type": "auth_required"}))
        await ws.recv()
        await ws.send(json.dumps({"type": "auth_ok"}))
        sub, ask = json.loads(await ws.recv()), json.loads(await ws.recv())
        assert (sub["type"], ask["type"]) == ("subscribe_events", "get_states") and ask["id"] > sub["id"]
        await ws.send(json.dumps({"id": sub["id"], "type": "result", "success": True, "result": None}))
        await ws.send(json.dumps({"id": ask["id"], "type": "result", "success": True, "result": [other, answers.pop(0)]}))
        if answers:
            return  # the connection drops, and the door closes meanwhile
        await asyncio.sleep(10)

    async with websockets.serve(fake_ha, "127.0.0.1", 0) as ha:
        monkeypatch.setenv("HA_TOKEN", "ha-secret")
        svc = RelayService(standalone_config(nats_server.url), registry)
        await svc.start(guard=False)
        port = next(iter(ha.sockets)).getsockname()[1]
        spec = {"name": "lake-ha", "type": "homeassistant", "url": f"ws://127.0.0.1:{port}", "reread": ["door"]}
        task = asyncio.create_task(build(svc.relay, BridgeConfig.model_validate(spec)).run())

        async def two() -> bool:
            return len(await svc.messages("ha.>")) == 2

        await eventually(two)
        task.cancel()
        was, now = await svc.messages("ha.>")
        assert (was["data"]["new_state"]["state"], now["data"]["new_state"]["state"]) == ("on", "off")
        assert now["data"]["old_state"] is None and now["data"]["component"] == "door"
        assert now["time"].startswith("2026-12-20T20:07:00")  # when it closed, not when Relay found out
        await svc.stop()


async def test_home_assistant_bridge_reads_doors_again_while_connected(
    nats_server: Server, registry: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A shut door keeps a recent reading while its sensor works, and has none that says anything once it doesn't (#216)."""
    import websockets

    clock = [f"2026-12-20T2{h}:00:00+00:00" for h in range(4)]
    asked: list[int] = []

    async def fake_ha(ws: Any) -> None:
        await ws.send(json.dumps({"type": "auth_required"}))
        await ws.recv()
        await ws.send(json.dumps({"type": "auth_ok"}))
        await ws.recv()
        for n, now in enumerate(clock):
            ask = json.loads(await ws.recv())
            assert ask["type"] == "get_states"
            asked.append(ask["id"])
            state, changed = ("off", "2026-12-01T08:00:00+00:00") if n < 3 else ("unavailable", now)
            door = {"entity_id": "binary_sensor.front_door", "state": state, "attributes": {"device_class": "door"},
                    "last_changed": changed, "last_updated": changed, "context": {"id": "ctx-shut"}}
            other = {"entity_id": "sensor.power", "state": "5", "attributes": {}, "last_changed": clock[0], "last_updated": now}
            await ws.send(json.dumps({"id": ask["id"], "type": "result", "success": True, "result": [other, door]}))
        await asyncio.sleep(10)

    async with websockets.serve(fake_ha, "127.0.0.1", 0) as ha:
        monkeypatch.setenv("HA_TOKEN", "ha-secret")
        svc = RelayService(standalone_config(nats_server.url), registry)
        await svc.start(guard=False)
        port = next(iter(ha.sockets)).getsockname()[1]
        spec = {"name": "lake-ha", "type": "homeassistant", "url": f"ws://127.0.0.1:{port}", "reread": ["door"],
                "reread_every": "1s"}
        task = asyncio.create_task(build(svc.relay, BridgeConfig.model_validate(spec)).run())

        async def five() -> bool:
            return len(await svc.messages("ha.>")) == 5

        await eventually(five, timeout=8)
        task.cancel()
        got = await svc.messages("ha.>")
        assert [m["data"]["entity_id"] for m in got] == ["binary_sensor.front_door"] * 5
        # when it changed, for whoever missed that, then as of each answer by Home Assistant's own clock
        assert [m["time"][:13] for m in got] == ["2026-12-01T08", *(t[:13] for t in clock)]
        assert [m["data"]["quality"] for m in got] == ["good"] * 4 + ["bad"]
        assert [m["correlation"] for m in got] == ["ctx-shut"] + [None] * 4  # the repeats don't fill that change's chain
        assert all(m["data"]["old_state"] is None for m in got) and asked == sorted(set(asked))
        route = HistorianRoute("ha.*.state.changed", "door", value="new_state.state", values={"on": 1.0, "off": 0.0})
        said = [line(Envelope.model_validate({k: v for k, v in m.items() if k != "subject"}), route) for m in got]
        assert all(said[:4]) and said[4] is None
        await svc.stop()


async def test_home_assistant_bridge_reads_thermometers_again_only_on_connection(
    nats_server: Server, registry: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A room that warmed up meanwhile is known at once, and a dead thermometer isn't made to look alive each hour (#276)."""
    import websockets

    asked: list[int] = []

    def state(entity_id: str, kind: str, value: str, changed: str) -> dict[str, Any]:
        return {"entity_id": entity_id, "state": value, "attributes": {"device_class": kind}, "last_changed": changed,
                "last_updated": changed, "context": {"id": f"ctx-{value}"}}  # fmt: skip

    async def fake_ha(ws: Any) -> None:
        await ws.send(json.dumps({"type": "auth_required"}))
        await ws.recv()
        await ws.send(json.dumps({"type": "auth_ok"}))
        await ws.recv()
        for _ in range(3):
            ask = json.loads(await ws.recv())
            asked.append(ask["id"])
            now = [state("sensor.kitchen", "temperature", "67.1", "2026-12-20T20:07:00+00:00"),
                   state("binary_sensor.front_door", "door", "off", "2026-12-20T19:00:00+00:00")]  # fmt: skip
            await ws.send(json.dumps({"id": ask["id"], "type": "result", "success": True, "result": now}))
        await asyncio.sleep(10)

    async with websockets.serve(fake_ha, "127.0.0.1", 0) as ha:
        monkeypatch.setenv("HA_TOKEN", "ha-secret")
        svc = RelayService(standalone_config(nats_server.url), registry)
        await svc.start(guard=False)
        port = next(iter(ha.sockets)).getsockname()[1]
        spec = {"name": "lake-ha", "type": "homeassistant", "url": f"ws://127.0.0.1:{port}", "reread": ["door"],
                "reread_every": "1s", "reread_connect": ["temperature"]}  # fmt: skip
        task = asyncio.create_task(build(svc.relay, BridgeConfig.model_validate(spec)).run())

        async def all_said() -> bool:
            return len(await svc.messages("ha.>")) == 5  # the door when it changed and at each of three answers

        await eventually(all_said, timeout=8)
        task.cancel()
        got = await svc.messages("ha.>")
        assert len(asked) == 3
        [kitchen] = [m for m in got if m["data"]["entity_id"] == "sensor.kitchen"]
        assert kitchen["data"]["new_state"]["state"] == "67.1" and kitchen["data"]["old_state"] is None
        assert kitchen["time"].startswith("2026-12-20T20:07:00")  # when it changed, so silence still counts from there
        await svc.stop()


async def test_a_change_that_could_not_be_published_is_read_again(
    nats_server: Server, registry: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As when NATS dies with a message on its way: Home Assistant's connection never noticed, so it won't say it again (#277)."""
    import websockets

    monkeypatch.setattr("relay.bridges.homeassistant.CATCH_UP_S", 0.3)
    shut, opened = "2026-12-20T19:00:00+00:00", "2026-12-20T20:07:00+00:00"
    now = {"entity_id": "binary_sensor.front_door", "state": "off", "attributes": {"device_class": "door"},
           "last_changed": shut, "context": {"id": "ctx-off"}}  # fmt: skip
    opens, connections = asyncio.Event(), []

    async def fake_ha(ws: Any) -> None:
        connections.append(ws)
        await ws.send(json.dumps({"type": "auth_required"}))
        await ws.recv()
        await ws.send(json.dumps({"type": "auth_ok"}))
        sub = json.loads(await ws.recv())

        async def tell() -> None:
            await opens.wait()
            old = dict(now)
            now.update(state="on", last_changed=opened, context={"id": "ctx-on"})
            event = {"event_type": "state_changed", "time_fired": opened, "context": now["context"],
                     "data": {"entity_id": now["entity_id"], "old_state": old, "new_state": now}}  # fmt: skip
            await ws.send(json.dumps({"id": sub["id"], "type": "event", "event": event}))

        telling = asyncio.create_task(tell())
        async for raw in ws:
            await ws.send(json.dumps({"id": json.loads(raw)["id"], "type": "result", "success": True, "result": [now]}))
        telling.cancel()

    async with websockets.serve(fake_ha, "127.0.0.1", 0) as ha:
        monkeypatch.setenv("HA_TOKEN", "ha-secret")
        svc = RelayService(standalone_config(nats_server.url), registry)
        await svc.start(guard=False)
        port = next(iter(ha.sockets)).getsockname()[1]
        spec = {"name": "lake-ha", "type": "homeassistant", "url": f"ws://127.0.0.1:{port}", "reread": ["door"]}
        bridge = build(svc.relay, BridgeConfig.model_validate(spec))
        publish, lost = svc.relay.publish_envelope, []

        async def failing(env: Envelope, **kw: Any) -> Envelope:
            if (env.data.get("new_state") or {}).get("state") == "on" and len(lost) < 2:  # the change, then the first try after
                lost.append(env)
                raise TimeoutError("nats: timeout")
            return await publish(env, **kw)

        monkeypatch.setattr(svc.relay, "publish_envelope", failing)
        task = asyncio.create_task(bridge.run())

        async def said(state: str) -> bool:
            return any(m["data"]["new_state"]["state"] == state for m in await svc.messages("ha.>"))

        await eventually(lambda: said("off"))
        opens.set()
        await eventually(lambda: said("on"))
        task.cancel()
        [door] = [m for m in await svc.messages("ha.>") if m["data"]["new_state"]["state"] == "on"]
        assert door["time"].startswith("2026-12-20T20:07:00") and len(lost) == 2 and len(connections) == 1
        await svc.stop()


def test_an_answer_is_never_from_the_future() -> None:
    soon = utcnow() + timedelta(hours=6)
    read = read_at([{"last_changed": "2026-12-20T20:00:00+00:00", "last_updated": None}, {"last_updated": soon.isoformat()}])
    assert read and datetime.fromisoformat(read) <= utcnow()
    assert read_at([{"last_changed": "2026-12-20T20:00:00+00:00"}, {}]) == "2026-12-20T20:00:00+00:00"
    assert read_at([]) is None


@pytest.mark.parametrize("bad", [{"reread_every": "1h"}, {"reread": ["door"], "reread_every": "0s"},
                                 {"reread": ["door"], "reread_every": "hourly"}])  # fmt: skip
async def test_a_reread_that_cannot_work_stops_the_bridge(
    bad: dict[str, Any], registry: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HA_TOKEN", "x")
    relay = RelayService(standalone_config("nats://127.0.0.1:1"), registry).relay
    spec = {"name": "lake-ha", "type": "homeassistant", "url": "ws://127.0.0.1:1", **bad}
    with pytest.raises(ValueError, match="reread_every|duration"):
        await build(relay, BridgeConfig.model_validate(spec)).run()


def test_bridge_plugins_are_discovered() -> None:
    assert {"webhook", "mqtt", "homeassistant"} <= set(available())


async def test_mcp_tools(nats_server: Server, registry: Registry) -> None:
    from fastmcp import Client

    from relay.mcp_server import build_server

    svc = RelayService(standalone_config(nats_server.url), registry)
    await svc.start(guard=False)
    async with Client(build_server(svc)) as mcp:
        names = {t.name for t in await mcp.list_tools()}
        assert {"info", "list_kinds", "get_kind", "validate", "publish", "recent_messages", "streams", "consumers",
                "dead_letters"} <= names
        r = await mcp.call_tool("publish", {"kind": "demo.reading.taken", "data": {"sensor": "a", "value": 1, "unit": "C"},
                                            "entities": ["ent_A"]})
        assert r.data["subject"] == "demo.lake.reading.taken"
        r = await mcp.call_tool("recent_messages", {"subject": "demo.>"})
        assert r.structured_content["result"][-1]["entities"] == ["ent_A"]
        r = await mcp.call_tool("validate", {"kind": "demo.reading.taken", "data": {}})
        assert r.data["ok"] is False
    await svc.stop()


