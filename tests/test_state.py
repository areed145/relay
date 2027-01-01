"""Last values, liveness and quality (#44, #45, #87), kind schemas (#11), and the historian and pager bridges (#38, #62)."""

from __future__ import annotations

import asyncio
import itertools
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import nats
import pytest
from conftest import Server, eventually, standalone_config

from relay import Envelope, Registry, Source
from relay.app import Runtime, create_app
from relay.bridges import available, build
from relay.bridges.homeassistant import component_of, quality_of
from relay.bridges.influxdb import InfluxDbBridge, line
from relay.bridges.notify import NotifyBridge
from relay.bridges.templating import fields, fill, wanted
from relay.config import BridgeConfig, StateRoute
from relay.registry import push_kinds
from relay.service import RelayService
from relay.state import AT_ONCE, Component, SourceStatus, components_from, get_all, key_token
from relay.subjects import Kind

NOW = datetime(2026, 12, 20, 20, 0, tzinfo=UTC)


def ha(
    entity_id: str,
    state: str,
    *,
    at: datetime = NOW,
    device_class: str | None = None,
    entities: list[str] | None = None,
    site: str = "lake",
) -> Envelope:
    attrs = {"device_class": device_class, "unit_of_measurement": "°C"} if device_class else {}
    new = {"state": state, "attributes": attrs}
    return Envelope(
        source=Source(service="home-assistant", site=site),
        kind="ha.state.changed",
        time=at,
        entities=entities or [],
        data={"entity_id": entity_id, "new_state": new, "component": component_of(entity_id, new), "quality": quality_of(new)},
    )


# -- pure functions --------------------------------------------------------------------------------------------
def test_home_assistant_states_carry_component_and_quality() -> None:
    assert component_of("sensor.freezer_temperature", {"attributes": {"device_class": "temperature"}}) == "temperature"
    assert component_of("lock.front_door", {"state": "locked"}) == "lock"
    assert quality_of({"state": "unavailable"}) == "bad" and quality_of(None) == "bad"
    assert quality_of({"state": "-18.5"}) == "good"


def test_components_from_a_message() -> None:
    route = StateRoute(components={"temperature": {"stale_after": "10m", "expire_after": "30m"}})
    [c] = components_from(
        ha("sensor.freezer_temperature", "-18.5", device_class="temperature", entities=["ent_FREEZER"]), route, now=NOW
    )
    assert (c.entity, c.component, c.value, c.quality, c.ref) == (
        "ent_FREEZER",
        "temperature",
        "-18.5",
        "good",
        "sensor.freezer_temperature",
    )
    assert c.stale_after == 600 and c.expires == NOW + timedelta(minutes=30)
    assert c.key == "lake.ent_FREEZER.temperature"
    assert Component.decode(c.encode()) == c
    # No Lattice id: the source's own name is the entity. A late replay that has already expired sets nothing.
    [c] = components_from(ha("binary_sensor.front_door", "on"), route, now=NOW)
    assert c.entity == "binary_sensor.front_door" and key_token(c.entity) == "binary_sensor/front_door"
    assert components_from(ha("binary_sensor.front_door", "on"), route, now=NOW + timedelta(days=1)) == []


def test_a_value_said_again_keeps_when_it_changed() -> None:
    """A reread, or a new attribute, gives an old value a new time (#320)."""

    def said(changed: Any) -> dict[str, Any]:
        env = ha("lock.front_door", "locked")
        env.data["new_state"]["last_changed"] = changed
        [c] = components_from(env, StateRoute(), now=NOW)
        assert Component.decode(c.encode()) == c
        return c.view(NOW)

    long_ago = NOW - timedelta(hours=3)
    v = said(long_ago.isoformat())
    assert (v["time"], v["changed"]) == (NOW.isoformat(), long_ago.isoformat())
    assert said("2026-12-20T17:00:00")["changed"] == long_ago.isoformat()  # no offset: UTC, as everywhere
    assert all("changed" not in said(odd) for odd in (None, "", "a while ago", 7))
    before = json.loads(components_from(ha("lock.front_door", "locked"), StateRoute(), now=NOW)[0].encode())
    del before["changed"]  # as an older Relay stored it
    assert Component.decode(json.dumps(before).encode()).changed is None


def test_quality_downgrades_with_age_and_a_dead_source() -> None:
    [c] = components_from(
        ha("sensor.freezer_temperature", "-18", device_class="temperature"),
        StateRoute(stale_after="10m", expire_after="1h"),
        now=NOW,
    )
    assert c.view(NOW + timedelta(minutes=5))["quality"] == "good"
    late = c.view(NOW + timedelta(minutes=11))
    assert late["quality"] == "uncertain" and "expected interval" in late["why"]
    assert c.view(NOW, source_online=False)["quality"] == "uncertain"
    [bad] = components_from(ha("sensor.freezer_temperature", "unavailable"), StateRoute(), now=NOW)
    assert bad.view(NOW + timedelta(hours=2))["quality"] == "bad"  # bad stays bad, never "uncertain"


def test_a_source_without_heartbeats_reads_offline() -> None:
    st = SourceStatus("lake", "home-assistant", "online", NOW, NOW, 30.0)
    assert st.view(NOW + timedelta(seconds=59))["status"] == "online"
    gone = st.view(NOW + timedelta(seconds=61))
    assert gone["status"] == "offline" and "no heartbeat" in gone["reason"]


def test_relay_owns_only_its_source_kinds() -> None:
    assert str(Kind.parse("relay.source.online")) == "relay.source.online"
    with pytest.raises(ValueError):
        Kind.parse("relay.source.renamed")


def test_templates() -> None:
    env = Envelope(
        source=Source(service="dispatch", site="lake"),
        kind="work.task.created",
        correlation="c1",
        entities=["ent_F"],
        data={"case_id": "case_1", "step": "triage", "title": "Freezer warm"},
    )
    v = fields(env)
    assert fill("{site}: {title} {missing}", v) == "lake: Freezer warm "
    assert fill("{correlation}/{entity}/{event}", v) == "c1/ent_F/created"
    assert wanted({"step": "triage"}, v) and wanted({"step": ["triage", "review"]}, v)
    assert not wanted({"step": "review"}, v)


def test_historian_line_protocol() -> None:
    bridge_cfg = {
        "match": "ha.*.state.changed",
        "measurement": "{component}",
        "ref": "entity_id",
        "value": "new_state.state",
        "unit": "new_state.attributes.unit_of_measurement",
        "quality": "quality",
    }
    from relay.bridges.influxdb import HistorianRoute

    route = HistorianRoute(**bridge_cfg)
    p = line(ha("sensor.freezer_temperature", "-18.5", device_class="temperature", entities=["ent_F"]), route)
    assert p == (
        "temperature,entity=ent_F,quality=good,ref=sensor.freezer_temperature,site=lake,unit=°C "
        f"value=-18.5 {int(NOW.timestamp() * 1e9)}"
    )
    assert line(ha("binary_sensor.front_door", "on"), route) is None  # not a number: not a reading


def test_historian_writes_true_and_false_as_numbers() -> None:
    """A control system's alarm is a tag that is true while it stands (relay#347)."""
    from relay.bridges.influxdb import HistorianRoute

    route = HistorianRoute("scada.*.tag.changed", "{component}", ref="tag", value="value", quality="quality")

    def said(value: Any, quality: str = "good") -> str | None:
        data = {"tag": "GLC.unit_B_trip", "component": "unit_B_trip", "value": value, "quality": quality}
        return line(Envelope(source=Source(service="scada", site="field"), kind="scada.tag.changed", time=NOW, data=data), route)

    assert " value=1.0 " in (said(True) or "") and " value=0.0 " in (said(False) or "")
    assert said(None, "bad") is None  # a dead link neither raises an alarm nor clears one


def test_historian_writes_words_as_the_numbers_they_stand_for() -> None:
    route = {"match": "ha.*.state.changed", "measurement": "{component}", "ref": "entity_id", "value": "new_state.state"}
    b = _bridge(
        InfluxDbBridge,
        {"name": "historian", "type": "influxdb", "routes": [route | {"values": {"on": 1, "off": 0, "unlocked": 0}}]},
        lambda req: httpx.Response(204),
    )
    said = {s: b.lines(ha("binary_sensor.front_door", s, device_class="door")) for s in ("on", "off", "unavailable", "7")}
    assert [" value=1.0 " in said["on"][0], " value=0.0 " in said["off"][0], " value=7.0 " in said["7"][0]] == [True] * 3
    assert said["unavailable"] == []  # neither open nor shut
    for bad in ({True: 1}, {"on": "yes"}):  # YAML reads an unquoted on as true
        with pytest.raises(ValueError, match="values"):
            _bridge(InfluxDbBridge, {"name": "h", "type": "influxdb", "routes": [route | {"values": bad}]}, None)
        with pytest.raises(ValueError, match="words"):
            _bridge(InfluxDbBridge, {"name": "h", "type": "influxdb", "routes": [route | {"words": bad}]}, None)


# -- bridges over HTTP ---------------------------------------------------------------------------------------
def _bridge(cls: Any, spec: dict[str, Any], handler: Any) -> Any:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://far")
    return cls(None, BridgeConfig.model_validate(spec), client=client)


async def test_historian_writes_points() -> None:
    got: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        got.append(req)
        return httpx.Response(204)

    b = _bridge(
        InfluxDbBridge,
        {
            "name": "historian",
            "type": "influxdb",
            "org": "home",
            "bucket": "readings",
            "routes": [
                {"match": "ha.*.state.changed", "measurement": "{component}", "ref": "entity_id", "value": "new_state.state"}
            ],
        },
        handler,
    )
    assert await b.write(ha("sensor.freezer_temperature", "-18", device_class="temperature")) == 1
    assert await b.write(ha("binary_sensor.front_door", "on")) == 0
    [req] = got
    assert req.url.path == "/api/v2/write" and req.url.params["bucket"] == "readings"
    assert req.content.decode().startswith("temperature,quality=good,ref=sensor.freezer_temperature,site=lake")


async def test_pager_sends_a_linked_page() -> None:
    got: list[dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        got.append({"path": req.url.path, **json.loads(req.content)})
        return httpx.Response(200, json=[])

    b = _bridge(
        NotifyBridge,
        {
            "name": "pager",
            "type": "notify",
            "link": "https://conn.lake/m/#/case/{case_id}",
            "target": {"type": "homeassistant", "services": ["mobile_app_phone"]},
            "routes": [
                {
                    "match": "work.*.task.created",
                    "when": {"step": "triage"},
                    "title": "{site}: {title}",
                    "message": "A new case needs triage",
                }
            ],
        },
        handler,
    )
    env = Envelope(
        source=Source(service="dispatch", site="lake"),
        kind="work.task.created",
        correlation="corr1",
        data={"case_id": "case_9", "task_id": "t1", "step": "triage", "title": "Freezer warm"},
    )
    await b.handle(env)
    await b.handle(env.model_copy(update={"data": {**env.data, "step": "review"}}))  # not a triage task: no page
    assert got == [
        {
            "path": "/api/services/notify/mobile_app_phone",
            "title": "lake: Freezer warm",
            "message": "A new case needs triage",
            "data": {
                "tag": "corr1",
                "group": "ops-os",
                "url": "https://conn.lake/m/#/case/case_9",
                "clickAction": "https://conn.lake/m/#/case/case_9",
            },
        }
    ]


def test_new_bridges_are_plugins() -> None:
    assert {"influxdb", "notify"} <= set(available())


def test_push_kinds_over_http(tmp_path: Any) -> None:
    (tmp_path / "mine.yaml").write_text(
        "kinds:\n  - kind: sigint.alert.opened\n    description: d\n"
        "    versions: {1: {type: object}, 2: {type: object, required: [alert_id]}}\n"
    )
    seen: list[tuple[str, int]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        seen.append((req.url.path, body["version"]))
        assert req.headers["authorization"] == "Bearer s3cret"
        return httpx.Response(200, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://relay")
    assert push_kinds("http://relay", [tmp_path], token="s3cret", client=client) == [
        "sigint.alert.opened v1",
        "sigint.alert.opened v2",
    ]
    assert seen == [("/api/kinds/sigint.alert.opened", 1), ("/api/kinds/sigint.alert.opened", 2)]


# -- against NATS --------------------------------------------------------------------------------------------
def ageless(entity: dict[str, Any]) -> dict[str, Any]:
    """An entity's state without how old each value is, which is worked out anew at every read."""
    parts = {name: {k: v for k, v in c.items() if k != "age_s"} for name, c in entity["components"].items()}
    return entity | {"components": parts}


async def test_state_keeper_keeps_last_values(nats_server: Server, registry: Registry) -> None:
    cfg = standalone_config(nats_server.url)
    svc = RelayService(cfg, registry)
    await svc.start(guard=False)
    try:
        now = datetime.now(UTC)
        old = ha(
            "sensor.freezer_temperature",
            "-19",
            at=now - timedelta(minutes=2),
            device_class="temperature",
            entities=["ent_FREEZER"],
        )
        new = ha("sensor.freezer_temperature", "-8.5", at=now, device_class="temperature", entities=["ent_FREEZER"])
        door = ha("binary_sensor.front_door", "on", at=now, device_class="door")
        for env in (new, old, door):  # out of order: the older value must not win
            await svc.relay.publish_envelope(env)

        async def kept() -> bool:
            return len(await svc.entities_state()) == 2

        await eventually(kept)
        [freezer] = await svc.entity_state("ent_FREEZER")
        assert freezer["components"]["temperature"]["value"] == "-8.5"
        assert freezer["components"]["temperature"]["quality"] == "good"
        assert freezer["refs"] == ["sensor.freezer_temperature"]
        await asyncio.sleep(0.15)  # its age has moved on by the next read
        [by_ref] = await svc.entity_state("sensor.freezer_temperature")  # found by its ref too
        assert ageless(by_ref) == ageless(freezer)
        [front] = await svc.relay.state("binary_sensor.front_door")
        assert front["components"]["door"]["value"] == "on"

        # Liveness: the source goes offline, and its values turn uncertain.
        await svc.report_source("home-assistant", "online")
        assert {s["source"]: s["status"] for s in await svc.sources()}["home-assistant"] == "online"
        await svc.report_source("home-assistant", "offline", "connection lost")
        [src] = [s for s in await svc.relay.sources() if s["source"] == "home-assistant"]
        assert (src["status"], src["reason"]) == ("offline", "connection lost")
        [freezer] = await svc.entity_state("ent_FREEZER")
        assert freezer["components"]["temperature"]["quality"] == "uncertain"
    finally:
        await svc.stop()


async def test_bridges_report_liveness_and_state_is_served(nats_server: Server, registry: Registry) -> None:
    cfg = standalone_config(nats_server.url)
    cfg.bridges = [BridgeConfig.model_validate({"name": "sensors", "type": "webhook", "kind": "demo.reading.taken"})]
    rt = Runtime(cfg, RelayService(cfg, registry))
    await rt.start()
    app = create_app(cfg, rt, start=False)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://relay") as client:

            async def online() -> bool:
                r = (await client.get("/api/sources")).json()
                return bool(r) and r[0]["status"] == "online"

            await eventually(online)
            [src] = (await client.get("/api/sources")).json()
            assert src["source"] == "sensors" and src["site"] == "lake"
            info = (await client.get("/api/info")).json()
            assert info["bridges"][0]["status"] == "online"

            await rt.service.relay.publish_envelope(
                ha("sensor.freezer_temperature", "-18", at=datetime.now(UTC), device_class="temperature")
            )

            async def has_state() -> bool:
                return (await client.get("/api/state/sensor.freezer_temperature")).status_code == 200

            await eventually(has_state)
            [e] = (await client.get("/api/state")).json()
            assert e["components"]["temperature"]["value"] == "-18"
            assert (await client.get("/api/state/nothing.here")).status_code == 404

            s = (await client.get("/api/kinds/demo.reading.taken/schema")).json()
            assert s["$id"] == "relay:demo.reading.taken/v2" and "unit" in s["required"]
            s1 = (await client.get("/api/kinds/demo.reading.taken/schema", params={"version": 1})).json()
            assert s1["$id"] == "relay:demo.reading.taken/v1"
            assert (await client.get("/api/kinds/demo.reading.taken/schema", params={"version": 9})).status_code == 404
    finally:
        await rt.stop()
    # Stopping says so: the source is offline, not merely quiet.
    svc = RelayService(cfg, registry)
    await svc.relay.connect()
    try:
        [src] = await svc.sources()
        assert (src["status"], src["reason"]) == ("offline", "relay stopped")
    finally:
        await svc.relay.close()


async def test_state_and_schema_mcp_tools(nats_server: Server, registry: Registry) -> None:
    from fastmcp import Client

    from relay.mcp_server import build_server

    svc = RelayService(standalone_config(nats_server.url), registry)
    await svc.start(guard=False)
    try:
        await svc.relay.publish_envelope(ha("lock.front_door", "locked", at=datetime.now(UTC)))

        async def kept() -> bool:
            return bool(await svc.entities_state())

        await eventually(kept)
        async with Client(build_server(svc)) as mcp:
            names = {t.name for t in await mcp.list_tools()}
            assert {"get_state", "sources", "get_schema"} <= names
            r = await mcp.call_tool("get_state", {"entity": "lock.front_door"})
            assert r.structured_content["result"][0]["components"]["lock"]["value"] == "locked"
            r = await mcp.call_tool("get_schema", {"kind": "ha.state.changed"})
            assert r.data["$id"] == "relay:ha.state.changed/v1"
    finally:
        await svc.stop()


def test_build_rejects_unknown_targets() -> None:
    with pytest.raises(ValueError, match="not supported"):
        build(None, BridgeConfig.model_validate({"name": "p", "type": "notify", "target": {"type": "carrier-pigeon"}}))


async def test_lattice_resolver_qualifies_refs() -> None:
    from relay.entities import LatticeResolver

    asked: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        asked.append(req.url.params["ref"])
        return httpx.Response(200, json={"entities": ["ent_FREEZER"]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://lattice")
    resolve = LatticeResolver("http://lattice", "home", "ha_entity", ref="lake/{ref}", client=client)
    assert await resolve("sensor.freezer_temperature") == ["ent_FREEZER"]
    assert await resolve("sensor.freezer_temperature") == ["ent_FREEZER"]  # cached
    assert asked == ["ha_entity=lake/sensor.freezer_temperature"]


async def test_lattice_out_of_reach_holds_up_one_message_not_every_one(monkeypatch: pytest.MonkeyPatch) -> None:
    from relay import entities

    now, asked, up, takes = 1000.0, [], True, 5.0
    monkeypatch.setattr(entities.time, "monotonic", lambda: now)

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal now
        asked.append(req.url.params["ref"])
        if not up:
            now += takes
            raise httpx.ConnectTimeout("the link is down")
        return httpx.Response(200, json={"entities": ["ent_DOOR"]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://lattice")
    resolve = entities.LatticeResolver("http://lattice", "home", "ha_entity", ttl=600, retry=30, client=client)
    assert await resolve("lock.door") == ["ent_DOOR"]

    up, now = False, now + 601  # the answer is too old, and Lattice can't be reached
    asked.clear()
    assert await resolve("lock.door") == ["ent_DOOR"]  # the last ids known
    for n in range(50):
        assert await resolve(f"sensor.s{n}") == []
    assert await resolve("lock.door") == ["ent_DOOR"]
    assert asked == ["ha_entity=lock.door"]  # only the first waited for it

    up, now = True, now + 31
    assert await resolve("sensor.s1") == ["ent_DOOR"]

    up, takes = False, 0.01  # restarting: it refuses at once, which holds up nothing, so the next message asks again
    assert await resolve("sensor.new") == []
    up = True
    assert await resolve("sensor.new") == ["ent_DOOR"]


async def test_a_value_that_is_being_replaced_is_never_missing(nats_server: Server) -> None:
    """One in three reads or so came back empty while a key was written without a pause (#384)."""
    nc = await nats.connect(nats_server.url)
    writer = await nats.connect(nats_server.url)
    kv = await nc.jetstream().create_key_value(bucket="B")
    busy = await writer.jetstream().key_value("B")
    await kv.put("lake.a.x", b"0")
    await kv.put("hewie.a.x", b"other")

    async def write() -> None:
        for i in itertools.count(1):
            await busy.put("lake.a.x", str(i).encode())

    writing = asyncio.create_task(write())
    try:
        for _ in range(300):
            assert len(await get_all(kv, "lake.*.*")) == 1
        await kv.delete("hewie.a.x")
        assert await get_all(kv, "hewie.*.*") == await get_all(kv, "nowhere.>") == []
    finally:
        writing.cancel()
        await writer.close()
        await nc.close()


async def test_many_values_are_asked_for_together_and_only_of_the_sites_wanted(nats_server: Server) -> None:
    """One by one, a hub with 3,500 values took a second and a half to say them, and so did every page that reads them."""
    nc = await nats.connect(nats_server.url)
    kv = await nc.jetstream().create_key_value(bucket="B")
    sites = {f"{site}.e{i:03}.x": f"{site}{i}".encode() for site in ("lake", "field") for i in range(100)}
    for key, value in sites.items():
        await kv.put(key, value)
    under_way, most, read, get = 0, 0, [], kv.get

    async def watched(key: str) -> Any:
        nonlocal under_way, most
        read.append(key)
        under_way += 1
        most = max(most, under_way)
        try:
            return await get(key)
        finally:
            under_way -= 1

    kv.get = watched  # type: ignore[method-assign]
    assert sorted(await get_all(kv, ">")) == sorted(sites.values())
    assert 1 < most <= AT_ONCE
    read.clear()
    assert len(await get_all(kv, ">", lambda site: site == "field")) == 100 and not [k for k in read if k.startswith("lake.")]
    await nc.close()


async def test_a_read_that_is_given_up_leaves_no_subscription(nats_server: Server) -> None:
    """Helm asks every second whether a command took effect, and gives up after a few (#305)."""
    nc = await nats.connect(nats_server.url)
    kv = await nc.jetstream().create_key_value(bucket="B")
    await kv.put("lake.a.x", b"0")
    await get_all(kv, ">")
    before = len(nc._subs)
    for turns in range(1, 40):  # given up a little later each time
        reading = asyncio.create_task(get_all(kv, ">"))
        for _ in range(turns):
            await asyncio.sleep(0.0002)
        reading.cancel()
        await asyncio.gather(reading, return_exceptions=True)
    assert len(nc._subs) == before
    await nc.close()
