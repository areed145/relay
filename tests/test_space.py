"""Readings give way before alerts, and Relay says it is running out of room while it still has some (#235)."""

from __future__ import annotations

import asyncio
import re
from collections import namedtuple
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest
import yaml
from conftest import ROOT, Pair, Server, eventually
from nats.js import api as js_api

from relay import Envelope, Source, space
from relay.app import Runtime, create_app
from relay.config import Config, Retention, SpaceConfig, expand_env, parse_size
from relay.service import RelayService
from relay.space import judge
from relay.state import SiteStatus
from relay.topology import apply, plan

GB = 10**9
Usage = namedtuple("Usage", "total used free")


def cfg(url: str, site: str = "lake", role: str = "hub", **kw: Any) -> Config:
    topology = {"role": role, "sites": ["lake", "hewie"], "hub_site": "lake", "domains": {"ha": {}, "sigint": {}}}
    return Config.model_validate({
        "site": site, "nats": {"servers": [url]}, "store": "memory",
        "registry": {"mode": "open"}, "liveness": {"interval": "1s"},
        "topology": topology | kw.pop("topology", {}),
    } | kw)


def shipped(node: str = "hub") -> Config:
    raw = yaml.safe_load((ROOT / "deploy" / f"relay.{node}.yaml").read_text())
    return Config.model_validate(expand_env(raw) | {"bridges": [], "pieces": {}})


# -- pure functions ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize(("text", "n"), [("3GB", 3 * GB), ("1.5G", 1_500_000_000), ("500MB", 5 * 10**8), ("2GiB", 2 * 1024**3),
                                          ("250 mb", 25 * 10**7), ("1000", 1000), (42, 42), ("-1", -1)])  # fmt: skip
def test_sizes(text: str | int, n: int) -> None:
    assert parse_size(text) == n == Retention.model_validate({"max_bytes": text}).max_bytes


@pytest.mark.parametrize("text", ["3 gigs", "GB", "", "0", "-5", None, 3e9])
def test_a_size_that_is_not_one_is_refused(text: Any) -> None:
    with pytest.raises(ValueError, match="max_bytes|must look like"):
        Retention.model_validate({"max_bytes": text})


def test_low_is_said_early_and_does_not_flap() -> None:
    c = SpaceConfig.model_validate({"min_free": "2GB", "max_store": "10GB"})
    assert judge(c, 3 * GB, 7 * GB).low == ()
    assert judge(c, 1_900_000_000, 7 * GB).low == ("disk",)
    assert judge(c, 3 * GB, 8 * GB).low == ("store",)
    both = judge(c, GB, 9 * GB)
    assert both.low == ("disk", "store")
    assert both.summary == ("is running out of room: has 1.0 GB of disk left (warns under 2.0 GB) and has used 9.0 GB of the "
                            "10.0 GB its messages may take")
    assert judge(c, 2_100_000_000, 7_500_000_000, both).low == both.low  # a little better isn't enough
    assert judge(c, 2_300_000_000, 7 * GB, both).low == ()
    unread = judge(c, None, None, both)
    assert (unread.low, unread.summary) == (both.low, both.summary)  # as it was, in the same words
    assert judge(SpaceConfig.model_validate({"min_free": 0}), 0, 10**15).low == ()


def test_the_lake_gives_way_readings_only_and_fits_its_store() -> None:
    c = shipped()
    streams = {p.name: p.config.max_bytes for p in plan(c)}
    capped = {n: b for n, b in streams.items() if b and b > 0}
    # an old outlook is no use either: each one has all that is expected
    assert set(capped) == {"SITE_LAKE", "DLQ_LAKE", "RELAY_HA", "RELAY_Z2M", "RELAY_OUTLOOK", "RELAY_DLQ"}
    # a week of the lake's readings, 1.9 GB in each on 2026-12-22, fits: a limit must not drop what is kept today
    assert min(capped["SITE_LAKE"], capped["RELAY_HA"]) > 1.9 * GB
    # with every limit reached there is history to spare before the warning, which would otherwise never go away
    assert sum(capped.values()) < space.STORE_SHARE * (1 - space.MARGIN) * c.space.max_store


@pytest.mark.parametrize("node", ["hub", "leaf"])
def test_relay_and_nats_agree_on_the_store(node: str) -> None:
    conf = re.search(r"max_file_store: (\S+)", (ROOT / "deploy" / "nats" / f"{node}.conf").read_text())
    assert conf and parse_size(conf.group(1)) == shipped(node).space.max_store


def test_a_node_that_just_started_does_not_say_it_is_fine_before_it_knows() -> None:
    c = SpaceConfig.model_validate({"min_free": "2GB", "max_store": "10GB"})
    for free, used in ((2_100_000_000, GB), (None, GB), (5 * GB, None), (5 * GB, 7_500_000_000)):
        first = judge(c, free, used)
        assert first.low == () and first.unsure, (free, used)
        assert judge(c, free, used, first).unsure == first.unsure  # still not known
        fine = judge(c, 5 * GB, GB, first)
        assert (fine.low, fine.unsure) == ((), ())
    one = judge(c, GB, None)  # one part known to be low is enough
    assert (one.low, one.unsure) == (("disk",), ("store",))


# -- against NATS ------------------------------------------------------------------------------------------------
async def test_readings_give_way_and_no_alert_does(nats_server: Server) -> None:
    capped = {"max_bytes": "1MB"}
    limits = {"domains": {"ha": capped, "sigint": {}}, "site_buffer": capped}
    svc = RelayService(cfg(nats_server.url, topology={"sites": ["lake"], **limits}))
    await svc.start()
    try:
        async def tell(kind: str, data: Any) -> str:
            return (await svc.relay.publish(kind, data)).id

        alerts: list[str] = []

        async def all_there() -> bool:
            return [m["id"] for m in await svc.messages("sigint.>")] == alerts

        for n in range(6):  # 3 MB of readings into streams that may hold 1 MB, with alerts among them
            alerts.append(await tell("sigint.alert.opened", {"n": n}))
            # The hub copies it out of the site's buffer at once. That buffer drops its oldest whatever they are, so its
            # limit has to be far more than arrives before a copy: here a megabyte is a few milliseconds, at the lake days.
            await eventually(all_there)
            for _ in range(100):
                await tell("ha.state.changed", {"pad": "x" * 6000})
        assert await all_there()
        rows = {s["name"]: s for s in await svc.streams()}
        for name in ("RELAY_HA", "SITE_LAKE"):
            assert rows[name]["bytes"] <= rows[name]["max_bytes"] == 1_000_000 and rows[name]["messages"] < 600, rows[name]
        assert rows["RELAY_SIGINT"]["max_bytes"] is None
    finally:
        await svc.stop()


async def test_limits_that_do_not_fit_the_store_are_refused_in_words(nats_server: Server) -> None:
    svc = RelayService(cfg(nats_server.url, topology={"site_buffer": {"max_bytes": "3GB"}}, space={"max_store": "5GB"}))
    await svc.relay.connect()
    try:
        with pytest.raises(ValueError, match=r"add up to 6.0 GB, more than space.max_store \(5.0 GB\)"):
            await apply(svc.relay.js, svc.cfg)
    finally:
        await svc.stop()


async def test_health_goes_red_and_stays_up(nats_server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    left = [5 * GB]
    monkeypatch.setattr(space, "FRESH_S", 0.0)
    monkeypatch.setattr(space.shutil, "disk_usage", lambda _: Usage(16 * GB, 0, left[0]))
    c = cfg(nats_server.url, space={"min_free": "2GB", "max_store": "1MB"}, topology={"sites": ["lake"]})
    rt = Runtime(c)
    app = create_app(c, rt)
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://relay"
    ) as http:
        await eventually(lambda: rt.service.relay.connected)
        assert (await http.get("/healthz")).json() == {"ok": True, "site": "lake"}
        left[0] = GB
        r = await http.get("/healthz")
        assert r.status_code == 200 and r.json() == {
            "ok": False, "site": "lake", "detail": "is running out of room: has 1.0 GB of disk left (warns under 2.0 GB)"}
        left[0] = 5 * GB
        for _ in range(15):  # and NATS's own count, against its limit
            await rt.service.relay.publish("ha.state.changed", {"pad": "x" * 60_000})
        r = await http.get("/healthz")
        assert r.json()["ok"] is False and "of the 1 MB its messages may take" in r.json()["detail"]


async def test_the_hub_says_once_that_a_site_is_low_and_once_that_it_is_not(
    hub_and_leaf: Pair, monkeypatch: pytest.MonkeyPatch
) -> None:
    left = {"lake": 5 * GB, "hewie": 5 * GB}
    monkeypatch.setattr(space, "FRESH_S", 0.0)
    monkeypatch.setattr(space.shutil, "disk_usage", lambda path: Usage(16 * GB, 0, left[path]))
    lake, hewie = (cfg(u.url, site, role, space={"path": site, "min_free": "2GB"})
                   for u, site, role in ((hub_and_leaf.hub, "lake", "hub"), (hub_and_leaf.leaf, "hewie", "leaf")))  # fmt: skip
    hub, leaf = RelayService(lake), RelayService(hewie)
    heard: list[Envelope] = []

    async def on(env: Envelope) -> None:
        heard.append(env)

    def low(svc: RelayService, site: str) -> Callable[[], Awaitable[str | None]]:
        async def ask() -> str | None:
            return {s["site"]: s["low_space"] for s in await svc.sites()}[site]
        return ask

    await hub.start(guard=False)
    try:
        await hub.relay.consume("relay.*.space.*", "test-space", on)  # durable, as Dispatch's trigger is
        await leaf.start(guard=False)
        await eventually(lambda: _online(hub, 2))
        assert not heard
        left["hewie"] = GB
        await eventually(low(hub, "hewie"))
        await eventually(lambda: heard)
        assert (heard[0].kind, str(heard[0].subject)) == ("relay.space.low", "relay.lake.space.low")
        assert heard[0].data["site"] == "hewie" and heard[0].data["low"] == ["disk"]
        assert heard[0].data["summary"] == "hewie is running out of room: has 1.0 GB of disk left (warns under 2.0 GB)"
        left["lake"] = GB  # the hub judges itself the same way
        await eventually(lambda: len(heard) == 2)
        assert heard[1].data["site"] == "lake"

        await hub.stop()  # a restart neither says it again nor forgets what it said
        left["lake"] = 2_100_000_000  # better, by too little to say so, while nobody was looking
        hub = RelayService(lake)
        await hub.start(guard=False)
        heard.clear()
        await hub.relay.consume("relay.*.space.*", "test-space", on)
        await asyncio.sleep(2.5)  # two heartbeats
        assert not heard and (await low(hub, "lake")())
        left["hewie"] = left["lake"] = 5 * GB
        await eventually(lambda: len(heard) == 2, timeout=15)
        assert {(e.kind, e.data["site"]) for e in heard} == {("relay.space.ok", "hewie"), ("relay.space.ok", "lake")}
        ok = next(e for e in heard if e.data["site"] == "hewie")
        assert ok.correlation == ok.causation and ok.data["summary"] == "hewie has room for its messages"
        said = await hub.messages(">", correlation=ok.correlation)
        assert [m["kind"] for m in said] == ["relay.space.low", "relay.space.ok"]
        assert await low(hub, "hewie")() is None
    finally:
        await leaf.stop()
        await hub.stop()


async def test_a_low_that_could_not_be_said_is_said_at_the_next_heartbeat(
    nats_server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = RelayService(cfg(nats_server.url, topology={"sites": ["lake"]}, liveness={"interval": "1h"}))
    await svc.start(guard=False)
    try:
        beat = svc.relay.envelope("relay.site.heartbeat", {"interval_s": 3600, "space": {"low": ["disk"], "summary": "is low"}})
        real = svc.relay.publish

        async def refused(*a: Any, **kw: Any) -> Envelope:
            raise RuntimeError("no room")

        monkeypatch.setattr(svc.relay, "publish", refused)
        with pytest.raises(RuntimeError):
            await svc.site_keeper.heard(beat)
        monkeypatch.setattr(svc.relay, "publish", real)
        kv = await svc.state.sites_bucket()
        put, puts = kv.put, []

        async def second_fails(*a: Any, **kw: Any) -> int:
            puts.append(a)
            if len(puts) == 2:
                raise RuntimeError("no room")
            return await put(*a, **kw)

        monkeypatch.setattr(kv, "put", second_fails)
        with pytest.raises(RuntimeError):  # said, and what it said not kept: it isn't said again
            await svc.site_keeper.heard(beat)
        await svc.site_keeper.heard(beat)
        assert [m["kind"] for m in await svc.messages("relay.*.space.*")] == ["relay.space.low"]
        # a Relay from before this says nothing of its room, which is not that it has any
        await svc.site_keeper.heard(svc.relay.envelope("relay.site.heartbeat", {"interval_s": 3600}))
        assert (await svc.sites())[0]["low_space"] == "lake is low"
    finally:
        await svc.stop()


async def test_each_part_recovers_on_its_own(nats_server: Server) -> None:
    """A part nobody can judge doesn't hold back word that the other has room again, or a later warning."""
    svc = RelayService(cfg(nats_server.url, topology={"sites": ["lake"]}, liveness={"interval": "1h"}))
    limits = SpaceConfig.model_validate({"min_free": "2GB", "max_store": "10GB"})
    await svc.start(guard=False)
    try:
        await asyncio.sleep(0.5)  # its own first heartbeat
        room: space.Room | None = None

        async def beat(free: int, used: int, *, restarted: bool = False) -> list[str]:
            nonlocal room
            room = judge(limits, free, used, None if restarted else room)
            await svc.site_keeper.heard(
                svc.relay.envelope("relay.site.heartbeat", {"interval_s": 3600, "space": room.view()}))
            return [m["kind"].rsplit(".", 1)[1] for m in await svc.messages("relay.*.space.*")]

        between = 7_500_000_000  # better than low, not yet fine
        assert await beat(9 * GB, between, restarted=True) == []
        assert await beat(GB, between) == ["low"]
        assert await beat(9 * GB, between) == ["low", "ok"]
        assert await beat(9 * GB, 8 * GB) == ["low", "ok", "low"]
        assert await beat(9 * GB, between, restarted=True) == ["low", "ok", "low"]  # not known to be over
        assert (await svc.sites())[0]["low_space"].startswith("lake is running out of room: has used 8.0 GB")
        assert await beat(9 * GB, GB) == ["low", "ok", "low", "ok"]
        assert (await svc.sites())[0]["low_space"] is None
    finally:
        await svc.stop()


async def test_a_quiet_site_the_bucket_refused_is_kept_at_the_next_look(
    nats_server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = RelayService(cfg(nats_server.url))
    await svc.start(guard=False)
    try:
        keeper = svc.site_keeper
        hewie = Source(service="relay", site="hewie")
        await keeper.heard(Envelope(source=hewie, kind="relay.site.heartbeat", data={"interval_s": 1}))
        kv = await svc.state.sites_bucket()
        put = kv.put

        async def refused(*a: Any, **kw: Any) -> int:
            raise RuntimeError("no room")

        monkeypatch.setattr(kv, "put", refused)
        await eventually(lambda: keeper.sites["hewie"].status == "quiet", timeout=8)
        assert (await svc.state.site_statuses())["hewie"].status == "online"
        monkeypatch.setattr(kv, "put", put)

        async def kept() -> bool:
            return (await svc.state.site_statuses())["hewie"].status == "quiet"

        await eventually(kept)
        assert [m["kind"] for m in await svc.messages("relay.*.site.*")] == ["relay.site.quiet"]
    finally:
        await svc.stop()


async def test_a_hub_from_before_this_takes_the_new_subjects(nats_server: Server) -> None:
    svc = RelayService(cfg(nats_server.url))
    await svc.relay.connect()
    try:
        before = ["relay.lake.site.back", "relay.lake.site.quiet"]
        await svc.relay.js.add_stream(js_api.StreamConfig(name="RELAY_RELAY", subjects=before))
        await apply(svc.relay.js, svc.cfg)
        await svc.relay.publish("relay.space.low", {"site": "lake"})
        old = b'{"site":"lake","status":"online","since":"2026-12-22T00:00:00+00:00","interval":20,"grace":2}'
        assert SiteStatus.decode(old).space_event is None
    finally:
        await svc.stop()


async def _online(svc: RelayService, n: int) -> bool:
    return sum(s["status"] == "online" for s in await svc.sites()) == n
