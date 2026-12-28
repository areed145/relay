"""The synthetic sites beside the homes, as deploy/sims sets them up (#464)."""

from __future__ import annotations

import asyncio
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import nats
import pytest
import yaml
from conftest import KINDS, NATS_BIN, Server, eventually, free_port, write_conf

from relay.config import Config, expand_env, load_config, parse_size
from relay.service import RelayService
from relay.space import MARGIN, STORE_SHARE
from relay.topology import apply, plan

ROOT = Path(__file__).resolve().parent.parent
SIMS = ROOT / "deploy" / "sims"
sys.path.insert(0, str(SIMS))
import add  # noqa: E402
import keys  # noqa: E402

SITES = {"northfield": "northfield", "harbor": "airport"}  # each site's folder under sim/


def read(path: Path) -> Any:
    return yaml.safe_load(path.read_text())


# -- what the hub gains -------------------------------------------------------------------------------------------------
def test_the_hub_only_gains_and_a_second_time_nothing() -> None:
    have = read(ROOT / "deploy" / "relay.hub.yaml")
    more = read(SIMS / "lake" / "relay.yaml")
    new = add.added(have, more)
    assert new["topology"]["sites"] == ["lake", "hewie", "northfield", "harbor"]
    pager = next(b for b in new["bridges"] if b["name"] == "pager")
    assert {"adam", "nia", "mia"} <= set(pager["people"]) and {"homeassistant", "field", "air"} <= set(pager["channels"])
    assert add.added(new, more) == new
    # NATS sets each limit aside, so with the new one they still have to fit
    top = Config.model_validate(expand_env(new)).topology
    aside = [d.max_bytes or 0 for d in (*top.domains.values(), top.site_buffer, top.dead_letters)]
    assert sum(aside) < 0.9 * parse_size(new["space"]["max_store"])


def test_a_photo_that_the_hub_has_for_its_homes_stays_on_them() -> None:
    more = read(SIMS / "lake" / "conn.yaml")
    [photo] = more["map"]["backgrounds"]
    new = add.added({"map": {"backgrounds": [photo | {"projects": ["home"]}]}}, more)
    assert new["map"]["backgrounds"] == [photo | {"projects": ["home", "field", "airfield"]}]
    assert add.added(new, more) == new
    with pytest.raises(add.Clash, match="another Satellite"):
        add.added({"map": {"backgrounds": [photo | {"url": "https://else/{z}/{x}/{y}"}]}}, more)


@pytest.mark.parametrize(
    ("have", "says"),
    [
        ({"bridges": [{"name": "pager", "people": {"mia": {"homeassistant": "mias_real_phone"}}}]}, "people.mia"),
        ({"topology": {"domains": {"scada": {"max_age": "9d"}}}}, "scada.max_age"),
    ],
)
def test_a_name_the_hub_has_for_something_real_is_refused(have: dict[str, Any], says: str) -> None:
    with pytest.raises(add.Clash, match=says):
        add.added(have, read(SIMS / "lake" / "relay.yaml"))
    with pytest.raises(add.Clash, match="http.callers has another nia"):
        add.added({"http": {"callers": [{"name": "nia", "token": "hers"}]}}, read(SIMS / "lake" / "conn.yaml"))


def test_nothing_is_written_when_one_file_clashes(tmp_path: Path) -> None:
    good, bad = tmp_path / "conn.yaml", tmp_path / "helm.yaml"
    good.write_text("site: lake\n")
    bad.write_text("http: {callers: [{name: nia, token: hers}]}\n")
    cmd = [sys.executable, str(SIMS / "add.py"), "--to", str(tmp_path / "out"), f"conn={good}", f"helm={bad}"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 1 and "Nothing was written" in r.stderr and not (tmp_path / "out").exists()


def test_each_compose_file_names_only_what_runs_together_and_reaches_what_its_settings_name() -> None:
    adds = {f: read(SIMS / "lake" / f"compose.{f}.yaml")["services"] for f in ("relay", "pieces")}
    hub = read(ROOT / "deploy" / "docker-compose.hub.yml")["services"]
    assert set(adds["relay"]) == {"nats", "relay"} <= set(hub)  # Compose refuses an addition to a service that isn't there
    assert set(adds["pieces"]) == {"sigint", "helm", "dispatch", "conn"}
    for name, service in (adds["relay"] | adds["pieces"]).items():
        mine = SIMS / "lake" / f"{name}.yaml"
        if name != "relay" and mine.exists() and "host.docker.internal" in mine.read_text():
            assert service["extra_hosts"] == ["host.docker.internal:host-gateway"], name
        if name in ("nats", "relay"):  # the new file takes the place of the hub's own
            theirs = {v.split(":")[1] for v in hub[name]["volumes"]}
            assert {v.split(":")[1] for v in service["volumes"]} <= theirs


# -- the crews and the keys ---------------------------------------------------------------------------------------------
def test_every_one_of_the_crews_can_come_in_and_be_reached() -> None:
    crews = {who: site for site, folder in SITES.items() for who in read(ROOT / "sim" / folder / "crew.yaml")["people"]}
    phones = {w: p["phone"] for f in SITES.values() for w, p in read(ROOT / "sim" / f / "crew.yaml")["people"].items()}
    [pager] = read(SIMS / "lake" / "relay.yaml")["bridges"]
    way = {"northfield": "field", "harbor": "air"}
    assert pager["people"] == {w: [{way[site]: phones[w]}] for w, site in crews.items()}
    token = {who: f"${{CREW_{who.upper()}}}" for who in crews}
    conn, helm = (read(SIMS / "lake" / f"{p}.yaml")["http"]["callers"] for p in ("conn", "helm"))
    assert {c["name"]: c["token"] for c in conn} == token
    assert {c["name"]: c["token"] for c in helm if ":" not in c["name"]} == token
    for folder in SITES.values():
        assert read(ROOT / "sim" / folder / "simulator.yaml")["people"].items() <= token.items()


def test_every_key_a_file_asks_for_is_made_and_the_simulators_get_none_that_changes_anything_real() -> None:
    sims, lake = keys.files("192.0.2.10", "192.0.2.20", "lake", "home", 200, "1")
    asked = {v for f in (SIMS / "lake").glob("*.yaml") for v in re.findall(r"\$\{(\w+)\}", f.read_text())}
    asked |= set(re.findall(r"password: \$(\w+)", add.link((ROOT / "deploy" / "nats" / "hub.conf").read_text())))
    of_the_hub = {n for n in asked if n.endswith("_NATS_PASSWORD") and n != "SIMS_NATS_PASSWORD"}
    assert asked - of_the_hub - {"LAKE_CONFIGS", "RELAY_REPO"} <= set(lake)
    assert "SIMS_INFLUX_TOKEN" in lake and lake["SIMS_INFLUX_TOKEN"] == sims["HISTORIAN_TOKEN"]
    for folder in SITES.values():
        for file in ("simulator.yaml", "config/relay-leaf.yaml"):
            got = set(re.findall(r"\$\{(\w+)", (ROOT / "sim" / folder / file).read_text()))
            assert got <= {*sims, "STATE", "KINDS"}  # compose.yaml sets those two
    # what the simulators' machine may do at Dispatch and Helm is read
    for piece, name in (("dispatch", "SIMS_DISPATCH_TOKEN"), ("helm", "SIMS_HELM_TOKEN")):
        [may] = [c["may"] for c in read(SIMS / "lake" / f"{piece}.yaml")["http"]["callers"] if c["token"] == f"${{{name}}}"]
        assert may == [] and lake[name] in sims.values()
    assert not {lake[n] for n in keys.ONBOARD} & set(sims.values())


def small_relay(folder: str, monkeypatch: pytest.MonkeyPatch) -> Config:
    """The config of a site's own Relay on the simulators' machine, with the keys filled in."""
    sims, _ = keys.files("192.0.2.10", "192.0.2.20", "lake", "home", 200, "1")
    for k, v in (sims | {"STATE": "/tmp", "KINDS": str(KINDS)}).items():
        monkeypatch.setenv(k, v)
    return load_config(ROOT / "sim" / folder / "config" / "relay-leaf.yaml")


@pytest.mark.parametrize("folder", SITES.values())
def test_a_sites_relay_starts_with_what_the_keys_say(folder: str, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = small_relay(folder, monkeypatch)
    assert (cfg.deployment, cfg.topology.hub_site, cfg.http.host) == ("home", "lake", "127.0.0.1")
    assert "lake" in cfg.topology.sites


@pytest.mark.parametrize("site", SITES)
async def test_a_sites_streams_fit_the_nats_it_is_given(site: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if NATS_BIN is None:
        pytest.skip("nats-server not on PATH (set NATS_SERVER)")
    cfg = small_relay(SITES[site], monkeypatch)
    conf = (SIMS / "nats-leaf.conf").read_text()
    port = free_port()
    for k, v in {"NATS_SITE": site, "NATS_PORT": str(port), "HUB_LEAF_URL": f"nats-leaf://127.0.0.1:{free_port()}"}.items():
        monkeypatch.setenv(k, v)
    (tmp_path / "leaf.conf").write_text(conf.replace("/data/jetstream", str(tmp_path / "js")))
    server = Server(site, tmp_path / "leaf.conf", port).start()
    nc = await nats.connect(server.url)
    try:
        await apply(nc.jetstream(), cfg)  # NATS sets each limit aside, and refuses a stream that doesn't fit
    finally:
        await nc.close()
        server.stop()
    # Relay is told what NATS has, so that it says it in words, and there is room left for what has no limit
    [store] = re.findall(r"max_file_store: (\S+)", conf)
    assert cfg.space.max_store == parse_size(store)
    aside = sum(max(p.config.max_bytes or 0, 0) for p in plan(cfg))
    assert aside < STORE_SHARE * (1 - MARGIN) * parse_size(store)


# -- the simulators' link -----------------------------------------------------------------------------------------------
@pytest.fixture
def hub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Server, Server]]:
    """The hub on deploy/nats/hub.conf, as add.py writes it, and northfield's NATS linked in as the user sims."""
    if NATS_BIN is None:
        pytest.skip("nats-server not on PATH (set NATS_SERVER)")
    for who in ("RELAY", "LAKE", "LEAF", "SYS", "SIMS"):
        monkeypatch.setenv(f"{who}_NATS_PASSWORD", f"p-{who}")
    port, link, mqtt, leaf_port = (free_port() for _ in range(4))
    conf = add.link((ROOT / "deploy" / "nats" / "hub.conf").read_text())
    for was, now in (("0.0.0.0:4222", port), ("0.0.0.0:7422", link), ("0.0.0.0:1883", mqtt), ("127.0.0.1:8222", free_port())):
        assert was in conf
        conf = conf.replace(was, f"127.0.0.1:{now}")
    (tmp_path / "hub.conf").write_text(conf.replace("/data/jetstream", str(tmp_path / "hub")))
    one = Server("hub", tmp_path / "hub.conf", port).start()
    remote = f'leafnodes {{ remotes: [{{ url: "nats-leaf://sims:p-SIMS@127.0.0.1:{link}" }}] }}'
    two = Server("leaf", write_conf(tmp_path, "leaf", leaf_port, "northfield", remote), leaf_port).start()
    yield one, two
    two.stop()
    one.stop()


def node(site: str, role: str, server: Server, **more: Any) -> RelayService:
    sites = ["lake", "hewie", "northfield", "harbor"]
    return RelayService(
        Config.model_validate(
            {
                "site": site,
                "nats": {"servers": [server.url]} | more.pop("nats", {}),
                "store": "memory",
                "registry": {"mode": "open"},
                "liveness": {"interval": "1s"},
                "topology": {"role": role, "sites": sites, "domains": {"scada": {}}} | more,
            }
        )
    )


async def test_the_simulators_link_brings_everything_the_field_says(hub: tuple[Server, Server]) -> None:
    lake = node("lake", "hub", hub[0], nats={"user": "relay", "password": "p-RELAY"})
    field = node("northfield", "leaf", hub[1], hub_site="lake")
    await lake.start(guard=False)
    try:
        await field.start(guard=False)
        nc = await nats.connect(hub[1].url)
        for i in range(8000):  # more than the hub takes in before it says that it kept up
            await nc.publish("scada.northfield.tag.changed", b"x" * 900)
            if i % 500 == 0:
                await nc.flush()
        await nc.close()

        async def came() -> bool:
            return bool((await lake.relay.js.stream_info("RELAY_SCADA")).state.messages == 8000)

        async def online() -> bool:
            return {s["site"]: s["status"] for s in await lake.sites()}["northfield"] == "online"

        await eventually(came, timeout=20)
        await eventually(online)
    finally:
        await field.stop()
        await lake.stop()


async def test_the_simulators_key_hears_and_forges_nothing_of_a_house(hub: tuple[Server, Server]) -> None:
    refused: list[str] = []

    async def no(e: Exception) -> None:
        refused.append(str(e).lower())

    house = await nats.connect(hub[0].url, user="relay", password="p-RELAY")
    sims = await nats.connect(hub[0].url, user="sims", password="p-SIMS", error_cb=no)
    try:
        js = house.jetstream()
        await js.add_stream(name="RELAY_HA", subjects=["ha.*.*.*"])
        await js.publish("ha.lake.door.opened", b"real")
        hear = ["_INBOX.>", "$JS.ACK.>", "$JS.API.>", "$JS.S.>", "$JS.FC.>", "ha.>", "ha.lake.*.*", "relay.dlq.>", ">"]
        say = ["_INBOX.x.y", "$JS.ACK.RELAY_HA.pager.1.1.1.1.0", "$JS.FC.RELAY_HA.pager.x", "ha.lake.door.opened"]
        say += ["$JS.API.STREAM.DELETE.RELAY_HA", "$JS.lake.API.STREAM.PURGE.RELAY_HA", "relay.dlq.lake.x", "rpc.lake.a.b.c"]
        heard: list[str] = []

        async def on(m: Any) -> None:
            heard.append(m.subject)

        for s in hear:
            await sims.subscribe(s, cb=on)
        for s in say:
            await sims.publish(s, b"{}")
        await sims.flush()
        await js.stream_info("RELAY_HA")  # its answer comes to an inbox
        got = await js.pull_subscribe("ha.>", durable="pager")
        [m] = await got.fetch(1, timeout=5)
        await m.ack_sync()
        await asyncio.sleep(0.5)
        assert heard == []
        for s in (*hear, *say):  # NATS names the hub's own API without its domain
            assert any(f'"{s.lower().replace("$js.lake.", "$js.")}"' in r for r in refused), s
        assert (await js.stream_info("RELAY_HA")).state.messages == 1
    finally:
        await sims.close()
        await house.close()
