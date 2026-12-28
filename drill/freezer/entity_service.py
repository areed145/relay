"""Load the homelab entity service's export into Lattice's ``home`` namespace (issue #155).

The entity service has already worked out which of Home Assistant's devices, Proxmox's guests and hand-made entries are
one thing at both houses, what each is called and what it connects to, with every correction a person has made. This
takes that answer as it is and sends it to Lattice as two sources:

- ``entity_service``: one record per thing, carrying the ids of everything in it, plus the houses, floors, areas and
  Home Assistant entities, and how they connect.
- ``entity_members``: one record per device or guest in a thing. These hold the Lattice id steady when a thing is
  merged, split or named by hand in the entity service, which can change the thing's own id.

    # from the running service into Lattice (a write token in LATTICE_TOKEN)
    python drill/freezer/entity_service.py --url http://entities.local:8095 --lattice http://lake-nuc:8095 \\
        --ontology drill/freezer/lattice/home.yaml

    # keep an export, and load that
    python drill/freezer/entity_service.py --url http://entities.local:8095 --save entities.json
    python drill/freezer/entity_service.py --from entities.json --lattice http://localhost:8095 --dry-run

    # keep it loaded: again every 10 minutes, until stopped (what deploy/'s entity-service-sync runs)
    python drill/freezer/entity_service.py --url http://entities.local:8095 --lattice http://lake-nuc:8095 --every 10m

Run it again whenever the entity service changes; each run is the full set. A run changes nothing in Lattice when the
service can't be read, couldn't read one of its own sources, has stopped refreshing, or has nothing left of a house's
devices or guests (``--force`` when they are really gone). ``ha_registry.py`` can be loaded too, before
or after: its records join these on ``ha_entity`` and ``ha_device``, and add the device classes and units Sigint needs.

Only reads the entity service; writes only to Lattice. What things are doing (states, online or offline) is left out,
of a saved export too.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

import httpx
from ha_registry import NotLoaded, lattice_args, run

THINGS, MEMBERS = "entity_service", "entity_members"
SHARED = "shared"  # in neither house: the internet, a cloud service
STUCK = 3600  # seconds since the service last read its own sources, which it does every 10 minutes
FIRST_HOUSE = "lake"  # its entity ids carry no house in the export; the others' do ("hewie:sensor.x")

THING_FIELDS = ("id", "label", "kind", "site", "area", "floor", "floor_level", "integration", "manufacturer", "model")
MEMBER_FIELDS = ("source", "key", "site", "name")
ENTITY_FIELDS = ("entity_id", "key", "device", "display", "former")


def slim(state: dict[str, Any]) -> dict[str, Any]:
    """The parts of the service's ``/api/state`` this loads: nothing about what a thing is doing."""

    def keep(row: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
        return {k: row[k] for k in fields if k in row}

    return {
        "sites": (state.get("status") or {}).get("sites") or {},
        "things": [
            {
                **keep(t, THING_FIELDS),
                "members": [keep(m, MEMBER_FIELDS) for m in t.get("members") or []],
                "entity_list": [keep(e, ENTITY_FIELDS) for e in t.get("entity_list") or []],
            }
            for t in state["things"]
        ],
        "edges": [keep(e, ("s", "t", "conn", "why")) for e in state["edges"]],
    }


def not_read(export: dict[str, Any]) -> list[str]:
    """What the service could not read, or has not read yet. Its things are missing from the export or out of date, and
    loading that would retire them in Lattice. A source nobody has set up ("no ... yet") is not a failure."""
    if not export["sites"] or not export["things"]:
        return ["nothing yet: it has just started"]
    return [
        f"{site} {what}: {said}"
        for site, status in sorted(export["sites"].items())
        for what, said in sorted(status.items())
        if not str(said).startswith(("ok", "no ", "nothing "))
    ]


def _entity_key(e: dict[str, Any], house_of: dict[str, str]) -> tuple[str, str]:
    """A Home Assistant entity's house and id. One on a device is in the device's house; one on no device says so."""
    if e.get("device"):
        return house_of[e["device"]], e["entity_id"]
    house, _, eid = str(e.get("key") or e["entity_id"]).rpartition(":")
    return house or FIRST_HOUSE, eid


def records(export: dict[str, Any]) -> list[dict[str, Any]]:
    """The two Lattice sources, each with its full set."""
    recs: dict[str, dict[str, Any]] = {}
    members: list[dict[str, Any]] = []
    rels: list[dict[str, Any]] = []

    def rel(rtype: str, a: str, b: str, **more: Any) -> None:
        rels.append({"type": rtype, "from": f"{THINGS}:{a}", "to": f"{THINGS}:{b}", **more})

    def place(key: str, kind: str, name: str, ids: dict[str, Any], within: str | None, **attrs: Any) -> str:
        if key not in recs:
            recs[key] = {"key": key, "kind": kind, "name": name, "identifiers": ids, "attributes": attrs}
            if within:
                rel("part_of", key, within)
        return key

    things = export["things"]
    house_of = {m["key"]: m["site"] for t in things for m in t["members"] if m["source"] == "ha_device"}
    rows = [(t, e, *_entity_key(e, house_of)) for t in things for e in t["entity_list"]]
    # an id an entity had before a rename finds it still, unless another entity has the id now or had it too
    taken = {(house, eid) for _, _, house, eid in rows}
    had = Counter((house, old) for _, e, house, _ in rows for old in set(e.get("former") or []))

    for t in things:
        key, house, label = f"thing/{t['id']}", t["site"], t["label"]
        ids: dict[str, list[str]] = {"entity_service": [t["id"]]}
        for m in t["members"]:
            scheme, value = m["source"], f"{m['site']}/{m['key']}"  # ha_device or proxmox
            ids.setdefault(scheme, []).append(value)
            members.append(
                {"key": f"{scheme}/{value}", "kind": "device", "name": f"{m['site']}/{m['name']}", "identifiers": {scheme: value}}
            )
        about = {"role": t["kind"], **{k: t.get(k) for k in ("integration", "manufacturer", "model")}}
        recs[key] = {
            "key": key,
            "kind": "device",
            "name": label if house == SHARED else f"{house}/{label}",
            "identifiers": ids,
            "attributes": {"house": house, **{k: v for k, v in about.items() if v}},
        }
        if house == SHARED:
            continue
        where = place(f"site/{house}", "site", house.title(), {"ha_site": house}, None)
        if t.get("floor"):
            name = f"{house}/{t['floor']}"
            level = {} if t.get("floor_level") is None else {"level": t["floor_level"]}
            where = place(f"floor/{name}", "floor", name, {"floor_name": name}, where, **level)
        if t.get("area") and t["area"] != "(no area)":
            name = f"{house}/{t['area']}"
            where = place(f"area/{name}", "area", name, {"area_name": name}, where)
        rel("located_in", key, where)

    for t, e, house, eid in rows:
        name = f"{house}/{eid}"
        former = sorted(o for o in set(e.get("former") or []) if (house, o) not in taken and had[house, o] == 1)
        recs[f"entity/{name}"] = {
            "key": f"entity/{name}",
            "kind": "entity",
            "name": f"{house}/{e.get('display') or eid}",
            "identifiers": {"ha_entity": name, **({"ha_entity_former": [f"{house}/{o}" for o in former]} if former else {})},
            "attributes": {"house": house, "domain": eid.split(".", 1)[0]},
            **({"previous_keys": [f"entity/{house}/{o}" for o in former]} if former else {}),
        }
        rel("part_of", f"entity/{name}", f"thing/{t['id']}")

    for x in export["edges"]:
        rtype, conn = ("runs_on" if x["conn"] == "runs on" else "connects_to"), x["conn"]
        a, b = f"thing/{x['s']}", f"thing/{x['t']}"
        rel(rtype, a, b, key=f"{rtype}|{a}|{b}|{conn}", attributes={"connection": conn, "why": x["why"]})  # two can differ by it

    return [
        {"source": THINGS, "records": list(recs.values()), "relations": rels},
        {"source": MEMBERS, "records": members, "relations": []},
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--url", help="the entity service's URL")
    src.add_argument("--from", dest="from_file", help="an export saved with --save")
    p.add_argument("--save", help="save the export to this file")
    p.add_argument("--partial", action="store_true", help="load even if the service could not read one of its sources")
    lattice_args(p)
    a = p.parse_args(argv)
    if a.url == "":
        p.error("the entity service's URL is empty: set ENTITY_SERVICE_URL")

    def read() -> dict[str, Any]:
        if a.url:
            r = httpx.get(f"{a.url.rstrip('/')}/api/state", timeout=60)
            r.raise_for_status()
            state = r.json()
            last = (state.get("status") or {}).get("last_run")
            if last and time.time() - last > STUCK:  # it answers, but with what it knew then
                raise NotLoaded(f"the entity service last read its sources {(time.time() - last) / 3600:.0f} hours ago")
            export = slim(state)
        else:
            export = json.loads(Path(a.from_file).read_text())
        failed = not_read(export)
        if failed and not a.partial:
            raise NotLoaded("the entity service has not read everything:\n  " + "\n  ".join(failed))
        if a.save:
            Path(a.save).write_text(json.dumps(export, indent=1, ensure_ascii=False))
        return export

    if a.lattice or a.every:
        return run(p, a, lambda: records(read()))
    try:
        export = read()
    except NotLoaded as e:
        print(f"not loaded: {e}", file=sys.stderr)
        return 1
    if not a.save:
        json.dump(records(export), sys.stdout, indent=1, ensure_ascii=False)
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
