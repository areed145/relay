"""The wizard that installs a site, and the hub's part of it (#734). ``deploy/site/trial.py`` does it all with containers."""

from __future__ import annotations

import asyncio
import io
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import NATS_BIN, ROOT, free_port, wait_port

from relay.client import Relay, RelayError
from relay.config import Config
from relay.registry import Registry
from relay.topology import plan

sys.path.insert(0, str(ROOT / "deploy" / "site"))
import links  # noqa: E402
import ops_os  # noqa: E402

KEYS = [ops_os.link_key.new() for _ in range(4)]
PUBLIC = [ops_os.link_key.public(k) for k in KEYS]
HUB = (ROOT / "deploy/nats/hub.twolinks.conf").read_text()
HUB_RELAY = (ROOT / "deploy/relay.hub.yaml").read_text()
BUNDLE: dict[str, Any] = {
    "site": "well-pad", "size": "relay", "hub": {"site": "lake", "address": "hub.example"}, "project": "field", "store": "5GB",
    "reads": {"homeassistant": {"address": "ha.example:8123"}, "zigbee2mqtt": {"topic": "zigbee2mqtt"},
              "opcua": {"address": "opc.tcp://scada:4840", "under": "nsu=urn:field;s=Wells"}, "weather": {"county": "TXC057"}},
    "images": {"relay": "relay:x", "nats": "nats:x"},
}  # fmt: skip

ALONE = BUNDLE | {
    "size": "alone", "lattice": "http://hub:8095", "historian": "own", "timezone": "America/Chicago",
    "pager": {"homeassistant": "ha.example:8123"}, "people": {"jo": "mobile_app_jos_phone"},
    "images": {x: f"{x}:x" for x in ("relay", "nats", "sigint", "dispatch", "influxdb")},
}  # fmt: skip


CENTER = {k: v for k, v in ALONE.items() if k not in ("hub", "lattice")} | {
    "site": "mesa", "size": "hub", "address": "http://ops-hub:8110", "documents": "/srv/documents", "model": 20,
    "people": {"jo": "mobile_app_jos_phone", "ann-lee": "mobile_app_anns_phone"},
}  # fmt: skip
CENTER["images"] = {x: f"{x}:x" for x in ops_os.runs(CENTER)}


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("OPS_OS_HOME", str(tmp_path / "machine"))
    return tmp_path / "machine"


def valid(conf: str, tmp_path: Path) -> None:
    if NATS_BIN is None:
        pytest.skip("nats-server not on PATH (set NATS_SERVER)")
    file = tmp_path / "nats.conf"
    file.write_text(conf)
    words = {k: f"p-{k}" for k in re.findall(r"\$([A-Z_]+_PASSWORD)", conf)}
    env = words | {
        "HEWIE_LINK_KEY": PUBLIC[2],
        "HEWIE_READINGS_KEY": PUBLIC[3],
        "HUB_LINK_SEED": KEYS[0],
        "HUB_READINGS_SEED": KEYS[1],
    }
    got = subprocess.run([NATS_BIN, "-c", str(file), "-t"], env=env, capture_output=True, text=True)
    assert got.returncode == 0, got.stderr


def test_a_site_gets_what_hewie_has_under_its_own_name(tmp_path: Path) -> None:
    new = links.add_to_nats(HUB, "well-pad", *PUBLIC[:2])
    valid(new, tmp_path)
    assert links.keys(new, "well-pad") == tuple(PUBLIC[:2])
    bare = links.renamed(new, "hewie")
    for theirs, own in (("HEWIE", "WELL_PAD"), ("HEWIE_READINGS", "WELL_PAD_READINGS")):
        was = links.block(bare, theirs).replace("$HEWIE_LINK_KEY", PUBLIC[0]).replace("$HEWIE_READINGS_KEY", PUBLIC[1])
        assert links.block(bare, own) == was.replace("HEWIE", "WELL_PAD").replace("hewie", "well-pad")
    added = set(links.block(new, "HOME").splitlines()) - set(links.block(HUB, "HOME").splitlines())
    assert (
        sum("account: WELL_PAD" in x for x in added)
        == sum("account: HEWIE" in x for x in links.block(HUB, "HOME").splitlines())
        == 9
    )
    assert links.block(new, "HEWIE") == links.block(HUB, "HEWIE")


def test_a_hub_by_another_name_and_a_third_site(tmp_path: Path) -> None:
    new = links.add_to_nats(HUB.replace("lake", "center"), "shed", *PUBLIC[:2])
    more = [ops_os.link_key.public(ops_os.link_key.new()) for _ in range(2)]
    new = links.add_to_nats(new, "barn", *more)
    valid(new, tmp_path)
    assert "relay.lake" not in new and "accounts: [HEWIE, SHED, BARN]" in new


def test_only_that_sites_keys_are_replaced() -> None:
    one = links.add_to_nats(HUB, "shed", *PUBLIC[:2])
    two = links.new_keys(one, "shed", *PUBLIC[2:])
    assert links.keys(two, "shed") == tuple(PUBLIC[2:]) and links.keys(two, "hewie") == links.keys(HUB, "hewie")
    assert two.replace(PUBLIC[2], PUBLIC[0]).replace(PUBLIC[3], PUBLIC[1]) == one


def test_a_hub_that_has_the_site_or_one_password_for_all_is_left_alone() -> None:
    with pytest.raises(links.Failed, match="already"):
        links.add_to_nats(HUB, "hewie", *PUBLIC[:2])
    with pytest.raises(links.Failed, match=r"hub.twolinks.conf"):
        links.add_to_nats((ROOT / "deploy/nats/hub.conf").read_text(), "shed", *PUBLIC[:2])


def test_the_hubs_relay_copies_the_site_too() -> None:
    new = links.add_to_relay(HUB_RELAY, "shed", ["ha", "z2m"])
    assert yaml.safe_load(new)["topology"]["sites"] == ["lake", "hewie", "shed"]
    assert len(new.splitlines()) == len(HUB_RELAY.splitlines())  # one line changed, and no comment lost
    assert links.add_to_relay(new, "shed", ["ha"]) == new
    with pytest.raises(links.Failed, match="doesn't carry scada"):
        links.add_to_relay(HUB_RELAY, "shed", ["ha", "scada"])


def test_what_a_site_runs_on_is_valid(tmp_path: Path) -> None:
    assert ops_os.faults(BUNDLE) == []
    cfg = Config.model_validate(ops_os.relay_config(BUNDLE | {"lattice": "http://hub:8095"}, tmp_path))
    assert [s.name for s in plan(cfg)] == ["SITE_WELL_PAD", "DLQ_WELL_PAD"] and set(cfg.topology.domains) == {
        "ha",
        "z2m",
        "scada",
        "outlook",
    }
    assert {b.name for b in cfg.bridges} == {f"well-pad-{x}" for x in BUNDLE["reads"]}
    known = Registry.from_paths([ROOT / "examples/kinds"])
    assert {"z2m.device.reported", "ha.state.changed", "scada.tag.changed", "outlook.report.issued"} <= {
        k.kind for k in known.kinds()
    }
    valid(links.leaf("well-pad", ops_os.address(BUNDLE), "5G", ["zigbee2mqtt"]), tmp_path)
    assert '"nats-leaf://hub.example:7422"' in links.leaf("well-pad", ops_os.address(BUNDLE), "5G", [])


def test_each_container_gets_only_its_own_secrets_and_only_mqtt_is_open(tmp_path: Path) -> None:
    def site(reads: dict[str, Any]) -> dict[str, Any]:
        return ops_os.compose(BUNDLE | {"reads": reads}, BUNDLE["images"], tmp_path)["services"]  # type: ignore[no-any-return]

    all_of_it = site(BUNDLE["reads"])
    assert "HA_TOKEN" in all_of_it["relay"]["environment"] and "HA_TOKEN" not in all_of_it["nats"]["environment"]
    assert not {"HUB_LINK_SEED", "HUB_READINGS_SEED", "DEVICES_PASSWORD"} & set(all_of_it["relay"]["environment"])
    assert [p for s in all_of_it.values() for p in s["ports"] if not p.startswith("127.0.0.1:")] == ["1883:1883"]
    less = site({"weather": {"county": "TXC057"}})
    assert (
        all(p.startswith("127.0.0.1:") for s in less.values() for p in s["ports"])
        and "HA_TOKEN" not in less["relay"]["environment"]
    )


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"size": "big"}, "size"),
        ({"site": "Shed"}, "site"),
        ({"site": "home"}, "for something else"),
        ({"site": "40"}, "start with a letter"),
        ({"site": "off"}, "for something else"),
        ({"site": "lake"}, "the hub has that name"),
        ({"hub": {"site": "lake", "address": 'x" }'}}, "hub.address"),
        ({"reads": {}}, "reads"),
        ({"reads": {"weather": {"county": "here"}}}, "reads.weather.county"),
        ({"reads": {"weather": {"county": "TXC057", "token": "x"}}}, "reads.weather.token: isn't a setting"),
        ({"store": "lots"}, "store"),
        ({"images": {}}, "release"),
        ({"password": "x"}, "password: isn't a setting"),
        ({"people": {"jo": "x"}}, "people: is only for a site of size alone, or a hub"),
    ],
)
def test_a_wrong_bundle_says_what_to_change(change: dict[str, Any], says: str) -> None:
    assert any(says in x for x in ops_os.faults(BUNDLE | change))


def test_secrets_are_made_once_and_only_for_their_owner(home: Path) -> None:
    ops_os.keep(BUNDLE, {"HA_TOKEN": "abc"})
    first = ops_os.read_secrets("well-pad")
    file = home / "well-pad" / "secrets.env"
    assert file.stat().st_mode & 0o777 == 0o600 and file.parent.stat().st_mode & 0o777 == 0o700
    assert first["HA_TOKEN"] == "abc" and set(first) == {"HA_TOKEN", *ops_os.made(BUNDLE)}
    ops_os.keep(BUNDLE, dict(first))
    assert ops_os.read_secrets("well-pad") == first
    with pytest.raises(links.Failed, match="quote"):
        ops_os.write_secrets("well-pad", {"HA_TOKEN": "a'b"})


def test_a_release_names_the_images_unless_the_bundle_does(monkeypatch: pytest.MonkeyPatch) -> None:
    release = {"release": "2027.01.05", "nats": {"image": "nats@sha256:1"}, "pieces": {"relay": {"image": "relay@sha256:2"}}}
    monkeypatch.setattr(ops_os, "fetch", lambda name: release)
    said = {k: v for k, v in BUNDLE.items() if k != "images"} | {"release": "2027.01.05"}
    assert ops_os.find_images(said) == {"relay": "relay@sha256:2", "nats": "nats@sha256:1"}
    assert ops_os.find_images(said | {"images": {"relay": "mine"}}) == {"relay": "mine", "nats": "nats@sha256:1"}


@pytest.mark.parametrize(
    ("version", "good"), [((2, 14, 9), False), ((2, 14, 10), True), ((2, 15, 0), False), ((2, 15, 3), True), ((2, 16, 0), True)]
)
def test_which_nats_a_hub_needs(version: tuple[int, ...], good: bool) -> None:
    assert ops_os.holds(version) is good


def test_a_name_that_differs_only_by_a_dash_is_another_site() -> None:
    conf = links.add_to_nats(HUB, "well-pad", *PUBLIC[:2])
    with pytest.raises(links.Failed, match="only by - and _"):
        links.keys(conf, "well_pad")
    with pytest.raises(links.Failed, match="the hub itself"):
        links.add_to_nats(HUB, "lake", *PUBLIC[:2])


def test_a_container_is_made_again_when_its_files_change(tmp_path: Path) -> None:
    def label(service: str, **files: str) -> Any:
        return ops_os.compose(BUNDLE, BUNDLE["images"], tmp_path, **files)["services"][service]["labels"]

    assert label("nats", nats="a") == label("nats", nats="a", relay="b") != label("nats", nats="b")
    before = label("relay", relay="a")
    (tmp_path / "kinds").mkdir()
    (tmp_path / "kinds" / "own.yaml").write_text("kinds: []")
    assert label("relay", relay="a") != before


def test_going_back_says_which_file_is_not_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    files = {tmp_path / "nats.conf": "nats", tmp_path / "relay.yaml": "relay"}
    for f in files:
        f.write_text("new")

    def put(file: Path, text: str) -> None:
        if file.name == "nats.conf":
            raise OSError("no space left")
        file.write_text(text)

    monkeypatch.setattr(ops_os, "put", put)
    said = ops_os.go_back([], files, {}, [])
    assert "nats.conf could NOT be put back (no space left)" in said and (tmp_path / "relay.yaml").read_text() == "relay"


def test_a_site_that_works_alone_keeps_its_readings_and_pages_its_own_people(tmp_path: Path) -> None:
    assert ops_os.faults(ALONE) == []
    said = ops_os.relay_config(ALONE, tmp_path)
    Config.model_validate(said)
    assert {"sigint", "work"} <= set(said["topology"]["domains"])
    bridges = {b["name"]: b for b in said["bridges"]}
    assert [r["match"] for r in bridges["historian"]["routes"]] == ["ha.*.state.changed", "scada.*.tag.changed"]
    assert bridges["pager"]["routes"] == [{"match": "work.well-pad.page.*", "page": True}]
    assert bridges["pager"]["people"] == {"jo": {"homeassistant": "mobile_app_jos_phone"}}
    conf = ops_os.dispatch_config(ALONE)
    assert conf["hub"]["site"] == "lake" and conf["nats"]["user"] == "well-pad"
    theirs = ALONE | {"historian": {"url": "http://db:8086", "org": "field", "bucket": "raw"}}
    assert "HISTORIAN_TOKEN" in ops_os.missing(theirs, {"INFLUX_TOKEN": "made here"}) and "INFLUX_TOKEN" in ops_os.made(ALONE)
    services = ops_os.compose(theirs, ALONE["images"], tmp_path)["services"]
    assert "influxdb" not in services and "influx+http://db:8086?org=field&bucket=raw" in services["sigint"]["command"]


def test_what_it_adds_gets_only_its_own_secrets(tmp_path: Path) -> None:
    services = ops_os.compose(ALONE, ALONE["images"], tmp_path)["services"]
    got = {k: {x for x in v["environment"] if x in ops_os.SECRETS} for k, v in services.items()}
    assert got["nats"] == ops_os.OF_NATS
    assert got["relay"] == {"RELAY_NATS_PASSWORD", "RELAY_TOKEN", "LATTICE_TOKEN", "HA_TOKEN", "INFLUX_TOKEN", "NTFY_TOKEN"}
    assert got["dispatch"] == {"DISPATCH_TOKEN", "DISPATCH_SETUP_TOKEN", "LATTICE_TOKEN"}
    assert got["sigint"] == {"SIGINT_API_KEY", "LATTICE_TOKEN"} and got["influxdb"] == set()
    assert {p for s in services.values() for p in s.get("ports", []) if not p.startswith("127.")} == {"1883:1883", "8100:8100"}


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"lattice": None}, "lattice"),
        ({"reads": {"weather": {"county": "TXC057"}}}, "nothing to watch"),
        ({"historian": {"url": "http://db:8086"}}, "historian"),
        ({"historian": {"url": "http://db:8086", "org": "a&b", "bucket": "raw"}}, "historian"),
        ({"pager": {"pigeon": "coop"}}, "pager"),
        ({"pager": {"homeassistant": "other:8123"}}, "there is one token"),
        ({"people": {}}, "people"),
        ({"people": {"Jo": "mobile_app_x"}}, "people.Jo: has to be a name"),
        ({"people": {"jo": "notify.jo"}}, "people.jo: has to be the phone"),
        ({"timezone": "Chicago"}, "timezone"),
        ({"images": {"relay": "x", "nats": "x"}}, "release"),
    ],
)
def test_what_a_site_that_works_alone_has_to_say(change: dict[str, Any], says: str) -> None:
    said = {k: v for k, v in (ALONE | change).items() if v is not None}
    assert any(says in x for x in ops_os.faults(said))


def test_the_hub_leaves_the_pages_of_a_site_that_works_alone_to_it() -> None:
    new = links.add_to_relay(HUB_RELAY, "shed", ["ha"], alone=True)
    assert "work.*.page" not in new and '{match: "work.lake.page.*", page: true}' in new
    assert links.add_to_relay(new, "shed", ["ha"], alone=True) == new
    other = HUB_RELAY.replace(
        '      - {match: "work.*.page.*", page: true}',
        """      - {match: "work.barn.page.*", page: true}
      - {match: "work.*.page.*", title: kept}""",
    )
    assert links.add_to_relay(other, "shed", ["ha"], alone=True) == links.add_to_relay(other, "shed", ["ha"])
    with pytest.raises(links.Failed, match="paged twice"):
        links.add_to_relay(HUB_RELAY.replace('"work.*.page.*"', '"work.>"'), "shed", ["ha"], alone=True)


def test_an_older_release_says_what_it_lacks(monkeypatch: pytest.MonkeyPatch) -> None:
    pieces = {x: {"image": x} for x in ("relay", "sigint", "dispatch")}
    monkeypatch.setattr(ops_os, "fetch", lambda _: {"release": "2027.01.05", "nats": {"image": "nats"}, "pieces": pieces})
    with pytest.raises(links.Failed, match="no image of influxdb"):
        ops_os.find_images({k: v for k, v in ALONE.items() if k != "images"} | {"release": "2027.01.05"})


@pytest.mark.parametrize("file", ["leaf.sitekeys.conf", "leaf.twolinks.conf"])
def test_a_sites_dispatch_may_answer_the_hub(file: str) -> None:
    """A request that came over a link with a key of its own is answered on _R_, and NATS refused the answer (#797)."""
    user = re.search(r"user: hewie.*?publish: (.*?)\n", (ROOT / "deploy/nats" / file).read_text(), re.S)
    assert user and '"_R_.>"' in user[1]


def test_a_site_that_works_alone_isnt_made_a_feeder_before_its_hub_takes_over(home: Path) -> None:
    ops_os.no_way_back(BUNDLE)
    (home / "well-pad").mkdir(parents=True)
    (home / "well-pad" / "dispatch.yaml").write_text("")
    ops_os.no_way_back(ALONE)
    with pytest.raises(links.Failed, match="Nothing was changed"):
        ops_os.no_way_back(BUNDLE)


def test_a_hub_runs_every_piece_and_its_files_are_valid(tmp_path: Path, home: Path) -> None:
    assert ops_os.faults(CENTER) == []
    every = {"nats", "relay", "lattice", "influxdb", "sigint", "dispatch", "helm", "seer", "conn", "dossier"}
    assert set(ops_os.runs(CENTER)) == every
    assert ops_os.faults(CENTER | {"reads": {}}) == []
    cfg = Config.model_validate(ops_os.relay_config(CENTER, tmp_path))
    assert cfg.topology.role == "hub" and cfg.topology.sites == ["mesa"]
    assert {"ha", "z2m", "scada", "sigint", "lattice", "work", "control", "agents", "records"} <= set(cfg.topology.domains)
    valid(links.hub("mesa", "5G", ["zigbee2mqtt"], []), tmp_path)


def test_a_hub_lets_in_the_sites_it_was_told_about_and_no_other(tmp_path: Path, home: Path) -> None:
    (home / "mesa").mkdir(parents=True)
    told = [{"site": "shed", "key": PUBLIC[0], "readings_key": PUBLIC[1], "alone": True},
            {"site": "pad-7", "key": PUBLIC[2], "readings_key": PUBLIC[3], "alone": False}]  # fmt: skip
    (home / "mesa/sites.json").write_text(ops_os.json.dumps(told))
    conf = links.hub("mesa", "5G", [], ops_os.joined_to("mesa"))
    valid(conf, tmp_path)
    assert "hewie" not in conf.lower() and "lake" not in conf.lower()
    assert links.keys(conf, "shed") == (PUBLIC[0], PUBLIC[1]) and links.keys(conf, "pad-7") == (PUBLIC[2], PUBLIC[3])
    assert Config.model_validate(ops_os.relay_config(CENTER, tmp_path)).topology.sites == ["mesa", "shed", "pad-7"]
    assert ops_os.dispatch_config(CENTER)["sites"] == {"shed": {}}  # which works its own cases


def test_each_piece_of_a_hub_gets_only_its_own_secrets(tmp_path: Path) -> None:
    files = {p: "x" for p in ops_os.hubs.configs(CENTER)}
    made = ops_os.compose(CENTER, CENTER["images"], tmp_path, others=files)
    has = {k: {x for x in s["environment"] if re.search("TOKEN|KEY|PASSWORD", x)} for k, s in made["services"].items()}
    assert [k for k, v in has.items() if "ANTHROPIC_API_KEY" in v] == ["seer"]
    assert [k for k, v in has.items() if "CONN_TOKEN_ANN_LEE" in v] == ["conn"]
    assert "HELM_TOKEN" not in has["seer"] | has["dispatch"]  # with Conn's token they could approve
    assert not {"HA_TOKEN", "INFLUX_TOKEN", "HELM_SETUP_TOKEN", "DISPATCH_SETUP_TOKEN"} & has["conn"]
    for p, conf in ops_os.hubs.configs(CENTER).items():
        named = set(re.findall(r"\$\{(\w+)\}", ops_os.json.dumps(conf)))
        assert named <= set(made["services"][p]["environment"]), p
    opened = {p for s in made["services"].values() for p in s.get("ports", []) if not p.startswith("127.0.0.1:")}
    assert opened == {"7422:7422", "1883:1883", "8095:8095", "8110:8110"}


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"hub": {"site": "lake", "address": "lake"}}, "hub: a hub has none"),
        ({"lattice": "http://x:1"}, "lattice: a hub has none"),
        ({"address": "ops-hub"}, "address: has to be where"),
        ({"documents": "manuals"}, "documents: has to be a folder"),
        ({"model": "lots"}, "model: has to be the most"),
        ({"people": {"ann-lee": "x", "ann_lee": "y"}}, "differ only by"),
    ],
)
def test_what_a_hub_has_to_say(change: dict[str, Any], says: str) -> None:
    assert any(says in x for x in ops_os.faults(CENTER | change))


def test_a_hub_isnt_made_anything_else(home: Path) -> None:
    (home / "well-pad").mkdir(parents=True)
    (home / "well-pad/conn.yaml").write_text("")
    with pytest.raises(links.Failed, match="is the hub now"):
        ops_os.no_way_back(ALONE)


def test_a_site_that_the_hub_doesnt_take_isnt_written_down(tmp_path: Path, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "bundle.yaml").write_text(yaml.safe_dump(CENTER))
    (home / "mesa").mkdir(parents=True)
    (home / "mesa/folder").write_text(str(tmp_path))
    tries: list[list[str]] = []

    def start(*_: Any) -> None:
        tries.append([x["site"] for x in ops_os.joined_to("mesa")])
        print("Starting", flush=True)
        done.append(tries[-1])
        if tries[-1] and wrong:
            raise wrong[0]

    done: list[list[str]] = []
    wrong: list[BaseException] = [links.Failed("no")]
    monkeypatch.setattr(ops_os, "start", start)
    monkeypatch.setattr(ops_os.signal, "signal", lambda *_: None)
    a = ops_os.argparse.Namespace(site="shed", key=PUBLIC[0], readings_key=PUBLIC[1], domains="ha,z2m", works_alone=False,
                                  replace=False, yes=True, compose=None, env_file=None, folder=None)  # fmt: skip
    with pytest.raises(links.Failed, match="runs without it again: no"):
        ops_os.add_site(a)
    assert tries == [["shed"], []] and ops_os.joined_to("mesa") == []
    wrong[0] = KeyboardInterrupt()  # as when the connection drops
    with pytest.raises(links.Failed, match="runs without it again: stopped"):
        ops_os.add_site(a)
    assert ops_os.joined_to("mesa") == []

    class Gone(io.StringIO):  # the terminal goes away while the hub starts
        def write(self, text: str) -> int:
            if text == "Starting":
                raise OSError(5, "Input/output error")
            return len(text)

    done.clear()
    with monkeypatch.context() as m, pytest.raises(links.Failed, match="runs without it again"):
        m.setattr(sys, "stdout", Gone())
        ops_os.add_site(a)
    assert done == [[]]  # going back got past its own words
    wrong.clear()
    ops_os.add_site(a)
    tries.clear()
    ops_os.add_site(a)  # a second time it still sees to it that the hub runs on that
    assert tries == [["shed"]]


@pytest.fixture
def released(tmp_path: Path, home: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A site on a release, whose steps are written down and not done."""
    words = yaml.safe_dump({k: v for k, v in ALONE.items() if k != "images"}) + "release: 2027.01.01  # mine\n"
    (tmp_path / "bundle.yaml").write_text(words)
    (home / "well-pad").mkdir(parents=True)
    (home / "well-pad/compose.yaml").touch()
    does: dict[str, Any] = {"did": [], "newest": "2027.01.02", "words": words}

    def release(name: str) -> dict[str, Any]:
        name = does["newest"] if name == "latest" else name
        pieces = {x: {"image": f"{x}:{name}"} for x in ("relay", "sigint", "dispatch")}
        return {"release": name, "nats": {"image": "nats:1"}, "influxdb": {"image": "influxdb:1"}, "pieces": pieces}

    def step(name: str) -> Any:
        def do(*a: Any, **_: Any) -> Any:
            does["did"].append(name)
            if name in does:
                raise does.pop(name)
            if name == "start":
                found = release(ops_os.read(tmp_path)["release"])
                (home / "well-pad/release.json").write_text(json.dumps(found))
                does["did"][-1] += " " + found["release"]
                return {"relay": "relay:x"}

        return do

    monkeypatch.setattr(ops_os, "fetch", release)
    monkeypatch.setattr(ops_os, "machine", lambda _: ([], []))
    monkeypatch.setattr(ops_os, "stop_on_signals", lambda: None)
    monkeypatch.setattr(ops_os.signal, "signal", lambda *_: None)
    for x in ("start", "pull", "room", "whole", "copy", "tell", "docker"):
        monkeypatch.setattr(ops_os, x, step(x))
    ops_os.start()  # type: ignore[call-arg]
    does["did"].clear()
    return does


def test_an_upgrade_copies_the_stores_first_and_a_rollback_puts_them_back(tmp_path: Path, home: Path, released: Any) -> None:
    ops_os.upgrade(tmp_path, "latest", yes=True)
    assert released["did"] == ["pull", "room", "docker", "copy", "start 2027.01.02", "tell"]
    assert (tmp_path / "bundle.yaml").read_text() == released["words"].replace("2027.01.01", "2027.01.02")
    kept = json.loads((home / "well-pad/before.json").read_text())
    assert kept["state"] == "done"
    assert set(kept["stores"]) == {f"ops-os-well-pad_{x}-data" for x in ("relay", "sigint", "dispatch")}
    with pytest.raises(links.Failed, match="older than"):
        ops_os.upgrade(tmp_path, "2027.01.01", yes=True)
    released["did"].clear()
    ops_os.rollback(tmp_path, yes=True)
    assert released["did"] == ["pull", "whole", "docker", "copy", "start 2027.01.01"]
    assert (tmp_path / "bundle.yaml").read_text() == released["words"]
    with pytest.raises(links.Failed, match="no upgrade"):
        ops_os.rollback(tmp_path, yes=True)


def test_an_upgrade_that_stops_before_it_starts_leaves_the_site_as_it_was(tmp_path: Path, home: Path, released: Any) -> None:
    released["copy"] = KeyboardInterrupt()
    with pytest.raises(links.Failed, match="runs on 2027.01.01 as before: stopped"):
        ops_os.upgrade(tmp_path, "latest", yes=True)
    assert released["did"][-1] == "start 2027.01.01" and (tmp_path / "bundle.yaml").read_text() == released["words"]
    assert not (home / "well-pad/before.json").exists()


def test_the_way_back_from_an_upgrade_that_failed_isnt_lost_to_the_next(tmp_path: Path, home: Path, released: Any) -> None:
    released["start"] = links.Failed("dispatch isn't ready")
    with pytest.raises(links.Failed, match="(?s)dispatch isn't ready.*rollback"):
        ops_os.upgrade(tmp_path, "latest", yes=True)
    released["newest"] = "2027.01.03"
    with pytest.raises(links.Failed, match="didn't finish"):
        ops_os.upgrade(tmp_path, "latest", yes=True)
    ops_os.rollback(tmp_path, yes=True)
    ops_os.upgrade(tmp_path, "latest", yes=True)
    assert ops_os.read(tmp_path)["release"] == "2027.01.03"


def test_a_rollback_that_is_cut_off_has_to_be_finished_first(tmp_path: Path, home: Path, released: Any) -> None:
    ops_os.upgrade(tmp_path, "latest", yes=True)
    released["copy"] = KeyboardInterrupt()
    with pytest.raises(links.Failed, match="isn't back yet"):
        ops_os.rollback(tmp_path, yes=True)
    released["newest"] = "2027.01.03"
    for step in (lambda: ops_os.up(tmp_path), lambda: ops_os.upgrade(tmp_path, "latest", yes=True)):
        with pytest.raises(links.Failed, match="rollback didn't finish"):
            step()
    ops_os.rollback(tmp_path, yes=True)
    assert ops_os.read(tmp_path)["release"] == "2027.01.01" and not ops_os.state(home / "well-pad")


def test_a_rollback_without_its_copies_touches_nothing(tmp_path: Path, home: Path, released: Any) -> None:
    ops_os.upgrade(tmp_path, "latest", yes=True)
    released["did"].clear()
    released["whole"] = links.Failed("gone")
    with pytest.raises(links.Failed, match="gone"):
        ops_os.rollback(tmp_path, yes=True)
    assert released["did"] == ["pull", "whole"] and ops_os.state(home / "well-pad") == "done"


def test_what_would_stop_an_upgrade_halfway_stops_it_before_it_begins(tmp_path: Path, released: Any) -> None:
    file = tmp_path / "bundle.yaml"
    file.write_text(released["words"].replace("release:", '"release":'))
    with pytest.raises(links.Failed, match="one line that starts with release:"):
        ops_os.upgrade(tmp_path, "latest", yes=True)
    file.write_text(released["words"].replace("2027.01.01", "2027.01.02"))  # by hand, and up wasn't run
    with pytest.raises(links.Failed, match="runs on 2027.01.01. Write"):
        ops_os.upgrade(tmp_path, "latest", yes=True)
    file.write_text(released["words"] + yaml.safe_dump({"images": ALONE["images"]}))
    with pytest.raises(links.Failed, match="on no release"):
        ops_os.upgrade(tmp_path, "latest", yes=True)
    assert released["did"] == []


def test_old_restarts_of_a_piece_that_ran_on_dont_count(monkeypatch: pytest.MonkeyPatch) -> None:
    def docker(*a: str, **_: Any) -> subprocess.CompletedProcess[str]:
        if a[0] != "inspect":
            return subprocess.CompletedProcess(a, 0, "box")
        found = [{"RestartCount": count.pop(0), "Config": {}, "State": {"Running": len(count) == 0}}]
        return subprocess.CompletedProcess(a, 0, json.dumps(found))

    monkeypatch.setattr(ops_os, "docker", docker)
    monkeypatch.setattr(ops_os.time, "sleep", lambda _: None)
    count = [5, 5]
    assert ops_os.comes_up("shed", "influxdb")
    count = [0, 1, 2, 3, 4]
    assert not ops_os.comes_up("shed", "dispatch")


def test_neighbors_are_sites_that_work_alone_with_an_address() -> None:
    assert ops_os.faults(ALONE | {"neighbors": {"barn": "barn-nuc", "mill": "10.0.0.7:7423"}}) == []
    for near, says in (
        ({"lake": "x"}, "another site"),
        ({"well_pad": "x"}, "another site"),
        ({"barn": "a b"}, "address"),
        ({"Barn": "x"}, "name of a site"),
        (["barn"], "list of sites"),
    ):
        assert any(says in x for x in ops_os.faults(ALONE | {"neighbors": near})), near
    assert any("neighbors" in x for x in ops_os.faults(BUNDLE | {"neighbors": {"barn": "x"}}))
    assert any("a hub has none" in x for x in ops_os.faults(CENTER | {"neighbors": {"barn": "x"}}))


def test_only_a_site_that_lets_a_neighbor_in_opens_a_port_and_stands_in(tmp_path: Path, home: Path) -> None:
    asks = ALONE | {"neighbors": {"barn-2": "barn-nuc"}}

    def pager(bundle: dict[str, Any]) -> dict[str, Any]:
        return next(b for b in ops_os.relay_config(bundle, tmp_path)["bridges"] if b["name"] == "pager")

    def nats(bundle: dict[str, Any]) -> dict[str, Any]:
        return dict(ops_os.compose(bundle, bundle["images"], tmp_path)["services"]["nats"])

    assert pager(asks)["neighbors"] == ["barn-2"] and "stand_in" not in pager(asks)
    assert "NEIGHBOR_BARN_2_SEED" in ops_os.made(asks) and "NEIGHBOR_BARN_2_SEED" in nats(asks)["environment"]
    assert "7422:7422" not in nats(asks)["ports"] and "neighbors" not in pager(ALONE)
    (home / "well-pad").mkdir(parents=True)
    (home / "well-pad" / "neighbors.json").write_text(json.dumps([{"site": "barn-2", "key": PUBLIC[0]}]))
    assert pager(ALONE)["stand_in"] is True and "7422:7422" in nats(ALONE)["ports"]


async def test_a_link_to_a_neighbor_carries_a_page_it_should_send_and_nothing_else(tmp_path: Path) -> None:
    """Two sites that each ask the other, without a hub: real servers, on the files that the wizard makes."""
    if NATS_BIN is None:
        pytest.skip("nats-server not on PATH (set NATS_SERVER)")
    sites = {"shed": "barn-2", "barn-2": "shed"}
    port = {s: (free_port(), free_port()) for s in sites}
    seeds = dict(zip(sites, KEYS, strict=False))
    relays: dict[str, Relay] = {}
    running = []
    try:
        for s, other in sites.items():
            conf = links.with_neighbors(
                links.leaf(s, "127.0.0.1:1", "1G", []),
                s,
                {other: f"127.0.0.1:{port[other][1]}"},
                [{"site": other, "key": ops_os.link_key.public(seeds[other])}],
            )
            conf = conf.replace("0.0.0.0:4222", f"127.0.0.1:{port[s][0]}").replace("0.0.0.0:7422", f"127.0.0.1:{port[s][1]}")
            conf = conf.replace("http: 127.0.0.1:8222", "").replace("/data/jetstream", str(tmp_path / s))
            conf = conf.replace('reconnect: "5s"', 'reconnect: "1s"')
            file = tmp_path / f"{s}.conf"
            file.write_text(conf)
            env = {"HUB_LINK_SEED": KEYS[2], "HUB_READINGS_SEED": KEYS[3], links.seed(other): seeds[s]}
            env |= {"RELAY_NATS_PASSWORD": "pr", "SITE_NATS_PASSWORD": "ps"}
            running.append(subprocess.Popen([NATS_BIN, "-c", str(file), "-l", str(tmp_path / f"{s}.log")], env=env))
        for s in sites:
            wait_port(port[s][0])
            login = {"user": "relay", "password": "pr"}
            url = f"nats://127.0.0.1:{port[s][0]}"
            relays[s] = await Relay("relay", s, servers=[url], connect_options=login).connect()
        heard: dict[str, list[str]] = {s: [] for s in sites}

        def listener(s: str) -> Any:
            async def hear(msg: Any) -> None:
                heard[s].append(msg.subject)

            return hear

        for s in sites:

            async def answer(env: Any, s: str = s) -> dict[str, str]:
                return {"by": s, "for": env.source.site}

            await relays[s].serve("relay.page.send", answer)
            await relays[s].serve("relay.reach.read", answer)
            await relays[s].nc.subscribe(">", cb=listener(s))
            await relays[s].nc.flush()

        async def asked(s: str, other: str) -> Any:
            try:
                return (await relays[s].request("relay.page.send", {}, site=other, timeout=1)).data
            except (RelayError, TimeoutError):  # the second while someone here listens to everything
                return None

        for s, other in sites.items():
            end = time.monotonic() + 15
            while not (got := await asked(s, other)) and time.monotonic() < end:
                await asyncio.sleep(0.2)
            assert got == {"by": other, "for": s}, (tmp_path / f"{s}.log").read_text()
        for s, other in sites.items():
            with pytest.raises((RelayError, TimeoutError)):
                await relays[s].request("relay.reach.read", {}, site=other, timeout=1)
            heard[other].clear()
            for subject in (f"work.{s}.page.requested", f"rpc.helm.{other}.command.run", f"$JS.{other}.API.INFO", "_INBOX.x"):
                await relays[s].nc.publish(subject, b"{}")
            await relays[s].nc.flush()
            await asyncio.sleep(0.5)
            assert heard[other] == []
    finally:
        for r in relays.values():
            await r.close()
        for p in running:
            p.terminate()
            p.wait()


PASSKEYS = {k: v for k, v in CENTER.items() if k != "images"} | {
    "address": "https://conn.example.net", "sign_in": {"pocket_id": "https://id.example.net"}, "release": "2027.01.05",
}  # fmt: skip
THEIRS = PASSKEYS | {"sign_in": {"issuer": "https://id.example.net", "client": "abc"}}


def made_for(bundle: dict[str, Any], folder: Path) -> dict[str, Any]:
    files = {p: "x" for p in ops_os.hubs.configs(bundle)}
    return dict(ops_os.compose(bundle, {x: x for x in ops_os.runs(bundle)}, folder, others=files)["services"])


@pytest.mark.parametrize("bundle", [PASSKEYS, THEIRS])
def test_badge_comes_with_a_sign_in_and_words_go(bundle: dict[str, Any], tmp_path: Path) -> None:
    assert ops_os.faults(bundle) == []
    own = bundle is PASSKEYS
    assert set(ops_os.runs(bundle)) - set(ops_os.runs(CENTER)) == {"badge", *(["pocket-id"] if own else [])}
    services, conf = made_for(bundle, tmp_path), ops_os.hubs.configs(bundle)
    has = {k: {x for x in s["environment"] if re.search("TOKEN|KEY|PASSWORD|SECRET", x)} for k, s in services.items()}
    secret = ops_os.passkeys.secret(bundle)
    assert [k for k, v in has.items() if secret in v] == ["conn"]
    assert [k for k, v in has.items() if "BADGE_TOKEN" in v] == ["badge"]  # it does everything there
    assert sorted(k for k, v in has.items() if "DISPATCH_BADGE_TOKEN" in v) == ["badge", "dispatch"]
    assert not any("CONN_TOKEN_JO" in v for v in has.values()) and conf["conn"]["http"]["callers"] == []
    assert conf["conn"]["sign_in"]["client_id"] == ("conn" if own else "abc")
    for p in ("badge", "conn"):
        assert set(re.findall(r"\$\{(\w+)\}", ops_os.json.dumps(conf[p]))) <= set(services[p]["environment"])
    opened = {p for s in services.values() for p in s.get("ports", []) if not p.startswith("127.0.0.1:")}
    assert opened - {"7422:7422", "1883:1883", "8095:8095", "8110:8110"} == (set() if own else {"8112:8112"})
    assert (secret in ops_os.needed(bundle)) is not own  # a person gives the one that their sign-in made
    assert (secret in ops_os.made(bundle)) is own


def test_each_sign_in_starts_over(home: Path, tmp_path: Path) -> None:
    """Badge knows people by what their sign-in calls them, so what one got done says nothing about another."""
    another = THEIRS | {"sign_in": {"issuer": "https://login.example.com", "client": "abc"}}
    (home / "mesa").mkdir(parents=True)
    for one in (PASSKEYS, THEIRS, another):
        assert "badge" not in ops_os.dispatch_config(one)
        for name in (ops_os.LISTED, ops_os.OPENED):
            (home / "mesa" / name).write_text(ops_os.passkeys.which(one))
        assert ops_os.dispatch_config(one)["badge"]["sites"] == ["mesa"]
    assert "badge" not in ops_os.dispatch_config(PASSKEYS) and "badge" not in ops_os.dispatch_config(CENTER)
    stores = {made_for(x, tmp_path)["badge"]["environment"]["BADGE_STORE"] for x in (PASSKEYS, THEIRS, another)}
    assert stores == {ops_os.hubs.configs(x)["badge"]["store"] for x in (PASSKEYS, THEIRS, another)} and len(stores) == 3
    assert len({ops_os.passkeys.people(x) for x in (PASSKEYS, THEIRS, another)}) == 3  # the one before can't send any more
    assert len({ops_os.passkeys.secret(x) for x in (PASSKEYS, THEIRS, another)}) == 3


def test_a_new_pocket_id_opens_once_it_has_accounts(home: Path, tmp_path: Path) -> None:
    assert made_for(PASSKEYS, tmp_path)["pocket-id"]["ports"] == ["127.0.0.1:1411:1411"]
    (home / "mesa").mkdir(parents=True)
    (home / "mesa" / ops_os.OPENED).write_text("own")
    assert made_for(PASSKEYS, tmp_path)["pocket-id"]["ports"] == ["1411:1411"]


def test_alarms_dont_wait_for_the_sign_in(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def breaks(*_: Any) -> list[str]:
        raise links.Failed("Badge doesn't answer")

    did: list[str] = []
    for name, does in {
        "read": lambda _: PASSKEYS, "no_way_back": lambda _: None, "settled": lambda *_, **__: None, "missing": lambda *_: {},
        "machine": lambda _: ([], []), "start": lambda *_, **__: {"relay": "r"}, "finds": lambda _: "", "by_badge": breaks,
        "finished": lambda _: did.append("finished"), "tell": lambda *_: did.append("told"),
    }.items():  # fmt: skip
        monkeypatch.setattr(ops_os, name, does)
    with pytest.raises(links.Failed, match="how people sign in isn't finished:\nBadge doesn't answer"):
        ops_os.up(tmp_path)
    assert did == ["finished", "told"]


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"sign_in": {"pocket_id": "http://id.example.net"}}, "sign_in.pocket_id: has to be an address"),
        ({"sign_in": {"pocket_id": "https://conn.example.net/"}}, "another address than Conn's"),
        ({"people": {"jo_": "jo-phone"}}, "Pocket ID can't take jo_"),
        ({"address": "http://ops-hub:8110"}, "address: has to start with https://"),
        ({"sign_in": {"issuer": "https://id.example.net"}}, "sign_in: has to be pocket_id"),
        ({"sign_in": "yes"}, "sign_in: has to be pocket_id"),
        ({"sign_in": None}, "sign_in: has to be pocket_id"),
    ],
)
def test_what_a_sign_in_has_to_say(change: dict[str, Any], says: str) -> None:
    assert any(says in x for x in ops_os.faults(PASSKEYS | change))


def test_a_release_before_pocket_id_says_what_it_lacks() -> None:
    got = {"release": "2027.01.01", "nats": {"image": "n"}, "influxdb": {"image": "i"},
           "pieces": {x: {"image": x} for x in ops_os.runs(CENTER) if x not in ("nats", "influxdb")}}  # fmt: skip
    with pytest.raises(links.Failed, match="no image of badge, pocket-id"):
        ops_os.images_of(got, PASSKEYS)
