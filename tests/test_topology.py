"""Phase 1's done test: events from both houses reach the hub, and survive a link drop."""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
from conftest import KINDS, NATS_BIN, Pair, Server, eventually, needs_nats, standalone_config
from nats.js.errors import NotFoundError

from relay import Envelope, Registry, Relay
from relay.config import Config
from relay.store import MemoryStore
from relay.topology import apply, plan


def cfg(site: str, role: str, url: str) -> Config:
    return Config.model_validate({
        "site": site, "nats": {"servers": [url]}, "store": "memory",
        "topology": {"role": role, "sites": ["lake", "hewie"], "domains": {"ha": {"max_age": "30d"}}},
    })


def test_plan_hub_and_leaf() -> None:
    hub = {p.name: p.describe() for p in plan(cfg("lake", "hub", "nats://x"))}
    assert hub["SITE_LAKE"] == "SITE_LAKE: captures ha.lake.*.*"
    assert hub["RELAY_HA"] == "RELAY_HA: sources SITE_LAKE[ha.>], SITE_HEWIE[ha.>] via $JS.hewie.API"
    assert "RELAY_DLQ" in hub
    leaf = [p.name for p in plan(cfg("hewie", "leaf", "nats://x"))]
    assert leaf == ["SITE_HEWIE", "DLQ_HEWIE"]


async def count(relay: Relay, stream: str) -> int:
    try:
        return int((await relay.js.stream_info(stream)).state.messages)
    except NotFoundError:
        return 0


async def test_both_houses_reach_the_hub_and_survive_a_link_drop(hub_and_leaf: Pair) -> None:
    reg = Registry(MemoryStore())
    reg.load_files([KINDS])
    hub_cfg, leaf_cfg = cfg("lake", "hub", hub_and_leaf.hub.url), cfg("hewie", "leaf", hub_and_leaf.leaf.url)

    lake = await Relay.from_config(hub_cfg, reg, service="ha-bridge").connect()
    hewie = await Relay.from_config(leaf_cfg, reg, service="ha-bridge").connect()
    await apply(hewie.js, leaf_cfg)
    await apply(lake.js, hub_cfg)

    # Live: a subscriber at the hub sees the other house's events as they happen.
    seen: list[Envelope] = []

    async def on(env: Envelope) -> None:
        seen.append(env)

    await lake.subscribe("ha.*.state.changed", on)
    await asyncio.sleep(0.5)  # let interest cross the leaf link

    def state(n: int) -> dict[str, object]:
        return {"entity_id": "binary_sensor.front_door", "new_state": {"state": "on" if n % 2 else "off"}}

    await lake.publish("ha.state.changed", state(1))
    await hewie.publish("ha.state.changed", state(2))
    await eventually(lambda: {e.source.site for e in seen} == {"lake", "hewie"})

    # Durable: both land in the hub's domain stream.
    await eventually(lambda: count(lake, "RELAY_HA"), timeout=15)
    await eventually(lambda: _eq(count(lake, "RELAY_HA"), 2), timeout=15)

    # Link drop: stop the hub. The other house keeps publishing into its own stream.
    await lake.close()
    hub_and_leaf.hub.stop()
    for n in range(3, 8):
        await hewie.publish("ha.state.changed", state(n))
    assert await count(hewie, "SITE_HEWIE") == 6

    # Link back: the hub catches up from where it stopped, with nothing lost or doubled.
    hub_and_leaf.hub.start()
    lake = await Relay.from_config(hub_cfg, reg, service="console").connect()
    # From 2.12.9 on NATS first waits 30 s for an answer to what it asked before the link was back.
    await eventually(lambda: _eq(count(lake, "RELAY_HA"), 7), timeout=60)
    got = await lake.replay("ha.*.state.changed")
    assert [e.source.site for e in got].count("hewie") == 6
    assert len({e.id for e in got}) == 7

    await lake.close()
    await hewie.close()


async def _eq(c: object, n: int) -> bool:
    return await c == n  # type: ignore[misc]


@needs_nats
@pytest.mark.parametrize("house", ["hub", "leaf"])
@pytest.mark.parametrize("random", ["123e45abc", "7" * 40, "0000000d"])
def test_nats_takes_a_password_made_as_the_example_says(tmp_path: Path, house: str, random: str) -> None:
    """NATS reads a variable as configuration, so one that starts with a digit could stop it from starting (#251)."""
    deploy = Path(__file__).parents[1] / "deploy"
    [said] = re.findall(r"(?:echo \"\w*\$\()?openssl rand -hex 24(?:\)\")?", (deploy / f"{house}.env.example").read_text())
    (tmp_path / "openssl").write_text(f"#!/bin/sh\necho {random}\n")
    (tmp_path / "openssl").chmod(0o755)
    env = os.environ | {"PATH": f"{tmp_path}:{os.environ['PATH']}"}
    made = subprocess.run(["sh", "-c", said], env=env, capture_output=True, text=True, check=True).stdout.strip()
    names = ("RELAY_NATS_PASSWORD", "LAKE_NATS_PASSWORD", "LEAF_NATS_PASSWORD", "SYS_NATS_PASSWORD", "HEWIE_NATS_PASSWORD")
    env |= dict.fromkeys(names, made) | {"HUB_LEAF_URL": f"nats-leaf://leaf:{made}@localhost:7422"}
    check = [str(NATS_BIN), "-t", "-c", str(deploy / "nats" / f"{house}.conf")]
    checked = subprocess.run(check, env=env, capture_output=True, text=True)
    assert checked.returncode == 0, checked.stderr


def capped(site: str, role: str, url: str) -> Config:
    raw = cfg(site, role, url).model_dump(mode="json")
    raw["topology"]["domains"]["ha"] |= {"max_msgs_per_subject": 50}
    return Config.model_validate(raw)


@needs_nats
async def test_a_site_that_floods_the_hub_pushes_out_only_its_own_messages(hub_and_leaf: Pair) -> None:
    reg = Registry(MemoryStore())
    reg.load_files([KINDS])
    hub_cfg, leaf_cfg = capped("lake", "hub", hub_and_leaf.hub.url), cfg("hewie", "leaf", hub_and_leaf.leaf.url)
    lake = await Relay.from_config(hub_cfg, reg, service="ha-bridge").connect()
    hewie = await Relay.from_config(leaf_cfg, reg, service="ha-bridge").connect()
    await apply(hewie.js, leaf_cfg)
    await apply(lake.js, cfg("lake", "hub", hub_and_leaf.hub.url))
    for n in range(5):
        await lake.publish("ha.state.changed", {"entity_id": f"sensor.quiet_{n}"})
    for n in range(300):
        await hewie.publish("ha.state.changed", {"entity_id": f"sensor.loud_{n}"})
    await eventually(lambda: _eq(count(lake, "RELAY_HA"), 305), timeout=15)

    await apply(lake.js, hub_cfg)  # one that comes later is kept to from the site's next message on
    for n in range(20):
        await hewie.publish("ha.state.changed", {"entity_id": f"sensor.more_{n}"})
    await eventually(lambda: _eq(count(lake, "RELAY_HA"), 55), timeout=15)
    got = await lake.replay("ha.*.state.changed")
    assert [e.source.site for e in got].count("lake") == 5
    assert got[-1].data["entity_id"] == "sensor.more_19"
    await lake.close()
    await hewie.close()


async def test_a_piece_that_starts_while_the_streams_are_made_hears_every_site(nats_server: Server) -> None:
    cfg = standalone_config(nats_server.url)
    at = nats_server.url
    async with Relay("early", "lake", servers=at) as early, Relay("s", "lake", servers=at) as r:
        real, reads = r.js.add_stream, set()

        async def add_stream(config: Any) -> Any:  # a piece that looks for its stream after each one is made
            made = await real(config)
            name = await early.stream_for("demo.>")
            if name in {s.config.name for s in await r.js.streams_info()}:
                reads.add(name)
            return made

        assert await early.stream_for("demo.>") == "SITE_LAKE"  # nothing is there yet, and it asks again later
        r.js.add_stream = add_stream  # type: ignore[method-assign]
        await apply(r.js, cfg)
        assert reads == {"RELAY_DEMO"}
        began = time.monotonic()
        await r.publish("demo.thing.changed", {"n": 1})
        await eventually(lambda: _has(r, "RELAY_DEMO", 1))
        assert time.monotonic() - began < 5  # a source that wasn't there yet is found soon


async def _has(r: Relay, stream: str, n: int) -> bool:
    return bool((await r.js.stream_info(stream)).state.messages == n)


async def test_room_moves_from_one_stream_to_another_either_way(nats_server: Server) -> None:
    nats_server.stop()
    nats_server.conf.write_text(nats_server.conf.read_text().replace("domain: lake", "domain: lake, max_file_store: 1GB"))
    nats_server.start()

    def sized(site: str, domain: str) -> Config:
        return Config.model_validate({
            "site": "lake", "nats": {"servers": [nats_server.url]}, "store": "memory",
            "topology": {"role": "standalone", "domains": {"demo": {"max_bytes": domain}}, "site_buffer": {"max_bytes": site},
                         "defaults": {"max_bytes": "1MB"}, "dead_letters": {"max_bytes": "1MB"}},
        })  # fmt: skip

    async with Relay("s", "lake", servers=nats_server.url) as r:
        for site, domain in ("600MB", "300MB"), ("300MB", "600MB"), ("600MB", "300MB"):
            await apply(r.js, sized(site, domain))
        assert (await r.js.stream_info("RELAY_DEMO")).config.max_bytes < 400_000_000
