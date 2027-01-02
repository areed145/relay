"""The drills in drill/<scenario>: each one self-contained, its register fitting its ontology, its configs whole."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

DRILL = Path(__file__).resolve().parents[1] / "drill"
sys.path.insert(0, str(DRILL.parent / "tools"))
import onboard  # noqa: E402

ALARMS = sorted([*DRILL.glob("*/sigint/alarms.yaml"), *DRILL.parent.glob("sim/*/sigint/alarms.yaml")])


def _loader():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("ha_registry", DRILL / "freezer" / "ha_registry.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ha_registry"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_a_dry_run_leaves_the_ontology_alone() -> None:
    ha, there, sent = _loader(), True, []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append((req.method, req.url.path))
        return httpx.Response(200 if there or req.method != "GET" else 404, json={})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    onto = str(DRILL / "freezer" / "lattice" / "home.yaml")
    ns, sync = "/api/ns/home", ("POST", "/api/ns/home/sync")
    ha.send("http://lattice", "home", {}, dry_run=True, ontology=onto, client=client)
    assert sent == [("GET", ns), sync]
    sent.clear()
    ha.send("http://lattice", "home", {}, ontology=onto, client=client)
    assert sent == [("GET", ns), ("PUT", f"{ns}/ontology"), sync]
    sent.clear()
    there = False
    ha.send("http://lattice", "home", {}, dry_run=True, ontology=onto, client=client)
    assert sent == [("GET", ns), ("PUT", ns), sync]  # nothing to measure against without it


def test_registry_becomes_one_lattice_source() -> None:
    ha = _loader()
    src = ha.records("lake", ha.read_dir(DRILL / "freezer" / "sample" / "ha-lake"))
    assert src["source"] == "ha_lake"
    recs = {r["key"]: r for r in src["records"]}
    fz = recs["entity/sensor.chest_freezer_temperature"]
    assert fz["identifiers"] == {"ha_entity": "lake/sensor.chest_freezer_temperature"}
    assert fz["attributes"]["device_class"] == "temperature" and fz["attributes"]["unit"] == "°C"
    dev = recs["device/d0f1e2a3b4c5d6e7f8091a2b3c4d5e6f"]
    assert dev["kind"] == "device" and dev["identifiers"]["zigbee"] == ["0x00158d0001a2b3c4"]
    rels = {(r["type"], r["from"], r["to"]) for r in src["relations"]}
    assert (
        "part_of",
        "ha_lake:entity/sensor.chest_freezer_temperature",
        "ha_lake:device/d0f1e2a3b4c5d6e7f8091a2b3c4d5e6f",
    ) in rels
    assert ("located_in", "ha_lake:device/d0f1e2a3b4c5d6e7f8091a2b3c4d5e6f", "ha_lake:area/garage") in rels
    assert ("part_of", "ha_lake:area/garage", "ha_lake:floor/basement") in rels
    assert recs["device/0f9e8d7c6b5a49382716051f2e3d4c5b"]["name"] == "lake/Sump Pump"  # the user's name wins


def test_every_relation_type_is_in_the_ontology() -> None:
    ha = _loader()
    onto = yaml.safe_load((DRILL / "freezer" / "lattice" / "home.yaml").read_text())
    src = ha.records("lake", ha.read_dir(DRILL / "freezer" / "sample" / "ha-lake"))
    assert {r["kind"] for r in src["records"]} <= set(onto["kinds"])
    assert {r["type"] for r in src["relations"]} <= set(onto["relations"])
    schemes = {s for r in src["records"] for s in r.get("identifiers", {})}
    assert schemes <= set(onto["identifiers"])
    kind = {f"{src['source']}:{r['key']}": r["kind"] for r in src["records"]}
    part_of = {kind[r["from"]] for r in src["relations"] if r["type"] == "part_of"}
    assert onto["relations"]["part_of"]["part"] == ["entity"] and {"entity", "area"} <= part_of  # rooms don't go with a floor


def test_both_houses_locks_and_lights_have_their_interface() -> None:
    ha = _loader()
    onto = yaml.safe_load((DRILL / "freezer" / "lattice" / "home.yaml").read_text())
    terms = onto["kinds"]["entity"]["implements"]
    assert set(terms) == set(onto["interfaces"])
    for house in ("lake", "hewie"):
        recs = {r["key"]: r for r in ha.records(house, ha.read_dir(DRILL / "freezer" / "sample" / "ha-lake"))["records"]}
        has = {
            name: {k for k, r in recs.items() if r["kind"] == "entity" and r["attributes"]["domain"] in t["where"]["domain"]}
            for name, t in terms.items()
        }
        assert has == {"lockable": {"entity/lock.front_door"}, "switchable": {"entity/light.kitchen", "entity/switch.sump_pump"}}


def _entity_loader():  # type: ignore[no-untyped-def]
    _loader()  # it sends with the registry loader's client
    spec = importlib.util.spec_from_file_location("entity_service", DRILL / "freezer" / "entity_service.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["entity_service"] = mod
    spec.loader.exec_module(mod)
    return mod


def _entity_state() -> dict[str, Any]:
    """What the entity service's /api/state answers, cut down: a camera two integrations report, its server, a VM of the
    same name at the other house, and the internet."""

    def thing(tid: str, label: str, site: str, members: list[tuple[str, str, str]], ents: list[dict[str, Any]], **kw: Any) -> Any:
        m = [{"source": s, "site": h, "key": k, "name": k, "area": ""} for s, h, k in members]
        base = {"area": "(no area)", "floor": "", "floor_level": None, "integration": "x", "manufacturer": "", "model": ""}
        return {**base, "id": tid, "label": label, "site": site, "kind": "device", "members": m, "entity_list": ents, **kw}

    def ent(eid: str, device: str, display: str, **kw: Any) -> dict[str, Any]:
        return {"entity_id": eid, "device": device, "display": display, "state": "secret", "former": [], **kw}

    return {
        "status": {"sites": {"lake": {"ha": "ok: 2 devices", "proxmox": "ok: 1"}, "hewie": {"ha": "ok: 1", "proxmox": "ok"}}},
        "things": [
            thing(
                "d:cam1",
                "Yard Camera",
                "lake",
                [("ha_device", "lake", "cam1"), ("ha_device", "lake", "cam2")],
                [
                    ent("camera.yard", "cam1", "Yard Camera", former=["camera.old", "sensor.yard_wifi"]),
                    ent("sensor.yard_wifi", "cam2", "Yard Camera · Wi-Fi"),
                ],
                area="Yard",
                floor="Outside",
                floor_level=0,
            ),
            thing("nuc", "Server", "lake", [("proxmox", "lake", "pve")], [], kind="infrastructure"),
            thing("pve:hewie:pve", "pve", "hewie", [("proxmox", "hewie", "pve")], []),
            thing(
                "internet",
                "Internet",
                "shared",
                [("ha_device", "lake", "ping1"), ("ha_device", "hewie", "ping2")],
                [
                    ent("sensor.ping", "ping1", "Internet · Ping"),
                    ent("sensor.ping", "ping2", "Internet · Ping"),
                    ent("binary_sensor.down", "", "Internet · Down", key="hewie:binary_sensor.down"),
                    ent("binary_sensor.down", "", "Internet · Down", key="binary_sensor.down"),
                ],
            ),
        ],
        "edges": [
            {"s": "d:cam1", "t": "internet", "conn": "cloud", "why": "model link"},
            {"s": "d:cam1", "t": "internet", "conn": "wi-fi", "why": "set here"},
            {"s": "d:cam1", "t": "nuc", "conn": "runs on", "why": "model link"},
        ],
    }


def test_the_entity_services_things_become_lattice_records() -> None:
    es = _entity_loader()
    things, members = es.records(es.slim(_entity_state()))
    recs = {r["key"]: r for r in things["records"]}
    cam = recs["thing/d:cam1"]
    assert cam["name"] == "lake/Yard Camera"
    assert cam["identifiers"] == {"entity_service": ["d:cam1"], "ha_device": ["lake/cam1", "lake/cam2"]}
    assert recs["thing/nuc"]["identifiers"]["proxmox"] == ["lake/pve"]
    assert recs["thing/pve:hewie:pve"]["identifiers"]["proxmox"] == ["hewie/pve"]  # the same name, another house's server
    assert recs["thing/internet"]["name"] == "Internet"  # in neither house
    assert {r["key"]: r["identifiers"] for r in members["records"]}["ha_device/lake/cam2"] == {"ha_device": "lake/cam2"}
    rels = {(r["type"], r["from"].split(":", 1)[1], r["to"].split(":", 1)[1]) for r in things["relations"]}
    assert ("part_of", "entity/lake/camera.yard", "thing/d:cam1") in rels
    assert ("located_in", "thing/d:cam1", "area/lake/Yard") in rels and (
        "part_of",
        "area/lake/Yard",
        "floor/lake/Outside",
    ) in rels
    assert ("runs_on", "thing/d:cam1", "thing/nuc") in rels
    links = [r for r in things["relations"] if r["type"] == "connects_to"]
    assert {r["attributes"]["connection"] for r in links} == {"cloud", "wi-fi"} and len({r["key"] for r in links}) == 2


def test_home_assistant_ids_keep_their_house_and_their_history() -> None:
    es = _entity_loader()
    things, _ = es.records(es.slim(_entity_state()))
    recs = {r["key"]: r for r in things["records"]}
    found = {r["identifiers"]["ha_entity"] for r in things["records"] if r["kind"] == "entity"}
    both = {f"{house}/{eid}" for house in ("lake", "hewie") for eid in ("sensor.ping", "binary_sensor.down")}
    assert found == both | {"lake/camera.yard", "lake/sensor.yard_wifi"}
    yard = recs["entity/lake/camera.yard"]
    assert yard["identifiers"]["ha_entity_former"] == ["lake/camera.old"]  # not the id another entity has now
    assert yard["previous_keys"] == ["entity/lake/camera.old"]


def test_the_entity_services_records_fit_the_home_ontology() -> None:
    es = _entity_loader()
    onto = yaml.safe_load((DRILL / "freezer" / "lattice" / "home.yaml").read_text())
    sources = es.records(es.slim(_entity_state()))
    recs = [r for s in sources for r in s["records"]]
    assert {s for r in recs for s in r["identifiers"]} <= set(onto["identifiers"])
    kind = {f"{s['source']}:{r['key']}": r["kind"] for s in sources for r in s["records"]}
    for r in sources[0]["relations"]:
        spec = onto["relations"][r["type"]]
        assert kind[r["from"]] in spec["from"] and kind[r["to"]] in spec["to"], r


def test_the_home_network_is_its_wiring() -> None:
    es = _entity_loader()
    onto = yaml.safe_load((DRILL / "freezer" / "lattice" / "home.yaml").read_text())
    net = onto["hierarchies"]["network"]
    state = _entity_state()
    state["edges"] = [{"s": "x", "t": "y", "conn": c, "why": ""} for c in ("ethernet", "runs on", "backups (SMB)", "tailnet")]
    rels = [r for r in es.records(es.slim(state))[0]["relations"] if r["type"] in net["relations"]]
    counted = {r["attributes"]["connection"] for r in rels if r["attributes"]["connection"] in net["where"]["connection"]}
    assert counted == {"ethernet", "runs on"} and len(rels) == 4


def test_an_export_missing_a_house_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    es = _entity_loader()
    state = _entity_state()
    export = es.slim(state)
    assert "secret" not in json.dumps(export) and es.not_read(export) == []  # no house's states in a saved export
    state["status"]["sites"]["hewie"] = {"ha": "no token in entities.env yet", "proxmox": "nothing in bucket yet"}
    assert es.not_read(es.slim(state)) == []  # a house nobody has set up
    state["status"]["sites"]["hewie"]["ha"] = "error: timed out"
    saved = tmp_path / "export.json"
    saved.write_text(json.dumps(es.slim(state)))
    assert es.main(["--from", str(saved)]) == 1 and "hewie ha: error: timed out" in capsys.readouterr().err
    assert es.main(["--from", str(saved), "--partial"]) == 0
    assert es.not_read(es.slim({"status": {"sites": {}}, "things": [], "edges": []}))  # the service just started


class _Stop(Exception):
    """Ends a loader that goes on until it is stopped."""


class _Lattice:
    """As much of Lattice as a loader talks to: it keeps each source's last full set."""

    def __init__(self) -> None:
        self.has: dict[str, list[dict[str, Any]]] | None = {}
        self.calls: list[tuple[str, str]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append((req.method, req.url.path))
        if self.has is None:
            return httpx.Response(404, json={"error": "no namespace home"})
        if req.method == "GET":
            rows, skip = self.has.get(req.url.params["source"], []), int(req.url.params["offset"])
            return httpx.Response(200, json={"total": len(rows), "records": rows[skip : skip + 3]})  # a few to a page
        body = json.loads(req.content)
        assert body["min_ratio"] == 0.8
        self.has |= {s["source"]: s["records"] for s in body["sources"]}
        return httpx.Response(200, json={"sources": {s["source"]: {"records": {"added": 1}} for s in body["sources"]}})


@pytest.fixture
def lattice(monkeypatch: pytest.MonkeyPatch) -> _Lattice:
    there, client = _Lattice(), httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **_: client(transport=httpx.MockTransport(there)))
    return there


def _runs(monkeypatch: pytest.MonkeyPatch, *between: Any) -> list[float]:
    """Stop the loader after its last run, doing one thing between each run and the next."""
    waited, todo = [], list(between)

    def sleep(seconds: float) -> None:
        waited.append(seconds)
        if not todo:
            raise _Stop
        todo.pop(0)()

    monkeypatch.setattr("time.sleep", sleep)
    return waited


def test_a_scheduled_load_that_cant_read_the_entity_service_changes_nothing(
    lattice: _Lattice, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    es, state = _entity_loader(), _entity_state()
    state["status"]["last_run"] = time.time()
    hewie, things, up = state["status"]["sites"]["hewie"], state["things"], [True]

    def get(url: str, **_: Any) -> httpx.Response:
        if not up[0]:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json=state, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    waited = _runs(
        monkeypatch,
        lambda: up.__setitem__(0, False),  # it can't be reached
        lambda: (up.__setitem__(0, True), hewie.update(ha="error: timed out")),  # it couldn't read a house
        # nor hear from a house's Proxmox for an hour, which it says as if nobody had set that up
        lambda: (
            hewie.update(ha="ok: 1", proxmox="nothing in bucket proxmox_hewie yet"),
            state.update(things=[*things[:2], things[3]]),
        ),
        lambda: (state.update(things=things), state["status"].update(last_run=time.time() - 7200)),  # it answers, but is stuck
        lambda: state["status"].update(last_run=time.time()),  # all is well again
    )
    with pytest.raises(_Stop):
        es.main(["--url", "http://entities", "--lattice", "http://lattice", "--every", "10m"])
    said = capsys.readouterr()
    assert waited == [600] * 6 and said.out.count("loaded: entity_service 1 added") == 2
    assert lattice.calls.count(("POST", "/api/ns/home/sync")) == 2  # the first run and the last
    for why in ("refused", "hewie ha: error", "entity_members has no proxmox/hewie records, but 1 in Lattice", "2 hours ago"):
        assert said.err.count(why) == 1, why
    assert {m for m, path in lattice.calls if not path.endswith("/sync")} == {"GET"}  # and it never sends the ontology


def test_a_load_with_a_kind_of_thing_gone_waits_for_a_person(
    lattice: _Lattice, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ha = _loader()
    sample = DRILL / "freezer" / "sample" / "ha-lake"
    for f in sample.iterdir():
        (tmp_path / f.name).write_text(f.read_text())
    args = ["--house", "lake", "--from", str(tmp_path), "--lattice", "http://lattice"]
    lattice.has = None
    assert ha.main(args) == 1 and "load it once with --ontology" in capsys.readouterr().err
    lattice.has = {}
    assert ha.main(args) == 0
    (tmp_path / "area_registry.json").write_text("[]")
    before = list(lattice.has["ha_lake"])
    assert ha.main(args) == 1 and "ha_lake has no area records" in capsys.readouterr().err
    assert lattice.has["ha_lake"] == before
    assert ha.main([*args, "--force"]) == 0 and len(lattice.has["ha_lake"]) < len(before)


@pytest.mark.parametrize("extra", [["--ontology", "x"], ["--force"], ["--dry-run"], ["--every", "0s"], ["--every", "soon"]])
def test_a_scheduled_load_takes_no_decisions(extra: list[str]) -> None:
    with pytest.raises(SystemExit):
        _loader().main(["--house", "lake", "--from", "x", "--lattice", "http://lattice", "--every", "10m", *extra])


async def test_a_home_assistant_that_is_starting_is_not_read() -> None:
    import websockets

    ha, state = _loader(), "STARTING"

    async def answer(ws: Any) -> None:
        await ws.send(json.dumps({"type": "auth_required"}))
        await ws.recv()
        await ws.send(json.dumps({"type": "auth_ok"}))
        async for text in ws:
            ask = json.loads(text)
            result = {"state": state, "latitude": 12.5, "longitude": -34.5} if ask["type"] == "get_config" else []
            await ws.send(json.dumps({"id": ask["id"], "success": True, "result": result}))

    async with websockets.serve(answer, "127.0.0.1", 0) as server:
        url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
        with pytest.raises(ha.NotLoaded, match="STARTING"):
            await ha.fetch(url, "t")
        state = "RUNNING"
        reg, at = await ha.fetch(url, "t")
    assert set(reg) == set(ha.REGISTRIES) and at == {"latitude": 12.5, "longitude": -34.5}
    [site] = ha.records("lake", reg, at=at)["records"]
    assert site["attributes"] == at
    assert ha.place({"latitude": 0, "longitude": 0}) == ha.place({"latitude": 12.5}) == ha.place({}) == {}, "nobody has set it"


def test_a_saved_folder_doesnt_say_where_the_house_is(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ha = _loader()

    async def fetch(url: str, token: str) -> Any:
        at = {"latitude": 12.5, "longitude": -34.5}
        zone = {"entity_id": "zone.home", "state": "1", "attributes": {"friendly_name": "Home", **at}}
        return dict.fromkeys(ha.REGISTRIES, []) | {"states": [zone]}, at

    monkeypatch.setattr(ha, "fetch", fetch)
    monkeypatch.setenv("HA_TOKEN", "t")
    assert ha.main(["--house", "lake", "--ha", "ws://ha", "--save", str(tmp_path)]) == 0
    assert {p.stem for p in tmp_path.iterdir()} == set(ha.REGISTRIES)
    assert not any("12.5" in p.read_text() for p in tmp_path.iterdir())


def _field_loader():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("af_register", DRILL / "gas-lift" / "af_register.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["af_register"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_field_register_becomes_one_lattice_source() -> None:
    af = _field_loader()
    src = af.records("northfield", *af.read_dir(DRILL / "gas-lift" / "register"))
    assert src["source"] == "af_northfield"
    recs = {r["key"]: r for r in src["records"]}
    assert recs["element/GLC-B"]["kind"] == "compressor"
    assert recs["element/GL-03"]["identifiers"] == {"af_element": "northfield/GL-03"}
    assert recs["tag/GL-03.casing_p"]["identifiers"] == {"scada_tag": "GL-03.casing_p"}
    assert recs["tag/GL-03.casing_p"]["attributes"]["unit"] == "psi"
    rels = {(r["type"], r["from"], r["to"]) for r in src["relations"]}
    assert ("part_of", "af_northfield:tag/GLC.unit_B_speed", "af_northfield:element/GLC-B") in rels
    assert ("part_of", "af_northfield:element/GLC-B", "af_northfield:element/GLC") in rels
    fed = {r["from"] for r in src["relations"] if r["type"] == "lift_gas_from"}
    assert len(fed) == 24 and "af_northfield:element/GL-07" in fed


def test_field_register_fits_its_ontology() -> None:
    af = _field_loader()
    onto = yaml.safe_load((DRILL / "gas-lift" / "lattice" / "field.yaml").read_text())
    src = af.records("northfield", *af.read_dir(DRILL / "gas-lift" / "register"))
    assert {r["kind"] for r in src["records"]} <= set(onto["kinds"])
    assert {r["type"] for r in src["relations"]} <= set(onto["relations"])
    assert {s for r in src["records"] for s in r.get("identifiers", {})} <= set(onto["identifiers"])


def test_field_assets_are_one_select_per_kind() -> None:
    cfg = yaml.safe_load((DRILL / "gas-lift" / "sigint" / "assets.yaml").read_text())
    assert [a["select"]["kind"] for a in cfg["assets"]] == ["station", "compressor", "well"]


def test_a_house_waits_out_a_delay_though_a_reading_repeats() -> None:
    """Home Assistant sends only changes, so without ``holds`` a fridge that stays at 10.0 isn't seen to have stayed there."""
    cfg = yaml.safe_load((DRILL / "freezer" / "sigint" / "assets.yaml").read_text())
    limits = {(a["id"], role): lim for a in cfg["assets"] for role, lim in a.get("limits", {}).items()}
    assert [k for k, lim in limits.items() if "on_delay" in lim and not lim.get("holds")] == []


@pytest.mark.parametrize("alarms", ALARMS, ids=lambda p: p.parents[1].name)
def test_no_alarm_text_writes_out_a_limit(alarms: Path) -> None:
    """A limit is set in assets.yaml alone, and the page gives it beside the reading. Written in a record or a step too, it
    is wrong as soon as somebody changes the limit."""
    said = [r["summary"] for r in yaml.safe_load(alarms.read_text())["records"]]
    steps = alarms.parent.parent / "setup" / "dispatch.yaml"
    if steps.exists():
        said += [s["title"] for p in yaml.safe_load(steps.read_text()).get("processes", {}).values() for s in p.get("steps", [])]
    assert [t for t in said if re.search(r"\b(below|above|under|over|past)\s+-?\d", t)] == []


def test_the_sensor_named_for_an_area_measures_it() -> None:
    ha = _loader()
    reg = ha.read_dir(DRILL / "freezer" / "sample" / "ha-lake")
    area = next(a for a in reg["area_registry"] if a["area_id"] == "kitchen")
    area |= {"temperature_entity_id": "sensor.kitchen_temperature", "humidity_entity_id": "sensor.gone"}
    got = [r for r in ha.records("lake", reg)["relations"] if r["type"] == "measures"]
    assert got == [
        {"type": "measures", "from": "ha_lake:entity/sensor.kitchen_temperature", "to": "ha_lake:area/kitchen"}
    ]  # one Lattice doesn't have is left out


# -- every drill ------------------------------------------------------------------------------------------------------
SCENARIOS = sorted(p.parent for p in DRILL.glob("*/scenario.yaml"))
TOGETHER = "side-by-side"  # onboards other drills' folders, so it has no assets or alarms of its own
SITES = [p for p in SCENARIOS if p.name != TOGETHER]
PIECES = ("relay", "dispatch", "helm", "seer", "conn")


def _load(path: Path):  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(f"drill_{path.parent.name}_{path.stem}".replace("-", "_"), path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _source(folder: Path) -> tuple[dict, dict]:  # type: ignore[type-arg]
    onto, src = onboard.Site(folder).register() or ({}, {})
    return onto, src


def test_there_are_six_sites_and_one_drill_of_them_together() -> None:
    assert (DRILL / TOGETHER / "scenario.yaml").exists()
    assert [p.name for p in SITES] == ["freezer", "gas-lift", "outage", "pad", "shift-change", "tower"]


@pytest.mark.parametrize("folder", SCENARIOS, ids=lambda p: p.name)
def test_a_drill_is_self_contained(folder: Path) -> None:
    spec = yaml.safe_load((folder / "scenario.yaml").read_text())
    assert (folder / "drill.py").exists() and (folder / "README.md").exists()
    if folder in SITES:
        assert (folder / "sigint" / "assets.yaml").exists() and (folder / "sigint" / "alarms.yaml").exists()
    for piece in PIECES:
        if piece in spec["ports"]:
            text = (folder / "config" / f"{piece}.yaml").read_text()
            assert "${SRC}" not in text and "../" not in text, f"{piece}.yaml reaches outside the drill"
            assert str(spec["ports"][piece]) in text, f"{piece}.yaml doesn't serve on its scenario port"
    ports = [p for k, p in spec["ports"].items()] + [v for k, v in (spec.get("leaf") or {}).items() if k != "site"]
    assert len(ports) == len(set(ports))


@pytest.mark.parametrize("folder", SCENARIOS, ids=lambda p: p.name)
def test_a_drills_nodes_start_with_nothing_about_the_site(folder: Path) -> None:
    dispatch = yaml.safe_load((folder / "config" / "dispatch.yaml").read_text())
    assert not {"processes", "triggers", "roles"} & set(dispatch)
    assert "rotas" not in dispatch["on_call"] and not {"escalation", "events"} & set(dispatch["paging"])
    if (folder / "config" / "helm.yaml").exists():
        assert not {"policies", "routes", "roles"} & set(yaml.safe_load((folder / "config" / "helm.yaml").read_text()))


def test_drills_can_run_side_by_side() -> None:
    seen: dict[int, str] = {}
    for folder in SCENARIOS:
        spec = yaml.safe_load((folder / "scenario.yaml").read_text())
        for p in [*spec["ports"].values(), *[v for k, v in (spec.get("leaf") or {}).items() if k != "site"]]:
            assert p not in seen, f"{folder.name} and {seen[p]} both use port {p}"
            seen[p] = folder.name


@pytest.mark.parametrize("folder", SCENARIOS, ids=lambda p: p.name)
def test_a_drills_register_fits_its_ontology(folder: Path) -> None:
    onto, src = _source(folder)
    assert {r["kind"] for r in src["records"]} <= set(onto["kinds"])
    assert {r["type"] for r in src["relations"]} <= set(onto["relations"])
    assert {s for r in src["records"] for s in r.get("identifiers", {})} <= set(onto["identifiers"])


@pytest.mark.parametrize("folder", SITES, ids=lambda p: p.name)
def test_a_drills_assets_and_lessons_name_its_register(folder: Path) -> None:
    _, src = _source(folder)
    refs = {
        f"{scheme}={v}"
        for r in src["records"]
        for scheme, vals in r.get("identifiers", {}).items()
        for v in (vals if isinstance(vals, list) else [vals])
    }
    assets = yaml.safe_load((folder / "sigint" / "assets.yaml").read_text())["assets"]
    kinds = {r["kind"] for r in src["records"]}
    for a in assets:
        sel = dict(a.get("select") or {})
        assert sel.pop("kind", None) in kinds | {None}
        assert {a.get("entity") or a.get("place"), *sel.values()} - {None} <= refs
    lessons = folder / "seer" / "lessons.yaml"
    if lessons.exists():
        for le in yaml.safe_load(lessons.read_text())["lessons"]:
            assert set(le["entities"]) <= refs, le["title"]


@pytest.mark.parametrize("folder", SITES, ids=lambda p: p.name)
def test_a_drills_alarm_records_load(folder: Path) -> None:
    records = yaml.safe_load((folder / "sigint" / "alarms.yaml").read_text())["records"]
    assert records and all(r["id"] and r["match"] for r in records)


def test_relay_carries_every_pieces_kinds() -> None:
    docs = [yaml.safe_load(f.read_text()) for f in (DRILL.parent / "examples" / "kinds").glob("*.yaml")]
    kinds = {k["kind"].split(".")[0] for d in docs for k in d.get("kinds", [d])}
    assert {"sigint", "lattice", "work", "control", "agents"} <= kinds


def test_the_generic_register_names_tags_by_element_and_attribute() -> None:
    reg = _load(DRILL.parent / "tools" / "register.py")
    src = reg.load("harbor", DRILL / "tower" / "register")
    recs = {r["key"]: r for r in src["records"]}
    assert recs["element/GS-28R"]["identifiers"] == {"element": "harbor/GS-28R"}
    assert recs["tag/GS-28R.ddm"]["identifiers"] == {"tag": "GS-28R.ddm"}
    rels = {(r["type"], r["from"], r["to"]) for r in src["relations"]}
    assert ("serves", "register_harbor:element/GS-28R", "register_harbor:element/RWY-28R") in rels
    assert ("part_of", "register_harbor:element/RWY-28R", "register_harbor:site") in rels


def test_the_generic_register_refuses_a_relation_to_nothing(tmp_path: Path) -> None:
    reg = _load(DRILL.parent / "tools" / "register.py")
    (tmp_path / "elements.csv").write_text("element,kind,parent,serves\nA,navaid,,NOPE\n")
    (tmp_path / "attributes.csv").write_text("element,attribute,tag,unit\n")
    with pytest.raises(ValueError, match="NOPE"):
        reg.load("x", tmp_path)


def test_a_register_says_what_is_known_of_its_things(tmp_path: Path) -> None:
    reg = _load(DRILL.parent / "tools" / "register.py")
    (tmp_path / "elements.csv").write_text("element,kind,parent,description\nA,line,,To the shed\n")
    (tmp_path / "attributes.csv").write_text("element,attribute,tag,unit\n")

    def says(*rows: str) -> dict[str, Any]:
        (tmp_path / "details.csv").write_text("\n".join(["element,detail,value,unit", *rows]) + "\n")
        return {r["name"]: r.get("attributes") for r in reg.load("s", tmp_path)["records"]}

    wall = {"value": 0.322, "unit": "in"}
    assert says("A,wall,0.322,in", 'A,grade,"""X52""",')["s/A"] == {
        "description": "To the shed",
        "wall": wall,
        "grade": {"value": "X52"},
    }
    for wrong, why in (
        (["A,wall,1,in", "A,wall,2,in"], "wall twice"),
        (["A,description,1,"], "description twice"),
        (["A,grade,X52,"], "isn't JSON"),
        (["C,wall,1,in"], "details.csv: C not in elements.csv"),
    ):
        with pytest.raises(ValueError, match=why):
            says(*wrong)


def test_a_register_says_what_people_call_a_reading(tmp_path: Path) -> None:
    reg = _load(DRILL.parent / "tools" / "register.py")
    (tmp_path / "elements.csv").write_text("element,kind,parent\nA,dryer,\nB,mast,\n")
    (tmp_path / "attributes.csv").write_text("element,attribute,tag,unit\nA,temp,A.temp,F\nB,temp,B.temp,F\nA,level,A.level,%\n")
    (tmp_path / "labels.csv").write_text("attribute,label\ntemp,reboiler temperature\nB.temp,air temperature\n")
    called = {r["name"]: r["attributes"].get("label") for r in reg.load("s", tmp_path)["records"] if r["kind"] == "tag"}
    assert called == {"s/A.temp": "reboiler temperature", "s/B.temp": "air temperature", "s/A.level": None}
    (tmp_path / "labels.csv").write_text("attribute,label\nwet,water in the gas\n")
    with pytest.raises(ValueError, match="labels.csv: wet not in attributes.csv"):
        reg.load("s", tmp_path)


def test_a_register_says_where_its_things_are(tmp_path: Path) -> None:
    reg = _load(DRILL.parent / "tools" / "register.py")
    (tmp_path / "elements.csv").write_text("element,kind,parent\nA,shed,\nB,pump,A\n")
    (tmp_path / "attributes.csv").write_text("element,attribute,tag,unit\n")
    point = {"type": "Point", "coordinates": [-103.5, 31.8]}

    def says(*elements: str | None) -> dict[str, Any]:
        found = [{"type": "Feature", "properties": {"element": e}, "geometry": point} for e in elements]
        (tmp_path / "places.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": found}))
        return {r["name"]: r.get("attributes") for r in reg.load("s", tmp_path)["records"]}

    assert says("B") == {"S": None, "s/A": {}, "s/B": {"geometry": point}}
    for wrong, why in ((["B", "B"], "two places"), ([None], "names no element"), (["C"], "C not in elements.csv")):
        with pytest.raises(ValueError, match=why):
            says(*wrong)
