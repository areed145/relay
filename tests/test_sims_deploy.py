"""The synthetic sites beside the homes, as deploy/sims sets them up (#464)."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import KINDS

from relay.config import Config, expand_env, load_config, parse_size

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


@pytest.mark.parametrize("folder", SITES.values())
def test_a_sites_relay_starts_with_what_the_keys_say(folder: str, monkeypatch: pytest.MonkeyPatch) -> None:
    sims, _ = keys.files("192.0.2.10", "192.0.2.20", "lake", "home", 200, "1")
    for k, v in (sims | {"STATE": "/tmp", "KINDS": str(KINDS)}).items():
        monkeypatch.setenv(k, v)
    cfg = load_config(ROOT / "sim" / folder / "config" / "relay-leaf.yaml")
    assert (cfg.deployment, cfg.topology.hub_site, cfg.http.host) == ("home", "lake", "127.0.0.1")
    assert "lake" in cfg.topology.sites
