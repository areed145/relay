"""Each site links in to the hub with a key of its own, and can speak for no other (#690)."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import re
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import nats
import nkeys
import pytest
from conftest import NATS_BIN, ROOT, Server, eventually, free_port
from nats.aio.msg import Msg
from nats.nuid import NUID

from relay import Envelope, Kind, Relay, Source
from relay.client import _decode, holds_links
from relay.config import Config
from relay.service import RelayService
from relay.topology import apply, plan

DEPLOY = ROOT / "deploy"
sys.path.insert(0, str(DEPLOY / "nats"))
sys.path.insert(0, str(DEPLOY / "sims"))
import add  # noqa: E402
import link_key  # noqa: E402

SITES = ["lake", "hewie", "northfield", "harbor"]


def cfg(site: str, role: str, server: Server, **more: Any) -> Config:
    said = {
        "site": site,
        "nats": {"servers": [server.url]} | more.pop("nats", {}),
        "store": "memory",
        "registry": {"mode": "open"},
        "liveness": {"interval": "1s"},
        "topology": {"role": role, "hub_site": "lake", "sites": SITES, "domains": {"ha": {}, "work": {}}}
        | more.pop("topology", {}),
    }
    return Config.model_validate(said | more)


@dataclass
class Homes:
    """The two houses and the simulators' machine, each on the file it is shipped with."""

    folder: Path
    monkeypatch: pytest.MonkeyPatch
    link: int = field(default_factory=free_port)
    servers: list[Server] = field(default_factory=list)

    def server(self, name: str, conf: str, **env: str) -> Server:
        for k, v in env.items():
            self.monkeypatch.setenv(k, v)
        port = free_port()
        for was, now in (("4222", port), ("7422", self.link), ("1883", free_port()), ("8222", free_port())):
            conf = re.sub(rf"(?:0\.0\.0\.0|127\.0\.0\.1):{was}", f"127.0.0.1:{now}", conf)
        file = self.folder / f"{name}.conf"
        file.write_text(conf.replace("/data/jetstream", str(self.folder / name)).replace('"5s"', '"1s"'))
        self.servers.append(Server(name, file, port).start())
        return self.servers[-1]

    def hub(self, *, behind: int = 0, **keys: str) -> Server:
        """On the file for two links where there is a key for the second. ``behind`` is its own port, when ``link`` is something
        in between: it tells a site to come back through that."""
        file = "hub.twolinks.conf" if "HEWIE_READINGS_KEY" in keys else "hub.sitekeys.conf"
        conf = add.link((DEPLOY / "nats" / file).read_text())
        if behind:
            conf = conf.replace("listen: 0.0.0.0:7422", f'listen: 127.0.0.1:{behind}\n  advertise: "127.0.0.1:{self.link}"')
        return self.server("hub", conf, **keys, **{f"{x}_NATS_PASSWORD": f"p-{x}" for x in ("RELAY", "LAKE", "SYS", "SIMS")})

    def hewie(self, seed: str, readings: str = "") -> Server:
        conf = (DEPLOY / "nats" / f"leaf.{'twolinks' if readings else 'sitekeys'}.conf").read_text()
        url = f"nats-leaf://127.0.0.1:{self.link}"
        keys = {"HUB_LINK_SEED": seed, "HUB_READINGS_SEED": readings}
        return self.server("hewie", conf, **keys, HUB_LEAF_URL=url, HEWIE_NATS_PASSWORD="p-HEWIE")

    def northfield(self) -> Server:
        conf = (DEPLOY / "sims" / "nats-leaf.conf").read_text().replace("port: $NATS_PORT", "listen: 127.0.0.1:4222")
        url = f"nats-leaf://sims:p-SIMS@127.0.0.1:{self.link}"
        return self.server("northfield", conf.replace("host: 127.0.0.1 ", "#"), NATS_SITE="northfield", HUB_LEAF_URL=url)


@pytest.fixture
def homes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Homes]:
    if NATS_BIN is None:
        pytest.skip("nats-server not on PATH (set NATS_SERVER)")
    out = Homes(tmp_path, monkeypatch)
    yield out
    for s in reversed(out.servers):
        s.stop()


PAGER = {
    "name": "phones",
    "type": "notify",
    "channels": {"ntfy": {"type": "ntfy", "url": "http://ntfy"}},
    "people": {"jo": {"ntfy": "jo"}},
}
AS_RELAY = {"nats": {"user": "relay", "password": "p-RELAY"}}


async def count(relay: Relay, stream: str) -> int:
    return int((await relay.js.stream_info(stream)).state.messages)


async def reaches(relay: Relay, n: int, timeout: float = 60) -> None:
    async def there() -> bool:
        return await count(relay, "RELAY_HA") == n

    await eventually(there, timeout=timeout)


async def test_a_house_with_its_own_key_catches_up_after_a_link_drop(homes: Homes) -> None:
    seed = link_key.new()
    hub, leaf = homes.hub(HEWIE_LINK_KEY=link_key.public(seed)), homes.hewie(seed)
    lake = RelayService(cfg("lake", "hub", hub, **AS_RELAY))
    watch = {"every": "1s", "watch": {"lake": {"site": "lake", "after": "30s", "page": ["jo"]}}}
    hewie = RelayService(cfg("hewie", "leaf", leaf, pieces=watch, bridges=[PAGER], **AS_RELAY))
    await lake.start(guard=False)
    try:
        await hewie.start(guard=False)
        live: list[Envelope] = []

        async def on(env: Envelope) -> None:
            live.append(env)

        await lake.relay.subscribe("ha.hewie.state.changed", on)
        await asyncio.sleep(1)
        await hewie.relay.publish("ha.state.changed", {"n": 0})
        await eventually(lambda: [e.data["n"] for e in live] == [0])
        await reaches(lake.relay, 1)

        async def online() -> bool:
            return {s["site"]: s["status"] for s in await lake.sites()}["hewie"] == "online"

        await eventually(online)
        await eventually(lambda: "lake" in hewie.pieces.heard)  # that house hears that the hub is there

        # what a page from that house goes by: it asks the hub who chose to be reached how, and hears the answer
        assert (await hewie.relay.request("relay.reach.read", {"mark": None}, site="lake")).data["people"] == {}

        async def answer(env: Envelope) -> dict[str, str]:
            return {"asked by": env.source.site}

        await hewie.relay.serve("work.copy.read", answer)  # and what the hub asks a piece in that house
        await asyncio.sleep(1)
        assert (await lake.relay.request("work.copy.read", {}, site="hewie")).data == {"asked by": "lake"}

        hub.stop()
        for n in range(1, 200):
            await hewie.relay.publish("ha.state.changed", {"n": n})
        assert await count(hewie.relay, "SITE_HEWIE") >= 200
        hub.start()
        await eventually(lambda: lake.relay.connected, timeout=20)
        await reaches(lake.relay, 200)
        got = await lake.relay.replay("ha.hewie.>", limit=1000)
        assert [e.data["n"] for e in got] == list(range(200))  # in order, once each
    finally:
        await hewie.stop()
        await lake.stop()


async def rogue(port: int, seed: str, *subjects: str, listen: tuple[str, ...] = (), wait: float = 0) -> bytes:
    """What the hub tells a machine that has a site's key, but speaks the link's own protocol and doesn't hold itself to the
    limits as NATS would."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        info = json.loads((await reader.readline()).split(b" ", 1)[1])
        signed = nkeys.from_seed(bytearray(seed.encode())).sign(info["nonce"].encode())
        who = {
            "nkey": link_key.public(seed),
            "sig": base64.urlsafe_b64encode(signed).rstrip(b"=").decode(),
            "name": NUID().next().decode(),
        }
        who |= {"version": "2.14.11", "headers": True, "remote_account": "$G", "compression": "off"}
        writer.write(b"CONNECT " + json.dumps(who).encode() + b"\r\nPING\r\n")
        said = await asyncio.wait_for(reader.readuntil(b"PONG\r\n"), 10)
        for subject in listen:
            writer.write(f"LS+ {subject}\r\n".encode())
        await asyncio.sleep(wait)
        # In one go, since the hub hangs up on a link that says what it may not
        writer.write(b"".join(f"LMSG {x} 0\r\n\r\n".encode() for x in subjects) + b"PING\r\n")
        with contextlib.suppress(ConnectionError):
            while more := await asyncio.wait_for(reader.read(65536), 10):
                said += more
                if b"PONG" in more:
                    break
        return said
    finally:
        writer.close()


async def test_a_houses_key_cannot_speak_as_the_lake_or_delete_what_the_hub_has(homes: Homes) -> None:
    seed = link_key.new()
    hub = homes.hub(HEWIE_LINK_KEY=link_key.public(seed))
    house = await nats.connect(hub.url, user="relay", password="p-RELAY")
    try:
        js = house.jetstream()
        await js.add_stream(name="RELAY_HA", subjects=["ha.lake.*.*"])
        await js.publish("ha.lake.door.opened", b"real")
        heard: list[str] = []

        async def on(m: Msg) -> None:
            heard.append(m.subject)

        for subject in ("ha.>", "relay.dlq.>", "control.>", "rpc.>", "_INBOX.x.>", "$MQTT.>", "$JS.S.>"):
            await house.subscribe(subject, cb=on)
        await house.flush()
        say = ["ha.lake.door.opened", "ha.northfield.door.opened", "relay.dlq.lake.x", "control.lake.command.sent", "_INBOX.x.y"]
        say += [
            "rpc.dispatch.lake.case.start",
            "rpc.dispatch.hewie.case.start",
            "$MQTT.msgs.a",
            "$JS.S.x",
            "$JS.S.northfield.S.x",
        ]
        say += ["$JS.API.STREAM.DELETE.RELAY_HA", "$JS.lake.API.STREAM.DELETE.RELAY_HA", "$JS.API.STREAM.PURGE.RELAY_HA"]
        say += ["$JS.ACK.RELAY_HA.x.1.1.1.1.0"]
        for subject in say:  # each on a link of its own, and then its own word, which shows that the one before it was read
            await rogue(homes.link, seed, subject, "ha.hewie.door.opened")
        await eventually(lambda: len(heard) >= len(say))
        assert heard == ["ha.hewie.door.opened"] * len(say)  # its own, and nothing else
        assert (await js.stream_info("RELAY_HA")).state.messages == 1
    finally:
        await house.close()


async def test_a_hub_that_copies_already_takes_the_new_subjects_without_copying_again(homes: Homes) -> None:
    """Its streams were made before a site's copies had subjects of their own: Relay is updated first, and the keys come later."""
    hub, leaf = homes.hub(HEWIE_LINK_KEY=link_key.public(link_key.new())), homes.northfield()
    lake = await Relay.from_config(cfg("lake", "hub", hub, **AS_RELAY)).connect()
    north = await Relay.from_config(cfg("northfield", "leaf", leaf)).connect()
    try:
        await apply(north.js, cfg("northfield", "leaf", leaf))
        now = plan(cfg("lake", "hub", hub))
        for p in now:
            before = [replace(s, external=s.external and replace(s.external, deliver=None)) for s in p.config.sources or []]
            await lake.js.add_stream(replace(p.config, sources=before or None))
        for n in range(20):
            await north.publish("ha.state.changed", {"n": n})
        await apply(lake.js, cfg("lake", "hub", hub))
        for n in range(20, 40):
            await north.publish("ha.state.changed", {"n": n})
        await reaches(lake, 40)
        await asyncio.sleep(2)
        assert sorted(e.data["n"] for e in await lake.replay("ha.>")) == list(range(40))
    finally:
        for r in (lake, north):
            await r.close()


async def test_a_houses_link_learns_nothing_of_what_the_hub_does_with_the_others(homes: Homes) -> None:
    seed = link_key.new()
    hub, leaf, field_ = homes.hub(HEWIE_LINK_KEY=link_key.public(seed)), homes.hewie(seed), homes.northfield()
    lake = await Relay.from_config(cfg("lake", "hub", hub, **AS_RELAY)).connect()
    hewie = await Relay.from_config(cfg("hewie", "leaf", leaf, **AS_RELAY)).connect()
    north = await Relay.from_config(cfg("northfield", "leaf", field_)).connect()
    try:
        await apply(hewie.js, cfg("hewie", "leaf", leaf))
        await apply(north.js, cfg("northfield", "leaf", field_))
        await apply(lake.js, cfg("lake", "hub", hub))
        for r in (lake, hewie, north):
            await r.publish("ha.state.changed", {})
        await reaches(lake, 3)
        await hewie.close()
        leaf.stop()
        told = (await rogue(homes.link, seed, wait=1)).decode()
        subjects = [x.split()[1] for x in told.splitlines() if x.startswith("LS+ ")]
        copies = [x for x in subjects if x.startswith("$JS.S")]
        assert copies and all(x.startswith("$JS.S.hewie.") for x in copies), copies
        assert not [x for x in subjects if "northfield" in x or "harbor" in x or "NORTHFIELD" in x], subjects
        own = ("$JS.", "$SYS.", "$LDS.", "_R_.", "relay.dlq.hewie.", "rpc.relay.lake.reach.read")
        assert not [x for x in subjects if not x.startswith(own) and x.split(".")[1] != "hewie"], subjects
    finally:
        for r in (lake, north):
            await r.close()


@pytest.mark.parametrize("links", [1, 2])
async def test_a_copied_key_reaches_nothing_of_its_own_house(homes: Homes, links: int) -> None:
    """The hub passes what one link in an account says on to the others in it, and the house's real link is one (#717)."""
    seed, second = link_key.new(), link_key.new()
    more = {"HEWIE_READINGS_KEY": link_key.public(second)} if links == 2 else {}
    hub, leaf = homes.hub(HEWIE_LINK_KEY=link_key.public(seed), **more), homes.hewie(seed, second if links == 2 else "")
    lake = await Relay.from_config(cfg("lake", "hub", hub, **AS_RELAY)).connect()
    hewie = await Relay.from_config(cfg("hewie", "leaf", leaf, **AS_RELAY)).connect()
    try:
        await apply(hewie.js, cfg("hewie", "leaf", leaf))
        await apply(lake.js, cfg("lake", "hub", hub))
        await hewie.publish("ha.state.changed", {"n": 0})
        await reaches(lake, 1)
        heard: list[str] = []

        async def on(m: Msg) -> None:
            heard.append(m.subject)

        async def answer(env: Envelope) -> dict[str, str]:
            heard.append("asked")
            return {}

        for subject in ("control.>", "ha.>", "_INBOX.x.>"):
            await hewie.nc.subscribe(subject, cb=on)
        await hewie.serve("work.copy.read", answer)
        await hewie.nc.flush()
        await asyncio.sleep(1)
        api = "$JS.hewie.API"
        v = lake.nc.connected_server_version
        # An older hub trusts the other end with what it says, so a made-up answer gets through. Nothing else here does (#858)
        answers = ["_INBOX.x.y"] if holds_links(f"{v.major}.{v.minor}.{v.patch}") else []
        for subject in (
            *answers,
            "control.hewie.command.sent",
            "rpc.work.hewie.copy.read",
            f"{api}.STREAM.PURGE.SITE_HEWIE",
            f"{api}.STREAM.DELETE.SITE_HEWIE",
            f"{api}.STREAM.MSG.GET.SITE_HEWIE",
            "$JS.API.STREAM.PURGE.SITE_HEWIE",
        ):
            await rogue(homes.link, seed, subject)
        assert await count(hewie, "SITE_HEWIE") == 1 and not heard

        # Listening, each on a link of its own, since the hub closes one that asks for too much
        ears = ("ha.hewie.state.changed", "*.hewie.*.*", "$JS.S.hewie.>", "$JS.hewie.API.STREAM.>", "_R_.>", ">")
        listening = [asyncio.create_task(rogue(homes.link, seed, listen=(x,), wait=2)) for x in ears]
        await asyncio.sleep(1)
        await hewie.publish("ha.state.changed", {"n": 1})
        for subject, told in zip(ears, await asyncio.gather(*listening), strict=True):
            assert not re.findall(rb"MSG \S+", told), subject  # a wildcard is taken, and nothing that it may not hear comes on it
        await reaches(lake, 2)
        assert heard == ["ha.hewie.state.changed"]  # the house's own
        assert await count(hewie, "SITE_HEWIE") == 2
    finally:
        for r in (lake, hewie):
            await r.close()


async def test_one_sites_key_is_replaced_without_touching_another(homes: Homes) -> None:
    old, new = link_key.new(), link_key.new()
    hub, leaf, field_ = homes.hub(HEWIE_LINK_KEY=link_key.public(old)), homes.hewie(old), homes.northfield()
    lake = await Relay.from_config(cfg("lake", "hub", hub, **AS_RELAY)).connect()
    hewie = await Relay.from_config(cfg("hewie", "leaf", leaf, **AS_RELAY)).connect()
    north = await Relay.from_config(cfg("northfield", "leaf", field_)).connect()
    try:
        await apply(hewie.js, cfg("hewie", "leaf", leaf))
        await apply(north.js, cfg("northfield", "leaf", field_))
        await apply(lake.js, cfg("lake", "hub", hub))
        await hewie.publish("ha.state.changed", {"n": 1})
        await north.publish("ha.state.changed", {"n": 1})
        await reaches(lake, 2)

        hub.stop()
        homes.monkeypatch.setenv("HEWIE_LINK_KEY", link_key.public(new))
        hub.start()  # hewie's old key opens nothing now
        await hewie.publish("ha.state.changed", {"n": 2})
        await north.publish("ha.state.changed", {"n": 2})
        await eventually(lambda: lake.connected, timeout=20)
        await reaches(lake, 3)
        await asyncio.sleep(3)
        assert sorted(e.source.site for e in await lake.replay("ha.>")) == ["hewie", "northfield", "northfield"]

        leaf.stop()
        homes.monkeypatch.setenv("HUB_LINK_SEED", new)
        leaf.start()
        await reaches(lake, 4)  # and what it kept meanwhile arrives
    finally:
        for r in (lake, hewie, north):
            await r.close()


# -- what NATS doesn't check -------------------------------------------------------------------------------------------
def message(subject: str, site: str, stream: str = "") -> Msg:
    env = Envelope(source=Source(service="x", site=site), kind="ha.door.opened", data={})
    copied = {"Nats-Stream-Source": f"{stream} 7 ha.> > x"} if stream else None
    return Msg(_client=None, subject=subject, data=env.encode(), headers=copied)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("subject", "site", "stream", "taken"),
    [
        ("ha.hewie.door.opened", "hewie", "", True),
        ("ha.hewie.door.opened", "hewie", "SITE_HEWIE:C1S4cS0v", True),
        ("ha.lake.door.opened", "lake", "SITE_LAKE", True),
        ("ha.lake.door.opened", "lake", "RELAY_HA:C1S4cS0v", True),  # a leaf's copy of what the hub has
        ("ha.hewie.door.opened", "lake", "", False),
        ("ha.lake.door.opened", "lake", "SITE_HEWIE:C1S4cS0v", False),
        ("ha.lake.door.opened", "hewie", "SITE_HEWIE:C1S4cS0v", False),
        ("rpc.ha.lake.door.opened", "hewie", "", True),  # a request names the site it is for
    ],
)
def test_a_message_is_taken_only_from_the_site_it_names(subject: str, site: str, stream: str, taken: bool) -> None:
    assert (_decode(message(subject, site, stream)) is not None) is taken


async def test_what_another_site_says_in_a_houses_name_is_set_aside(nats_server: Server) -> None:
    c = Config.model_validate({"site": "lake", "nats": {"servers": [nats_server.url]}, "store": "memory",
                               "topology": {"role": "standalone", "sites": ["lake"], "domains": {"ha": {}}}})  # fmt: skip
    relay = await Relay.from_config(c).connect()
    try:
        await apply(relay.js, c)
        got: list[str] = []

        async def on(env: Envelope) -> None:
            got.append(env.source.site)

        await relay.consume("ha.*.door.opened", "alarms", on, stream="SITE_LAKE", deliver="all")
        await relay.js.publish("ha.lake.door.opened", message("", "hewie").data)
        await relay.publish("ha.door.opened", {})
        await eventually(lambda: got == ["lake"])
        [aside] = [m async for m in _all(relay, "DLQ_LAKE")]
        assert "not from the site it names" in aside.headers["Relay-Dlq-Reason"]
    finally:
        await relay.close()


async def _all(relay: Relay, stream: str) -> AsyncIterator[Any]:
    state = (await relay.js.stream_info(stream)).state
    for n in range(state.first_seq, state.last_seq + 1):
        yield await relay.js.get_msg(stream, seq=n)


async def test_an_answer_goes_to_an_inbox_and_nowhere_else(nats_server: Server) -> None:
    relay = await Relay("relay", "lake", servers=nats_server.url).connect()
    try:
        asked, out = [], []

        async def answer(env: Envelope) -> dict[str, str]:
            asked.append(env.source.site)
            return {}

        async def on(m: Msg) -> None:
            out.append(m.subject)

        await relay.serve("relay.reach.read", answer)
        await relay.nc.subscribe("ha.>", cb=on)
        env = Envelope(source=Source(service="relay", site="hewie"), kind="relay.reach.read", data={})
        subject = Kind.parse("relay.reach.read").subject("lake").rpc
        await relay.nc.publish(subject, env.encode(), reply="ha.lake.door.opened")
        await relay.nc.publish(subject, b"no envelope", reply="ha.lake.door.opened")
        assert (await relay.request("relay.reach.read")).data == {}
        assert asked == ["lake"] and not out
    finally:
        await relay.close()


# -- the files -----------------------------------------------------------------------------------------------------
def lines(name: str) -> list[str]:
    text = re.sub(r"\s*#.*", "", (DEPLOY / "nats" / name).read_text())
    text = re.sub(r"\s*authorization \{[^}]*\}", "", text)  # hub.conf's one password
    text = re.sub(r"\n  HEWIE(?:_READINGS)? \{.*?\n  \}", "", text, flags=re.S)  # the other house's, and what HOME shares
    text = re.sub(r"\n    (?:ex|im)ports: \[.*?\n    \]", "", text, flags=re.S)
    text = re.sub(r"\s*\{ nkey: .*?\} \}|\s*\{ nkey: .*?\n        \} \}", "", text, flags=re.S)  # each link's user
    text = re.sub(r"\n    \{[^{}]*HUB_READINGS_SEED[^{}]*\}", "", text)  # the second link
    text = re.sub(r"\n\s*nkey: \S+", "", text)
    return [x.strip() for x in text.splitlines() if x.strip()]


@pytest.mark.parametrize("house", ["hub", "leaf"])
def test_the_two_files_of_a_house_differ_only_in_the_link(house: str) -> None:
    assert lines(f"{house}.conf") == lines(f"{house}.sitekeys.conf")


def test_a_house_without_the_new_lines_runs_as_before() -> None:
    """An update for something else must not give a house a file that its env file has no key for."""
    for house, var in (("hub", "HUB_CONF"), ("leaf", "LEAF_CONF")):
        text = (DEPLOY / f"docker-compose.{house}.yml").read_text()
        assert f"./nats/${{{var}:-{house}.conf}}:" in text and "nats:${NATS_TAG:-2.12-alpine}" in text
        said = dict(x.split("=", 1) for x in (DEPLOY / f"{house}.env.example").read_text().splitlines() if re.match(r"\w+=", x))
        assert said[var] == f"{house}.twolinks.conf" and holds_links(said["NATS_TAG"].partition("-")[0])


def test_a_key_is_made_kept_and_never_shown(tmp_path: Path) -> None:
    file = tmp_path / "leaf.env"
    file.write_text("A=1\nHUB_LINK_SEED=\nB=2")
    file.chmod(0o600)

    def run(*more: str) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, str(DEPLOY / "nats" / "link_key.py"), str(file), *more]
        return subprocess.run(cmd, capture_output=True, text=True)

    made = run()
    [first] = re.findall(r"^HUB_LINK_SEED=(SU\w+)$", file.read_text(), re.M)
    assert made.returncode == 0 and made.stdout.strip() == link_key.public(first) and re.match(r"U\w{55}$", made.stdout)
    assert file.read_text() == f"A=1\nHUB_LINK_SEED={first}\nB=2\n" and file.stat().st_mode & 0o777 == 0o600
    again = run()
    assert again.returncode == 1 and first in file.read_text()
    assert run("--show").stdout == made.stdout
    other = run("--replace")
    assert other.returncode == 0 and other.stdout != made.stdout and first not in file.read_text()
    assert file.read_text().count("HUB_LINK_SEED=") == 1
    said = "".join(r.stdout + r.stderr for r in (made, again, other))
    [second] = re.findall(r"^HUB_LINK_SEED=(SU\w+)$", file.read_text(), re.M)
    assert first not in said and second not in said and not re.search(r"\bSU[A-Z2-7]{56}\b", said)  # a public key may have SU


@pytest.mark.parametrize(
    ("version", "holds"),
    [
        ("2.12.15", False),
        ("2.14.9", False),
        ("2.14.10", True),
        ("2.14.11-RC.1", True),
        ("2.15.2", False),
        ("2.15.3", True),
        ("3.0.0", True),
    ],
)
def test_which_nats_holds_a_link_to_its_limits(version: str, holds: bool) -> None:
    assert holds_links(version) is holds


def test_ci_runs_on_a_nats_that_holds_a_link_to_its_limits() -> None:
    """Else no run would try all that a copied key can say (#858)."""
    said = re.search(r"NATS_VERSION: v(\S+)", (ROOT / ".github" / "workflows" / "ci.yml").read_text())
    assert said and holds_links(said[1])
