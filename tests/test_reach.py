"""How each person is reached: their own ways beside the site's, a test page, and whether each way works."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import Pair, Server, eventually, standalone_config

from relay import Envelope, Registry, Relay, Source
from relay import reach as reach_module
from relay.app import Runtime, create_app
from relay.bridges.channels import Undelivered
from relay.bridges.notify import NotifyBridge
from relay.cli import main
from relay.config import BridgeConfig, Config, Retention
from relay.reach import Changed, NoAnswer, Reach, TooSoon
from relay.service import RelayService
from relay.store import MemoryStore, SqliteStore, Store, open_store

SPEC: dict[str, Any] = {
    "name": "pager",
    "type": "notify",
    "channels": {
        "ntfy": {"type": "ntfy", "url": "http://ntfy"},
        "teams": {"type": "teams", "webhooks": {"control-room": "http://teams/secret"}},
        "home": {"type": "homeassistant", "url": "http://ha"},
        "sms": {"type": "webhook", "url": "http://sms"},
        "email": {"type": "email", "host": "127.0.0.1", "port": 1, "from": "ops@field.example", "security": "none"},
    },
    "people": {"jo": [{"ntfy": "site-jo"}, {"sms": "+15550100"}], "sam": {"ntfy": "site-sam"}},
    "links": {"case": "http://conn/m/#/case/{case_id}", "reach": "http://conn/m/#/reach/{test}"},
    "routes": [{"match": "work.*.page.*", "page": True}],
}


class Far:
    """The services pages go through: what they got, and which of them are down."""

    def __init__(self) -> None:
        self.got: list[tuple[str, dict[str, Any]]] = []
        self.down: set[str] = set()

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/services":
            services = {"mobile_app_jos_phone": {}, "persistent_notification": {}}
            return httpx.Response(
                200, json=[{"domain": "light", "services": {"turn_on": {}}}, {"domain": "notify", "services": services}]
            )
        if req.url.host in self.down:
            return httpx.Response(500)
        body = json.loads(req.content)
        where = {"ntfy": body.get("topic"), "sms": body.get("address")}.get(req.url.host, req.url.path.rsplit("/", 1)[-1])
        self.got.append((f"{req.url.host}/{where}", body))
        return httpx.Response(200)

    def went(self) -> list[str]:
        out = [where for where, _ in self.got]
        self.got.clear()
        return out


def pager(far: Far, store: Store | None = None, **spec: Any) -> Reach:
    client = httpx.AsyncClient(transport=httpx.MockTransport(far))
    bridge = NotifyBridge(None, BridgeConfig.model_validate(SPEC | spec), client=client)  # type: ignore[arg-type]
    bridge.store = store or MemoryStore()
    return Reach(bridge, bridge.store)


def page(*to: str, **data: Any) -> Envelope:
    body = {"tag": "case_1", "to": list(to), "title": "Freezer warm", "message": "High", "about": "case", "case_id": "case_1"}
    return Envelope(source=Source(service="dispatch", site="lake"), kind="work.page.requested", data=body | data)


def way(channel: str, address: str, when: str = "always") -> dict[str, str]:
    return {"channel": channel, "address": address, "when": when}


def kept(r: Reach) -> None:
    """Wait until how the last pages went is in the store."""
    r.pager._store_thread.submit(lambda: None).result()


class Stuck:
    """A store that hangs from when ``stuck`` is set, or fails from when ``broken`` is."""

    def __init__(self) -> None:
        self.real, self.go, self.broken = MemoryStore(), threading.Event(), False
        self.go.set()

    def __getattr__(self, name: str) -> Any:
        def call(*args: Any, **kw: Any) -> Any:
            self.go.wait(20)
            if self.broken:
                raise OSError("the store is gone")
            return getattr(self.real, name)(*args, **kw)

        return call


def later(r: Reach, person: str) -> None:
    """Long enough after the person's last test page for another."""
    for t in r.store.tries(person):
        past = {k: (datetime.fromisoformat(v) - timedelta(minutes=1)).isoformat(timespec="milliseconds")
                for k in ("tested", "confirmed", "failed", "sent") if (v := getattr(t, k))}  # fmt: skip
        r.store.note_try(person, t.channel, t.address, **past)


@pytest.fixture(params=["sqlite", "postgres"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Store:
    if request.param == "sqlite":
        return SqliteStore(tmp_path / "relay.db")
    if not (url := os.environ.get("RELAY_TEST_POSTGRES")):
        pytest.skip("set RELAY_TEST_POSTGRES to an empty Postgres database")
    found = open_store(url)
    found._all("DELETE FROM relay_reach")  # type: ignore[attr-defined]
    found._all("DELETE FROM relay_reach_tries")  # type: ignore[attr-defined]
    return found


def test_a_store_keeps_one_newest_version(store: Store) -> None:
    first = store.put_reach("jo", [way("ntfy", "a")], "jo", 0)
    assert first and (first.version, first.ways) == (1, [way("ntfy", "a")])
    assert store.put_reach("jo", [way("ntfy", "b")], "jo", 0) is None  # someone was first
    assert (cleared := store.put_reach("jo", None, "jo", 1)) and cleared.version == 2 and cleared.ways is None
    assert store.put_reach("jo", [way("ntfy", "b")], "jo", 1) is None
    assert (again := store.put_reach("jo", [way("ntfy", "b")], "jo", 2)) and again.version == 3
    assert [r.person for r in store.reaches()] == ["jo"] and store.reach("sam") is None
    store.note_try("jo", "ntfy", "a", problem="down", failed="t1")
    store.note_try("jo", "ntfy", "a", sent="t2", problem=None)
    [t] = store.tries("jo")
    assert (t.sent, t.problem, t.failed) == ("t2", None, "t1")


async def test_a_page_goes_the_way_its_person_chose_and_back_to_the_sites() -> None:
    far = Far()
    r = pager(far)
    await r.pager.handle(page("jo"))
    assert far.went() == ["ntfy/site-jo", "sms/+15550100"]
    version = r.save("jo", [way("ntfy", "jos-own"), way("teams", "control-room", "unanswered")], by="jo", version=0)
    await r.pager.handle(page("jo", "sam"))
    assert sorted(far.went()) == ["ntfy/jos-own", "ntfy/site-sam"]
    await r.pager.handle(page("jo", reason="unanswered"))
    assert sorted(far.went()) == ["ntfy/jos-own", "teams/secret"]
    assert r.clear("jo", by="jo", version=version) == 2
    await r.pager.handle(page("jo"))
    assert far.went() == ["ntfy/site-jo", "sms/+15550100"]


async def test_someone_the_site_never_heard_of_can_add_themselves() -> None:
    far = Far()
    r = pager(far)
    assert r.people(["kim"]) == [
        {"person": "kim", "reached": "none", "channels": [], "set_by": "nobody", "problem": "no way to be reached"}
    ]
    r.save("kim", [way("home", "mobile_app_kims_phone")], by="kim", version=0)
    await r.pager.handle(page("kim"))
    assert far.went() == ["ha/mobile_app_kims_phone"]
    assert [p["person"] for p in r.people()] == ["jo", "kim", "sam"]


async def test_only_the_person_changes_their_own() -> None:
    r = pager(Far())
    for by in ("sam", "", "agent:seer"):
        with pytest.raises(PermissionError):
            r.save("jo", [way("ntfy", "x")], by=by, version=0)
        with pytest.raises(PermissionError):
            r.clear("jo", by=by, version=0)
        with pytest.raises(PermissionError):
            await r.test("jo", by=by, channel="ntfy", address="site-jo")
        with pytest.raises(PermissionError):
            r.confirm("jo", by=by, test="x")
    with pytest.raises(PermissionError, match="agent"):
        r.save("agent:seer", [way("ntfy", "x")], by="agent:seer", version=0)
    r.save("jo", [way("ntfy", "one")], by="jo", version=0)
    with pytest.raises(Changed):
        r.save("jo", [way("ntfy", "two")], by="jo", version=0)


@pytest.mark.parametrize(
    ("ways", "says"),
    [
        ([], "at least one"),
        ([way("ntfy", "a", "failed")], "every page"),
        ([way("ntfy", "a"), way("ntfy", "a", "failed")], "twice"),
        ([way("ntfy", "a", "sometimes")], "when is one of"),
        ([way("ntfy", "not a topic")], "topic"),
        ([way("pigeon", "a")], "pigeon"),
        ([way("sms", "+15550199")], "sms"),  # it may cost money: the site says who is on it
        ([way("teams", "https://evil.example/hook")], "webhooks"),
        ([way("home", "../light/turn_on")], "mobile_app_"),
        ([way("home", "persistent_notification")], "mobile_app_"),
        ([way("email", "a@b.example,c@d.example")], "one email"),
        ([way("email", "a@b.example\nBcc: c@d.example")], "one address"),
        ([way("ntfy", f"t{i}") for i in range(7)], "most"),
    ],
)
def test_a_way_that_cant_work_or_isnt_theirs_to_take_is_refused(ways: list[dict[str, str]], says: str) -> None:
    r = pager(Far())
    with pytest.raises(ValueError, match=says):
        r.save("jo", ways, by="jo", version=0)
    assert r.store.reach("jo") is None


def test_a_way_the_site_gave_them_stays_theirs_and_a_site_can_open_or_close_a_channel() -> None:
    r = pager(Far())
    r.save("jo", [way("ntfy", "jos-own"), way("sms", "+15550100", "failed")], by="jo", version=0)
    r.save("jo", [way("sms", "+15550100")], by="jo", version=1)
    channels = SPEC["channels"]
    turned = {"sms": channels["sms"] | {"choose": True}, "ntfy": channels["ntfy"] | {"choose": False}}
    r = pager(Far(), channels=channels | turned)
    r.save("jo", [way("sms", "+15550199")], by="jo", version=0)
    with pytest.raises(ValueError, match="ntfy"):
        r.save("sam", [way("ntfy", "mine")], by="sam", version=0)


async def test_a_way_the_site_took_away_is_left_out() -> None:
    far, store = Far(), MemoryStore()
    pager(far, store).save("jo", [way("teams", "control-room"), way("ntfy", "jos-own", "failed")], by="jo", version=0)
    without = {k: v for k, v in SPEC["channels"].items() if k != "teams"}
    r = pager(far, store, channels=without)
    await r.pager.handle(page("jo"))
    assert far.went() == ["ntfy/jos-own"]  # the first there is now, so it is for every page
    r = pager(far, store, channels={"sms": SPEC["channels"]["sms"]}, people={"jo": {"sms": "+15550100"}})
    await r.pager.handle(page("jo"))
    assert far.went() == ["sms/+15550100"] and r.people(["jo"])[0]["set_by"] == "site"


async def test_a_test_page_goes_one_way_and_counts_once_it_arrived() -> None:
    far = Far()
    r = pager(far)
    r.save("jo", [way("ntfy", "jos-own"), way("home", "mobile_app_jos_phone", "failed")], by="jo", version=0)
    assert r.people(["jo"])[0]["reached"] == "untested"
    sent = await r.test("jo", by="jo", channel="home", address="mobile_app_jos_phone")
    [(where, body)] = far.got
    assert sent["sent"] is True and where == "ha/mobile_app_jos_phone"
    assert body["data"]["url"] == f"http://conn/m/#/reach/{sent['test']}"
    assert r.people(["jo"])[0]["reached"] == "untested"  # the service took it, which isn't the same
    with pytest.raises(TooSoon):
        await r.test("jo", by="jo", channel="ntfy", address="jos-own")
    with pytest.raises(LookupError):
        r.confirm("jo", by="jo", test="made-up")
    assert r.confirm("jo", by="jo", test=sent["test"])["channel"] == "home"
    first, second = (await r.person("jo"))["ways"]
    assert (first["state"], second["state"]) == ("untested", "confirmed") and second["confirmed"]
    assert r.people(["jo"])[0]["reached"] == "confirmed"
    r.save("jo", [way("home", "mobile_app_new_phone")], by="jo", version=1)
    assert r.people(["jo"])[0]["reached"] == "untested"  # another phone
    with pytest.raises(LookupError, match="save it first"):
        await r.test("jo", by="jo", channel="home", address="mobile_app_jos_phone")


async def test_someone_every_way_fails_for_shows_until_one_works_again() -> None:
    far = Far()
    r = pager(far)
    r.save("jo", [way("ntfy", "jos-own"), way("teams", "control-room", "unanswered")], by="jo", version=0)
    sent = await r.test("jo", by="jo", channel="ntfy", address="jos-own")
    r.confirm("jo", by="jo", test=sent["test"])
    far.down = {"ntfy"}
    with pytest.raises(Exception, match="500"):
        await r.pager.handle(page("jo"))
    kept(r)
    [jo] = r.people(["jo"])  # teams still works, but only once nobody answered
    assert (jo["reached"], jo["problem"]) == ("failing", "ntfy answered 500")
    r.confirm("jo", by="jo", test=sent["test"])  # the old test's link once more: it says nothing about now
    assert r.people(["jo"])[0]["reached"] == "failing"
    later(r, "jo")
    assert await r.test("jo", by="jo", channel="ntfy", address="jos-own") | {"test": ""} == {
        "test": "",
        "sent": False,
        "problem": "ntfy answered 500",
    }
    far.down = set()
    await r.pager.handle(page("jo"))
    kept(r)
    assert r.people(["jo"])[0]["reached"] == "untested"  # it takes pages again, but no test arrived since


async def test_a_store_that_hangs_holds_up_no_page_after_the_first() -> None:
    far, store = Far(), Stuck()
    r = pager(far, store)  # type: ignore[arg-type]
    r.save("jo", [way("ntfy", "jos-own")], by="jo", version=0)
    await r.pager.handle(page("jo"))
    r.save("jo", [way("ntfy", "jos-newer")], by="jo", version=1)
    far.went()
    store.go.clear()
    began = time.monotonic()
    await r.pager.handle(page("jo"))
    first = time.monotonic()
    for _ in range(20):
        await r.pager.handle(page("jo", "sam"))
    assert first - began < 2 and time.monotonic() - first < 1
    assert set(far.went()) == {"ntfy/jos-newer", "ntfy/site-sam"}
    began = time.monotonic()
    asked = asyncio.create_task(r.person("jo"))
    await asyncio.sleep(0.05)
    assert time.monotonic() - began < 0.5  # the loop goes on
    store.go.set()
    assert (await asked)["person"] == "jo"


async def test_a_store_that_never_answered_loses_no_page() -> None:
    far, store = Far(), Stuck()
    r = pager(far, store)  # type: ignore[arg-type]
    r.save("kim", [way("ntfy", "kims")], by="kim", version=0)
    store.broken = True
    await r.pager.handle(page("jo"))
    assert far.went() == ["ntfy/site-jo", "sms/+15550100"]  # the site's, since hers aren't known
    with pytest.raises(Undelivered):  # so it is tried again, where a Reject would end it
        await r.pager.handle(page("kim"))
    with pytest.raises(NoAnswer):
        await r.person("kim")
    store.broken = False
    await r.pager.handle(page("kim"))
    assert far.went() == ["ntfy/kims"]


@pytest.mark.parametrize("ways", [["ntfy"], "x", [{"channel": "ntfy", "address": 7, "when": "always"}], [{"channel": "ntfy"}]])
async def test_a_spoiled_row_falls_back_to_the_sites(ways: Any) -> None:
    far = Far()
    r = pager(far)
    r.store.put_reach("sam", ways, "sam", 0)
    await r.pager.handle(page("sam"))
    assert far.went() == ["ntfy/site-sam"] and r.people(["jo", "sam"])[1]["set_by"] == "site"


async def test_what_follows_a_page_goes_where_it_went() -> None:
    far = Far()
    r = pager(far)
    await r.pager.handle(page("sam"))
    r.save("sam", [way("ntfy", "sams-new")], by="sam", version=0)
    far.went()
    cleared = page("sam").model_copy(update={"kind": "work.page.cleared", "id": "m_cleared"})
    await r.pager.handle(cleared)
    assert sorted(far.went()) == ["ntfy/sams-new", "ntfy/site-sam"]


async def test_a_way_whose_channel_is_gone_for_now_isnt_lost_by_a_save() -> None:
    store = MemoryStore()
    pager(Far(), store).save("jo", [way("ntfy", "jos-own"), way("teams", "control-room", "unanswered")], by="jo", version=0)
    r = pager(Far(), store, channels={k: v for k, v in SPEC["channels"].items() if k != "teams"})
    shown = (await r.person("jo"))["ways"]
    without = pager(Far(), store, channels={k: v for k, v in SPEC["channels"].items() if k != "ntfy"}, people={})
    assert without.people(["jo"])[0]["reached"] == "untested"  # teams is for every page now
    assert [(w["channel"], w["state"]) for w in shown] == [("ntfy", "untested"), ("teams", "failing")]
    r.save("jo", [{k: w[k] for k in ("channel", "address", "when")} for w in shown], by="jo", version=1)
    assert [w["channel"] for w in store.reach("jo").ways] == ["ntfy", "teams"]  # type: ignore[union-attr]


async def test_a_save_during_an_older_read_isnt_forgotten() -> None:
    far, store = Far(), Stuck()
    r = pager(far, store)  # type: ignore[arg-type]
    await r.pager.handle(page("jo"))
    row = store.real.put_reach("kim", [way("ntfy", "kims")], "kim", 0)
    store.reaches = lambda: (time.sleep(0.4), [])[1]  # type: ignore[attr-defined]  # what was there before
    first = asyncio.create_task(r.pager.handle(page("jo")))
    await asyncio.sleep(0.1)
    assert row
    r.pager.changed(row)
    far.went()
    await r.pager.handle(page("kim"))
    await first
    assert "ntfy/kims" in far.went()


async def test_a_dropped_phone_that_is_dead_is_no_reason_to_retry() -> None:
    far = Far()
    r = pager(far)
    r.save("jo", [way("home", "mobile_app_old")], by="jo", version=0)
    await r.pager.handle(page("jo"))
    r.save("jo", [way("ntfy", "jos-own")], by="jo", version=1)
    far.went()
    far.down = {"ha"}
    await r.pager.handle(page("jo", final=True).model_copy(update={"kind": "work.page.cleared", "id": "m_cleared"}))
    assert far.went() == ["ntfy/jos-own"] and not r.pager._went


async def test_a_clear_is_retried_on_a_phone_that_is_only_used_differently_now() -> None:
    far = Far()
    r = pager(far)
    await r.pager.handle(page("jo"))
    r.save("jo", [way("ntfy", "site-jo"), way("sms", "+15550100", "failed")], by="jo", version=0)
    far.down = {"sms"}
    with pytest.raises(Undelivered):
        await r.pager.handle(page("jo").model_copy(update={"kind": "work.page.cleared", "id": "m_cleared"}))


async def test_a_page_being_sent_when_relay_stops_is_sent_once(nats_server: Server, registry: Registry) -> None:
    far, begun = Far(), asyncio.Event()

    async def slow(req: httpx.Request) -> httpx.Response:
        begun.set()
        await asyncio.sleep(0.5)
        return far(req)

    async def node() -> Runtime:
        cfg = standalone_config(nats_server.url)
        cfg.topology.domains["work"] = Retention()
        cfg.bridges = [BridgeConfig.model_validate(SPEC)]
        rt = Runtime(cfg, RelayService(cfg, registry))
        await rt.start()
        assert (p := rt.service.pager)
        p.channels["ntfy"].client = httpx.AsyncClient(transport=httpx.MockTransport(slow))  # type: ignore[attr-defined]
        return rt

    flags = {"quiet": False, "withdraw": False, "final": False}
    rt = await node()
    await asyncio.sleep(0.5)
    await rt.service.relay.publish_envelope(page("sam", page_id="p1", reason="new", at=datetime.now(UTC).isoformat(), **flags))
    await asyncio.wait_for(begun.wait(), 10)
    await rt.stop()
    assert far.went() == ["ntfy/site-sam"]
    rt = await node()
    await asyncio.sleep(2)
    await rt.stop()
    assert far.went() == []


async def test_a_newer_test_that_never_arrives_is_a_doubt() -> None:
    r = pager(Far())
    asked = {"by": "sam", "channel": "ntfy", "address": "site-sam"}
    sent = await r.test("sam", **asked)
    assert r.confirm("sam", by="sam", test=sent["test"])["state"] == "confirmed"
    later(r, "sam")
    await r.test("sam", **asked)
    r.store.note_try("sam", "ntfy", "site-sam", confirmed="2026-01-01T00:00:00.000+00:00")
    assert r.people(["sam"])[0]["reached"] == "untested"


async def test_what_there_is_to_choose_from() -> None:
    r = pager(Far())
    got = await r.person("sam")
    assert {c["name"]: c["addresses"] for c in got["channels"]} == {
        "ntfy": [],
        "teams": ["control-room"],
        "home": ["mobile_app_jos_phone"],
        "email": [],
    }
    assert "secret" not in json.dumps(got) and got["version"] == 0 and got["set_by"] == "site"


async def test_the_api_and_the_agents_view(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = Config.model_validate(
        {"store": f"sqlite:///{tmp_path}/relay.db", "bridges": [SPEC], "http": {"console": False, "token": "t"}}
    )
    rt = Runtime(cfg, RelayService(cfg))
    transport = httpx.ASGITransport(app=create_app(cfg, rt, start=False))
    async with httpx.AsyncClient(transport=transport, base_url="http://relay") as c:
        assert (await c.get("/api/reach")).status_code == 401
        c.headers["Authorization"] = "Bearer t"
        assert "site-jo" not in (await c.get("/api/reach")).text  # never an address
        assert [p["reached"] for p in (await c.get("/api/reach", params={"person": ["jo", "kim"]})).json()] == [
            "untested",
            "none",
        ]
        me = {"by": "jo", "version": 0}
        body = {"ways": [way("ntfy", "jos-own")]}
        assert (await c.put("/api/reach/jo", params=me | {"by": "sam"}, json=body)).status_code == 403
        assert (await c.put("/api/reach/jo", params=me, json={"ways": [way("ntfy", "a b")]})).status_code == 422
        assert (await c.put("/api/reach/jo", params=me, json=body)).json() == {"person": "jo", "version": 1}
        assert (await c.put("/api/reach/jo", params=me, json=body)).status_code == 409
        assert (await c.get("/api/reach/jo")).json()["ways"][0]["address"] == "jos-own"
        asked = {"by": "jo", "channel": "ntfy", "address": "nobodys"}
        assert (await c.post("/api/reach/jo/test", json=asked)).status_code == 404
        sent = (await c.post("/api/reach/jo/test", json=asked | {"address": "jos-own"})).json()
        assert sent["sent"] is False and "can't be reached" in sent["problem"]
        assert (await c.post("/api/reach/jo/test", json=asked | {"address": "jos-own"})).status_code == 429
        assert (await c.post("/api/reach/jo/arrived", json={"by": "jo", "test": sent["test"]})).status_code == 200
        assert (await c.delete("/api/reach/jo", params=me | {"version": 1})).json()["version"] == 2

    from fastmcp import Client

    from relay.mcp_server import build_server

    async with Client(build_server(rt.service)) as mcp:
        got = await mcp.call_tool("reachable", {"people": ["kim"]})
        assert "no way to be reached" in str(got)
        assert not {t.name for t in await mcp.list_tools()} & {"set_reach", "clear_reach", "test_reach"}

    conf = tmp_path / "relay.yaml"
    conf.write_text(json.dumps(cfg.model_dump(mode="json", include={"store", "bridges"})))
    assert main(["-c", str(conf), "reach", "jo", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["person"] == "jo"


async def test_a_relay_that_delivers_no_pages_says_so() -> None:
    cfg = Config.model_validate({"store": "memory", "http": {"console": False}})
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(cfg, start=False)), base_url="http://r") as c:
        r = await c.get("/api/reach")
    assert r.status_code == 404 and "delivers no pages" in r.json()["detail"]


# -- at a site that delivers its own pages ----------------------------------------------------------------------------
def at_a_site(far: Far, store: Store | None = None, *shared: str) -> Reach:
    r = pager(far, store, from_hub=list(shared or ("ntfy", "sms")))
    return Reach(r.pager, r.store, hub="lake")


async def test_a_site_pages_people_as_they_chose_at_the_hub() -> None:
    """relay#354: on the channels whose addresses mean the same at both, and the site's own ways when those fail."""
    far = Far()
    r = at_a_site(far)
    chose = [way("home", "mobile_app_the_hubs_name_for_it"), way("ntfy", "jos-own")]
    r.adopt({"jo": {"ways": chose, "by": "jo"}, "sam": {"ways": None, "by": "sam"}})
    await r.pager.handle(page("jo", "sam"))
    assert sorted(far.went()) == ["ntfy/jos-own", "ntfy/site-sam"]
    assert r.store.reach("jo").ways == chose[1:]  # type: ignore[union-attr]  # an address that means nothing here isn't kept
    assert [(w["address"], w["when"]) for w in (await r.person("jo"))["ways"]] == [
        ("jos-own", "always"), ("site-jo", "failed"), ("+15550100", "failed")]
    r.adopt({"jo": {"ways": None, "by": "jo"}})  # Jo went back to the site's
    await r.pager.handle(page("jo", tag="case_2"))
    assert sorted(far.went()) == ["ntfy/site-jo", "sms/+15550100"]


async def test_what_someone_chose_at_the_site_before_counts_until_the_hub_says() -> None:
    far, store = Far(), MemoryStore()
    pager(far, store).save("jo", [way("home", "mobile_app_jos_phone")], by="jo", version=0)
    r = at_a_site(far, store, "ntfy")
    await r.pager.handle(page("jo"))
    assert far.went() == ["ha/mobile_app_jos_phone"]
    r.adopt({"jo": {"ways": [way("ntfy", "jos-own")], "by": "jo"}})
    await r.pager.handle(page("jo", tag="case_2"))
    assert far.went() == ["ntfy/jos-own"]


async def test_the_sites_own_way_is_tried_when_what_someone_chose_fails() -> None:
    far = Far()
    r = at_a_site(far, None, "ntfy")
    r.adopt({"jo": {"ways": [way("ntfy", "jos-own")], "by": "jo"}})
    far.down = {"ntfy"}  # it is at the hub's end of a link that is down
    with pytest.raises(Undelivered):
        await r.pager.handle(page("jo"))
    assert far.went() == ["sms/+15550100"]


async def test_a_way_kept_for_when_nobody_answers_still_stands_in_for_one_that_fails() -> None:
    """The site has Jo's text messages for every page, so they are what is left when ntfy is down."""
    far = Far()
    r = at_a_site(far)
    r.adopt({"jo": {"ways": [way("ntfy", "jos-own"), way("sms", "+15550100", "unanswered")], "by": "jo"}})
    far.down = {"ntfy"}
    with pytest.raises(Undelivered):
        await r.pager.handle(page("jo"))
    assert far.went() == ["sms/+15550100"]
    with pytest.raises(Undelivered):
        await r.pager.handle(page("jo", reason="unanswered", tag="case_2"))
    assert far.went() == ["sms/+15550100"]  # once


async def test_someone_the_site_doesnt_list_falls_back_to_everyones_ways() -> None:
    far = Far()
    r = pager(far, from_hub=["ntfy"], everyone=[{"sms": "+15550199"}])
    r.pager.store = r.store
    r.adopt({"kim": {"ways": [way("ntfy", "kims-own")], "by": "kim"}})
    far.down = {"ntfy"}
    with pytest.raises(Undelivered):
        await r.pager.handle(page("kim"))
    assert far.went() == ["sms/+15550199"]


def test_an_older_answer_never_writes_over_a_newer_one() -> None:
    r = at_a_site(Far())
    r._turn = 2
    r.adopt({"jo": {"ways": [way("ntfy", "new")], "by": "jo"}}, 2)
    r.adopt({"jo": {"ways": [way("ntfy", "old")], "by": "jo"}}, 1)  # it was given up on, and ended late
    row = r.store.reach("jo")
    assert row and row.ways == [way("ntfy", "new")]


async def test_a_change_undone_after_a_try_that_failed_is_undone_here_too(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reach_module, "EVERY_S", 0.01)
    r = at_a_site(Far())
    old, new = {"jo": {"ways": [way("ntfy", "old")], "by": "jo"}}, {"jo": {"ways": [way("ntfy", "new")], "by": "jo"}, "sam": {}}
    says = [("m1", old), ("m2", new), ("m1", old)]  # Sam's row can't be taken, and then the hub has the old one again

    class Hub:
        async def request(self, kind: str, data: Any, *, site: str) -> Any:
            mark, people = says.pop(0) if len(says) > 1 else says[0]
            answer = {"mark": mark} if data["mark"] == mark else {"mark": mark, "people": people}
            return Envelope(source=Source(service="relay", site=site), kind=kind, data=answer)

    task = asyncio.create_task(r.follow(Hub()))  # type: ignore[arg-type]

    def ways() -> Any:
        return (row := r.store.reach("jo")) and row.version == 3 and row.ways

    await eventually(ways)
    task.cancel()
    assert ways() == [way("ntfy", "old")]


def test_one_row_that_cant_be_taken_holds_up_nobody_else() -> None:
    r = at_a_site(Far())
    with pytest.raises(KeyError):  # so it is asked for again
        r.adopt({"ann": {"ways": None}, "jo": {"ways": [way("ntfy", "jos-own")], "by": "jo"}})
    assert r.store.reach("jo")


async def test_a_store_that_hangs_at_the_hub_takes_no_thread_a_page_needs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reach_module, "ANSWER_S", 1.05)
    store = Stuck()
    teller = reach_module.Teller(store)  # type: ignore[arg-type]
    first = await teller.answer(None)
    assert first["people"] == {} and await teller.answer(first["mark"]) == {"mark": first["mark"]}
    store.go.clear()
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(2))
    try:
        for _ in range(4):
            with pytest.raises(NoAnswer):
                await teller.answer(None)
        assert await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo("localhost", 80), 5)
    finally:
        store.go.set()
    assert (await teller.answer(None))["mark"] == first["mark"]
    store.broken = True
    with pytest.raises(NoAnswer):
        await teller.answer(None)
    teller.close()


async def test_the_hubs_word_counts_whatever_its_version(tmp_path: Path) -> None:
    """The hub's store may have been put back from a backup, or new."""
    far, store = Far(), SqliteStore(tmp_path / "relay.db")
    r = at_a_site(far, store)
    for topic in ("first", "second", "third"):
        r.adopt({"jo": {"ways": [way("ntfy", topic)], "by": "jo"}})
    r.adopt({"jo": {"ways": [way("ntfy", "third")], "by": "jo"}})
    kept_row = store.reach("jo")
    assert kept_row and kept_row.version == 3  # one that says nothing new isn't a change
    await r.pager.handle(page("jo"))
    assert far.went() == ["ntfy/third"]
    r.adopt({})  # a hub that knows of nobody takes nothing away
    assert store.reach("jo") == kept_row


def test_at_such_a_site_nobody_changes_it_there() -> None:
    r = at_a_site(Far())
    for change in (lambda: r.save("jo", [way("ntfy", "x")], by="jo", version=0), lambda: r.clear("jo", by="jo", version=0)):
        with pytest.raises(PermissionError, match="change it at the hub, lake"):
            change()


def test_from_hub_names_channels_and_is_for_a_leaf() -> None:
    with pytest.raises(ValueError, match="which it has no channel for"):
        pager(Far(), from_hub=["pigeon"])
    raw = standalone_config("nats://x").model_dump() | {"bridges": [SPEC | {"from_hub": ["ntfy"]}]}
    with pytest.raises(ValueError, match="is for a leaf"):
        Config.model_validate(raw)
    other = SPEC | {"name": "other", "from_hub": ["ntfy"]}
    with pytest.raises(ValueError, match="for the first notify bridge"):
        Config.model_validate(raw | {"topology": {"role": "leaf", "hub_site": "hub"}, "bridges": [SPEC, other]})
    Config.model_validate(raw | {"topology": {"role": "leaf", "hub_site": "hub", "domains": {"work": {}}}})


async def test_a_way_added_at_the_hub_is_used_by_a_page_a_cut_off_site_sends(
    hub_and_leaf: Pair, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reach_module, "EVERY_S", 0.2)
    far = Far()

    def node(site: str, role: str, url: str, **spec: Any) -> Config:
        return Config.model_validate({
            "site": site, "nats": {"servers": [url]}, "store": f"sqlite:///{tmp_path}/{site}.db",
            "registry": {"mode": "open"}, "bridges": [SPEC | {"settle_s": 0} | spec],
            "topology": {"role": role, "hub_site": "lake", "sites": ["lake", "hewie"], "domains": {"work": {}}},
        })  # fmt: skip

    async def run(cfg: Config) -> Runtime:
        rt = Runtime(cfg)
        await rt.start(guard=False)
        assert rt.service.pager
        for c in rt.service.pager.channels.values():
            c.client = httpx.AsyncClient(transport=httpx.MockTransport(far))
        return rt

    hub = await run(node("lake", "hub", hub_and_leaf.hub.url, routes=[{"match": "work.lake.page.*", "page": True}]))
    site = node("hewie", "leaf", hub_and_leaf.leaf.url, from_hub=["ntfy"])
    leaf = await run(site)
    seen: list[Envelope] = []

    async def on(env: Envelope) -> None:
        seen.append(env)

    listener = await Relay("test", "lake", servers=[hub_and_leaf.hub.url]).connect()
    asked: list[Envelope] = []

    async def on_request(env: Envelope) -> None:
        asked.append(env)

    await listener.subscribe(">", on)
    await listener.subscribe("rpc.>", on_request)
    try:
        hub.service.reach().save("jo", [way("ntfy", "jos-own")], by="jo", version=0)
        await eventually(lambda: leaf.service.registry.store.reach("jo"))
        await eventually(lambda: asked)
        assert not [e for e in seen if e.kind == "relay.reach.read"]  # an address isn't for whoever listens
        await hub.stop()
        hub_and_leaf.hub.stop()
        await leaf.stop()
        leaf = await run(site)  # and it is still there after a restart
        await leaf.service.relay.publish("work.page.requested", page("jo").data)
        await eventually(lambda: far.got)
        assert far.went() == ["ntfy/jos-own"]
    finally:
        await listener.close()
        await leaf.stop()
