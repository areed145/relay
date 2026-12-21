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
