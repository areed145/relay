"""The drills in drill/<scenario>: each one self-contained, its register fitting its ontology, its configs whole."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

DRILL = Path(__file__).resolve().parents[1] / "drill"
sys.path.insert(0, str(DRILL.parent / "tools"))
import onboard  # noqa: E402


def _loader():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("ha_registry", DRILL / "freezer" / "ha_registry.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ha_registry"] = mod
    spec.loader.exec_module(mod)
    return mod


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


def _kitchen() -> tuple[Any, dict[str, Any], str]:
    """The registry loader, the sample registry, and its kitchen sensor's device id."""
    ha = _loader()
    reg = ha.read_dir(DRILL / "freezer" / "sample" / "ha-lake")
    return ha, reg, next(d["id"] for d in reg["device_registry"] if d["name"] == "Kitchen Sensor")


def _links(source: dict[str, Any]) -> set[tuple[str, str, str]]:
    return {(r["type"], r["from"].split(":", 1)[1], r["to"].split(":", 1)[1]) for r in source["relations"]}


def test_the_registry_leaves_places_to_the_entity_service() -> None:
    ha, reg, sensor = _kitchen()
    eid = "sensor.kitchen_temperature"
    next(a for a in reg["area_registry"] if a["area_id"] == "kitchen")["temperature_entity_id"] = eid
    placed = {
        ("ha_device", f"lake/{sensor}"): "lake/kitchen",  # names are compared as Lattice does, whatever their case
        ("ha_entity", f"lake/{eid}"): None,
        ("area_name", "lake/Kitchen"): None,
        ("floor_name", "lake/Main"): None,
        ("area_name", "hewie/Garage"): None,  # another house's
    }
    whole, added = ha.records("lake", reg), ha.records("lake", reg, placed=placed)
    assert added["records"] == whole["records"]  # every id and attribute is still there
    assert _links(added) <= _links(whole)
    assert {x[:2] for x in _links(whole) - _links(added)} == {
        ("located_in", f"device/{sensor}"),
        ("part_of", f"entity/{eid}"),
        ("part_of", "area/kitchen"),
        ("part_of", "floor/main"),
    }
    assert ("measures", f"entity/{eid}", "area/kitchen") in _links(added)
    assert ha.moved("lake", reg, placed) == []


@pytest.mark.parametrize("elsewhere", ["lake/Garage", "lake/Kitchen and Dining", None])
def test_a_rooms_sensor_stays_in_it_when_its_thing_is_elsewhere(elsewhere: str | None) -> None:
    ha, reg, sensor = _kitchen()
    placed = {("ha_device", f"lake/{sensor}"): elsewhere, ("ha_entity", "lake/sensor.kitchen_temperature"): None}
    links = _links(ha.records("lake", reg, placed=placed))
    assert ("located_in", "entity/sensor.kitchen_temperature", "area/kitchen") in links
    assert not any(x[:2] == ("located_in", f"device/{sensor}") for x in links)  # the thing itself is in one place
    assert ha.moved("lake", reg, placed) == [
        f"Kitchen Sensor: lake/Kitchen in Home Assistant, {elsewhere or 'no area'} in the entity service"
    ]
    next(e for e in reg["entity_registry"] if e["entity_id"] == "sensor.kitchen_temperature")["area_id"] = "utility"
    links = _links(ha.records("lake", reg, placed=placed))
    assert ("located_in", "entity/sensor.kitchen_temperature", "area/utility") in links  # its own area comes first


def test_the_registry_load_asks_lattice_what_is_placed(monkeypatch: pytest.MonkeyPatch) -> None:
    ha, _, sensor = _kitchen()
    es = _entity_loader()
    state = _entity_state()
    cam = state["things"][0]  # the kitchen sensor is one of the yard camera's two devices
    cam["members"][0]["key"] = cam["entity_list"][0]["device"] = sensor
    things = es.records(es.slim(state))[0]

    def answer(request: httpx.Request) -> httpx.Response:
        what = request.url.path.rsplit("/", 1)[-1]
        rows = [{**r, "source": "entity_service"} for r in things[what]]
        if what == "records":
            assert request.url.params["source"] == "entity_service"
            rows = [{**r, "identifiers": [[s, v] for s, vs in r["identifiers"].items() for v in es_list(vs)]} for r in rows]
        else:
            rows = [r for r in rows if r["type"] == request.url.params["type"]]
        start = int(request.url.params["offset"])
        return httpx.Response(200, json={"total": len(rows), what: rows[start : start + 2]})  # a server with small pages

    def es_list(v: Any) -> list[str]:
        return v if isinstance(v, list) else [v]

    with httpx.Client(transport=httpx.MockTransport(answer)) as c:
        placed = ha.placed_by("http://lattice", "home", client=c)
    assert placed["ha_device", f"lake/{sensor}"] == "lake/Yard" and placed["ha_device", "lake/ping1"] is None
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(404))) as c:
        assert ha.placed_by("http://lattice", "new", client=c) == {}

    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(ha, "placed_by", lambda *a, **kw: placed)
    monkeypatch.setattr(ha, "send", lambda lattice, ns, source, *a, **kw: sent.append(source) or {})
    folder = str(DRILL / "freezer" / "sample" / "ha-lake")
    assert ha.main(["--house", "lake", "--from", folder, "--lattice", "http://lattice"]) == 0
    assert not any(x[:2] == ("located_in", f"device/{sensor}") for x in _links(sent[0]))
    assert ("located_in", "entity/sensor.kitchen_temperature", "area/kitchen") in _links(sent[0])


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


def test_there_are_five_drills() -> None:
    assert [p.name for p in SCENARIOS] == ["freezer", "gas-lift", "outage", "shift-change", "tower"]


@pytest.mark.parametrize("folder", SCENARIOS, ids=lambda p: p.name)
def test_a_drill_is_self_contained(folder: Path) -> None:
    spec = yaml.safe_load((folder / "scenario.yaml").read_text())
    assert (folder / "drill.py").exists() and (folder / "README.md").exists()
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


@pytest.mark.parametrize("folder", SCENARIOS, ids=lambda p: p.name)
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


@pytest.mark.parametrize("folder", SCENARIOS, ids=lambda p: p.name)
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
