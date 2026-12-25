"""A person is told when a piece of Ops OS stops, also when it is one that pages go through (#37)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest
import yaml
from conftest import KINDS, ROOT, Pair, Server, eventually

from relay import Envelope, Source
from relay.app import create_app
from relay.cli import main
from relay.config import Config, expand_env
from relay.pieces import PieceKeeper
from relay.reach import NoAnswer
from relay.service import RelayService
from relay.store import PieceRow, SqliteStore

PAGER = {
    "name": "pager",
    "type": "notify",
    "channels": {"ntfy": {"type": "ntfy", "url": "http://ntfy"}},
    "people": {"jo": {"ntfy": "site-jo"}, "sam": {"ntfy": "site-sam"}},
    "links": {"triage": "http://conn/m/#/"},
    "routes": [{"match": "work.*.page.*", "page": True}],
}
DISPATCH = {"url": "http://dispatch:8100", "page": ["jo"], "means": "no alarm reaches anyone until it is back"}
SIGINT = {"url": "http://sigint:8000", "path": "/readyz", "means": "no alarm can go off until it is back"}


class World:
    """The pieces' health and the phone, over one fake transport."""

    def __init__(self) -> None:
        self.answers: dict[str, httpx.Response | None] = {}
        self.pages: list[dict[str, Any]] = []
        self.refuse: set[str] = set()

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.host == "ntfy":
            body = json.loads(req.content)
            if body["topic"] in self.refuse:
                return httpx.Response(500)
            self.pages.append(body)
            return httpx.Response(200)
        if req.url.path == "/readyz" and f"{req.url.host}/readyz" not in self.answers:
            return httpx.Response(404)
        got = self.answers.get(f"{req.url.host}{req.url.path}", httpx.Response(200, json={"ok": True}))
        if got is None:
            raise httpx.ConnectError("refused")
        return httpx.Response(got.status_code, content=got.content)

    def titles(self) -> list[str]:
        out = [p["title"] for p in self.pages]
        self.pages.clear()
        return out


def cfg(url: str = "nats://127.0.0.1:1", site: str = "lake", role: str = "hub", store: str = "memory", **pieces: Any) -> Config:
    return Config.model_validate(
        {
            "site": site,
            "nats": {"servers": [url]},
            "store": store,
            "registry": {"paths": [str(KINDS)]},
            "liveness": {"interval": "1s", "grace": 1},
            "topology": {"role": role, "sites": ["lake", "hewie"], "hub_site": "lake", "domains": {"ha": {}, "work": {}}},
            "bridges": [PAGER],
            "pieces": {"every": "1s", "after": "1s", "watch": pieces},
        }
    )


def service(world: World, c: Config, monkeypatch: pytest.MonkeyPatch) -> RelayService:
    svc = RelayService(c)
    pager = svc.reach().pager
    for ch in pager.channels.values():
        monkeypatch.setattr(ch, "client", httpx.AsyncClient(transport=httpx.MockTransport(world)))
    svc.pieces.client = httpx.AsyncClient(transport=httpx.MockTransport(world))
    return svc


async def after(keeper: PieceKeeper, seconds: float) -> None:
    """Look, as if everything that is wrong had been for so long."""
    await keeper.check()
    for w in keeper.watches.values():
        if w.bad_since is not None:
            w.bad_since -= seconds
    await keeper.check()


async def looks(keeper: PieceKeeper) -> None:
    """As many good answers as it takes to believe that something is back."""
    for _ in range(3):
        await keeper.check()


# -- the config --------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("watch", "why"),
    [
        ({"sigint": {}}, "needs a url"),
        ({"nats": {}}, "needs page"),
        ({"nats": {"url": "http://nats", "page": ["jo"]}}, "takes no url"),
        ({"lake": {"site": "lake", "page": ["jo"]}}, "A hub uses liveness"),
        ({"sigint": {"url": "http://x", "site": "lake"}}, "not both"),
        ({"Sigint": {"url": "http://x"}}, "lowercase"),
    ],
)
def test_a_watch_that_could_tell_nobody_is_refused(watch: dict[str, Any], why: str) -> None:
    with pytest.raises(ValueError, match=why):
        cfg(**watch)


def test_a_leaf_pages_itself_and_needs_a_pager() -> None:
    with pytest.raises(ValueError, match="only the hub's word"):
        cfg(site="hewie", role="leaf", sigint=SIGINT)
    raw = cfg(site="hewie", role="leaf", lake={"site": "lake", "page": ["jo"]}).model_dump()
    with pytest.raises(ValueError, match="no notify bridge"):
        Config.model_validate(raw | {"bridges": []})


def test_the_shipped_files_watch_every_piece_that_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    hub = Config.model_validate(expand_env(yaml.safe_load((ROOT / "deploy/relay.hub.yaml").read_text())))
    # the pieces run from other compose files, so their containers' names mean nothing here: the host's ports do (#308)
    asked = {n: w.url for n, w in hub.pieces.watch.items() if w.url}
    ports = {"lattice": 8095, "sigint": 8098, "dispatch": 8100, "conn": 8110}
    assert asked == {n: f"http://host.docker.internal:{port}" for n, port in ports.items()}
    relay = yaml.safe_load((ROOT / "deploy/docker-compose.hub.yml").read_text())["services"]["relay"]
    assert relay["extra_hosts"] == ["host.docker.internal:host-gateway"]
    # what no case can be opened about goes straight to a person, and only that
    assert {n for n, w in hub.pieces.watch.items() if w.page} == {"dispatch", "nats"}
    [pager] = [b for b in hub.bridges if b.type == "notify"]
    assert {p for w in hub.pieces.watch.values() for p in w.page} <= set(pager.options["people"])
    raw = yaml.safe_load((ROOT / "deploy/relay.leaf.yaml").read_text())
    assert not Config.model_validate(expand_env(raw)).pieces.watch["lake"].enabled  # until its phone is known
    monkeypatch.setenv("HEWIE_WATCHES_LAKE", "true")
    leaf = Config.model_validate(expand_env(raw))
    assert leaf.pieces.watch["lake"].enabled and leaf.bridges[0].enabled
    assert leaf.pieces.watch["lake"].site == "lake" and leaf.pieces.watch["lake"].page


# -- what Relay says itself --------------------------------------------------------------------------------------
async def test_relay_pages_when_dispatch_stops_with_nats_down_too(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    svc = service(world, cfg(dispatch=DISPATCH, nats={"page": ["jo"], "means": "nothing is heard"}), monkeypatch)
    world.answers["dispatch/healthz"] = None
    await svc.pieces.check()
    assert not world.pages  # a restart is over sooner than that
    await after(svc.pieces, 1)
    assert sorted(p["title"] for p in world.pages) == ["Dispatch stopped", "NATS stopped"]
    page = next(p for p in world.pages if p["title"] == "Dispatch stopped")
    assert page["message"] == "No alarm reaches anyone until it is back. No answer, for 1 minute."
    assert page["priority"] == 5 and page["click"] == "http://conn/m/#/"
    world.pages.clear()
    await after(svc.pieces, 60)
    assert not world.pages  # once

    world.answers.clear()
    await looks(svc.pieces)
    assert world.pages[0]["title"] == "Dispatch is back" and world.pages[0]["priority"] == 2
    await svc.pieces.check()
    assert world.titles() == ["Dispatch is back"]


async def test_a_page_that_fails_is_tried_again_for_whoever_missed_it(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    svc = service(world, cfg(dispatch=DISPATCH | {"page": ["jo", "sam", "nobody"]}), monkeypatch)
    world.answers["dispatch/healthz"] = httpx.Response(503, json={"detail": "the database is gone"})
    world.refuse = {"site-jo"}
    await after(svc.pieces, 1)
    assert [p["topic"] for p in world.pages] == ["site-sam"]
    [row] = svc.piece_rows()
    assert row["status"] == "stopped" and row["problem"] == "the database is gone"
    assert "jo couldn't be paged" in row["untold"] and "nobody couldn't be paged" in row["untold"]
    world.refuse.clear()
    await svc.pieces.check()
    assert [p["topic"] for p in world.pages] == ["site-sam", "site-jo"]


async def test_a_restarted_relay_says_nothing_twice_and_still_says_it_is_back(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    world, c = World(), cfg(store=f"sqlite:///{tmp_path}/relay.db", dispatch=DISPATCH)
    world.answers["dispatch/healthz"] = None
    await after(service(world, c, monkeypatch).pieces, 1)
    assert world.titles() == ["Dispatch stopped"]
    again = service(world, c, monkeypatch)
    await after(again.pieces, 1)
    assert world.titles() == [] and again.piece_rows()[0]["status"] == "stopped"
    world.answers.clear()
    await looks(again.pieces)
    assert world.titles() == ["Dispatch is back"]


async def test_dispatch_cut_off_from_relay_counts_as_stopped_but_not_with_nats_away(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    svc = service(world, cfg(dispatch=DISPATCH), monkeypatch)
    world.answers["dispatch/healthz"] = httpx.Response(200, json={"ok": True, "relay": False})
    await after(svc.pieces, 1)
    assert svc.piece_rows()[0]["status"] == "unknown"  # Relay has no connection itself, so it can't tell
    monkeypatch.setattr(type(svc.relay), "connected", True)
    await svc.pieces.check()  # it may still be connecting again
    await after(svc.pieces, 1)
    assert world.titles() == ["Dispatch stopped"]
    monkeypatch.setattr(type(svc.relay), "connected", False)
    await looks(svc.pieces)
    assert world.titles() == [] and svc.piece_rows()[0]["status"] == "stopped"  # nothing says that it is back


# -- what Dispatch is told ---------------------------------------------------------------------------------------
async def test_a_stopped_piece_is_an_event_for_dispatch_and_another_when_it_is_back(
    nats_server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World()
    svc = service(world, cfg(nats_server.url, sigint=SIGINT), monkeypatch)
    heard: list[Envelope] = []

    async def on(env: Envelope) -> None:
        heard.append(env)

    await svc.start(guard=False)
    try:
        await svc.relay.consume("relay.*.piece.*", "test-pieces", on)  # durable, as Dispatch's trigger is
        await eventually(lambda: svc.piece_rows()[0]["status"] == "up")  # by /healthz: it has no /readyz yet
        world.answers["sigint/readyz"] = httpx.Response(503, json={"detail": "no asset could be read"})
        await eventually(lambda: heard)
        stopped = heard[0]
        assert str(stopped.subject) == "relay.lake.piece.stopped" and stopped.data["piece"] == "sigint"
        assert stopped.data["summary"] == "Sigint stopped: no alarm can go off until it is back"
        assert stopped.data["problem"] == "no asset could be read"
        world.answers.clear()
        await eventually(lambda: len(heard) == 2)
        assert heard[1].kind == "relay.piece.back" and heard[1].correlation == stopped.id
        assert heard[1].data["piece"] == "sigint"
        await asyncio.sleep(1.5)
        assert len(heard) == 2 and not world.pages
    finally:
        await svc.stop()


# -- a person's change -------------------------------------------------------------------------------------------
async def test_a_person_turns_a_watch_off_and_makes_it_wait_longer(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    c = cfg(dispatch=DISPATCH)
    c.http.token = "t"
    svc = service(world, c, monkeypatch)
    app = create_app(c, start=False)
    app.state.runtime.service.pieces = svc.pieces
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://relay", headers={"Authorization": "Bearer t"}) as http:
        url = "/api/pieces/lake:dispatch"
        assert (await http.get("/api/pieces", headers={"Authorization": ""})).status_code == 401
        assert (await http.put(url, params={"by": "agent:seer", "version": 0}, json={"on": False})).status_code == 403
        assert (await http.put("/api/pieces/lake:x", params={"by": "jo", "version": 0}, json={})).status_code == 404
        assert (await http.put(url, params={"by": "jo", "version": 0}, json={"after_s": 5})).status_code == 422
        asked = await http.put(url, params={"by": "jo", "version": 0, "dry_run": True}, json={"on": False})
        assert asked.json()["warnings"] == ["nobody is told when this happens: no alarm reaches anyone until it is back"]
        off = await http.put(url, params={"by": "jo", "version": 0}, json={"on": False})
        assert off.json()["on"] is False and off.json()["version"] == 1 and off.json()["by"] == "jo"
        assert (await http.put(url, params={"by": "sam", "version": 0}, json={})).status_code == 409
        world.answers["dispatch/healthz"] = None
        await after(svc.pieces, 1)
        [row] = (await http.get("/api/pieces")).json()
        assert row["status"] == "stopped" and not world.pages  # still seen, and nobody is told

        assert (await http.delete(url, params={"by": "jo", "version": 1})).json()["on"] is True
        await svc.pieces.check()
        assert world.titles() == ["Dispatch stopped"]  # on again while it is still stopped
        world.answers.clear()
        await looks(svc.pieces)
        longer = await http.put(url, params={"by": "jo", "version": 2}, json={"after_s": 600})
        assert longer.json()["after_s"] == 600 and longer.json()["own"]["after_s"] == 1
        world.pages.clear()
        world.answers["dispatch/healthz"] = None
        await after(svc.pieces, 300)
        assert not world.pages
        await after(svc.pieces, 301)
        assert world.titles() == ["Dispatch stopped"]


# -- what the review of #294 found --------------------------------------------------------------------------------
async def test_nats_without_its_store_counts_as_stopped(nats_server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    """Connected, but nothing can be stored: no alarm's page gets through, so Relay says it itself."""
    world, whole = World(), nats_server.conf.read_text()
    svc = service(world, cfg(nats_server.url, nats={"page": ["jo"]}), monkeypatch)
    await svc.start(guard=False)
    try:
        await eventually(lambda: svc.piece_rows()[0]["status"] == "up")
        nats_server.stop()
        nats_server.conf.write_text(f"listen: 127.0.0.1:{nats_server.port}\n")
        nats_server.start()
        await eventually(lambda: world.pages, timeout=20)
        assert world.titles() == ["NATS stopped"]
        await eventually(lambda: svc.relay.connected, timeout=20)
        await asyncio.sleep(4)
        assert world.titles() == [] and svc.piece_rows()[0]["status"] == "stopped"
        nats_server.stop()
        nats_server.conf.write_text(whole)
        nats_server.start()
        await eventually(lambda: world.pages, timeout=20)
        assert world.titles() == ["NATS is back"]
    finally:
        await svc.stop()


async def test_a_relay_that_starts_without_the_store_waits_and_pages(
    nats_server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = nats_server.conf.read_text()
    nats_server.stop()
    nats_server.conf.write_text(f"listen: 127.0.0.1:{nats_server.port}\n")
    nats_server.start()
    world = World()
    svc = service(world, cfg(nats_server.url, nats={"page": ["jo"]}), monkeypatch)
    starting = asyncio.create_task(svc.start(guard=False))
    try:
        await eventually(lambda: world.pages or starting.done(), timeout=20)
        assert not starting.done() and world.titles() == ["NATS stopped"]
        nats_server.stop()
        nats_server.conf.write_text(whole)
        nats_server.start()
        await asyncio.wait_for(starting, 30)
    finally:
        starting.cancel()
        await svc.stop()


async def test_another_process_reads_what_the_running_relay_kept_each_time(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``relay mcp`` runs for days beside ``relay serve``."""
    world, c = World(), cfg(store=f"sqlite:///{tmp_path}/relay.db", dispatch=DISPATCH)
    running, mcp = service(world, c, monkeypatch), RelayService(c)
    await running.pieces.check()
    assert mcp.piece_rows()[0]["status"] == "up"
    world.answers["dispatch/healthz"] = None
    await after(running.pieces, 1)
    await running.pieces.change("lake:dispatch", by="jo", version=0, on=False)
    [row] = mcp.piece_rows()
    assert row["status"] == "stopped" and row["on"] is False


async def test_what_the_store_missed_is_kept_at_the_next_look(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    world, c = World(), cfg(store=f"sqlite:///{tmp_path}/relay.db", dispatch=DISPATCH)
    svc = service(world, c, monkeypatch)
    await svc.pieces.check()
    store = svc.registry.store
    with monkeypatch.context() as m:
        m.setattr(store, "put_piece_state", lambda *_: (_ for _ in ()).throw(OSError("away")))
        world.answers["dispatch/healthz"] = None
        await after(svc.pieces, 1)
    assert world.titles() == ["Dispatch stopped"] and store.piece_states()["lake:dispatch"]["status"] == "up"
    await svc.pieces.check()
    assert store.piece_states()["lake:dispatch"]["status"] == "stopped"


async def test_a_change_whose_answer_was_lost_can_be_changed_again(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    c = cfg(store=f"sqlite:///{tmp_path}/relay.db", dispatch=DISPATCH)
    svc = service(World(), c, monkeypatch)
    put = svc.registry.store.put_piece_change

    def lost(*a: Any) -> None:
        put(*a)
        raise OSError("the answer got lost")

    with monkeypatch.context() as m:
        m.setattr(svc.registry.store, "put_piece_change", lost)
        with pytest.raises(NoAnswer):
            await svc.pieces.change("lake:dispatch", by="jo", version=0, on=False)
    await svc.pieces.check()
    [row] = svc.pieces.rows()
    assert row["on"] is False and row["version"] == 1
    assert (await svc.pieces.change("lake:dispatch", by="jo", version=1))["on"] is True


async def test_a_leafs_watch_is_changed_at_the_hub_which_takes_over_a_newer_one(monkeypatch: pytest.MonkeyPatch) -> None:
    leaf = service(World(), cfg(site="hewie", role="leaf", lake={"site": "lake", "page": ["jo"]}), monkeypatch)
    with pytest.raises(PermissionError, match="at the hub"):
        await leaf.pieces.change("hewie:lake", by="jo", version=0, on=False)
    # a hub whose store came from an old backup knows less than the leaf
    row = PieceRow("hewie:lake", 7, {"on": False}, "jo", "2026-12-24T12:00:00+00:00")
    leaf.pieces.changes[row.id] = row
    hub = service(World(), cfg(), monkeypatch)
    await hub.pieces.heard_from("hewie", leaf.pieces.beat())
    assert hub.registry.store.piece_changes() == [row]
    got = await hub.pieces.change("hewie:lake", by="sam", version=7)
    assert got["on"] is True and got["version"] == 8


@pytest.mark.parametrize(
    "change",
    [{"by": "agent:seer"}, {"body": {"on": "no"}}, {"body": {"after_s": "long"}}, {"body": {"after_s": 1}}, {"by": ""}],
)
async def test_a_leaf_takes_no_change_that_the_hub_would_refuse(change: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    leaf = service(World(), cfg(site="hewie", role="leaf", lake={"site": "lake", "page": ["jo"]}), monkeypatch)
    said = {"id": "hewie:lake", "version": 9, "body": {"on": False}, "by": "jo", "at": "2026-12-24T12:00:00+00:00"} | change
    env = Envelope(source=Source(service="relay", site="lake"), kind="relay.site.heartbeat", data={"piece_changes": [said]})
    await leaf.pieces._heard_hub(env)
    assert leaf.piece_rows()[0]["version"] == 0 and leaf.piece_rows()[0]["on"] is True


async def test_nobody_can_speak_for_relay_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    svc = service(World(), cfg(), monkeypatch)
    with pytest.raises(ValueError, match="only Relay itself"):
        await svc.publish("relay.site.heartbeat", {"piece_changes": []}, durable=False)


async def test_a_piece_that_keeps_crashing_has_stopped_and_is_said_once(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    svc = service(world, cfg(dispatch=DISPATCH), monkeypatch)
    await svc.pieces.check()
    for _ in range(4):
        world.answers["dispatch/healthz"] = None
        await after(svc.pieces, 1)
        world.answers.clear()
        await svc.pieces.check()  # one good answer, and it is gone again
    assert world.titles() == ["Dispatch stopped"]
    await looks(svc.pieces)
    assert world.titles() == ["Dispatch is back"]


async def test_a_quiet_leafs_watches_are_unknown_until_it_is_heard(monkeypatch: pytest.MonkeyPatch) -> None:
    leaf = service(World(), cfg(site="hewie", role="leaf", lake={"site": "lake", "page": ["jo"]}), monkeypatch)
    leaf.pieces.watches["lake"].status = "up"
    hub = service(World(), cfg(), monkeypatch)
    await hub.pieces.heard_from("hewie", leaf.pieces.beat())
    assert hub.piece_rows()[0]["status"] == "up"
    await hub.pieces.lost("hewie")
    assert hub.piece_rows()[0]["status"] == "unknown" and "hewie" in hub.piece_rows()[0]["problem"]
    await hub.pieces.heard_from("hewie", leaf.pieces.beat())
    assert hub.piece_rows()[0]["status"] == "up"


@pytest.mark.parametrize("what", ["restart", "blip"])
async def test_the_hub_is_back_only_when_it_is_heard(what: str, tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """A leaf that restarts, or loses its own NATS for a moment, while the hub is still gone."""
    world, store = World(), f"sqlite:///{tmp_path}/relay.db"
    c = cfg(site="hewie", role="leaf", store=store, lake={"site": "lake", "page": ["jo"]})

    async def subscribe(*_: Any) -> None: ...

    def start() -> RelayService:
        svc = service(world, c, monkeypatch)
        monkeypatch.setattr(svc.relay, "subscribe", subscribe)
        return svc

    leaf = start()
    monkeypatch.setattr(type(leaf.relay), "connected", True)
    await leaf.pieces.check()
    assert leaf.piece_rows()[0]["status"] == "unknown"  # it was never heard
    leaf.pieces.waiting["lake"] -= 100
    await after(leaf.pieces, 1)
    assert world.titles() == ["Nothing is heard from lake"]
    if what == "restart":
        leaf = start()
    else:
        monkeypatch.setattr(type(leaf.relay), "connected", False)
        await leaf.pieces.check()
        monkeypatch.setattr(type(leaf.relay), "connected", True)
    await looks(leaf.pieces)
    assert world.titles() == [] and leaf.piece_rows()[0]["status"] == "stopped"
    beat = Envelope(source=Source(service="relay", site="lake"), kind="relay.site.heartbeat", data={"interval_s": 20})
    await leaf.pieces._heard_hub(beat)
    await looks(leaf.pieces)
    assert world.titles() == ["lake is heard again"]


async def test_a_newer_change_from_a_leaf_that_the_store_missed_is_written_later(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    hub = service(World(), cfg(store=f"sqlite:///{tmp_path}/relay.db"), monkeypatch)
    hub.registry.store.put_piece_change("hewie:lake", None, "jo", 0)
    row = {"id": "hewie:lake", "piece": "lake", "site": "hewie", "own": {"on": True, "after_s": 300}, "means": ""}
    row |= {"version": 5, "change": {"on": False}, "by": "jo", "at": "2026-12-24T12:00:00+00:00"}
    with monkeypatch.context() as m:
        m.setattr(hub.registry.store, "set_piece_change", lambda *_: (_ for _ in ()).throw(OSError("away")))
        await hub.pieces.heard_from("hewie", {"pieces": [row]})
    await hub.pieces.check()
    assert (await hub.pieces.change("hewie:lake", by="sam", version=5))["version"] == 6


def test_a_notify_bridge_that_delivers_no_pages_is_no_pager() -> None:
    raw = cfg(dispatch=DISPATCH).model_dump()
    only = PAGER | {"routes": [{"match": "ha.*.door.opened", "title": "Door"}]}
    with pytest.raises(ValueError, match="no notify bridge"):
        Config.model_validate(raw | {"bridges": [only]})


# -- the other house watches the hub -----------------------------------------------------------------------------
async def test_a_leaf_pages_when_the_hub_is_gone_and_the_hub_can_turn_that_off(
    hub_and_leaf: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World()
    hub = service(World(), cfg(hub_and_leaf.hub.url), monkeypatch)
    watch = {"site": "lake", "page": ["jo"], "after": "1s", "means": "its alarms may not reach you"}
    leaf = service(world, cfg(hub_and_leaf.leaf.url, "hewie", "leaf", lake=watch), monkeypatch)
    await hub.start(guard=False)
    await leaf.start(guard=False)
    up = True
    try:
        await eventually(lambda: [r["id"] for r in hub.piece_rows() if r["status"] == "up"] == ["hewie:lake"])
        assert not leaf.pieces._cut_off

        got = await hub.pieces.change("hewie:lake", by="jo", version=0, on=False)
        assert got["pending"] and got["on"] is False
        await eventually(lambda: not hub.piece_rows()[0]["pending"])
        assert leaf.piece_rows()[0]["on"] is False and leaf.piece_rows()[0]["by"] == "jo"
        assert leaf.registry.store.piece_changes()[0].body == {"on": False}  # kept there: the hub may be gone next
        await hub.pieces.change("hewie:lake", by="jo", version=1)
        await eventually(lambda: leaf.piece_rows()[0]["on"])

        await hub.stop()
        hub_and_leaf.hub.stop()
        up = False
        await eventually(lambda: world.pages, timeout=20)
        assert world.pages[0]["title"] == "Nothing is heard from lake"
        assert world.pages[0]["message"].startswith("Its alarms may not reach you. ")
        world.pages.clear()

        hub_and_leaf.hub.start()
        hub = service(World(), cfg(hub_and_leaf.hub.url), monkeypatch)
        await hub.start(guard=False)
        up = True
        await eventually(lambda: world.pages, timeout=20)
        assert world.titles() == ["lake is heard again"]
    finally:
        await leaf.stop()
        if up:
            await hub.stop()


def test_the_command_line_shows_what_the_running_relay_kept(tmp_path: Any, capsys: pytest.CaptureFixture[str]) -> None:
    c = cfg(store=f"sqlite:///{tmp_path}/relay.db", dispatch=DISPATCH, sigint=SIGINT)
    SqliteStore(tmp_path / "relay.db").put_piece_state(
        "lake:dispatch", {"status": "stopped", "since": "2026-12-24T12:00:00+00:00", "problem": "no answer"}
    )
    path = tmp_path / "relay.yaml"
    path.write_text(yaml.safe_dump(json.loads(c.model_dump_json(exclude_none=True))))
    assert main(["-c", str(path), "pieces", "--json"]) == 0
    rows = {r["piece"]: r for r in json.loads(capsys.readouterr().out)}
    assert rows["dispatch"]["status"] == "stopped" and rows["sigint"]["to"] is None
    assert main(["-c", str(path), "pieces"]) == 0
    assert "stopped" in capsys.readouterr().out
