"""The drills in drill/<scenario>: each one self-contained, its register fitting its ontology, its configs whole."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

DRILL = Path(__file__).resolve().parents[1] / "drill"
KIT = DRILL / "kit"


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


def test_field_assets_name_elements_in_the_register() -> None:
    af = _field_loader()
    elements, _ = af.read_dir(DRILL / "gas-lift" / "register")
    names = {f"af_element=northfield/{e['element']}" for e in elements}
    cfg = yaml.safe_load((DRILL / "gas-lift" / "sigint" / "assets.yaml").read_text())
    assert {a["entity"] for a in cfg["assets"]} <= names and len(cfg["assets"]) == 28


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
    spec = yaml.safe_load((folder / "scenario.yaml").read_text())
    lat = spec["lattice"]
    mod = _load(folder / lat.get("loader", "../kit/register.py"))
    return spec, mod.load(lat.get("site", spec["site"]), folder / lat["register"])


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


def test_drills_can_run_side_by_side() -> None:
    seen: dict[int, str] = {}
    for folder in SCENARIOS:
        spec = yaml.safe_load((folder / "scenario.yaml").read_text())
        for p in [*spec["ports"].values(), *[v for k, v in (spec.get("leaf") or {}).items() if k != "site"]]:
            assert p not in seen, f"{folder.name} and {seen[p]} both use port {p}"
            seen[p] = folder.name


@pytest.mark.parametrize("folder", SCENARIOS, ids=lambda p: p.name)
def test_a_drills_register_fits_its_ontology(folder: Path) -> None:
    spec, src = _source(folder)
    onto = yaml.safe_load((folder / spec["lattice"]["ontology"]).read_text())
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
    reg = _load(KIT / "register.py")
    src = reg.load("harbor", DRILL / "tower" / "register")
    recs = {r["key"]: r for r in src["records"]}
    assert recs["element/GS-28R"]["identifiers"] == {"element": "harbor/GS-28R"}
    assert recs["tag/GS-28R.ddm"]["identifiers"] == {"tag": "GS-28R.ddm"}
    rels = {(r["type"], r["from"], r["to"]) for r in src["relations"]}
    assert ("serves", "register_harbor:element/GS-28R", "register_harbor:element/RWY-28R") in rels
    assert ("part_of", "register_harbor:element/RWY-28R", "register_harbor:site") in rels


def test_the_generic_register_refuses_a_relation_to_nothing(tmp_path: Path) -> None:
    reg = _load(KIT / "register.py")
    (tmp_path / "elements.csv").write_text("element,kind,parent,serves\nA,navaid,,NOPE\n")
    (tmp_path / "attributes.csv").write_text("element,attribute,tag,unit\n")
    with pytest.raises(ValueError, match="NOPE"):
        reg.load("x", tmp_path)
