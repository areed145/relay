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
sys.path[:0] = [str(SIMS), str(ROOT / "sim" / "northfield"), str(ROOT / "sim" / "kit")]
import add  # noqa: E402
import grow  # noqa: E402
import keys  # noqa: E402

SITES = {"northfield": "northfield", "harbor": "airport", "ocant": "ocant"}  # each site's folder under sim/


def read(path: Path) -> Any:
    return yaml.safe_load(path.read_text())


# -- what the hub gains -------------------------------------------------------------------------------------------------
def test_the_hub_only_gains_and_a_second_time_nothing() -> None:
    have = read(ROOT / "deploy" / "relay.hub.yaml")
    more = read(SIMS / "lake" / "relay.yaml")
    new = add.added(have, more)
    assert new["topology"]["sites"] == ["lake", "hewie", "northfield", "harbor", "ocant"]
    pager = next(b for b in new["bridges"] if b["name"] == "pager")
    assert {"adam", "nia", "mia"} <= set(pager["people"]) and {"homeassistant", "field", "air"} <= set(pager["channels"])
    assert add.added(new, more) == new
    # NATS sets each limit aside, so with the new one they still have to fit
    top = Config.model_validate(expand_env(new)).topology
    aside = [d.max_bytes or 0 for d in (*top.domains.values(), top.site_buffer, top.dead_letters)]
    assert sum(aside) < 0.9 * parse_size(new["space"]["max_store"])


def test_a_photo_that_the_hub_has_for_its_homes_stays_on_them() -> None:
    more = read(SIMS / "lake" / "conn.yaml")
    photo, streets = more["map"]["backgrounds"]
    new = add.added({"map": {"backgrounds": [photo | {"projects": ["home"]}]}}, more)
    assert new["map"]["backgrounds"] == [photo | {"projects": ["home", "field", "airfield"]}, streets]
    spaces = {read(ROOT / "sim" / s / "site.yaml")["lattice"]["namespace"] for s in ("northfield", "airport", "ocant")}
    assert set(photo["projects"]) | set(streets["projects"]) == spaces, "a made-up site's map has nothing under it"
    assert add.added(new, more) == new
    with pytest.raises(add.Clash, match="another Satellite"):
        add.added({"map": {"backgrounds": [photo | {"url": "https://else/{z}/{x}/{y}"}]}}, more)


def test_the_hub_shows_the_made_up_cameras_beside_its_own() -> None:
    more = read(SIMS / "lake" / "conn.yaml")
    stands = [read(ROOT / "sim" / s / "config" / "conn.yaml")["cameras"] for s in ("northfield", "airport", "ocant")]
    own = {"name": "Driveway", "entity": "ha_entity=lake/camera.driveway", "namespace": "home", "still": "http://ha/a.jpg"}
    assert add.added({"cameras": [own]}, more)["cameras"] == [own, *more["cameras"]]
    assert {c["namespace"] for c in more["cameras"]} == {"airfield", "field", "offshore"}, "no camera of a home is listed here"
    here = [{k: str(v).replace("${SIMS_URL}", "http://127.0.0.1") for k, v in c.items()} for c in more["cameras"]]
    assert all({k: str(v) for k, v in c.items()} in here for s in stands for c in s), "each site's own, as its own Conn has them"
    assert all(c["page"] is True for c in more["cameras"]), "nobody's home is in the picture, so it needs no case to be looked at"


def test_the_hub_lists_every_camera_of_the_field_at_the_size_it_is_drawn_there() -> None:
    drawn = {r["element"] for r in grow.register(keys.WELLS).things if r["kind"] == "camera"}
    listed = [c["entity"].rpartition("/")[2] for c in read(SIMS / "lake" / "conn.yaml")["cameras"] if c["namespace"] == "field"]
    assert len(listed) == len(set(listed)) and set(listed) == drawn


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
            theirs = {re.sub(r"\$\{.*?\}", "", v).split(":")[1] for v in hub[name]["volumes"]}
            assert {v.split(":")[1] for v in service["volumes"]} <= theirs


# -- the crews and the keys ---------------------------------------------------------------------------------------------
def test_every_one_of_the_crews_can_come_in_and_be_reached() -> None:
    crews = {who: site for site, folder in SITES.items() for who in read(ROOT / "sim" / folder / "crew.yaml")["people"]}
    phones = {w: p["phone"] for f in SITES.values() for w, p in read(ROOT / "sim" / f / "crew.yaml")["people"].items()}
    [pager] = read(SIMS / "lake" / "relay.yaml")["bridges"]
    way = {"northfield": "field", "harbor": "air", "ocant": "sea"}
    assert pager["people"] == {w: [{way[site]: phones[w]}] for w, site in crews.items()}
    token = {who: f"${{CREW_{who.upper()}}}" for who in crews}
    for piece in ("conn", "helm", "dispatch"):  # each of the three asks who it is, and keeps them to their own site
        callers = [c for c in read(SIMS / "lake" / f"{piece}.yaml")["http"]["callers"] if ":" not in c["name"]]
        assert {c["name"]: (c["token"], c["exercises"]) for c in callers} == {w: (token[w], [crews[w]]) for w in crews}, piece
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
    assert not {lake[n] for n in (*keys.ONBOARD, *keys.HUB)} & set(sims.values())
    clients = read(SIMS / "lake" / "lattice.yaml")["auth"]["clients"]
    assert clients["simulators"]["access"] == "read" and sims["LATTICE_TOKEN"] == lake["SIMS_LATTICE_TOKEN"]
    assert {ns for c in clients.values() for ns in c["namespaces"]} == {"field", "airfield", "offshore"}
    theirs = {"auth": {"protect_reads": False, "clients": {"other": {"token_env": "OTHER", "namespaces": ["home"]}}}}
    new = add.added(theirs, read(SIMS / "lake" / "lattice.yaml"))["auth"]
    assert new["protect_reads"] is False and set(new["clients"]) == {"other", *clients}  # who reads stays the hub's to say


def test_whoever_the_simulators_add_is_for_their_sites_only() -> None:
    for piece in ("dispatch", "helm", "sigint"):
        more = read(SIMS / "lake" / f"{piece}.yaml")
        callers = {c["name"]: c for c in (more.get("http") or more)["callers"]}
        assert (callers["service:onboard"]["may"], callers["service:onboard"]["exercises"]) == (["setup"], list(SITES)), piece
        for name in callers.keys() - {"service:dispatch"}:  # a piece of the hub's own, which only reads
            assert callers[name]["exercises"] and set(callers[name]["exercises"]) <= set(SITES), name
    assert callers["service:dispatch"]["may"] == []


def test_each_piece_gets_the_keys_its_settings_name_and_no_other() -> None:
    _, lake = keys.files("192.0.2.10", "192.0.2.20", "lake", "home", 200, "1")
    env = keys.apart(lake)
    services = {k: v for f in ("relay", "pieces") for k, v in read(SIMS / "lake" / f"compose.{f}.yaml")["services"].items()}
    for name, service in services.items():
        assert service["env_file"] == [f"${{RELAY_REPO}}/deploy/sims/lake/{name}.env"]
    crews = {k for k in lake if k.startswith("CREW_")}
    assert {p: set(v) - crews for p, v in env.items()} == {
        "nats": {"SIMS_NATS_PASSWORD"},
        "relay": {"SIMS_URL"},
        "sigint": {"SIMS_URL", "SIMS_INFLUX_TOKEN", "ONBOARD_SIGINT_TOKEN", "DISPATCH_SIGINT_TOKEN"},
        "helm": {"SIMS_URL", "SIM_TOKEN", "ONBOARD_HELM_TOKEN", "SIMS_HELM_TOKEN", "SIMS_LATTICE_TOKEN"},
        "dispatch": {"ONBOARD_DISPATCH_TOKEN", "SIMS_DISPATCH_TOKEN", "DISPATCH_SIGINT_TOKEN", "DISPATCH_BADGE_TOKEN"},
        "badge": {"BADGE_TOKEN", "ONBOARD_BADGE_TOKEN", "DISPATCH_BADGE_TOKEN"},
        "conn": {"SIMS_URL", "SIMS_PRACTICE_TOKEN"},
        "lattice": {"ONBOARD_LATTICE_TOKEN", "SIMS_LATTICE_TOKEN"},
        "onboard": set(keys.ONBOARD),
    }
    assert {p for p, v in env.items() if crews <= set(v)} == {"helm", "dispatch", "conn"}
    assert not any(crews & set(v) for p, v in env.items() if p not in ("helm", "dispatch", "conn"))


def held(lake: Path) -> dict[str, dict[str, str]]:
    files = [f for f in lake.glob("*.env") if f.stem != "sims"]
    return {f.stem: dict(x.split("=", 1) for x in f.read_text().splitlines()) for f in files}


def test_a_hub_from_before_keeps_its_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lake = tmp_path / "lake"
    lake.mkdir()
    for f in (SIMS / "lake").glob("*.yaml"):
        (lake / f.name).write_text(f.read_text())
    monkeypatch.setattr(keys, "HERE", tmp_path)
    monkeypatch.setattr(sys, "argv", ["keys.py", "--split"])
    assert keys.main() == 1  # nothing to split
    _, had = keys.files("192.0.2.10", "192.0.2.20", "lake", "home", 200, "1")
    new = {"ONBOARD_SIGINT_TOKEN", "ONBOARD_LATTICE_TOKEN", "SIMS_LATTICE_TOKEN", *keys.HUB, "ONBOARD_BADGE_TOKEN", keys.PRACTICE}
    (lake / "sims.env").write_text("# ours\n" + "".join(f"{k}={v}\n" for k, v in had.items() if k not in new))
    before = (lake / "sims.env").read_text()
    capsys.readouterr()
    assert keys.main() == 0
    out = capsys.readouterr().out
    got = held(lake)
    assert {k: v for d in got.values() for k, v in d.items() if k not in new} == {k: v for k, v in had.items() if k not in new}
    assert got["sigint"]["DISPATCH_SIGINT_TOKEN"] == got["dispatch"]["DISPATCH_SIGINT_TOKEN"]
    assert not [v for d in got.values() for k, v in d.items() if v in out and k != "SIMS_URL"], "a key was shown"
    assert all(f.stat().st_mode & 0o77 == 0 for f in lake.glob("*.env") if f.stem != "sims")
    assert (lake / "sims.env").read_text() == before
    assert keys.main() == 1  # a second time it replaces nothing
    assert held(lake) == got


def test_a_hub_with_the_others_gains_badges_keys_and_loses_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lake = tmp_path / "lake"
    lake.mkdir()
    for f in (SIMS / "lake").glob("*.yaml"):
        (lake / f.name).write_text(f.read_text())
    monkeypatch.setattr(keys, "HERE", tmp_path)
    monkeypatch.setattr(sys, "argv", ["keys.py", "--more"])
    assert keys.main() == 1 and not list(lake.glob("*.env"))  # a hub without any asks for them all
    _, had = keys.files("192.0.2.10", "192.0.2.20", "lake", "home", 200, "1")
    new = {"BADGE_TOKEN", "ONBOARD_BADGE_TOKEN", "DISPATCH_BADGE_TOKEN"}
    for piece, values in keys.apart(had).items():
        if piece != "badge":
            (lake / f"{piece}.env").write_text("# ours\n" + "\n".join(f"{k}={v}" for k, v in values.items() if k not in new))
    capsys.readouterr()
    assert keys.main() == 0
    out, got = capsys.readouterr().out, {f.stem: keys.read(f) for f in lake.glob("*.env")}
    assert {p: set(v) for p, v in got.items()} == {p: set(v) for p, v in keys.apart(had).items()}
    assert all(v == had[k] for d in got.values() for k, v in d.items() if k not in new)
    assert got["badge"]["DISPATCH_BADGE_TOKEN"] == got["dispatch"]["DISPATCH_BADGE_TOKEN"]
    assert got["badge"]["ONBOARD_BADGE_TOKEN"] == got["onboard"]["ONBOARD_BADGE_TOKEN"]
    assert len(set(got["badge"].values())) == 3 and not [v for v in got["badge"].values() if v in out], "a key was shown"
    assert (lake / "badge.env").stat().st_mode & 0o77 == 0
    assert keys.main() == 0 and {f.stem: keys.read(f) for f in lake.glob("*.env")} == got


def test_a_new_crews_keys_are_for_both_machines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lake = tmp_path / "lake"
    lake.mkdir()
    for f in (SIMS / "lake").glob("*.yaml"):
        (lake / f.name).write_text(f.read_text())
    monkeypatch.setattr(keys, "HERE", tmp_path)
    monkeypatch.setattr(sys, "argv", ["keys.py", "--more"])
    _, had = keys.files("192.0.2.10", "192.0.2.20", "lake", "home", 200, "1")
    new = {f"CREW_{who.upper()}" for who in read(ROOT / "sim" / "ocant" / "crew.yaml")["people"]}
    for piece, values in keys.apart(had).items():
        (lake / f"{piece}.env").write_text("".join(f"{k}={v}\n" for k, v in values.items() if k not in new))
    assert keys.main() == 0
    out, theirs = capsys.readouterr().out, keys.read(tmp_path / "sims.more.env")
    assert set(theirs) == new and "sims.more.env" in out and not [v for v in theirs.values() if v in out], "a key was shown"
    for piece in ("conn", "helm", "dispatch"):
        got = keys.read(lake / f"{piece}.env")
        assert theirs.items() <= got.items() and all(got[k] == had[k] for k in got.keys() - new)
    assert (tmp_path / "sims.more.env").stat().st_mode & 0o77 == 0


def test_a_practice_can_be_asked_for_at_the_made_up_sites_with_a_key_that_both_machines_get(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """areed145/relay#745: Conn asks at each simulator's door, with a key that no piece and no crew has."""
    practice = read(SIMS / "lake" / "conn.yaml")["practice"]
    doors = {site: read(ROOT / "sim" / folder / "simulator.yaml")["ports"]["door"] for site, folder in SITES.items()}
    token = f"${{{keys.PRACTICE}}}"
    assert practice == {site: {"url": f"${{SIMS_URL}}:{door}", "token": token} for site, door in doors.items()}
    sims, had = keys.files("192.0.2.10", "192.0.2.20", "lake", "home", 200, "1")
    assert sims[keys.PRACTICE] == had[keys.PRACTICE] != had["SIM_TOKEN"]
    assert [p for p, v in keys.apart(had).items() if keys.PRACTICE in v] == ["conn"]

    lake = tmp_path / "lake"  # a hub from before there was a practice
    lake.mkdir()
    for f in (SIMS / "lake").glob("*.yaml"):
        (lake / f.name).write_text(f.read_text())
    for piece, values in keys.apart(had).items():
        new = (keys.PRACTICE, "SIMS_URL") if piece == "conn" else ()
        (lake / f"{piece}.env").write_text("".join(f"{k}={v}\n" for k, v in values.items() if k not in new))
    monkeypatch.setattr(keys, "HERE", tmp_path)
    monkeypatch.setattr(sys, "argv", ["keys.py", "--more"])
    assert keys.main() == 0
    got, theirs = keys.read(lake / "conn.env"), keys.read(tmp_path / "sims.more.env")
    assert theirs == {keys.PRACTICE: got[keys.PRACTICE]} and got["SIMS_URL"] == had["SIMS_URL"]
    assert theirs[keys.PRACTICE] not in capsys.readouterr().out, "a key was shown"


def test_dispatch_goes_by_badge_for_the_made_up_sites_and_no_home() -> None:
    link = read(SIMS / "lake" / "dispatch.yaml")["badge"]
    assert set(link["sites"]) == set(SITES)
    for folder in SITES.values():
        listed = set(read(ROOT / "sim" / folder / "setup" / "badge.yaml")["people"])
        assert listed == set(read(ROOT / "sim" / folder / "crew.yaml")["people"])
        assert listed == set(read(ROOT / "sim" / folder / "setup" / "dispatch.yaml")["roles"])


def test_sigints_callers_go_beside_the_hubs_own_or_in_a_file_of_their_own(tmp_path: Path) -> None:
    theirs = tmp_path / "access.yaml"
    theirs.write_text("callers: [{name: 'agent:seer', token: '${SEER}', may: []}]\n")
    for given, names in ((f"sigint={theirs}", ["agent:seer"]), ("sigint=", [])):
        cmd = [sys.executable, str(SIMS / "add.py"), "--to", str(tmp_path / "out"), given]
        subprocess.run(cmd, check=True, capture_output=True)
        got = [c["name"] for c in read(tmp_path / "out" / "sigint.yaml")["callers"]]
        assert got == [*names, "service:onboard", "service:dispatch"]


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
    sites = ["lake", "hewie", "northfield", "harbor", "ocant"]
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
        say += ["$JS.S.x", "$JS.S.hewie.S.x"]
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
