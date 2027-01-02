"""One project at a time (#554): which project each site says it is part of, and every list by it."""

from __future__ import annotations

import json
import time
from datetime import timedelta
from typing import Any

import httpx
import pytest
from conftest import Pair, Server, eventually
from test_sites import cfg, leaf_cfg
from test_tui import API, message, node, shown

from relay import Envelope, Source
from relay.app import Runtime, create_app
from relay.by_project import ByProject, narrowed
from relay.config import Config
from relay.console import Node
from relay.envelope import utcnow
from relay.service import RelayService
from relay.state import Component, SiteStatus
from relay.tui import RelayConsole

SITES = ["lake", "hewie", "northfield"]
DOMAINS = {"ha": {}, "work": {}, "sigint": {}, "lattice": {}, "scada": {}}


def hub_cfg(url: str = "nats://x", **more: Any) -> Config:
    said = cfg("lake", "hub", url, sites=SITES, domains=DOMAINS).model_dump()
    return Config.model_validate(said | {"namespace": "home"} | more)


@pytest.mark.parametrize(
    ("pattern", "site", "want"),
    [
        (">", "lake", "*.lake.*.*"),
        ("ha.>", "lake", "ha.lake.*.*"),
        ("ha.*.state.>", "lake", "ha.lake.state.*"),
        ("*.*.alert.opened", "lake", "*.lake.alert.opened"),
        ("ha.lake.state.changed", "lake", "ha.lake.state.changed"),
        ("ha.hewie.>", "lake", None),
        ("ha.lake", "lake", None),
    ],
)
def test_a_pattern_for_one_site(pattern: str, site: str, want: str | None) -> None:
    assert narrowed(pattern, site) == want


def test_a_project_left_out_is_where_the_bridges_look_things_up() -> None:
    def said(*spaces: str, **more: Any) -> str | None:
        bridges = [{"name": f"b{i}", "type": "mqtt", "entities": {"namespace": s}} for i, s in enumerate(spaces)]
        return Config.model_validate({"bridges": [*bridges, {"name": "x", "type": "mqtt"}], **more}).namespace

    assert said("field") == said("field", "field") == "field"
    assert said() is None and said("field", "home") is None  # which of them is for a person to say
    assert said("field", namespace="home") == "home"


async def test_a_site_says_its_project_in_its_heartbeat(hub_and_leaf: Pair) -> None:
    hub = RelayService(hub_cfg(hub_and_leaf.hub.url))
    leaf_said = leaf_cfg(hub_and_leaf.leaf.url).model_dump() | {"namespace": "field", "exercise": True}
    leaf = RelayService(Config.model_validate(leaf_said))
    await hub.start(guard=False)
    try:
        assert [p["name"] for p in await hub.projects()] == ["home"]  # hewie has said nothing yet
        await leaf.start(guard=False)
        await eventually(lambda: _named(hub, ["home", "field"]))
        home, field = await hub.projects()
        assert home == {"name": "home", "sites": ["lake", "northfield"], "exercise": False, "own": True, "open": 0, "urgent": 0}
        assert field == {"name": "field", "sites": ["hewie"], "exercise": True, "own": False, "open": 0, "urgent": 0}
        assert [s["site"] for s in await hub.sites("field")] == ["hewie"]
        assert [p["name"] for p in await leaf.projects()] == ["field"]  # a leaf hears nobody else
    finally:
        await leaf.stop()
        await hub.stop()


async def _named(svc: RelayService, want: list[str]) -> bool:
    return [p["name"] for p in await svc.projects()] == want


async def test_an_older_relay_says_nothing_and_is_the_hubs_own() -> None:
    st = SiteStatus.decode(b'{"site": "hewie", "status": "quiet", "since": "2026-12-28T00:00:00Z", "interval": 20, "grace": 2}')
    assert st.namespace is None and not st.exercise
    assert ByProject(RelayService(hub_cfg()), {"hewie": st}).of_site("hewie") == "home"


async def _two(svc: RelayService) -> None:
    """The field's Relay has been heard once: northfield is another project."""
    said = Envelope.model_validate(
        {"source": {"service": "relay", "site": "northfield"}, "kind": "relay.site.heartbeat",
         "data": {"interval_s": 3600, "namespace": "field", "exercise": True}}
    )  # fmt: skip
    assert svc.site_keeper is not None
    await svc.site_keeper.heard(said)


async def _say(svc: RelayService, kind: str, **data: Any) -> str:
    return (await svc.relay.publish(kind, data)).id


async def test_messages_are_of_the_project_they_are_about(hub_and_leaf: Pair) -> None:
    more: dict[str, Any] = {"registry": {"mode": "open"}}
    svc = RelayService(hub_cfg(hub_and_leaf.hub.url, **more))
    leaf_said = leaf_cfg(hub_and_leaf.leaf.url, sites=SITES, domains=DOMAINS).model_dump()
    leaf = RelayService(Config.model_validate(leaf_said | more | {"namespace": "field", "exercise": True}))
    await svc.start(guard=False)
    await leaf.start(guard=False)
    try:
        await eventually(lambda: _named(svc, ["home", "field"]))
        kitchen = await _say(svc, "ha.state.changed", entity_id="sensor.kitchen")
        reading = await _say(leaf, "scada.tag.changed", tag="W-1", site="lake")  # a leaf speaks for its own project
        ours = await _say(svc, "sigint.alert.opened", site="lake")
        theirs = await _say(svc, "sigint.alert.opened", site="hewie")
        minted = await _say(svc, "lattice.entity.minted", namespace="field")
        stranger = await _say(svc, "sigint.alert.opened", site="nowhere")
        for n in range(30):
            await _say(svc, "sigint.alert.opened", site="lake", n=n)

        async def got(project: str | None, **more: Any) -> set[str]:
            return {m["id"] for m in await svc.messages(project=project, **more)}

        async def arrived() -> bool:
            return len(await got(None)) == 36

        await eventually(arrived)
        assert await got("field") == {reading, theirs, minted}
        assert await got("field", limit=2, pattern="sigint.>") == {theirs}  # behind thirty of the house's
        assert await got("field", pattern="*.hewie.>") == {reading}
        home = await got("home")
        assert {kitchen, ours, stranger} <= home and not home & {reading, theirs, minted}  # what nobody can place is ours
        assert len(await got("home", limit=5)) == 5
        assert await got("nobody") == set()
        assert await got("home", correlation=theirs) == {theirs}  # a chain is followed wherever it goes
    finally:
        await leaf.stop()
        await svc.stop()


async def test_sources_and_values_are_of_the_project_of_their_site(nats_server: Server) -> None:
    svc = RelayService(hub_cfg(nats_server.url, registry={"mode": "open"}))
    await svc.start(guard=False)
    try:
        await _two(svc)
        await svc.report_source("lake-ha", "online")
        kv = await svc.state.sources_bucket()
        row = {"source": "scada", "status": "offline", "since": "2026-12-28T00:00:00+00:00",
               "last_seen": "2026-12-28T00:00:00+00:00", "interval": 30, "reason": "refused"}  # fmt: skip
        await kv.put("northfield.scada", json.dumps(row | {"site": "northfield"}).encode())
        assert [r["source"] for r in await svc.sources()] == ["lake-ha", "scada"]
        assert [r["source"] for r in await svc.sources(project="home")] == ["lake-ha"]
        assert [r["source"] for r in await svc.sources(project="field")] == ["scada"]
        assert {p["name"]: (p["open"], p["exercise"]) for p in await svc.projects()} == {"home": (0, False), "field": (1, True)}
        transport = httpx.ASGITransport(app=create_app(svc.cfg, Runtime(svc.cfg, svc), start=False))
        async with httpx.AsyncClient(transport=transport, base_url="http://relay") as http:
            assert [p["name"] for p in (await http.get("/api/projects")).json()] == ["home", "field"]
            assert [r["source"] for r in (await http.get("/api/sources?project=field")).json()] == ["scada"]
            assert [r["site"] for r in (await http.get("/api/sites?project=field")).json()] == ["northfield"]
            assert (await http.get("/api/state?project=field")).json() == []
            now = utcnow()
            for site in ("lake", "northfield", "unlisted"):
                await svc.state.put(Component(site, "lt-1", "level", 3, "scada", now, "good", 60, now + timedelta(hours=1)))
            for project, there in (("home", ["lake", "unlisted"]), ("field", ["northfield"])):
                assert [e["site"] for e in (await http.get(f"/api/state?project={project}")).json()] == there
            for site in ("lake", "northfield"):
                svc.traffic.see(Envelope(source=Source(service="scada", site=site), kind="scada.tag.changed", data={}), ok=True)
            sent = (await http.get("/api/traffic?project=home")).json()["publishers"]
            assert [r["source"] for r in sent] == ["scada@lake"]
            sent = (await http.get("/api/traffic?project=field")).json()["publishers"]
            assert [r["source"] for r in sent] == ["scada@northfield"]
            assert len((await http.get("/api/traffic")).json()["publishers"]) == 2
            svc.traffic.started -= 300  # as if it had run a while, and these came in the last whole minute
            now_in = int((time.monotonic() - svc.traffic.started) // 60)
            svc.traffic.minutes[-1] = (now_in - 1, svc.traffic.minutes[-1][1])
            by_minute = (await http.get("/api/traffic/history?project=field")).json()["sources"]
            assert [(r["source"], r["per_s"][-1]) for r in by_minute] == [("scada@northfield", 0.017)]
            assert len((await http.get("/api/traffic/history")).json()["sources"]) == 2
            assert (await http.get("/api/sites?project=")).status_code == 422
    finally:
        await svc.stop()


# -- the console -------------------------------------------------------------------------------------------------
HOME = {"name": "home", "sites": ["lake", "hewie"], "exercise": False, "own": True, "open": 2, "urgent": 1}
FIELD = {"name": "field", "sites": ["northfield"], "exercise": True, "own": False, "open": 1, "urgent": 0}
CABIN = {"name": "cabin", "sites": ["cabin"], "exercise": False, "own": False, "open": 1, "urgent": 1}


def of(projects: list[dict[str, Any]], asked: list[httpx.Request]) -> Node:
    n = node(asked)
    before = n.http._transport

    async def answer(request: httpx.Request) -> httpx.Response:
        project = request.url.params.get("project")
        if request.url.path == "/api/projects":
            return httpx.Response(200, json=projects)
        if request.url.path == "/api/messages" and project == "field":
            return httpx.Response(200, json=[message(90, "scada.northfield.tag.changed", tag="W-1")])
        if request.url.path == "/api/tail" and project == "field":
            return httpx.Response(200, text=": connected\n\n")
        if request.url.path == "/api/sources" and project == "field":
            return httpx.Response(200, json=[API["/api/sources"][0] | {"site": "northfield", "source": "scada"}])
        if request.url.path == "/api/traffic" and project == "field":
            sent = [{"source": "scada@northfield", "kind": "scada.tag.changed", "count": 5, "rejected": 0, "last": None}]
            return httpx.Response(200, json={"rate_per_s": 0.4, "publishers": sent})
        if request.url.path == "/api/sites" and project == "field":
            return httpx.Response(200, json=[])
        return await before.handle_async_request(request)

    return Node("http://relay", "t", httpx.MockTransport(answer))


def lines(app: RelayConsole) -> str:
    return str(next(iter(app.screen_stack[0].query(".choices"))).render())


async def test_the_console_shows_one_project_at_a_time() -> None:
    asked: list[httpx.Request] = []
    app = RelayConsole(of([HOME, FIELD, CABIN], asked), splash=False, refresh=0.05)
    async with app.run_test(size=(100, 40)) as pilot:
        await eventually(lambda: "lake-ha" in shown(app, "#home-view"))
        assert "home ▾" in lines(app) and "cabin: 1 site or source needs a look" in lines(app)
        assert "field" not in lines(app)  # nothing there is real, so it doesn't call
        await eventually(lambda: len(app.rows["messages"]) > 1)
        await pilot.press("N")
        await pilot.press("down", "enter")
        await eventually(lambda: "scada" in shown(app, "#home-view"))
        assert "lake-ha@lake is offline" not in shown(app, "#home-view")
        assert "scada@northfield" in shown(app, "#home-view").split("Who publishes most")[1]
        assert "RELAY_HA" in shown(app, "#home-view")  # what delivers the messages is every project's
        await eventually(lambda: [m["id"] for m in app.rows["messages"]] == ["01M090"])
        await pilot.press("2")
        await pilot.press("c")  # a chain is followed wherever it goes
        await eventually(lambda: asked and any("correlation" in r.url.params for r in asked))
        assert all("project" not in r.url.params for r in asked if "correlation" in r.url.params)
        await pilot.press("4")
        await eventually(lambda: "of every project" in shown(app, "#status"))


async def test_a_node_with_one_project_has_no_picker() -> None:
    app = RelayConsole(of([HOME], []), splash=False, refresh=0.05)
    async with app.run_test(size=(48, 40)) as pilot:
        await eventually(lambda: bool(app.projects))
        await pilot.press("N")
        assert len(app.screen_stack) == 1 and lines(app) == ""
