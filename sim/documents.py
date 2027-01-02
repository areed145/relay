"""Read the synthetic sites' documents with a real Dossier, Lattice and Sigint, and score it against each site's key.

    python sim/documents.py                 # in relay's .venv, with lattice, sigint and dossier beside it, each with a .venv
    python sim/documents.py airport         # only one site. Ocant takes minutes, because its drawings are pictures

The pieces start from nothing in a folder of their own, on ports of their own, and stop at the end. Each site's register goes
to Lattice, its ``sigint/`` to Sigint and its ``documents.yaml`` to Dossier the way ``tools/onboard.py`` sends them.
``documents/key.yaml`` says what a person reading the same documents would say; the reader never sees it. Dossier's rules are
also tried: nothing is used before a person says so, an agent can't say so, and it can be taken back.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from onboard import Onboarding, Site  # noqa: E402

READS = 1200  # seconds: a drawing that is a picture takes a quarter of a minute or more
NEAR = 0.00001  # degrees: a meter
SITES = {"northfield": "cmms", "airport": "facilities", "ocant": "records"}  # each site's folder, and its database's name
PORTS = {"lattice": 18095, "sigint": 18098, "dossier": 18106}
URLS = {p: f"http://127.0.0.1:{n}" for p, n in PORTS.items()}


class Score:
    def __init__(self) -> None:
        self.failed = 0

    def check(self, what: str, got: Any, want: Any) -> None:
        ok = got == want
        self.failed += not ok
        print(f"  {'pass' if ok else 'FAIL'}  {what}{'' if ok else f': {got!r}, not {want!r}'}")


def start(piece: str, env: dict[str, str], folder: Path, *more: str) -> subprocess.Popen[bytes]:
    try:  # what answers must be the one started here, not one that somebody left running
        httpx.get(f"{URLS[piece]}/healthz", timeout=2)
    except httpx.HTTPError:
        pass
    else:
        raise SystemExit(f"something already answers at {URLS[piece]}")
    command = ROOT.parent / piece / ".venv" / "bin" / piece
    with (folder / f"{piece}.log").open("wb") as log:
        args = [str(command), "serve", "--port", str(PORTS[piece]), *more]
        run = subprocess.Popen(
            args, env={"PATH": os.environ["PATH"], "HOME": str(folder)} | env, cwd=folder, stdout=log, stderr=log
        )
    for _ in range(100):
        try:
            httpx.get(f"{URLS[piece]}/healthz").raise_for_status()
            return run
        except httpx.HTTPError:
            if run.poll() is not None:
                break
            time.sleep(0.2)
    run.terminate()
    raise SystemExit(f"{piece} doesn't start:\n{(folder / f'{piece}.log').read_text()[-2000:]}")


def node(folder: Path, sites: list[str]) -> dict[str, Any]:
    """Dossier's own file: where the sites' documents and databases are."""
    folders, databases = {}, {}
    for name in sites:
        db = SITES[name]
        site = Site(ROOT / "sim" / name)
        folders[site.site] = str(site.dir / "documents")
        if (site.dir / "gis").is_dir():
            folders[f"{site.site}-maps"] = str(site.dir / "gis")
        conn = sqlite3.connect(folder / f"{db}.db")
        conn.executescript((site.dir / "documents" / f"{db}.sql").read_text())
        conn.close()
        databases[f"{site.site}-{db}"] = f"sqlite:///{folder / db}.db"
    return {
        "store": f"sqlite:///{folder / 'dossier.db'}",
        "files": str(folder / "files"),
        "folders": folders,
        "databases": databases,
        "lattice": {"url": URLS["lattice"]},
    }


def points(c: Any) -> Iterator[list[float]]:
    if isinstance(c[0], list):
        for x in c:
            yield from points(x)
    else:
        yield c


def maps(site: Site, s: Score, api: httpx.Client, features: dict[str, int]) -> None:
    """Each map is a layer, and its lines pass where the register has the things that they name."""
    layers = api.get("/api/layers", params={"project": site.ns}).json()["items"]
    s.check("every map is a layer", {x["name"]: x["features"] for x in layers}, features)
    rows = json.loads((site.dir / "register" / "places.geojson").read_text())["features"]
    places = {f["properties"]["element"]: list(points(f["geometry"]["coordinates"])) for f in rows}
    ends, off, unknown = 0, [], []
    for x in layers:
        for f in api.get(f"/api/layers/{x['id']}").json()["features"]:
            line = list(points(f["geometry"]["coordinates"]))
            if not f["properties"].get("entity"):  # by which Conn knows that it draws the thing already
                unknown.append(f["properties"]["cite"])
            for n in f["properties"]["names"]:
                xs, ys = zip(*places[n["text"]], strict=True)
                near = any(min(xs) - NEAR <= a <= max(xs) + NEAR and min(ys) - NEAR <= b <= max(ys) + NEAR for a, b in line)
                ends += 1
                if not (n["entity"] and near):
                    off.append(f"{f['properties']['cite']}: {n['text']}")
    s.check(f"what the {ends} ends of lines name is in Lattice, and is there", (ends > 0, off), (True, []))
    s.check("every shape is a thing in Lattice", unknown, [])


def copies(site: Site, s: Score, api: httpx.Client, lattice: httpx.Client, key: dict[str, Any], db: Path) -> None:
    """The maker, serial number and rating of each thing are in Lattice, with their source and date."""

    def thing(name: str) -> dict[str, Any]:
        found = lattice.get(f"/api/ns/{site.ns}/lookup", params={"scheme": "element", "value": f"{site.site}/{name}"}).json()
        got: dict[str, Any] = lattice.get(f"/api/ns/{site.ns}/entities/{found['entities'][0]}").json()
        return got

    def said(name: str) -> dict[str, Any]:
        values = thing(name)["values"]
        return {k: v["value"] for k, v in values.items() if v["source"] == key["copied_from"] and v["said"][0]["observed_at"]}

    s.check("what the setup copies is in Lattice, dated", {name: said(name) for name in key["copies"]}, key["copies"])
    lists = {
        name: {k: {c["source"]: c["value"] for c in v} for k, v in thing(name)["conflicts"].items()} for name in key["differ"]
    }
    s.check("what two sources disagree on is listed", lists, key["differ"])
    swap = key["swapped"]
    others = [name for name in key["copies"] if name != swap["thing"]]
    dates = [m["observed_at"] for name in others for m in thing(name)["members"]]
    conn = sqlite3.connect(db)
    conn.execute(swap["sql"])
    conn.commit()
    conn.close()
    api.post("/api/look").raise_for_status()
    s.check("a row that is changed changes it", said(swap["thing"])["serial_number"], swap["serial_number"])
    s.check("and no other thing's date", [m["observed_at"] for name in others for m in thing(name)["members"]], dates)


def limits(site: Site, s: Score, sigint: httpx.Client, wanted: list[dict[str, Any]]) -> None:
    """Sigint shows what a document says beside its own limit, and goes by it only once a person has taken it."""

    def rows() -> dict[tuple[Any, ...], dict[str, Any]]:
        got = sigint.get("/ops/document-limits", params={"project": site.ns})
        got.raise_for_status()
        named = [
            (x["entity_name"].removeprefix(f"{site.site}/"), x["reading"], x["way"], x["value"], x) for x in got.json()["items"]
        ]
        return {n[:4]: n[4] for n in named}

    def key(w: dict[str, Any]) -> tuple[Any, ...]:
        return w["of"], w["reading"], w["way"], w["value"]

    got = {k: (x["state"], [o["value"] for o in x["own"]], bool(x["cite"])) for k, x in rows().items()}
    s.check("each limit in a document is beside Sigint's own", got, {key(w): (w["state"], w["ours"], True) for w in wanted})
    asked = [w for w in wanted if "take" in w]
    for w in asked:
        url, said = f"/ops/document-limits/{rows()[key(w)]['id']}/answer", {"take": w["take"], "value": w["value"]}
        refused = sigint.post(url, params={"by": "agent:seer"}, json=said).status_code
        s.check(f"an agent can't answer for {w['of']}, {w['value']}", refused, 403)
        sigint.post(url, params={"by": "Sam"}, json=said).raise_for_status()
    after = rows()
    s.check(
        "a person's answers are kept, and done",
        [(after[key(w)]["state"], after[key(w)]["answer"]["by"]) for w in asked],
        [(w["then"], "Sam") for w in asked],
    )


def connections(s: Score, site: Site, get: Any, lattice: httpx.Client, decide: Any, wanted: dict[str, str]) -> None:
    """A connection on a drawing that the register lacks is in Lattice once a person says so, until they take it back."""

    def short(entity: str) -> str:
        return entity.removeprefix(f"{site.site}/")

    new = {
        f"{short(c['start']['entity_name'])} > {short(c['end']['entity_name'])}": c for c in get("connections", state="waiting")
    }
    s.check("the connections that the register lacks", {k: c["relation"] for k, c in new.items()}, wanted)

    def related(c: dict[str, Any]) -> int:
        ends = {c["start"]["entity"], c["end"]["entity"]}
        got = lattice.get(f"/api/ns/{site.ns}/relations", params={"entity": c["start"]["entity"], "limit": 10_000}).json()[
            "relations"
        ]
        return sum({r["from_entity"], r["to_entity"]} == ends for r in got)

    s.check("Lattice has none of them yet", [related(c) for c in new.values()], [0] * len(new))
    for c in new.values():
        decide(f"connections/{c['id']}", accept=True).raise_for_status()
    s.check("and has each once a person says so", [related(c) for c in new.values()], [1] * len(new))
    for c in new.values():
        decide(f"connections/{c['id']}", accept=False).raise_for_status()
    s.check("and none after they take it back", [related(c) for c in new.values()], [0] * len(new))


def pictures(s: Score, site: Site, get: Any, wanted: dict[str, dict[str, list[str]]]) -> None:
    """Which things of the register were recognized on each drawing that is a picture."""
    titles = {d["title"]: d["id"] for d in get("documents")}
    found = {}
    for title in wanted:
        names = [n["entity_name"] for f in get("facts", document=titles[title]) for n in f["names"] if n["entity_name"]]
        found[title] = {n.removeprefix(f"{site.site}/") for n in names}
    missed = {t: sorted(set(w["has"]) - found[t]) for t, w in wanted.items()}
    s.check("the things on each picture of a drawing are found", missed, {t: w.get("missed", []) for t, w in wanted.items()})
    extra = {t: sorted(found[t] - set(w["has"])) for t, w in wanted.items()}
    s.check("and nothing that isn't on it", extra, dict.fromkeys(wanted, []))


def score(name: str, s: Score, folder: Path) -> None:
    site = Site(ROOT / "sim" / name)
    print(f"\n{site.site}")
    onboarding = Onboarding(site, dict.fromkeys(site.spec.keys() | {"relay"}, "http://nowhere") | URLS, say=lambda line: None)
    onboarding._lattice()  # the parts this is about; the tool's own tests cover the rest
    onboarding._sigint()
    onboarding._holds("dossier")
    api = httpx.Client(base_url=URLS["dossier"], timeout=60)
    lattice = httpx.Client(base_url=URLS["lattice"], timeout=60)

    def get(path: str, **params: Any) -> list[dict[str, Any]]:
        r = api.get(f"/api/{path}", params={"project": site.ns, "limit": 1000} | params)
        r.raise_for_status()
        items: list[dict[str, Any]] = r.json()["items"]
        return items

    def count() -> Any:
        return lattice.get(f"/api/ns/{site.ns}").json()["entities"]

    def decide(path: str, **body: Any) -> httpx.Response:
        return api.post(f"/api/{path}/decide", json={"by": "Sam"} | body)

    def short(entity: str | None) -> str:
        return (entity or "").removeprefix(f"{site.site}/")

    away = api.post("/api/look", timeout=READS).json()["away"]
    s.check("every source answers", away, {})
    key = yaml.safe_load((site.dir / "documents" / "key.yaml").read_text())
    things = count()

    if "maps" in key:
        maps(site, s, api, key["maps"])
    drawn = {f["text"] for f in get("facts", kind="connection")}
    s.check(f"the {len(key['connections'])} connections drawn, and no other", sorted(drawn), sorted(key["connections"]))
    told = {d["title"]: api.get(f"/api/documents/{d['id']}").json()["versions"][0]["problems"] for d in get("documents")}
    s.check("every document is read, and says what wasn't", {k: v for k, v in told.items() if v}, key["problems"])
    names = get("names")
    sure = {n["text"]: short(n["entity_name"]) for n in names if n["state"] == "matched"}
    s.check("a name that Lattice was sure of is that thing", {k: v for k, v in sure.items() if k != v}, {})
    waits = {n["text"]: short(n["could_be"][0]["name"]) for n in names if n["state"] == "waiting"}
    s.check("the names that wait, with the right thing first", waits, key["waiting"])
    unknown = {n["text"] for n in names if n["state"] == "unknown"}
    s.check("the names that are no thing in the register", sorted(unknown), sorted(key["unknown"]))
    for q, cites in key["found"].items():
        s.check(f"where “{q}” is said", [f["cite"] for f in get("facts", q=q)], cites)

    one = next((n for n in names if n["state"] == "waiting"), None)
    if one:
        refused = decide(f"names/{one['id']}", entity=one["could_be"][0]["id"], by="agent:seer").status_code
        s.check("an agent can't settle a name", refused, 403)
    for n in names:
        if n["state"] == "waiting":
            decide(f"names/{n['id']}", entity=n["could_be"][0]["id"]).raise_for_status()
    s.check("no new thing came of it", count(), things)
    copies(site, s, api, lattice, key, folder / f"{SITES[name]}.db")
    if "drawn" in key:
        pictures(s, site, get, key["drawn"])
    if "new" in key:
        connections(s, site, get, lattice, decide, key["new"])
    if one:
        decide(f"names/{one['id']}", entity=None).raise_for_status()
    s.check("which leaves every thing as it was", count(), things)
    limits(site, s, httpx.Client(base_url=URLS["sigint"], timeout=60), key["limits"])


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("site", nargs="*", help=f"which of {', '.join(SITES)}; default all of them")
    sites = p.parse_args().site or list(SITES)
    if unknown := set(sites) - SITES.keys():
        p.error(f"no such site: {', '.join(sorted(unknown))}")
    folder, running, s = Path(tempfile.mkdtemp(prefix="documents-")), [], Score()
    try:
        running.append(start("lattice", {"LATTICE_DATA_DIR": str(folder / "lattice")}, folder))
        (folder / "exercise").mkdir()  # a historian that has nothing: only the limits matter here
        (folder / "historians.yaml").write_text(
            yaml.safe_dump({"historians": {"exercise": {"url": f"file://{folder}/exercise"}}})
        )
        env = {"LATTICE_URL": URLS["lattice"], "DOSSIER_URL": URLS["dossier"], "SIGINT_CONSOLE": "0"}
        env |= {"SIGINT_HISTORIANS": str(folder / "historians.yaml"), "SIGINT_STATE_URL": f"sqlite:///{folder / 'sigint.db'}"}
        running.append(start("sigint", env, folder, "--source", f"file://{folder}/exercise"))
        (folder / "dossier.yaml").write_text(yaml.safe_dump(node(folder, sites)))
        running.append(start("dossier", {"DOSSIER_CONFIG": str(folder / "dossier.yaml")}, folder))
        for name in sites:
            score(name, s, folder)
    finally:
        for r in reversed(running):
            r.terminate()
            try:
                r.wait(20)
            except subprocess.TimeoutExpired:  # Dossier finishes the page that it is at
                r.kill()
        shutil.rmtree(folder, ignore_errors=True)
    print(f"\n{'everything passed' if not s.failed else f'{s.failed} failed'}")
    return min(s.failed, 1)


if __name__ == "__main__":
    sys.exit(main())
