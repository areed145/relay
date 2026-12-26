"""Load a field's asset register into Lattice's ``field`` namespace: the work-site twin of ``drill/freezer/ha_registry.py``.

A field's register says what exists: the compression station, its compressor units, the wells and the historian
tags on each, which station each well takes its lift gas from and whose route it is on. Here it is two CSV files, shaped
like a PI AF export (``elements.csv``: element, template, parent, lift_gas_from, route, description; ``attributes.csv``: element,
attribute, tag, unit, measurement). This sends them to Lattice as one source's full set, ``af_<site>``, so a well
removed from the register retires in Lattice.

    python drill/gas-lift/af_register.py --site northfield --from drill/gas-lift/register \\
        --lattice http://127.0.0.1:8195 --ontology drill/gas-lift/lattice/field.yaml

    # print the records, and change nothing
    python drill/gas-lift/af_register.py --site northfield --from drill/gas-lift/register

Element identifiers are qualified with the site (``northfield/GL-03``); tags keep the historian's own names
(``GL-03.casing_p``), because Sigint asks the historian for them by that name. Only reads the files; writes only to
Lattice.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
import yaml

KINDS = {"gas_lift_compression": "station", "compressor": "compressor", "gas_lift_well": "well", "pumper_route": "route"}


def read_dir(path: str | Path) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """``(elements, attributes)`` from a folder holding ``elements.csv`` and ``attributes.csv``."""
    p = Path(path)
    with (p / "elements.csv").open(newline="") as f:
        elements = list(csv.DictReader(f))
    with (p / "attributes.csv").open(newline="") as f:
        attributes = list(csv.DictReader(f))
    return elements, attributes


def records(
    site: str, elements: list[dict[str, str]], attributes: list[dict[str, str]], label: str | None = None
) -> dict[str, Any]:
    """One Lattice source (``af_<site>``) with the field, every element and tag, and how they connect."""
    src = f"af_{site}"
    recs: list[dict[str, Any]] = []
    rels: list[dict[str, Any]] = []

    def rel(rtype: str, a: str, b: str) -> None:
        rels.append({"type": rtype, "from": f"{src}:{a}", "to": f"{src}:{b}"})

    recs.append({"key": "site", "kind": "site", "name": label or site.title(), "identifiers": {"af_site": site}})
    known = {e["element"] for e in elements}
    for e in elements:
        kind = KINDS.get(e["template"])
        if kind is None:
            raise ValueError(f"element {e['element']}: no entity kind for template {e['template']!r}")
        key = f"element/{e['element']}"
        recs.append(
            {
                "key": key,
                "kind": kind,
                "name": f"{site}/{e['element']}",
                "identifiers": {"af_element": f"{site}/{e['element']}"},
                "attributes": {"template": e["template"], **({"description": e["description"]} if e.get("description") else {})},
            }
        )
        parent = e.get("parent") or ""
        rel("part_of", key, f"element/{parent}" if parent in known else "site")
        if e.get("lift_gas_from") in known:
            rel("lift_gas_from", key, f"element/{e['lift_gas_from']}")
        if e.get("route") in known:
            rel("on_route", key, f"element/{e['route']}")
    for a in attributes:
        if a["element"] not in known:
            raise ValueError(f"tag {a['tag']}: element {a['element']!r} is not in elements.csv")
        key = f"tag/{a['tag']}"
        attrs = {k: a.get(k) for k in ("attribute", "unit", "measurement") if a.get(k)}
        recs.append(
            {"key": key, "kind": "tag", "name": f"{site}/{a['tag']}", "identifiers": {"scada_tag": a["tag"]}, "attributes": attrs}
        )
        rel("part_of", key, f"element/{a['element']}")
    return {"source": src, "records": recs, "relations": rels}


def load(site: str, folder: str | Path) -> dict[str, Any]:
    """The drill kit's entry point: the register in ``folder`` as one Lattice source."""
    return records(site, *read_dir(folder))


def send(
    lattice: str, ns: str, source: dict[str, Any], token: str | None = None, *, ontology: str | None = None
) -> dict[str, Any]:
    """Sync the source into Lattice; with ``ontology`` create the namespace (or update its ontology) first."""
    c = httpx.Client(timeout=60)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if ontology:
        onto = yaml.safe_load(Path(ontology).read_text())
        r = c.get(f"{lattice}/api/ns/{ns}", headers=headers)
        if r.status_code == 404:
            r = c.put(f"{lattice}/api/ns/{ns}", json={"ontology": onto}, headers=headers)
        else:
            r = c.put(f"{lattice}/api/ns/{ns}/ontology", json=onto, headers=headers)
        r.raise_for_status()
    r = c.post(f"{lattice}/api/ns/{ns}/sync", json={"sources": [source]}, headers=headers)
    r.raise_for_status()
    out: dict[str, Any] = r.json()
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--site", required=True, help="the field, as in Relay's sites (northfield)")
    p.add_argument("--label", help="the field's display name (default: the site, capitalized)")
    p.add_argument("--from", dest="from_dir", required=True, help="a folder with elements.csv and attributes.csv")
    p.add_argument("--lattice", help="Lattice's URL; the token comes from LATTICE_TOKEN (omit to print the records)")
    p.add_argument("--ns", default="field", help="the namespace (default field)")
    p.add_argument("--ontology", help="create or update the namespace with this ontology first")
    a = p.parse_args(argv)
    source = records(a.site, *read_dir(a.from_dir), label=a.label)
    if not a.lattice:
        json.dump(source, sys.stdout, indent=1)
        print()
        return 0
    out = send(a.lattice, a.ns, source, os.environ.get("LATTICE_TOKEN"), ontology=a.ontology)
    print(json.dumps(out.get("sources", out), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
