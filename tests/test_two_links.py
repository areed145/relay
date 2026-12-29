"""What happens now reaches the hub ahead of the readings that catch up after an outage (#689)."""

from __future__ import annotations

import asyncio
import base64
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import nats
import pytest
from conftest import ROOT, Pair, Server, eventually, free_port
from nats.aio.msg import Msg
from test_site_keys import AS_RELAY, Homes, cfg, count, lines, link_key, rogue
from test_site_keys import homes as homes

from relay import Envelope, Kind, Relay, Source
from relay.topology import apply, plan

READINGS = {"topology": {"domains": {"ha": {}, "sigint": {}}, "readings": ["ha"]}}
LEAF = {"topology": {"domains": {"ha": {}, "sigint": {}}}}


class SlowLink:
    """The line between a site and its hub: what the site sends shares one speed, and its connections take turns."""

    def __init__(self, port: int, hub: int, speed: int) -> None:
        self.port, self.hub, self.speed = port, hub, speed
        self.turn = asyncio.Lock()
        self.open: set[asyncio.StreamWriter] = set()

    async def up(self) -> None:
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 32768)  # so that what waits, waits at the site
        s.bind(("127.0.0.1", self.port))
        self.server = await asyncio.start_server(self.carry, sock=s, limit=16384)

    def down(self) -> None:
        self.server.close()
        for w in self.open:
            w.close()
        self.open.clear()

    async def carry(self, site: asyncio.StreamReader, to_site: asyncio.StreamWriter) -> None:
        hub, to_hub = await asyncio.open_connection("127.0.0.1", self.hub, limit=16384)
        self.open |= {to_site, to_hub}

        async def pump(come: asyncio.StreamReader, go: asyncio.StreamWriter, speed: int = 0) -> None:
            while some := await come.read(16384):
                if speed:
                    async with self.turn:
                        await asyncio.sleep(len(some) / speed)
                go.write(some)
                await go.drain()

        try:
            await asyncio.gather(pump(site, to_hub, self.speed), pump(hub, to_site))
        except OSError:
            pass
        finally:
            to_site.close()
            to_hub.close()


async def linked(hub: Relay, site: str = "hewie") -> None:
    """The site answers a request to copy its stream, all that the hub may ask of its JetStream. It refuses an empty one."""

    async def there() -> bool:
        try:
            await hub.nc.request(f"$JS.{site}.API.CONSUMER.CREATE.SITE_{site.upper()}.x", b"", timeout=0.5)
            return True
        except Exception:
            return False

    await eventually(there, timeout=20)


async def has(relay: Relay, stream: str, n: int, timeout: float = 60) -> None:
    async def there() -> bool:
        return await count(relay, stream) == n

    await eventually(there, timeout=timeout, every=0.02)


async def store(relay: Relay, readings: range) -> None:
    """Many at once, about a kilobyte each, and none like another, so that the link can't squeeze them."""
    subject = str(Kind.parse("ha.state.changed").subject("hewie"))
    for at in range(readings.start, readings.stop, 1000):
        said = [
            Envelope(source=Source(service="t", site="hewie"), kind="ha.state.changed",
                     data={"n": n, "x": base64.b64encode(os.urandom(500)).decode()})
            for n in range(at, min(at + 1000, readings.stop))
        ]  # fmt: skip
        await asyncio.gather(*(relay.js.publish(subject, e.encode(), headers={"Nats-Msg-Id": e.id}, timeout=30) for e in said))


BACKLOG = 40_000
SPEED = 1_250_000  # bytes a second: 10 Mbit/s


async def test_an_alert_overtakes_the_readings_that_catch_up(homes: Homes) -> None:
    main, readings = link_key.new(), link_key.new()
    behind = free_port()
    keys = {"HEWIE_LINK_KEY": link_key.public(main), "HEWIE_READINGS_KEY": link_key.public(readings)}
    hub, leaf = homes.hub(behind=behind, **keys), homes.hewie(main, readings)
    line = SlowLink(homes.link, behind, SPEED)
    await line.up()
    lake = await Relay.from_config(cfg("lake", "hub", hub, **AS_RELAY, **READINGS)).connect()
    hewie = await Relay.from_config(cfg("hewie", "leaf", leaf, **AS_RELAY, **LEAF)).connect()
    try:
        await apply(hewie.js, cfg("hewie", "leaf", leaf, **LEAF))
        await linked(lake)
        await asyncio.sleep(1)
        await apply(lake.js, cfg("lake", "hub", hub, **READINGS))
        await store(hewie, range(1))
        await hewie.publish("sigint.alert.raised", {"n": 0})
        await has(lake, "RELAY_HA", 1)
        await has(lake, "RELAY_SIGINT", 1)

        live: dict[int, float] = {}

        async def on(env: Envelope) -> None:
            live[env.data["n"]] = time.monotonic()

        await lake.subscribe("sigint.hewie.alert.raised", on)
        line.down()
        await store(hewie, range(1, BACKLOG))
        await line.up()

        async def begun() -> bool:
            return await count(lake, "RELAY_HA") > 100

        await eventually(begun, timeout=60)
        await linked(lake)  # the two links come back each on its own
        began, took = time.monotonic(), []
        while (behind_by := BACKLOG - await count(lake, "RELAY_HA")) > 0:
            n, said = len(took) + 1, time.monotonic()
            await hewie.publish("sigint.alert.raised", {"n": n})
            await has(lake, "RELAY_SIGINT", n + 1)
            stored = time.monotonic() - said
            await eventually(lambda n=n: n in live)
            took.append((behind_by, round(stored, 2), round(live[n] - said, 2)))
            await asyncio.sleep(2)
        assert time.monotonic() - began > 0.5 * BACKLOG * 1000 / SPEED and len(took) > 5  # the line was slow, and full
        assert max(max(stored, heard) for _, stored, heard in took) < 2, took

        await asyncio.sleep(1)
        assert await count(lake, "RELAY_HA") == BACKLOG
        got = await lake.replay("ha.hewie.>", limit=BACKLOG + 1)
        assert [e.data["n"] for e in got] == list(range(BACKLOG))  # every one, once, in order
    finally:
        await hewie.close()
        await lake.close()
        line.down()


async def test_a_house_goes_from_one_link_to_two_and_back_without_copying_again(homes: Homes) -> None:
    main, readings = link_key.new(), link_key.new()
    hub = homes.hub(HEWIE_LINK_KEY=link_key.public(main), HEWIE_READINGS_KEY=link_key.public(readings))
    leaf = homes.hewie(main)  # the hub is first, and the house is still on one link
    lake = await Relay.from_config(cfg("lake", "hub", hub, **AS_RELAY, **LEAF)).connect()
    hewie = await Relay.from_config(cfg("hewie", "leaf", leaf, **AS_RELAY, **LEAF)).connect()
    try:
        await apply(hewie.js, cfg("hewie", "leaf", leaf, **LEAF))
        await linked(lake)
        await apply(lake.js, cfg("lake", "hub", hub, **LEAF))  # as it was before Relay knew which domains carry readings
        await store(hewie, range(20))
        await has(lake, "RELAY_HA", 20)
        await apply(lake.js, cfg("lake", "hub", hub, **READINGS))
        await store(hewie, range(20, 40))
        await has(lake, "RELAY_HA", 40)

        await hewie.close()
        leaf.stop()
        leaf = homes.hewie(main, readings)  # the same store, now with both links
        hewie = await Relay.from_config(cfg("hewie", "leaf", leaf, **AS_RELAY, **LEAF)).connect()
        await store(hewie, range(40, 60))
        await hewie.publish("sigint.alert.raised", {})
        await has(lake, "RELAY_HA", 60)
        await has(lake, "RELAY_SIGINT", 1)

        await hewie.close()
        leaf.stop()
        leaf = homes.hewie(main)
        hewie = await Relay.from_config(cfg("hewie", "leaf", leaf, **AS_RELAY, **LEAF)).connect()
        await store(hewie, range(60, 80))
        await has(lake, "RELAY_HA", 80)
        await asyncio.sleep(2)
        assert [e.data["n"] for e in await lake.replay("ha.>", limit=100)] == list(range(80))
    finally:
        await hewie.close()
        await lake.close()


async def test_a_house_with_two_links_and_a_hub_that_knows_one_still_gets_its_alarms_through(homes: Homes) -> None:
    main = link_key.new()
    hub, leaf = homes.hub(HEWIE_LINK_KEY=link_key.public(main)), homes.hewie(main, link_key.new())
    lake = await Relay.from_config(cfg("lake", "hub", hub, **AS_RELAY, **READINGS)).connect()
    hewie = await Relay.from_config(cfg("hewie", "leaf", leaf, **AS_RELAY, **LEAF)).connect()
    try:
        await apply(hewie.js, cfg("hewie", "leaf", leaf, **LEAF))
        await linked(lake)
        await apply(lake.js, cfg("lake", "hub", hub, **READINGS))
        await store(hewie, range(5))
        for n in range(5):
            await hewie.publish("sigint.alert.raised", {"n": n})
        await has(lake, "RELAY_SIGINT", 5)
        await asyncio.sleep(3)
        assert await count(lake, "RELAY_HA") == 0 and await count(hewie, "SITE_HEWIE") == 10  # they wait at the house
    finally:
        await hewie.close()
        await lake.close()


async def test_readings_reach_a_hub_whose_link_has_no_keys(hub_and_leaf: Pair) -> None:
    lake = await Relay.from_config(cfg("lake", "hub", hub_and_leaf.hub, **READINGS)).connect()
    hewie = await Relay.from_config(cfg("hewie", "leaf", hub_and_leaf.leaf, **LEAF)).connect()
    try:
        await apply(hewie.js, cfg("hewie", "leaf", hub_and_leaf.leaf, **LEAF))
        await linked(lake)
        await apply(lake.js, cfg("lake", "hub", hub_and_leaf.hub, **READINGS))
        await store(hewie, range(5))
        await has(lake, "RELAY_HA", 5)
    finally:
        await hewie.close()
        await lake.close()


async def test_the_second_links_key_can_only_send_what_the_hub_copies(homes: Homes) -> None:
    main, readings = link_key.new(), link_key.new()
    hub = homes.hub(HEWIE_LINK_KEY=link_key.public(main), HEWIE_READINGS_KEY=link_key.public(readings))
    house = await nats.connect(hub.url, user="relay", password="p-RELAY")
    try:
        heard: list[str] = []

        async def on(m: Msg) -> None:
            heard.append(m.subject)

        for subject in ("ha.>", "sigint.>", "relay.dlq.>", "rpc.>", "$JS.S.>"):
            await house.subscribe(subject, cb=on)
        await house.flush()
        own = "$JS.S.hewie.readings.S.x"
        say = ["ha.hewie.door.opened", "ha.lake.door.opened", "sigint.hewie.alert.raised", "relay.dlq.hewie.x", "$JS.S.hewie.S.x"]
        say += ["$JS.S.northfield.readings.S.x", "rpc.dispatch.hewie.case.start", "$JS.API.STREAM.LIST"]
        for subject in say:
            await rogue(homes.link, readings, subject, own)
        await eventually(lambda: len(heard) >= len(say))
        assert heard == [own] * len(say)
        told = (await rogue(homes.link, readings, wait=1)).decode()
        asked = [x.split()[1] for x in told.splitlines() if x.startswith("LS+ ")]
        assert [x for x in asked if x.startswith("$JS.S")] == ["$JS.S.hewie.readings.>"], asked
        assert not [x for x in asked if not x.startswith(("$JS.", "$LDS.", "$SYS.", "_R_."))], asked  # nothing of the houses
    finally:
        await house.close()


async def test_the_second_links_key_can_not_reach_the_house_through_the_hub(homes: Homes) -> None:
    """The hub passes on what one link in an account says to the others in it, and the house's own second link is one."""
    main, readings = link_key.new(), link_key.new()
    hub = homes.hub(HEWIE_LINK_KEY=link_key.public(main), HEWIE_READINGS_KEY=link_key.public(readings))
    leaf = homes.hewie(main, readings)
    lake = await Relay.from_config(cfg("lake", "hub", hub, **AS_RELAY, **READINGS)).connect()
    hewie = await Relay.from_config(cfg("hewie", "leaf", leaf, **AS_RELAY, **LEAF)).connect()
    try:
        await apply(hewie.js, cfg("hewie", "leaf", leaf, **LEAF))
        await linked(lake)
        await apply(lake.js, cfg("lake", "hub", hub, **READINGS))
        await store(hewie, range(5))
        await has(lake, "RELAY_HA", 5)  # so the second link is up
        heard: list[str] = []

        async def on(m: Msg) -> None:
            heard.append(m.subject)

        await hewie.nc.subscribe("control.>", cb=on)
        await asyncio.sleep(1)
        listening = asyncio.create_task(rogue(homes.link, readings, wait=3, listen=(">",)))
        await asyncio.sleep(1)
        await store(hewie, range(5, 10))
        told = await listening
        assert b"LMSG" not in told, told
        for subject in ("control.hewie.command.sent", "$JS.hewie.API.STREAM.PURGE.SITE_HEWIE"):
            await rogue(homes.link, readings, subject)
        await asyncio.sleep(1)
        assert not heard and await count(hewie, "SITE_HEWIE") == 10
        await has(lake, "RELAY_HA", 10)
    finally:
        await hewie.close()
        await lake.close()


# -- the settings --------------------------------------------------------------------------------------------------
def test_only_a_hub_copies_readings_apart_and_only_from_other_sites() -> None:
    server = Server("x", ROOT, 1)
    ways = {
        p.name: [(s.name, s.external and s.external.deliver) for s in p.config.sources or []]
        for p in plan(cfg("lake", "hub", server, **READINGS))
    }
    assert ways["RELAY_HA"][:2] == [("SITE_LAKE", None), ("SITE_HEWIE", "$JS.S.hewie.readings")]
    assert ways["RELAY_SIGINT"][:2] == [("SITE_LAKE", None), ("SITE_HEWIE", "$JS.S.hewie")]
    with pytest.raises(ValueError, match="for a hub"):
        cfg("hewie", "leaf", server, **READINGS)
    with pytest.raises(ValueError, match="not in topology.domains: \\['z2m'\\]"):
        cfg("lake", "hub", server, topology={"domains": {"ha": {}}, "readings": ["z2m"]})


def test_the_lakes_settings_name_the_domains_with_readings() -> None:
    text = (ROOT / "deploy" / "relay.hub.yaml").read_text()
    assert re.search(r"^  readings: \[ha, z2m\]", text, re.M)


@pytest.mark.parametrize("house", ["hub", "leaf"])
def test_the_file_for_two_links_differs_only_in_the_links(house: str) -> None:
    def rest(name: str) -> list[str]:
        return [x for x in lines(name) if not x.startswith("deny_exports")]

    assert rest(f"{house}.twolinks.conf") == rest(f"{house}.sitekeys.conf")


def test_the_second_links_key_is_made_beside_the_first(tmp_path: Path) -> None:
    file = tmp_path / "leaf.env"
    file.write_text("HUB_LINK_SEED=\nA=1\n")
    file.chmod(0o600)

    def run(*more: str) -> str:
        cmd = [sys.executable, str(ROOT / "deploy" / "nats" / "link_key.py"), str(file), *more]
        return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()

    main, second = run(), run("--readings")
    seeds = dict(x.split("=") for x in file.read_text().splitlines())
    assert [link_key.public(seeds[x]) for x in ("HUB_LINK_SEED", "HUB_READINGS_SEED")] == [main, second]
    assert main != second and run("--show") == main and run("--readings", "--show") == second
    assert run("--readings", "--replace") != second and run("--show") == main
