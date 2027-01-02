"""Onboard a site: give each piece of Ops OS what it owns about it, over the piece's own API, from one folder.

    python tools/onboard.py sites/hewie --check      # ask every piece whether it would take its part; change nothing
    python tools/onboard.py sites/hewie              # the same check, then send everything, in order

Run it as often as you like: every step replaces what the last run sent, so a second run changes nothing, and a run
that stopped halfway is finished by the next. The folder's ``site.yaml`` says what there is, and a site without a part
leaves that piece alone::

    site: hewie
    lattice: {namespace: house, ontology: lattice/house.yaml, register: register}   # loader: my_register.py
    badge: setup/badge.yaml              # an exercise's made-up people, agents and services
    dispatch: setup/dispatch.yaml        # processes, triggers, roles, rotas, escalation and page rules
    helm: setup/helm.yaml                # policies, routes and roles
    sigint: {assets: sigint/assets.yaml, alarms: sigint/alarms.yaml}   # historian: the name of its own, in Sigint's file
    seer: seer/lessons.yaml
    exercise: true                       # the site isn't real: Dispatch and Helm are told so
    taking_part: [ana]                   # who hears its pages as they would real ones; nobody else's phone makes a sound

Where the pieces are comes from the environment, so no address or secret is in the folder: ``RELAY_URL`` (several, with
commas between, when the site is a leaf with its own Relay), ``LATTICE_URL``, ``BADGE_URL``,
``DISPATCH_URL``, ``HELM_URL``, ``SIGINT_URL`` and ``SEER_URL``, each with its ``ONBOARD_<PIECE>_TOKEN`` when it asks for one.

The order is the one in which each piece needs the last: Relay the kinds every piece publishes, Lattice the site's
things, Badge who acts there, Dispatch who does what, Helm what may be done, then Sigint, whose first alarm can then
open a case, and Seer.
It needs only ``relay-bus``. See https://areed145.github.io/relay/how-to/onboard-a-site/.
"""

from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import os
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import yaml

from relay.registry import push_kinds

TOOLS = Path(__file__).resolve().parent
TWO = ("dispatch", "helm", "sigint")  # where a setup can wait for a second person, who reads who asks and why
BY = "service:onboard"  # who asks, for a piece whose token names nobody: one person's word isn't kept under no name
WHY = 500  # the longest reason that every piece takes
KINDS = TOOLS.parent / "examples" / "kinds"  # every piece's kinds: Relay's copies
PIECES = ("relay", "lattice", "badge", "dispatch", "helm", "sigint", "seer", "dossier")
OPTIONAL = ("badge", "dossier")  # a site may have a part for it where it doesn't run yet
HEALTH = {"sigint": "/health"}  # else /healthz
PARTS = {  # what site.yaml may hold: a file, or the keys of a mapping, the first ones needed
    "lattice": (("namespace",), ("ontology", "register", "loader")),
    "badge": None,
    "dispatch": None,
    "helm": None,
    "sigint": (("assets",), ("alarms", "historian")),  # historian is a name, not a file
    "seer": None,
    "dossier": None,
}
SIGINT_ASSETS = ("tag_scheme", "role_attribute", "refresh", "assets")  # of the assets file, what a setup takes


class OnboardError(Exception):
    """What stopped it, in words a person can act on."""

    status: int | None = None  # what a piece answered, when that is what it was


@dataclass
class Done:
    """What a run did: a line per piece, what each warned about, and the ids that came back."""

    lines: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    assets: list[dict[str, Any]] = field(default_factory=list)
    lessons: dict[str, str] = field(default_factory=dict)  # a lesson's key, else its title -> its id in Seer


def plain(value: Any) -> Any:
    """YAML as JSON can carry it: ``since: 2026-12-21`` is a date in YAML, and its text everywhere else."""
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [plain(v) for v in value]
    return value.isoformat() if isinstance(value, dt.date) else value


def load_module(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    if not (spec and spec.loader):
        raise OnboardError(f"{path} isn't a Python file")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class Site:
    """A site's folder, read and checked as far as it can be without asking anyone."""

    def __init__(self, folder: Path) -> None:
        self.dir = folder
        self.spec: dict[str, Any] = self._yaml("site.yaml")
        if unknown := sorted(set(self.spec) - {"site", "exercise", "taking_part", *PIECES[1:]}):
            raise OnboardError(f"{folder / 'site.yaml'} has no part named {', '.join(unknown)}")
        if not self.spec.get("site"):
            raise OnboardError(f"{folder / 'site.yaml'} needs a site id")
        self.site = str(self.spec["site"])
        for part, keys in PARTS.items():
            self._shape(part, self.spec.get(part), keys)
        lat = self.spec.get("lattice") or {}
        self.ns: str | None = lat.get("namespace")
        for part in ("sigint", "seer", "dossier"):
            if self.spec.get(part) and not self.ns:
                raise OnboardError(f"{part}'s part names things in Lattice: say which namespace in lattice")
        self._exercise()

    def _exercise(self) -> None:
        """Whether the site is real. Anything unclear is refused: one taken for real can reach real phones and devices."""
        self.exercise = self.spec.get("exercise", False)
        self.taking_part = self.spec.get("taking_part", [])
        if not isinstance(self.exercise, bool):
            raise OnboardError(f"site.yaml: exercise is true or false, not {self.exercise!r}")
        if not isinstance(self.taking_part, list) or not all(isinstance(p, str) for p in self.taking_part):
            raise OnboardError("site.yaml: taking_part is a list of people")
        if self.taking_part and not self.exercise:
            raise OnboardError("site.yaml: taking_part says who is in an exercise: say exercise: true too")
        if self.exercise and not self.ns:
            raise OnboardError("site.yaml: an exercise needs a namespace of its own: say which in lattice")

    def _shape(self, part: str, given: Any, keys: tuple[tuple[str, ...], tuple[str, ...]] | None) -> None:
        if not given:
            return
        if keys is None:
            if not isinstance(given, str):
                raise OnboardError(f"site.yaml: {part} must name a file, not {given!r}")
            return
        needed, others = keys
        if not isinstance(given, dict) or set(given) - {*needed, *others} or not all(given.get(k) for k in needed):
            raise OnboardError(f"site.yaml: {part} takes {', '.join(needed + others)}, and needs {', '.join(needed)}")
        if part == "lattice" and given.get("register") and not given.get("ontology"):
            raise OnboardError("site.yaml: lattice has a register, so it needs its ontology too")

    def has(self, piece: str) -> bool:
        return piece == "relay" or bool(self.spec.get(piece))

    def _yaml(self, name: str) -> dict[str, Any]:
        try:
            got = yaml.safe_load((self.dir / name).read_text()) or {}
        except (OSError, yaml.YAMLError) as e:
            raise OnboardError(f"can't read {self.dir / name}: {e}") from e
        if not isinstance(got, dict):
            raise OnboardError(f"{self.dir / name} must be a mapping")
        out: dict[str, Any] = plain(got)
        return out

    def register(self) -> tuple[dict[str, Any], dict[str, Any]] | None:
        """The ontology, and the register as one Lattice source; None when another site's folder keeps the namespace."""
        lat = self.spec["lattice"]
        if not lat.get("register"):
            return None
        onto = self._yaml(lat["ontology"])
        loader = self.dir / lat["loader"] if lat.get("loader") else TOOLS / "register.py"
        try:
            source: dict[str, Any] = load_module(loader).load(self.site, self.dir / lat["register"])
        except (OSError, ValueError, KeyError) as e:
            raise OnboardError(f"the register doesn't load: {e}") from e
        recs, rels = source["records"], source["relations"]
        for what, used in (
            ("kinds", {r["kind"] for r in recs}),
            ("relations", {r["type"] for r in rels}),
            ("identifiers", {s for r in recs for s in r.get("identifiers", {})}),
        ):
            if missing := sorted(used - set(onto.get(what) or {})):
                raise OnboardError(f"the register uses {what} its ontology doesn't have: {', '.join(missing)}")
        return onto, source

    def setup(self, piece: str) -> dict[str, Any]:
        """What Badge, Dispatch, Helm, Sigint or Dossier is sent."""
        part = self.spec[piece]
        if piece != "sigint":  # which project the site is part of: its rules are for things of that one
            said: dict[str, Any] = {"namespace": self.ns} if self.ns else {}
            if self.exercise:
                said |= {"exercise": True} | ({"taking_part": self.taking_part} if piece == "dispatch" else {})
            return self._yaml(part) | said
        assets = self._yaml(part["assets"])
        alarms = self._yaml(part["alarms"]) if part.get("alarms") else {}
        records = alarms.get("records") or []
        own: dict[str, Any] = {"historian": part["historian"]} if part.get("historian") else {}
        if alarms.get("second_person"):  # the alarms that one person can't turn off (areed145/relay#748)
            own["second_person"] = alarms["second_person"]
        if self.exercise:
            own["exercise"] = True
        return {k: assets[k] for k in SIGINT_ASSETS if k in assets} | {"namespace": self.ns, "records": records} | own

    def lessons(self) -> list[dict[str, Any]]:
        got: list[dict[str, Any]] = self._yaml(self.spec["seer"]).get("lessons") or []
        titles = [le.get("title") for le in got]
        if None in titles or len(titles) != len(set(titles)):
            raise OnboardError("each lesson needs a title of its own: it is how the next run finds it")
        return got


class Onboarding:
    """One site and the pieces it is for. ``urls`` and ``tokens`` are by piece; Relay's url may be several."""

    def __init__(
        self,
        site: Site,
        urls: dict[str, str],
        tokens: dict[str, str] | None = None,
        say: Callable[[str], None] = print,
        transport: httpx.BaseTransport | None = None,
        shrink: bool = False,
        why: str = "",
        only: tuple[str, ...] = (),
    ) -> None:
        if wrong := [p for p in only if p not in PIECES or not site.has(p)]:
            raise OnboardError(f"{site.dir / 'site.yaml'} has no part for {', '.join(wrong)}")
        if len(why) > WHY:
            raise OnboardError(f"--why is at most {WHY} characters")
        self.why = why or f"{site.site}'s files changed"
        self.named: set[str] = set()  # the pieces that know who this is from the token
        self.shrink = shrink  # let the register drop more than half of what Lattice has from it
        self.site, self.say, self.tokens = site, say, tokens or {}
        self.left_out = [p for p in OPTIONAL if site.has(p) and not urls.get(p) and not only]
        self.pieces = [p for p in PIECES if site.has(p) and p not in self.left_out and (not only or p in only)]
        if missing := [f"{p.upper()}_URL" for p in self.pieces if not urls.get(p)]:
            raise OnboardError(f"set {', '.join(missing)}: {site.dir / 'site.yaml'} has a part for each")
        self.urls = {p: [u.strip().rstrip("/") for u in urls[p].split(",") if u.strip()] for p in self.pieces}
        self.http = httpx.Client(timeout=60, transport=transport)
        self.done = Done()

    @classmethod
    def from_env(cls, site: Site, shrink: bool = False, only: tuple[str, ...] = (), why: str = "") -> Onboarding:
        env = os.environ
        return cls(
            site,
            {p: env.get(f"{p.upper()}_URL", "") for p in PIECES},
            {p: t for p in PIECES if (t := env.get(f"ONBOARD_{p.upper()}_TOKEN"))},
            shrink=shrink,
            why=why,
            only=only,
        )

    # -- calls ------------------------------------------------------------------------------------------------------
    def _call(self, piece: str, method: str, path: str, url: str | None = None, **kw: Any) -> Any:
        token = self.tokens.get(piece)
        headers = {"X-API-Key": token} if token and piece == "sigint" else {"Authorization": f"Bearer {token}"} if token else {}
        base = url or self.urls[piece][0]
        try:
            r = self.http.request(method, f"{base}{path}", headers=headers, **kw)
        except httpx.HTTPError as e:
            raise OnboardError(f"{piece.title()} doesn't answer at {base}: {e or type(e).__name__}") from e
        if r.status_code >= 400:
            try:
                body = r.json()
                why = body.get("detail") or body.get("error") or body
            except (ValueError, AttributeError):
                why = r.text[:300]
            hint = ""
            if r.status_code in (401, 403):
                hint = f". ONBOARD_{piece.upper()}_TOKEN must be a token that may do this"
            err = OnboardError(f"{piece.title()} refused {method} {path} ({r.status_code}): {why}{hint}")
            err.status = r.status_code
            raise err
        if not r.headers.get("content-type", "").startswith("application/json"):
            if path in ("/health", "/healthz"):
                return None  # Lattice's health check says "ok"
            raise OnboardError(f"{base} doesn't answer {path} as {piece.title()} would: is it the right address?")
        return r.json()

    def _setup(self, piece: str, dry_run: bool) -> dict[str, Any]:
        path = f"/ops/setups/{self.site.site}" if piece == "sigint" else f"/api/setups/{self.site.site}"
        params = {"dry_run": "true"} if dry_run else {}
        if piece in TWO:
            params |= ({} if dry_run else {"why": self.why}) | ({} if piece in self.named else {"by": BY})
        try:
            got: dict[str, Any] = self._call(piece, "PUT", path, json=self.site.setup(piece), params=params)
        except OnboardError as e:
            if e.status != 403 or "by" not in params:
                raise
            self.named.add(piece)  # the token has a name of its own there, and can't give another
            return self._setup(piece, dry_run)
        if not dry_run:
            self.done.warnings += [f"{piece.title()}: {w}" for w in got.get("warnings") or []]
        return got

    def _waits(self, piece: str, got: dict[str, Any]) -> bool:
        """Whether the piece goes by the setup it had until somebody else agrees to this one."""
        if not got.get("asked"):
            return False
        w = got.get("waiting") or {}
        what = f"{w['title']}. " if w.get("title") else ""  # Sigint gives the alarms, and Conn words them
        more = "two more people agree" if w.get("needs", 2) > 1 else "one more person agrees"  # this tool isn't a person
        self._line(f"{piece.title()}: waits for a second person, and goes by what it had until then")
        self.done.warnings.append(
            f"{piece.title()} has not taken this: it changes something that takes two people. {what}"
            f"It is made when {more} in Conn, and is dropped after a day"
        )
        return True

    def _line(self, text: str) -> None:
        self.done.lines.append(text)
        self.say(text)

    # -- the two passes ---------------------------------------------------------------------------------------------
    def check(self) -> list[str]:
        """Find what would stop it before any piece is sent its part. Returns what they warn of.

        Badge, Dispatch, Helm, Sigint and Dossier check their part themselves. Relay, Lattice and Seer have no such check,
        so this reads from each with its token, and looks for what is known to be refused."""
        site, warned = self.site, []
        reg = site.register() if "lattice" in self.pieces else None
        lessons = site.lessons() if "seer" in self.pieces else []
        for piece in self.pieces:
            for url in self.urls[piece]:
                self._call(piece, "GET", HEALTH.get(piece, "/healthz"), url)
        for url in self.urls.get("relay", []):
            self._call("relay", "GET", "/api/kinds", url)
        if "lattice" in self.pieces:
            self._check_lattice(reg, lessons)
        if "seer" in self.pieces:
            self._lessons()
        for piece in ("badge", "dispatch", "helm", "sigint", "dossier"):
            if piece in self.pieces:
                warned += [f"{piece.title()}: {w}" for w in self._setup(piece, dry_run=True).get("warnings") or []]
        return warned

    def run(self) -> Done:
        """Check, then send each piece its part in order. ``OnboardError`` says what stopped it."""
        self.check()
        if "relay" in self.pieces:
            self._relay()
        if "lattice" in self.pieces:
            self._lattice()
        for piece in ("badge", "dispatch", "helm"):
            self._holds(piece)
        if "sigint" in self.pieces:
            self._sigint()
        if "seer" in self.pieces:
            self._seer()
        self._holds("dossier")
        for piece in self.left_out:
            self._line(f"{piece.title()}: left out, {piece.upper()}_URL isn't set")
        self._healthy()
        return self.done

    def _holds(self, piece: str) -> None:
        """Send a piece its part, and say what it holds of the site now."""
        if piece not in self.pieces:
            return
        got = self._setup(piece, dry_run=False)
        if self._waits(piece, got):
            return
        holds = "; ".join(f"{k.replace('_', ' ')} {', '.join(v)}" for k, v in got["names"].items() if v)
        self._line(f"{piece.title()}: {holds or 'nothing'}{'' if got['changed'] else ' (as it was)'}")

    def _check_lattice(self, reg: tuple[dict[str, Any], dict[str, Any]] | None, lessons: list[dict[str, Any]]) -> None:
        there = None
        try:
            there = self._call("lattice", "GET", f"/api/ns/{self.site.ns}")
        except OnboardError as e:
            if e.status != 404:  # not one that is still to be made, but a token it doesn't take
                raise
        if reg is None and there is None:
            raise OnboardError(f"Lattice has no namespace {self.site.ns}, and site.yaml has no register to fill it with")
        coming: set[str] = set()
        if reg is not None:
            source = reg[1]
            n = len(source["records"])
            had = next((s["records"] for s in (there or {}).get("sources", []) if s["source"] == source["source"]), 0)
            if n < had / 2 and not self.shrink:  # Lattice would refuse it, after it took the ontology
                raise OnboardError(
                    f"the register has {n} records, and Lattice has {had} from it. If that many are really gone, add --shrink"
                )
            for r in source["records"]:
                for scheme, ids in r.get("identifiers", {}).items():
                    coming |= {f"{scheme}={i}" for i in (ids if isinstance(ids, list) else [ids])}
        for ref in {r for le in lessons for r in le.get("entities") or []} - coming:
            if there is None:
                raise OnboardError(f"a lesson names {ref}, which is not in the register")
            self._entity(ref)

    # -- each piece -------------------------------------------------------------------------------------------------
    def _relay(self) -> None:
        kinds: list[str] = []
        for url in self.urls["relay"]:
            try:
                kinds = push_kinds(url, sorted(KINDS.glob("*.yaml")), token=self.tokens.get("relay"))
            except httpx.HTTPStatusError as e:
                raise OnboardError(f"Relay at {url} refused a kind ({e.response.status_code}): {e.response.text[:300]}") from e
            except httpx.HTTPError as e:
                raise OnboardError(f"Relay doesn't answer at {url}: {e or type(e).__name__}") from e
        at = f", at {len(self.urls['relay'])} Relays" if len(self.urls["relay"]) > 1 else ""
        self._line(f"Relay: {len(kinds)} kinds from every piece ({', '.join(sorted({k.split('.')[0] for k in kinds}))}){at}")

    def _lattice(self) -> None:
        reg = self.site.register()
        if reg is None:
            return
        onto, source = reg
        base = f"/api/ns/{self.site.ns}"
        self._call("lattice", "PUT", base, json={"ontology": onto})
        self._call("lattice", "POST", f"{base}/sync", json={"sources": [source], "force": self.shrink})
        kinds = ", ".join(f"{n} {k}" for k, n in Counter(r["kind"] for r in source["records"]).items())
        rels = ", ".join(f"{t} ×{n}" for t, n in Counter(r["type"] for r in source["relations"]).items())
        self._line(f"Lattice: namespace {self.site.ns}, {kinds}; relations {rels}")

    def _sigint(self) -> None:
        got = self._setup("sigint", dry_run=False)
        if self._waits("sigint", got):
            return
        self.done.assets = got["assets"]
        bad = [r for r in got["assets"] if r["result"] == "error"]
        if bad:
            raise OnboardError("Sigint can't read " + "; ".join(f"{r['entity']}: {r['note']}" for r in bad))
        what = ", ".join(f"{n} {k}" for k, n in Counter(r["result"] for r in got["assets"]).items())
        self._line(f"Sigint: {len(got['records'])} alarm records; assets from Lattice: {what or 'none'}")

    def _entity(self, ref: str) -> str:
        if "=" not in ref:
            return ref  # a Lattice id
        found = self._call("lattice", "GET", f"/api/ns/{self.site.ns}/lookup", params={"ref": ref})["entities"]
        if len(found) != 1:
            raise OnboardError(f"a lesson names {ref}, and Lattice has {len(found) or 'nothing'} by that name")
        return str(found[0])

    def _lessons(self) -> dict[str, dict[str, Any]]:
        """This site's lessons that Seer has, by title."""
        most = 500  # the most Seer answers with
        kept = self._call("seer", "GET", "/lessons", params={"limit": most})
        if len(kept) >= most:  # one it doesn't show would be added a second time
            raise OnboardError(f"Seer has {most} lessons or more, too many to tell which of this site's it has")
        return {le["title"]: le for le in kept if le["source"] == f"site:{self.site.site}"}

    def _seer(self) -> None:
        source, have = f"site:{self.site.site}", self._lessons()
        news: Counter[str] = Counter()
        for le in self.site.lessons():
            body = {
                "title": le["title"],
                "body": le.get("body", ""),
                "tags": le.get("tags", []),
                "entities": [self._entity(r) for r in le.get("entities", [])],
                "source": source,
            }
            old = have.get(le["title"])
            if old is None:
                new, did = self._call("seer", "POST", "/lessons", json=body), "added"
            elif any(old[k] != v for k, v in body.items()):
                new, did = self._call("seer", "PATCH", f"/lessons/{old['id']}", json=body), "changed"
            else:
                new, did = old, "as they were"
            news[did] += 1
            self.done.lessons[le.get("key", le["title"])] = new["id"]
        self._line("Seer: lessons: " + (", ".join(f"{n} {did}" for did, n in news.items()) or "none"))

    def _healthy(self) -> None:
        """Each piece still says it is well, now that it runs the site."""
        for piece in self.pieces:
            for url in self.urls[piece]:
                h = self._call(piece, "GET", HEALTH.get(piece, "/healthz"), url)
                if isinstance(h, dict) and h.get("ok") is False:
                    self.done.warnings.append(f"{piece.title()} says it isn't well: {h.get('detail') or h}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Onboard a site to every piece of Ops OS, from its folder.")
    p.add_argument("folder", type=Path, help="the site's folder, with its site.yaml")
    p.add_argument("--check", action="store_true", help="only look for what would stop it; change nothing")
    p.add_argument("--shrink", action="store_true", help="let the register drop more than half of its records in Lattice")
    p.add_argument("--only", default="", help="send these parts and leave the others, such as dispatch,sigint for a site's own")
    p.add_argument("--why", default="", help="why it changes, for whoever has to agree where that takes two people")
    a = p.parse_args(argv)
    onboarding, failed, warnings = None, False, []
    try:
        onboarding = Onboarding.from_env(Site(a.folder), a.shrink, tuple(x for x in a.only.split(",") if x), a.why)
        if a.check:
            warnings = onboarding.check()
            print(f"{onboarding.site.site}: nothing found that would stop it. Nothing was changed.")
        else:
            warnings = onboarding.run().warnings
            waits = any("takes two people" in w for w in warnings)
            print(f"{onboarding.site.site} is onboarded{', apart from what waits' if waits else ''}.")
    except OnboardError as e:
        print(f"error: {e}", file=sys.stderr)
        failed, warnings = True, onboarding.done.warnings if onboarding else []
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
