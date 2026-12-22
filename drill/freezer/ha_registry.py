"""Load a house's Home Assistant registries into Lattice's ``home`` namespace (issue #46).

Home Assistant knows what exists at a house: its floors, areas, devices and entities. This reads its four registries
(and the current states, for each entity's device class and unit) and sends them to Lattice as one source's full
set, ``ha_<house>``, so Lattice holds the house and everything in it under stable ids. Run it again whenever devices
change; it is a full set, so a device removed from HA retires in Lattice.

    # from a live Home Assistant (a long-lived token in HA_TOKEN), into Lattice (a write token in LATTICE_TOKEN)
    python drill/freezer/ha_registry.py --house lake --ha ws://homeassistant.local:8123/api/websocket \\
        --lattice http://lake-nuc:8095

    # from saved registries (what --save writes), as the tests and the drill do
    python drill/freezer/ha_registry.py --house lake --from drill/freezer/sample/ha-lake --lattice http://localhost:8095

    # see what would change, and change nothing
    python drill/freezer/ha_registry.py --house lake --from drill/freezer/sample/ha-lake --lattice http://localhost:8095 --dry-run

Every key and identifier is qualified with the house (``lake/sensor.chest_freezer_temperature``), so the two
houses never mix. The ontology is ``drill/freezer/lattice/home.yaml``; ``--ontology`` creates the namespace with it first.

Where the homelab entity service's things are loaded (``entity_service.py``, issue #155), they are the base: this adds
what they lack (device classes, units, network addresses, an area's named sensors, whatever the entity service leaves
out) and doesn't say again where a thing is. Load that first, then this. Where the two put a device in different areas,
its entities stay in Home Assistant's, and the load lists them.

Only reads Home Assistant; writes only to Lattice.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
import yaml

Placed = dict[tuple[str, str], str | None]  # an identifier -> the area its thing is in

REGISTRIES = {
    "floor_registry": "config/floor_registry/list",
    "area_registry": "config/area_registry/list",
    "device_registry": "config/device_registry/list",
    "entity_registry": "config/entity_registry/list",
    "states": "get_states",
}


async def fetch(url: str, token: str) -> dict[str, list[dict[str, Any]]]:
    """The four registries and the states, from Home Assistant's WebSocket API."""
    import websockets

    out: dict[str, list[dict[str, Any]]] = {}
    async with websockets.connect(url, max_size=64 * 2**20) as ws:
        hello = json.loads(await ws.recv())
        if hello.get("type") != "auth_required":
            raise RuntimeError(f"unexpected greeting from Home Assistant: {hello}")
        await ws.send(json.dumps({"type": "auth", "access_token": token}))
        auth = json.loads(await ws.recv())
        if auth.get("type") != "auth_ok":
            raise RuntimeError(f"Home Assistant refused the token: {auth.get('message', auth)}")
        for i, (name, command) in enumerate(REGISTRIES.items(), start=1):
            await ws.send(json.dumps({"id": i, "type": command}))
            while True:
                msg = json.loads(await ws.recv())
                if msg.get("id") == i:
                    break
            if not msg.get("success"):
                raise RuntimeError(f"{command}: {msg.get('error')}")
            out[name] = msg["result"]
    return out


def read_dir(path: str | Path) -> dict[str, list[dict[str, Any]]]:
    """Registries saved as ``<name>.json`` (what ``--save`` writes)."""
    p = Path(path)
    return {name: json.loads((p / f"{name}.json").read_text()) if (p / f"{name}.json").exists() else [] for name in REGISTRIES}


def records(
    house: str, reg: dict[str, list[dict[str, Any]]], label: str | None = None, placed: Placed | None = None
) -> dict[str, Any]:
    """One Lattice source (``ha_<house>``) with every floor, area, device and entity, and how they connect.

    ``placed`` is what the entity service already has, and the area it gives each thing. Where those are, and what they
    are part of, is left to it. When it has a device in another area than Home Assistant does, the device's entities still
    say they are in Home Assistant's: Sigint finds a room's sensor by its area, and must not lose it to a moved or merged
    thing."""
    placed = placed or {}
    src = f"ha_{house}"
    recs: list[dict[str, Any]] = []
    rels: list[dict[str, Any]] = []

    def ref(key: str) -> str:
        return f"{src}:{key}"

    def rel(rtype: str, a: str, b: str) -> None:
        rels.append({"type": rtype, "from": ref(a), "to": ref(b)})

    def known(scheme: str, value: str) -> bool:
        return (scheme, f"{house}/{value}") in placed

    recs.append({"key": "site", "kind": "site", "name": label or house.title(), "identifiers": {"ha_site": house}})
    for f in reg.get("floor_registry", []):
        key = f"floor/{f['floor_id']}"
        recs.append(
            {
                "key": key,
                "kind": "floor",
                "name": f"{house}/{f['name']}",
                "identifiers": {"ha_floor": f"{house}/{f['floor_id']}", "floor_name": f"{house}/{f['name']}"},
                "attributes": {"level": f.get("level")} if f.get("level") is not None else {},
            }
        )
        if not known("floor_name", f["name"]):
            rel("part_of", key, "site")
    floors = {f["floor_id"] for f in reg.get("floor_registry", [])}
    areas = set()
    for a in reg.get("area_registry", []):
        key = f"area/{a['area_id']}"
        areas.add(a["area_id"])
        recs.append(
            {
                "key": key,
                "kind": "area",
                "name": f"{house}/{a['name']}",
                "identifiers": {"ha_area": f"{house}/{a['area_id']}", "area_name": f"{house}/{a['name']}"},
            }
        )
        if not known("area_name", a["name"]):
            rel("part_of", key, f"floor/{a['floor_id']}" if a.get("floor_id") in floors else "site")
    area_names = {a["area_id"]: a["name"] for a in reg.get("area_registry", [])}
    devices = set()
    own_area: dict[str, str] = {}  # device -> its area in Home Assistant, when the entity service has it elsewhere
    for d in reg.get("device_registry", []):
        if d.get("disabled_by"):
            continue
        key = f"device/{d['id']}"
        devices.add(d["id"])
        ids: dict[str, Any] = {"ha_device": f"{house}/{d['id']}"}
        macs = [c[1] for c in d.get("connections") or [] if c and c[0] == "mac"]
        if macs:
            ids["mac"] = macs
        zig = [i[1] for i in d.get("identifiers") or [] if i and i[0] == "zha"]
        if zig:
            ids["zigbee"] = zig
        attrs = {k: d.get(k) for k in ("manufacturer", "model", "entry_type") if d.get(k)}
        recs.append(
            {
                "key": key,
                "kind": "device",
                "name": f"{house}/{d.get('name_by_user') or d.get('name') or d['id']}",
                "identifiers": ids,
                "attributes": {"house": house, **attrs},
            }
        )
        if not known("ha_device", d["id"]):
            rel("located_in", key, f"area/{d['area_id']}" if d.get("area_id") in areas else "site")
        elif d.get("area_id") in areas and not same_name(
            placed["ha_device", f"{house}/{d['id']}"], f"{house}/{area_names[d['area_id']]}"
        ):
            own_area[d["id"]] = d["area_id"]
    states = {s["entity_id"]: s for s in reg.get("states", [])}
    for e in reg.get("entity_registry", []):
        if e.get("disabled_by"):
            continue
        eid = e["entity_id"]
        key = f"entity/{eid}"
        attrs_state = (states.get(eid) or {}).get("attributes") or {}
        dc = e.get("device_class") or e.get("original_device_class") or attrs_state.get("device_class")
        attrs = {
            "house": house,
            "domain": eid.split(".", 1)[0],
            "platform": e.get("platform"),
            "device_class": dc,
            "unit": attrs_state.get("unit_of_measurement"),
            "category": e.get("entity_category"),
        }
        name = e.get("name") or e.get("original_name") or attrs_state.get("friendly_name") or eid
        recs.append(
            {
                "key": key,
                "kind": "entity",
                "name": f"{house}/{name}",
                "identifiers": {"ha_entity": f"{house}/{eid}"},
                "attributes": {k: v for k, v in attrs.items() if v not in (None, "")},
            }
        )
        here = known("ha_entity", eid)
        if e.get("device_id") in devices and not here:
            rel("part_of", key, f"device/{e['device_id']}")
        area = e.get("area_id") if e.get("area_id") in areas else own_area.get(e.get("device_id") or "")
        if area:  # an entity's own area, which the entity service doesn't have
            rel("located_in", key, f"area/{area}")
        elif e.get("device_id") not in devices and not here:
            rel("located_in", key, "site")
    keys = {r["key"] for r in recs}
    for a in reg.get("area_registry", []):  # the sensors a person named for the area (Settings > Areas > edit)
        for named in (a.get("temperature_entity_id"), a.get("humidity_entity_id")):
            if named and f"entity/{named}" in keys:
                rel("measures", f"entity/{named}", f"area/{a['area_id']}")
    return {"source": src, "records": recs, "relations": rels}


def moved(house: str, reg: dict[str, list[dict[str, Any]]], placed: Placed) -> list[str]:
    """Each device the entity service has in another area than Home Assistant does, for a person to settle."""
    names = {a["area_id"]: f"{house}/{a['name']}" for a in reg.get("area_registry", [])}
    out = []
    for d in reg.get("device_registry", []):
        ref, here = ("ha_device", f"{house}/{d['id']}"), names.get(d.get("area_id") or "")
        if d.get("disabled_by") or ref not in placed or not here or same_name(placed[ref], here):
            continue
        there = placed[ref] or "no area"
        out.append(f"{d.get('name_by_user') or d.get('name')}: {here} in Home Assistant, {there} in the entity service")
    return out


def load(house: str, folder: str | Path) -> dict[str, Any]:
    """The drill kit's entry point: the saved registries in ``folder`` as one Lattice source."""
    return records(house, read_dir(folder))


def same_name(a: str | None, b: str) -> bool:
    """Two area names, compared as the ontology's ``area_name`` compares them."""
    return a is not None and " ".join(a.lower().split()) == " ".join(b.lower().split())


def placed_by(
    lattice: str, ns: str, source: str = "entity_service", token: str | None = None, *, client: httpx.Client | None = None
) -> Placed:
    """The identifiers of every record ``source`` has in Lattice, each with the name of the area its record is in, or
    None when it is in none. Empty when the namespace isn't there yet."""
    c = client or httpx.Client(timeout=60)
    headers = {"Authorization": f"Bearer {token}"} if token else {}

    def rows(what: str, **params: Any) -> list[dict[str, Any]]:
        got: list[dict[str, Any]] = []
        while True:
            params |= {"limit": 1000, "offset": len(got)}
            r = c.get(f"{lattice}/api/ns/{ns}/{what}", params=params, headers=headers)
            if r.status_code == 404:
                return got
            r.raise_for_status()
            page = r.json()
            got += page[what]
            if not page[what] or len(got) >= page["total"]:
                return got

    recs = rows("records", source=source)
    if not recs:
        return {}
    areas = {f"{source}:{r['key']}": r["name"] for r in recs if r["kind"] == "area"}
    area_of = {x["from"]: areas.get(x["to"]) for x in rows("relations", type="located_in") if x["source"] == source}
    return {(scheme, value): area_of.get(f"{source}:{r['key']}") for r in recs for scheme, value in r["identifiers"]}


def send(
    lattice: str,
    ns: str,
    source: dict[str, Any] | list[dict[str, Any]],
    token: str | None = None,
    *,
    dry_run: bool = False,
    ontology: str | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Sync the source (or several, resolved together); with ``ontology`` create the namespace or update its ontology first."""
    c = client or httpx.Client(timeout=60)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if ontology:
        onto = yaml.safe_load(Path(ontology).read_text())
        r = c.get(f"{lattice}/api/ns/{ns}", headers=headers)
        if r.status_code == 404:
            r = c.put(f"{lattice}/api/ns/{ns}", json={"ontology": onto}, headers=headers)
        else:
            r = c.put(f"{lattice}/api/ns/{ns}/ontology", json=onto, headers=headers)
        r.raise_for_status()
    r = c.post(
        f"{lattice}/api/ns/{ns}/sync",
        json={"sources": source if isinstance(source, list) else [source], "dry_run": dry_run},
        headers=headers,
    )
    r.raise_for_status()
    out: dict[str, Any] = r.json()
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--house", required=True, help="the house, as in Relay's sites (lake, hewie)")
    p.add_argument("--label", help="the house's display name (default: the house, capitalized)")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--ha", help="Home Assistant's WebSocket URL; the token comes from HA_TOKEN")
    src.add_argument("--from", dest="from_dir", help="a folder of saved registries")
    p.add_argument("--save", help="also save what was read to this folder")
    p.add_argument("--lattice", help="Lattice's URL; the token comes from LATTICE_TOKEN (omit to print the records)")
    p.add_argument("--ns", default="home", help="the namespace (default home)")
    p.add_argument("--ontology", help="create or update the namespace with this ontology first")
    p.add_argument("--dry-run", action="store_true", help="ask Lattice what would change, and change nothing")
    a = p.parse_args(argv)
    if a.ha:
        token = os.environ.get("HA_TOKEN")
        if not token:
            p.error("set HA_TOKEN to a long-lived access token")
        reg = asyncio.run(fetch(a.ha, token))
    else:
        reg = read_dir(a.from_dir)
    if a.save:
        Path(a.save).mkdir(parents=True, exist_ok=True)
        for name, rows in reg.items():
            (Path(a.save) / f"{name}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    placed = placed_by(a.lattice, a.ns, token=os.environ.get("LATTICE_TOKEN")) if a.lattice else {}
    source = records(a.house, reg, a.label, placed)
    for line in moved(a.house, reg, placed):
        print(line, file=sys.stderr)
    if not a.lattice:
        json.dump(source, sys.stdout, indent=1, ensure_ascii=False)
        print()
        return 0
    out = send(a.lattice, a.ns, source, os.environ.get("LATTICE_TOKEN"), dry_run=a.dry_run, ontology=a.ontology)
    print(json.dumps(out.get("sources", out), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
