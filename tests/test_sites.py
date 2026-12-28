"""The hub notices when a site goes quiet (#110), and a leaf hears what the hub decided about it (#109)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from conftest import KINDS, Pair, Server, eventually, linked
from nats.js.errors import NotFoundError

from relay import Envelope, Registry, Relay
from relay.config import Config
from relay.envelope import utcnow
from relay.service import RelayService
from relay.state import SiteStatus
from relay.store import MemoryStore
from relay.topology import apply, plan

TRIAGED = "work.*.case.triaged"


def cfg(site: str, role: str, url: str, **topology: Any) -> Config:
    return Config.model_validate(
        {
            "site": site,
            "nats": {"servers": [url]},
            "store": "memory",
            "registry": {"paths": [str(KINDS)]},
            "liveness": {"interval": "1s", "grace": 1},
            "topology": {"role": role, "sites": ["lake", "hewie"], "domains": {"ha": {}, "work": {}}} | topology,
        }
    )


def leaf_cfg(url: str, **kw: Any) -> Config:
    return cfg("hewie", "leaf", url, hub_site="lake", from_hub=[TRIAGED], **kw)


async def status(svc: RelayService, site: str = "hewie") -> str:
    return {s["site"]: s["status"] for s in await svc.sites()}.get(site, "missing")


# -- pure functions --------------------------------------------------------------------------------------------
def test_limits_per_site() -> None:
    c = cfg("lake", "hub", "nats://x")
    c.liveness = type(c.liveness).model_validate({"interval": "20s", "grace": 2, "sites": {"hewie": {"interval": "1m"}}})
    assert c.liveness.limits("lake") == (20.0, 2)
    assert c.liveness.limits("hewie") == (60.0, 2)


def test_an_online_nobody_refreshes_reads_quiet() -> None:
    now = utcnow()
    st = SiteStatus("hewie", "online", now, now, 20.0, 2)
    assert st.view(now + timedelta(seconds=44))["status"] == "online"
    late = st.view(now + timedelta(seconds=46))
    assert late["status"] == "quiet" and late["reason"] == "no heartbeat for 46s"
    assert SiteStatus.decode(st.encode()) == st


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"from_hub": ["work.*.case"]}, "must be"),
        ({"from_hub": ["work.lake.case.triaged"]}, "must be"),
        ({"from_hub": ["nope.*.case.triaged"], "hub_site": "lake"}, "not in topology.domains"),
        ({"from_hub": [TRIAGED]}, "needs topology.hub_site"),
        ({"from_hub": [TRIAGED], "role": "hub"}, "for a leaf"),
    ],
)
def test_from_hub_is_checked(change: dict[str, Any], why: str) -> None:
    with pytest.raises(ValueError, match=why):
        cfg("hewie", change.pop("role", "leaf"), "nats://x", **change)


def test_a_leaf_plans_its_stream_from_the_hub() -> None:
    got = {p.name: p.describe() for p in plan(leaf_cfg("nats://x"))}
    assert got["RELAY_WORK"] == ("RELAY_WORK: sources SITE_HEWIE[work.>], RELAY_WORK[work.lake.case.triaged] via $JS.lake.API")
    assert "RELAY_HA" not in got and "RELAY_RELAY" not in got
    hub = {p.name: p.describe() for p in plan(cfg("lake", "hub", "nats://x"))}
    kinds = ("entity_mode.changed", "mode.changed", "piece.back", "piece.stopped", "site.back", "site.quiet")
    kinds += ("space.low", "space.ok")
    said = ", ".join(f"relay.lake.{k}" for k in kinds)
    assert hub["RELAY_RELAY"] == f"RELAY_RELAY: captures {said}"


# -- against NATS ------------------------------------------------------------------------------------------------
async def test_the_hub_says_when_a_site_goes_quiet_and_comes_back(hub_and_leaf: Pair) -> None:
    hub = RelayService(cfg("lake", "hub", hub_and_leaf.hub.url))
    leaf = RelayService(leaf_cfg(hub_and_leaf.leaf.url))
    heard: list[Envelope] = []

    async def on(env: Envelope) -> None:
        heard.append(env)

    await hub.start(guard=False)
    try:
        assert await status(hub) == "unknown"  # configured, never heard: not an alarm
        # A durable consumer, as Dispatch's trigger is: one for both events, in order.
        await hub.relay.consume("relay.*.site.*", "test-sites", on)
        await leaf.start(guard=False)
        await eventually(lambda: _is(status(hub), "online"))
        await asyncio.sleep(2)
        assert not heard and await leaf.sites() == []

        cut = utcnow()
        hub_and_leaf.leaf.stop()
        await eventually(lambda: heard, timeout=5)
        assert (utcnow() - cut).total_seconds() < 3
        assert await status(hub) == "quiet"
        [quiet] = heard
        assert (quiet.kind, str(quiet.subject)) == ("relay.site.quiet", "relay.lake.site.quiet")
        assert quiet.data["site"] == "hewie" and quiet.data["last_seen"]
        await asyncio.sleep(2)
        assert len(heard) == 1  # said once

        hub_and_leaf.leaf.start()
        await eventually(lambda: len(heard) == 2, timeout=15)
        back = heard[1]
        assert back.kind == "relay.site.back" and back.data["site"] == "hewie"
        assert back.correlation == back.causation == quiet.id
        assert await status(hub) == "online"
        assert [m["kind"] for m in await hub.messages(">", correlation=quiet.id)] == ["relay.site.quiet", "relay.site.back"]
    finally:
        await leaf.stop()
        await hub.stop()


async def test_a_restarted_hub_remembers_and_gives_each_site_its_patience(nats_server: Server) -> None:
    c = cfg("lake", "hub", nats_server.url)
    first = RelayService(c)
    await first.start(guard=False)
    now = utcnow()
    kv = await first.state.sites_bucket()
    await first.stop()

    second = RelayService(c)
    await second.relay.connect()
    kv = await second.state.sites_bucket()
    await kv.put("hewie", SiteStatus("hewie", "online", now, now - timedelta(hours=1), 60.0, 1).encode())
    await kv.put("gone", SiteStatus("gone", "quiet", now, now, 60.0, 1).encode())
    try:
        await second.site_keeper._load()
        assert set(second.site_keeper.sites) == {"lake", "hewie"}
        start = utcnow()
        assert await second.site_keeper.check(start) == []  # it was the hub that was away
        assert await second.site_keeper.check(start + timedelta(seconds=74)) == []
        assert await second.site_keeper.check(start + timedelta(seconds=76)) == ["hewie"]
        assert await second.site_keeper.check(start + timedelta(seconds=300)) == []
    finally:
        await second.stop()


async def test_a_quiet_sites_values_are_uncertain(nats_server: Server) -> None:
    from relay.state import Component

    svc = RelayService(cfg("lake", "hub", nats_server.url))
    await svc.start(guard=False)
    try:
        now = utcnow()
        later = now + timedelta(hours=1)
        await svc.state.put(Component("hewie", "ent_SUMP", "level", 40, "home-assistant", now, "good", 3600, later))
        kv = await svc.state.sites_bucket()
        await kv.put("hewie", SiteStatus("hewie", "quiet", now, now, 1.0, 1).encode())
        [sump] = await svc.entity_state("ent_SUMP")
        level = sump["components"]["level"]
        assert (level["quality"], level["why"]) == ("uncertain", "site hewie is quiet")
    finally:
        await svc.stop()


def triaged(n: int, relay: Relay) -> Envelope:
    return relay.envelope("work.case.triaged", {"n": n})


async def test_triage_reaches_a_leaf_and_waits_out_a_dead_link(hub_and_leaf: Pair) -> None:
    hub_c, leaf_c = cfg("lake", "hub", hub_and_leaf.hub.url), leaf_cfg(hub_and_leaf.leaf.url)
    reg = Registry(MemoryStore(), mode="open")
    dispatch = await Relay("dispatch", "lake", servers=hub_c.nats.servers, registry=reg).connect()
    sigint = await Relay("sigint", "hewie", servers=leaf_c.nats.servers, registry=reg).connect()
    await apply(sigint.js, leaf_c)
    await apply(dispatch.js, hub_c)
    got: list[tuple[str, int]] = []

    async def label(env: Envelope) -> None:
        got.append((env.source.site, env.data["n"]))

    try:
        assert await sigint.stream_for(TRIAGED) == "RELAY_WORK"  # as at a hub: the consumer needn't know where it runs
        await sigint.consume(TRIAGED, "sigint-labels-hewie", label, deliver="all")
        await dispatch.publish_envelope(triaged(1, dispatch))
        await dispatch.publish("work.task.created", {"n": 99})  # not chosen: it stays at the hub
        await eventually(lambda: got == [("lake", 1)], timeout=15)

        # The link drops: a decision at the hub waits, and one made at the site is heard at once.
        hub_and_leaf.leaf.stop()
        await dispatch.publish_envelope(triaged(2, dispatch))
        hub_and_leaf.leaf.start()
        await eventually(lambda: sigint.connected)
        await sigint.publish_envelope(triaged(3, sigint))
        await eventually(lambda: len(got) >= 3, timeout=30)
        await asyncio.sleep(2)  # the site's own decision must not come back from the hub a second time
        assert sorted(got) == [("hewie", 3), ("lake", 1), ("lake", 2)]
        assert (await sigint.js.stream_info("RELAY_WORK")).state.messages == 3
        with pytest.raises(NotFoundError):
            await sigint.js.stream_info("RELAY_HA")
    finally:
        await sigint.close()
        await dispatch.close()


async def _is(c: Any, want: str) -> bool:
    return bool(await c == want)


@pytest.fixture
def limited(tmp_path: Path) -> Iterator[Pair]:
    """A hub that a leaf links in to as a user who may speak only for its own site."""
    may = '{ publish: { allow: ["*.hewie.*.*", "$JS.hewie.API.>", "$JSC.>", "$JS.S.>", "$JS.FC.>", "$JS.ACK.>", "_INBOX.>"] }'
    may += ', subscribe: { allow: ["*.hewie.*.*", "$JS.hewie.API.>", "$JS.ACK.>", "$JS.FC.>", "_INBOX.>"] } }'
    users = f"{{ user: relay, password: x }}, {{ user: link, password: y, permissions: {may} }}"
    yield from linked(tmp_path, f"no_auth_user: relay\naccounts {{ HOME {{ jetstream: enabled, users: [{users}] }} }}", "link:y@")


async def test_the_hub_hears_a_site_whose_link_may_speak_only_for_itself(limited: Pair) -> None:
    hub = RelayService(cfg("lake", "hub", limited.hub.url))
    leaf = RelayService(cfg("hewie", "leaf", limited.leaf.url, hub_site="lake"))
    await hub.start(guard=False)
    try:
        await leaf.start(guard=False)
        await eventually(lambda: _is(status(hub), "online"))
    finally:
        await leaf.stop()
        await hub.stop()
