"""The home stack's Home Assistant registry loader (stack/ha_registry.py), on the sample registries."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import yaml

STACK = Path(__file__).resolve().parents[1] / "stack"


def _loader():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("ha_registry", STACK / "ha_registry.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ha_registry"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_registry_becomes_one_lattice_source() -> None:
    ha = _loader()
    src = ha.records("lake", ha.read_dir(STACK / "sample" / "ha-lake"))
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
    onto = yaml.safe_load((STACK / "lattice" / "home.yaml").read_text())
    src = ha.records("lake", ha.read_dir(STACK / "sample" / "ha-lake"))
    assert {r["kind"] for r in src["records"]} <= set(onto["kinds"])
    assert {r["type"] for r in src["relations"]} <= set(onto["relations"])
    schemes = {s for r in src["records"] for s in r.get("identifiers", {})}
    assert schemes <= set(onto["identifiers"])


def _field_loader():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("af_register", STACK / "field" / "af_register.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["af_register"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_field_register_becomes_one_lattice_source() -> None:
    af = _field_loader()
    src = af.records("northfield", *af.read_dir(STACK / "field" / "sample" / "af-northfield"))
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
    onto = yaml.safe_load((STACK / "field" / "lattice" / "field.yaml").read_text())
    src = af.records("northfield", *af.read_dir(STACK / "field" / "sample" / "af-northfield"))
    assert {r["kind"] for r in src["records"]} <= set(onto["kinds"])
    assert {r["type"] for r in src["relations"]} <= set(onto["relations"])
    assert {s for r in src["records"] for s in r.get("identifiers", {})} <= set(onto["identifiers"])


def test_field_assets_name_elements_in_the_register() -> None:
    af = _field_loader()
    elements, _ = af.read_dir(STACK / "field" / "sample" / "af-northfield")
    names = {f"af_element=northfield/{e['element']}" for e in elements}
    cfg = yaml.safe_load((STACK / "field" / "sigint" / "assets.yaml").read_text())
    assert {a["entity"] for a in cfg["assets"]} <= names and len(cfg["assets"]) == 28
