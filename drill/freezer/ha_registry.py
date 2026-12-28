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

    # keep it loaded: again every 10 minutes, until stopped (what deploy/'s ha-registry-sync runs)
    python drill/freezer/ha_registry.py --house lake --ha ws://homeassistant.local:8123/api/websocket \\
        --lattice http://lake-nuc:8095 --every 10m

    # see what would change, and change nothing
    python drill/freezer/ha_registry.py --house lake --from drill/freezer/sample/ha-lake --lattice http://localhost:8095 --dry-run

Every key and identifier is qualified with the house (``lake/sensor.chest_freezer_temperature``), so the two
houses never mix. The ontology is ``drill/freezer/lattice/home.yaml``; ``--ontology`` creates the namespace with it first.

The house itself gets the latitude and longitude that Home Assistant has for it, for Conn's map. They go to Lattice and nowhere
else: ``--save`` leaves them out, so that a saved folder doesn't say where someone lives.

A read that fails changes nothing in Lattice, and neither does one that comes back with too little: Home Assistant still
starting, every device or area of a kind gone, or a fifth of the records. ``--force`` loads the last two when they are true.

Only reads Home Assistant; writes only to Lattice.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import yaml

REGISTRIES = {
    "floor_registry": "config/floor_registry/list",
    "area_registry": "config/area_registry/list",
    "device_registry": "config/device_registry/list",
    "entity_registry": "config/entity_registry/list",
    "states": "get_states",
}
READ_TIMEOUT = 120  # seconds for all of it: a Home Assistant that takes the connection and goes silent is a failed read
MIN_RATIO = 0.8  # Lattice refuses a load with less than this share of the records the source has there


Registries = dict[str, list[dict[str, Any]]]


class NotLoaded(Exception):
    """Nothing was sent to Lattice, and why."""


def place(config: dict[str, Any]) -> dict[str, float]:
    """Where Home Assistant says the house is. Empty when it doesn't, or when nobody has set it: that is 0, 0."""
    at = {k: config.get(k) for k in ("latitude", "longitude")}
    said = {k: float(v) for k, v in at.items() if isinstance(v, int | float)}
    return said if len(said) == 2 and any(said.values()) else {}


async def fetch(url: str, token: str) -> tuple[Registries, dict[str, float]]:
    """The four registries and the states, from Home Assistant's WebSocket API, and the house's place."""
    import websockets

    out: Registries = {}
    at: dict[str, float] = {}
    async with asyncio.timeout(READ_TIMEOUT), websockets.connect(url, max_size=64 * 2**20) as ws:
        hello = json.loads(await ws.recv())
        if hello.get("type") != "auth_required":
            raise RuntimeError(f"unexpected greeting from Home Assistant: {hello}")
        await ws.send(json.dumps({"type": "auth", "access_token": token}))
        auth = json.loads(await ws.recv())
        if auth.get("type") != "auth_ok":
            raise RuntimeError(f"Home Assistant refused the token: {auth.get('message', auth)}")
        for i, (name, command) in enumerate({"config": "get_config", **REGISTRIES}.items(), start=1):
            await ws.send(json.dumps({"id": i, "type": command}))
            while True:
                msg = json.loads(await ws.recv())
                if msg.get("id") == i:
                    break
            if not msg.get("success"):
                raise RuntimeError(f"{command}: {msg.get('error')}")
            if name != "config":
                out[name] = msg["result"]
            elif (state := msg["result"].get("state", "RUNNING")) != "RUNNING":  # its entities aren't all there yet
                raise NotLoaded(f"Home Assistant is {state}, not RUNNING")
            else:
                at = place(msg["result"])
    return out, at


def read_dir(path: str | Path) -> dict[str, list[dict[str, Any]]]:
    """Registries saved as ``<name>.json`` (what ``--save`` writes)."""
    p = Path(path)
    return {name: json.loads((p / f"{name}.json").read_text()) if (p / f"{name}.json").exists() else [] for name in REGISTRIES}


def records(house: str, reg: Registries, label: str | None = None, at: dict[str, float] | None = None) -> dict[str, Any]:
    """One Lattice source (``ha_<house>``) with every floor, area, device and entity, and how they connect."""
    src = f"ha_{house}"
    recs: list[dict[str, Any]] = []
    rels: list[dict[str, Any]] = []

    def ref(key: str) -> str:
        return f"{src}:{key}"

    def rel(rtype: str, a: str, b: str) -> None:
        rels.append({"type": rtype, "from": ref(a), "to": ref(b)})

    site = {"key": "site", "kind": "site", "name": label or house.title(), "identifiers": {"ha_site": house}}
    recs.append(site | ({"attributes": at} if at else {}))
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
        rel("part_of", key, f"floor/{a['floor_id']}" if a.get("floor_id") in floors else "site")
    devices = set()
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
        rel("located_in", key, f"area/{d['area_id']}" if d.get("area_id") in areas else "site")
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
        if e.get("device_id") in devices:
            rel("part_of", key, f"device/{e['device_id']}")
        if e.get("area_id") in areas:
            rel("located_in", key, f"area/{e['area_id']}")
        elif e.get("device_id") not in devices:
            rel("located_in", key, "site")
    known = {r["key"] for r in recs}
    for a in reg.get("area_registry", []):  # the sensors a person named for the area (Settings > Areas > edit)
        for named in (a.get("temperature_entity_id"), a.get("humidity_entity_id")):
            if named and f"entity/{named}" in known:
                rel("measures", f"entity/{named}", f"area/{a['area_id']}")
    return {"source": src, "records": recs, "relations": rels}


def load(house: str, folder: str | Path) -> dict[str, Any]:
    """The drill kit's entry point: the saved registries in ``folder`` as one Lattice source."""
    return records(house, read_dir(folder))


def send(
    lattice: str,
    ns: str,
    source: dict[str, Any] | list[dict[str, Any]],
    token: str | None = None,
    *,
    dry_run: bool = False,
    ontology: str | None = None,
    force: bool = False,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Sync the source (or several, resolved together); with ``ontology`` create the namespace or update its ontology first.
    A ``dry_run`` creates a missing namespace, empty, and changes nothing else."""
    c = client or httpx.Client(timeout=60)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if ontology:
        onto = yaml.safe_load(Path(ontology).read_text())
        r = c.get(f"{lattice}/api/ns/{ns}", headers=headers)
        if r.status_code == 404:
            r = c.put(f"{lattice}/api/ns/{ns}", json={"ontology": onto}, headers=headers)
        elif not dry_run:  # putting it takes effect at once, so a dry run is measured against the ontology that is there
            r = c.put(f"{lattice}/api/ns/{ns}/ontology", json=onto, headers=headers)
        r.raise_for_status()
    r = c.post(
        f"{lattice}/api/ns/{ns}/sync",
        json={
            "sources": source if isinstance(source, list) else [source],
            "dry_run": dry_run,
            "force": force,
            "min_ratio": MIN_RATIO,
        },
        headers=headers,
    )
    if r.status_code == 400:  # what Lattice says is wrong with it
        raise NotLoaded(f"Lattice refused it: {r.json().get('error', r.text)}")
    r.raise_for_status()
    out: dict[str, Any] = r.json()
    return out


def _group(key: str) -> str:
    """What a record is one of: ``device/abc`` is a device, ``proxmox/hewie/pve`` one of Hewie's Proxmox guests."""
    return "/".join(key.split("/")[:-1][:2])


def lost(
    lattice: str, ns: str, sources: list[dict[str, Any]], token: str | None = None, *, client: httpx.Client | None = None
) -> list[str] | None:
    """The groups of records that Lattice has from these sources and the load has none of. A system that answers with
    nothing looks the same as a house with nothing in it, so this is asked about rather than believed. None: Lattice
    doesn't have the namespace."""
    c = client or httpx.Client(timeout=60)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    out = []
    for s in sources:
        had: dict[str, int] = {}
        seen, total = 0, 1
        while seen < total:
            page = {"source": s["source"], "limit": 1000, "offset": seen}
            r = c.get(f"{lattice}/api/ns/{ns}/records", params=page, headers=headers)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            rows, total = r.json()["records"], r.json()["total"]
            if not rows:
                break
            seen += len(rows)
            for row in rows:
                had[_group(row["key"])] = had.get(_group(row["key"]), 0) + 1
        now = {_group(r["key"]) for r in s["records"]}
        out += [f"{s['source']} has no {g} records, but {n} in Lattice" for g, n in sorted(had.items()) if g and g not in now]
    return out


def lattice_args(p: argparse.ArgumentParser) -> None:
    """The options every loader into Lattice takes."""
    p.add_argument("--lattice", help="Lattice's URL; the token comes from LATTICE_TOKEN (omit to print the records)")
    p.add_argument("--ns", default="home", help="the namespace (default home)")
    p.add_argument("--ontology", help="create or update the namespace with this ontology first")
    p.add_argument("--dry-run", action="store_true", help="ask Lattice what would change, and change no records")
    p.add_argument("--force", action="store_true", help="load though much of what Lattice has is missing: it is really gone")
    p.add_argument("--every", metavar="TIME", help="load again and again, this long apart (10m, 1h), until stopped")


def run(p: argparse.ArgumentParser, a: argparse.Namespace, read: Callable[[], list[dict[str, Any]]]) -> int:
    """Read the sources and load them into Lattice, once or ``--every`` so often. ``read`` raises when it can't read all
    of it, and then nothing is sent."""

    def once() -> dict[str, Any]:
        sources = read()
        token = os.environ.get("LATTICE_TOKEN")
        missing = lost(a.lattice, a.ns, sources, token)
        if missing is None and not a.ontology:
            raise NotLoaded(f"Lattice has no namespace {a.ns} yet: load it once with --ontology")
        if missing and not a.dry_run and not a.force:
            raise NotLoaded("; ".join(missing) + ". Use --force if they are really gone")
        out = send(a.lattice, a.ns, sources, token, dry_run=a.dry_run, ontology=a.ontology, force=a.force)
        if a.dry_run and missing:
            out["shrinks"] = [*out.get("shrinks", []), *missing]
        return out

    if not a.every:
        try:
            out = once()
        except NotLoaded as e:
            print(f"not loaded: {e}", file=sys.stderr)
            return 1
        print(json.dumps({k: out[k] for k in ("sources", "resolve", "entities", "events", "shrinks") if k in out}, indent=1))
        return 0

    from relay.config import parse_duration

    if not a.lattice or a.dry_run or a.force or a.ontology:
        # a person decides what is really gone, and when the ontology changes
        p.error("--every needs --lattice, and doesn't go with --dry-run, --force or --ontology")
    try:
        wait = parse_duration(a.every).total_seconds()
    except ValueError as e:
        p.error(str(e))
    if wait <= 0:
        p.error("--every must be more than 0")
    while True:
        try:
            print(f"loaded: {_summary(once())}", flush=True)
        except Exception as e:  # whatever it was, Lattice keeps what it has and the next one may work
            print(f"not loaded, trying again in {a.every}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        time.sleep(wait)


def _summary(out: dict[str, Any]) -> str:
    """One line: what a load changed in each source."""
    said = []
    for source, parts in out.get("sources", {}).items():
        n = {k: sum(part.get(k, 0) for part in parts.values()) for k in ("added", "updated", "removed")}
        said.append(f"{source} " + (", ".join(f"{v} {k}" for k, v in n.items() if v) or "no change"))
    return "; ".join(said)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--house", required=True, help="the house, as in Relay's sites (lake, hewie)")
    p.add_argument("--label", help="the house's display name (default: the house, capitalized)")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--ha", help="Home Assistant's WebSocket URL; the token comes from HA_TOKEN")
    src.add_argument("--from", dest="from_dir", help="a folder of saved registries")
    p.add_argument("--save", help="also save what was read to this folder")
    lattice_args(p)
    a = p.parse_args(argv)
    token = os.environ.get("HA_TOKEN", "")
    if a.ha and not token:
        p.error("set HA_TOKEN to a long-lived access token")

    def read() -> list[dict[str, Any]]:
        reg, at = asyncio.run(fetch(a.ha, token)) if a.ha else (read_dir(a.from_dir), {})
        if a.save:
            Path(a.save).mkdir(parents=True, exist_ok=True)
            for name, rows in reg.items():
                if name == "states":  # Home Assistant's home zone and trackers say where the house is too
                    said = [s.get("attributes") or {} for s in rows]
                    kept = [{k: v for k, v in x.items() if k not in ("latitude", "longitude")} for x in said]
                    rows = [s | {"attributes": x} for s, x in zip(rows, kept, strict=True)]
                (Path(a.save) / f"{name}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
        return [records(a.house, reg, a.label, at)]

    if a.lattice or a.every:
        return run(p, a, read)
    json.dump(read()[0], sys.stdout, indent=1, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
