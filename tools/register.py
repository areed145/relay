"""A site's asset register as one Lattice source: the generic loader the drills use when the site has no loader of
its own (the freezer drill reads Home Assistant's registries, the gas lift drill a PI AF export).

The register is a folder of files:

- ``elements.csv``: ``element, kind, parent, description`` and one column per relation the ontology names (say
  ``serves`` or ``powered_by``), each holding the element(s) it points at, ``;``-separated.
- ``attributes.csv``: ``element, attribute, tag, unit``: the historian tags on each element. A tag is named
  ``<element>.<attribute>``, so Sigint takes its role from the part after the dot. With ``yes`` in a column ``own`` a tag
  is another name of the element, and not a thing of its own, so what it says is said of the element: its mode, for one.
- ``places.geojson``, when the site has a map: a point, line or area for each element that has a place, in longitude and latitude.
  Each feature names its element in the property ``element``.
- ``details.csv``, when the site has any: ``element, detail, value, unit``: what is known of an element and doesn't change by the
  minute, such as a pipe's wall. The value is JSON, so a word is in quotes and a curve can be a list. In Lattice each is an
  attribute of the element's own name, with its ``value`` and ``unit``.
- ``labels.csv``, when the site has any: ``attribute, label``: what people call a reading, such as "water in the gas" for ``wet``.
  One for a whole tag (``WX.temp``) goes before one for its attribute. In Lattice it is the tag's ``label``, which names a chart.

- A column ``id:<scheme>`` in ``elements.csv`` or ``attributes.csv`` has what another system calls each thing or tag, such as
  ``id:floc`` for the maintenance system's name of the place. It is one more identifier, by which Lattice matches the two.

Identifiers: the site (``site=<site>``), each element qualified with the site (``element=<site>/<element>``), and
each tag by the historian's own name (``tag=<tag>``). Elements without a parent are part of the site.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any


def other_ids(row: dict[str, str]) -> dict[str, str]:
    """What other systems call a row's thing, by scheme: its ``id:`` columns."""
    return {c.removeprefix("id:"): v for c, v in row.items() if c.startswith("id:") and v}


FIXED = {"element", "kind", "parent", "description", "name"}


def places(file: Path) -> dict[str, Any]:
    """Each element's GeoJSON geometry, by its name; none when the site has no such file."""
    if not file.exists():
        return {}
    out: dict[str, Any] = {}
    for f in json.loads(file.read_text())["features"]:
        name = (f.get("properties") or {}).get("element")
        if not name or name in out:
            raise ValueError(f"{file.name}: " + (f"{name} has two places" if name else "a feature names no element"))
        out[name] = f["geometry"]
    return out


def details(file: Path) -> dict[str, dict[str, Any]]:
    """What is known of each element, by its name; none when the site has no such file."""
    out: dict[str, dict[str, Any]] = {}
    if not file.exists():
        return out
    with file.open(newline="") as f:
        for row in csv.DictReader(f):
            name, detail = row["element"], row["detail"]
            if detail in {"description", "geometry"} or detail in out.get(name, {}):
                raise ValueError(f"{file.name}: {name} has {detail} twice, here or in another file")
            try:
                value = json.loads(row["value"])
            except ValueError as e:
                raise ValueError(f"{file.name}: {detail} of {name} isn't JSON: {row['value']}") from e
            out.setdefault(name, {})[detail] = {"value": value} | ({"unit": row["unit"]} if row.get("unit") else {})
    return out


def labels(file: Path, tags: list[dict[str, str]]) -> dict[str, str]:
    """What people call each tag, by its name; none when the site has no such file."""
    if not file.exists():
        return {}
    with file.open(newline="") as f:
        said = {row["attribute"]: row["label"] for row in csv.DictReader(f)}
    if strays := said.keys() - {a["tag"] for a in tags} - {a["attribute"] for a in tags}:
        raise ValueError(f"{file.name}: {', '.join(sorted(strays))} not in attributes.csv")
    return {a["tag"]: found for a in tags if (found := said.get(a["tag"]) or said.get(a["attribute"]))}


def load(site: str, folder: Path, label: str | None = None) -> dict[str, Any]:
    with (folder / "elements.csv").open(newline="") as f:
        elements = list(csv.DictReader(f))
    with (folder / "attributes.csv").open(newline="") as f:
        attributes = list(csv.DictReader(f))
    src = f"register_{site}"
    recs: list[dict[str, Any]] = [{"key": "site", "kind": "site", "name": label or site.title(), "identifiers": {"site": site}}]
    rels: list[dict[str, Any]] = []

    def rel(rtype: str, a: str, b: str) -> None:
        rels.append({"type": rtype, "from": f"{src}:{a}", "to": f"{src}:{b}"})

    own: dict[str, list[str]] = defaultdict(list)
    known = {e["element"] for e in elements}
    at = places(folder / "places.geojson")
    known_of = details(folder / "details.csv")
    called = labels(folder / "labels.csv", attributes)
    for file, named in (("places.geojson", at.keys()), ("details.csv", known_of.keys())):
        if strays := named - known:
            raise ValueError(f"{file}: {', '.join(sorted(strays))} not in elements.csv")
    for e in elements:
        key = f"element/{e['element']}"
        attrs: dict[str, Any] = {k: e[k] for k in ("description",) if e.get(k)} | known_of.get(e["element"], {})
        if e["element"] in at:
            attrs["geometry"] = at[e["element"]]
        recs.append(
            {
                "key": key,
                "kind": e["kind"],
                "name": f"{site}/{e.get('name') or e['element']}",
                "identifiers": {"element": f"{site}/{e['element']}"} | other_ids(e),
                "attributes": attrs,
            }
        )
        parent = e.get("parent") or ""
        rel("part_of", key, f"element/{parent}" if parent in known else "site")
        for col, val in e.items():
            if col in FIXED or col.startswith("id:") or not val:
                continue
            for other in val.split(";"):
                if other.strip() not in known:
                    raise ValueError(f"element {e['element']}: {col} names {other!r}, which is not in elements.csv")
                rel(col, key, f"element/{other.strip()}")
    for a in attributes:
        if a["element"] not in known:
            raise ValueError(f"tag {a['tag']}: element {a['element']!r} is not in elements.csv")
        if a.get("own"):
            own[f"element/{a['element']}"].append(a["tag"])
            continue
        key = f"tag/{a['tag']}"
        attrs = {k: a[k] for k in ("attribute", "unit") if a.get(k)}
        if a["tag"] in called:
            attrs["label"] = called[a["tag"]]
        recs.append(
            {
                "key": key,
                "kind": "tag",
                "name": f"{site}/{a['tag']}",
                "identifiers": {"tag": a["tag"]} | other_ids(a),
                "attributes": attrs,
            }
        )
        rel("part_of", key, f"element/{a['element']}")
    for r in recs:
        if tags := own.get(r["key"]):
            r["identifiers"]["tag"] = tags
    return {"source": src, "records": recs, "relations": rels}
