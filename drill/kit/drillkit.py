"""The drill kit: start a scenario's stack from nothing, onboard it, replay its history, and check every hop.

Every drill in ``drill/<scenario>/`` is self-contained: its ``scenario.yaml`` names the site and the ports, and the
folder holds the configs each piece starts with, the ontology and register Lattice gets, the assets and alarm records
Sigint gets, the lessons Seer gets, and the history it replays. A drill run is::

    with Stack(HERE) as s:          # a fresh state folder; NATS, Lattice, Relay, Dispatch, Helm, Seer, Conn started
        s.onboard()                 # kinds to Relay, ontology and register to Lattice, lessons to Seer, assets to Sigint
        ...                         # the scenario's steps, through each piece's own API
                                    # on exit every process stops, unless --keep

The pieces are the sibling checkouts' installs (``<src>/<piece>/.venv/bin/<piece>``, else the one on the PATH); the
drill itself runs in Sigint's venv with ``relay`` installed beside it, because Sigint has no service that reads
Lattice assets and a historian on its own yet, so the drill is its runner. Nothing here imports another piece's code
except that runner, and nothing reads a file outside this repo.
"""

from __future__ import annotations

import argparse
import contextlib
import gzip
import importlib.util
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pandas as pd
import yaml

KIT = Path(__file__).resolve().parent
DRILLS = KIT.parent
RELAY = DRILLS.parent
SRC = Path(os.environ.get("OPS_OS_SRC", RELAY.parent))
KINDS = RELAY / "examples" / "kinds"  # every piece's kinds, Relay's copies: the only kinds a drill pushes


# -- output --------------------------------------------------------------------------------------------------------
FINDINGS: list[str] = []


def section(msg: str) -> None:
    print(msg, flush=True)


def step(msg: str) -> None:
    print(f"  ✓ {msg}", flush=True)


def note(msg: str) -> None:
    """A finding: something that works but shows where the design still assumes one kind of site."""
    FINDINGS.append(msg)
    print(f"  ! {msg}", flush=True)


def until(what: str, check: Callable[[], Any], timeout: float = 30.0, every: float = 0.3) -> Any:
    end = time.time() + timeout
    while time.time() < end:
        try:
            got = check()
        except (httpx.HTTPError, KeyError, ValueError):
            got = None
        if got:
            return got
        time.sleep(every)
    raise SystemExit(f"  ✗ gave up waiting: {what}")


def never(what: str, check: Callable[[], Any], wait: float) -> None:
    """Fail if ``check`` turns true within ``wait`` seconds."""
    end = time.time() + wait
    while time.time() < end:
        with contextlib.suppress(httpx.HTTPError, KeyError, ValueError):
            if check():
                raise SystemExit(f"  ✗ {what}")
        time.sleep(0.3)


# -- the stand-in pager ----------------------------------------------------------------------------------------------
def _page(path: str, body: dict[str, Any]) -> dict[str, Any]:
    if "address" in body:  # the webhook's own shape
        return {"service": body["address"], "at": time.time(), **body, "data": {"url": body.get("link"), "tag": body.get("tag")}}
    level = ((body.get("data") or {}).get("push") or {}).get("interruption-level")
    quiet = level == "passive" or body.get("message") == "clear_notification"
    return {"service": path.rsplit("/", 1)[-1], "at": time.time(), "quiet": quiet, **body}


@dataclass
class Pager:
    """Stands in for both targets of Relay's notify bridge, Home Assistant's ``/api/services/notify/<service>`` and a
    webhook, keeping each page with the phone it went to and whether it made a sound."""

    port: int
    pages: list[dict[str, Any]] = field(default_factory=list)

    def start(self) -> Pager:
        pages = self.pages

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - the stdlib's name
                body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
                pages.append(_page(self.path, body))
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.end_headers()
                self.wfile.write(b"[]")

            def log_message(self, *args: Any) -> None:
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        return self

    def since(self, n: int) -> list[dict[str, Any]]:
        return self.pages[n:]

    def rings(self, n: int = 0) -> list[dict[str, Any]]:
        """The pages since the first ``n`` that made a sound: not a quiet update or a "cleared" note."""
        return [p for p in self.pages[n:] if not p["quiet"]]

    def about(self, text: str, start: int = 0) -> dict[str, Any] | None:
        return next((p for p in self.pages[start:] if text in json.dumps(p)), None)

    def stop(self) -> None:
        self.srv.shutdown()


# -- a network link that can be cut ----------------------------------------------------------------------------------
class Link:
    """A TCP proxy standing in for a site's uplink: ``down()`` drops every connection and refuses new ones."""

    def __init__(self, listen: int, target: int) -> None:
        self.listen, self.target, self.up_ = listen, target, True
        self.conns: list[socket.socket] = []
        self.lock = threading.Lock()
        self.srv = socket.create_server(("127.0.0.1", listen), reuse_port=False)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            if not self.up_:
                c.close()
                continue
            try:
                u = socket.create_connection(("127.0.0.1", self.target))
            except OSError:
                c.close()
                continue
            with self.lock:
                self.conns += [c, u]
            for a, b in ((c, u), (u, c)):
                threading.Thread(target=self._pipe, args=(a, b), daemon=True).start()

    @staticmethod
    def _pipe(a: socket.socket, b: socket.socket) -> None:
        try:
            while data := a.recv(65536):
                b.sendall(data)
        except OSError:
            pass
        finally:
            for s in (a, b):
                with contextlib.suppress(OSError):
                    s.close()

    def down(self) -> None:
        self.up_ = False
        with self.lock:
            for s in self.conns:
                with contextlib.suppress(OSError):
                    s.shutdown(socket.SHUT_RDWR)
                    s.close()
            self.conns.clear()

    def up(self) -> None:
        self.up_ = True

    def close(self) -> None:
        self.down()
        self.srv.close()


# -- the stack -------------------------------------------------------------------------------------------------------
def _bin(piece: str) -> str:
    own = SRC / piece / ".venv" / "bin" / piece
    if own.exists():
        return str(own)
    found = shutil.which(piece)
    if not found:
        raise SystemExit(f"  ✗ no {piece}: run `make install` in {SRC / piece}, or put `{piece}` on the PATH")
    return found


def load_module(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem.replace("-", "_"), path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class Stack:
    """One scenario's Ops OS on this machine, from a fresh state folder, and the calls a drill makes on it."""

    def __init__(self, folder: Path, args: argparse.Namespace | None = None) -> None:
        self.dir = folder
        self.spec: dict[str, Any] = yaml.safe_load((folder / "scenario.yaml").read_text())
        self.site: str = self.spec["site"]
        self.ns: str = self.spec["lattice"]["namespace"]
        self.ports: dict[str, int] = dict(self.spec["ports"])
        self.args = args or argparse.Namespace(keep=False, state=None, report=None, clock=None)
        self.state = Path(self.args.state or tempfile.mkdtemp(prefix=f"ops-os-{folder.name}-"))
        self.state.mkdir(parents=True, exist_ok=True)
        self.procs: dict[str, subprocess.Popen[bytes]] = {}
        self.http = httpx.Client(timeout=15)
        self.pager = Pager(self.ports["pager"])
        self.link: Link | None = None
        self.report: dict[str, Any] = {"scenario": folder.name, "site": self.site}
        self.sigint: Sigint | None = None

    # urls
    def url(self, piece: str) -> str:
        return f"http://127.0.0.1:{self.ports[piece]}"

    # lifecycle -------------------------------------------------------------------------------------------------
    def __enter__(self) -> Stack:
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        if self.args.report:
            Path(self.args.report).write_text(json.dumps(self.report | {"findings": FINDINGS}, indent=1, default=str))
        if self.sigint:
            self.sigint.close()
        if self.args.keep:
            pids = " ".join(str(p.pid) for p in self.procs.values())
            print(f"left running; state and logs in {self.state}. Stop with: kill -- {pids}")
            return
        self.stop()

    def render(self, name: str) -> Path:
        text = (self.dir / "config" / name).read_text()
        for k, v in {"STATE": self.state, "DRILL": self.dir, "RELAY": RELAY, "KINDS": KINDS}.items():
            text = text.replace("${" + k + "}", str(v))
        out = self.state / name
        out.write_text(text)
        return out

    def _run(self, name: str, cmd: list[str], env: dict[str, str] | None = None) -> None:
        log = (self.state / f"{name}.log").open("wb")
        self.procs[name] = subprocess.Popen(
            cmd, stdout=log, stderr=subprocess.STDOUT, env={**os.environ, **(env or {})}, start_new_session=True
        )

    def _wait(self, name: str, url: str, timeout: float = 30.0) -> None:
        end = time.time() + timeout
        while time.time() < end:
            if self.procs[name].poll() is not None:
                raise SystemExit(f"  ✗ {name} exited: see {self.state / (name + '.log')}")
            with contextlib.suppress(httpx.HTTPError):
                if self.http.get(url, timeout=2).status_code < 500:
                    return
            time.sleep(0.3)
        raise SystemExit(f"  ✗ {name} didn't come up on {url}: see {self.state / (name + '.log')}")

    def _nats(self, name: str, port: int, domain: str | None, extra: str = "") -> None:
        conf = self.state / f"{name}.conf"
        js = f"domain: {domain}, " if domain else ""  # a JetStream domain only where a leaf node links in
        conf.write_text(
            f'server_name: {name}\nlisten: 127.0.0.1:{port}\njetstream {{ {js}store_dir: "{self.state / name}" }}\n{extra}\n'
        )
        self._run(name, [shutil.which("nats-server") or "nats-server", "-c", str(conf)])
        end = time.time() + 15
        while time.time() < end:
            with contextlib.suppress(OSError):
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                return
            time.sleep(0.2)
        raise SystemExit(f"  ✗ NATS {name} didn't start: see {self.state / (name + '.log')}")

    def start(self) -> None:
        section(f"Start {self.dir.name}: site {self.site}, a fresh state in {self.state}")
        leaf = self.spec.get("leaf")
        # the hub advertises the link, not its own port, or the leaf would reconnect around the cut
        hub_extra = (
            f'leafnodes {{ listen: 127.0.0.1:{leaf["hub_leafnodes"]}, advertise: "127.0.0.1:{leaf["link"]}" }}' if leaf else ""
        )
        self._nats("nats", self.ports["nats"], self.site if leaf else None, hub_extra)
        if leaf:  # the other site's own NATS and Relay, linked to the hub through a link the drill can cut
            self.link = Link(leaf["link"], leaf["hub_leafnodes"])
            self._nats(
                "nats-leaf",
                leaf["nats"],
                leaf["site"],
                f'leafnodes {{ reconnect: "1s", remotes: [{{ url: "nats-leaf://127.0.0.1:{leaf["link"]}" }}] }}',
            )
        self._run(
            "lattice",
            [
                _bin("lattice"),
                "serve",
                "--config",
                "/dev/null",
                "--port",
                str(self.ports["lattice"]),
                "--data-dir",
                str(self.state / "lattice"),
            ],
        )
        self._wait("lattice", f"{self.url('lattice')}/healthz")
        env = {"DRILL_PAGER_TOKEN": "drill"}
        self._run("relay", [_bin("relay"), "-c", str(self.render("relay.yaml")), "serve"], env)
        self._wait("relay", f"{self.url('relay')}/healthz")
        if leaf:
            self._run("relay-leaf", [_bin("relay"), "-c", str(self.render("relay-leaf.yaml")), "serve"], env)
            self._wait("relay-leaf", f"http://127.0.0.1:{leaf['relay']}/healthz")
        for piece in ("dispatch", "helm", "seer", "conn"):
            if piece in self.ports:
                self._run(piece, [_bin(piece), "-c", str(self.render(f"{piece}.yaml")), "serve"])
                self._wait(piece, f"{self.url(piece)}/healthz")
        self.pager.start()
        up = ", ".join(
            f"{p.title()} :{self.ports[p]}" for p in ("lattice", "relay", "dispatch", "helm", "seer", "conn") if p in self.ports
        )
        step(
            f"up: NATS :{self.ports['nats']}, {up}"
            + (
                f"; {leaf['site']}'s NATS :{leaf['nats']} and Relay :{leaf['relay']}, linked through :{leaf['link']}"
                if leaf
                else ""
            )
        )

    def stop(self) -> None:
        for p in reversed(list(self.procs.values())):
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGTERM)
        for p in self.procs.values():
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(p.pid, signal.SIGKILL)
        if self.link:
            self.link.close()
        with contextlib.suppress(Exception):
            self.pager.stop()
        if not self.args.state:
            shutil.rmtree(self.state, ignore_errors=True)

    # onboarding ------------------------------------------------------------------------------------------------
    def onboard(self) -> None:
        """Give each piece what it owns about this site, through its own API: Relay the kinds every piece publishes,
        Lattice the ontology and the register, Seer the site's lessons, Sigint the assets and alarm records.
        Dispatch's processes and Helm's policies are in the configs they started with: neither takes them over HTTP."""
        section("Onboard the site")
        pushed = self.push_kinds(self.url("relay"))
        if self.spec.get("leaf"):
            self.push_kinds(f"http://127.0.0.1:{self.spec['leaf']['relay']}")
        step(f"Relay: {len(pushed)} kinds from every piece ({', '.join(sorted({k.split('.')[0] for k in pushed}))})")
        out = self.lattice_onboard()
        step(f"Lattice: namespace {self.ns}, {out}")
        lessons = self.seer_onboard()
        if lessons:
            step(f"Seer: {len(lessons)} lesson(s): " + "; ".join(f"'{t}'" for t in lessons))
        self.sigint = Sigint(self)
        n = self.sigint.onboard()
        step(f"Sigint: {n} assets from Lattice, each with its tags and limits; alarm records from sigint/alarms.yaml")
        procs = self.http.get(f"{self.url('dispatch')}/api/processes").json()
        pol = self.http.get(f"{self.url('helm')}/api/policies").json() if "helm" in self.ports else []
        step(
            f"Dispatch runs {', '.join(p['name'] for p in procs)}"
            + (f"; Helm holds {len(pol)} policies" if pol else "")
            + " (from their config files: neither takes them over its API)"
        )

    def push_kinds(self, url: str) -> list[str]:
        from relay.registry import push_kinds

        return push_kinds(url, sorted(KINDS.glob("*.yaml")))

    def lattice_onboard(self) -> str:
        reg = self.spec["lattice"]
        mod = load_module(self.dir / reg.get("loader", "../kit/register.py"))
        source = mod.load(reg.get("site", self.site), self.dir / reg["register"])
        onto = yaml.safe_load((self.dir / reg["ontology"]).read_text())
        base = f"{self.url('lattice')}/api/ns/{self.ns}"
        r = self.http.put(base, json={"ontology": onto})
        r.raise_for_status()
        r = self.http.post(f"{base}/sync", json={"sources": [source]}, timeout=60)
        r.raise_for_status()
        kinds: dict[str, int] = {}
        for rec in source["records"]:
            kinds[rec["kind"]] = kinds.get(rec["kind"], 0) + 1
        rels: dict[str, int] = {}
        for rel in source["relations"]:
            rels[rel["type"]] = rels.get(rel["type"], 0) + 1
        return ", ".join(f"{n} {k}" for k, n in kinds.items()) + "; relations " + ", ".join(f"{k} ×{n}" for k, n in rels.items())

    def entity(self, ref: str) -> str:
        """The Lattice id for an identifier (``element=harbor/GS-28R``)."""
        url = f"{self.url('lattice')}/api/ns/{self.ns}/lookup"
        got = until(f"Lattice to know {ref}", lambda: self.http.get(url, params={"ref": ref}).json()["entities"], 10)
        return str(got[0])

    def neighbors(self, eid: str, rtype: str, direction: str = "in") -> list[dict[str, Any]]:
        got = self.http.get(
            f"{self.url('lattice')}/api/ns/{self.ns}/entities/{eid}/neighbors", params={"type": rtype, "direction": direction}
        ).json()["entities"]
        return [e for e in got if e["id"] != eid]  # Lattice lists the entity itself among its neighbors

    def seer_onboard(self) -> list[str]:
        f = self.dir / "seer" / "lessons.yaml"
        if "seer" not in self.ports or not f.exists():
            return []
        self.lessons: dict[str, str] = {}
        for le in yaml.safe_load(f.read_text())["lessons"]:
            body = {**le, "entities": [self.entity(r) for r in le.get("entities", [])], "source": f"{self.dir.name} drill"}
            body.pop("key", None)
            r = self.http.post(f"{self.url('seer')}/lessons", json=body)
            r.raise_for_status()
            self.lessons[le.get("key", le["title"])] = r.json()["id"]
        return [le for le in self.lessons]

    # history ---------------------------------------------------------------------------------------------------
    def history(self, end_at: pd.Timestamp | None = None) -> tuple[pd.DataFrame, pd.Timedelta]:
        """The scenario's recorded history (``data/historian.csv.gz``: time, tag, value), shifted so it ends at
        ``end_at`` (default five minutes ago, or the last time it was ``--clock``), and the shift. A drill names a
        recorded time in the shifted history as ``recorded + shift``, never by the shifted clock, which depends on
        the time of day the drill runs."""
        with gzip.open(self.dir / "data" / "historian.csv.gz", "rt") as f:
            long = pd.read_csv(f, parse_dates=["time"])
        wide = long.pivot_table(index="time", columns="tag", values="value", aggfunc="last").sort_index()
        freq = self.spec.get("history", {}).get("freq")
        if freq:
            wide = wide.reindex(pd.date_range(wide.index[0], wide.index[-1], freq=freq))
        if end_at is None:
            end_at = pd.Timestamp.now().floor("min") - pd.Timedelta(minutes=5)
            clock = getattr(self.args, "clock", None)
            if clock:  # end at the last time the clock showed this, so a run can be made as if at any time of day
                at_clock = end_at.normalize() + pd.Timedelta(clock + ":00")
                end_at = at_clock if at_clock <= end_at else at_clock - pd.Timedelta(days=1)
        shift = end_at - wide.index[-1]
        return wide.set_axis(wide.index + shift), shift

    # each piece's API ------------------------------------------------------------------------------------------
    def act(self, action: str, target: str, viewer: str, **fields: Any) -> httpx.Response:
        """What a person does in Conn (``POST /api/act``), forwarded to the owner."""
        return self.http.post(
            f"{self.url('conn')}/api/act", json={"action": action, "target": target, "viewer": viewer, "fields": fields}
        )

    def cases(self, **q: Any) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = self.http.get(f"{self.url('dispatch')}/cases", params={"limit": 500, **q}).json()
        return out

    def case(self, case_id: str) -> dict[str, Any]:
        out: dict[str, Any] = self.http.get(f"{self.url('dispatch')}/cases/{case_id}").json()
        return out

    def case_for(self, alert_id: str, timeout: float = 30.0) -> dict[str, Any]:
        return dict(
            until(
                f"Dispatch's case for alert {alert_id[:12]}",
                lambda: next((c for c in self.cases() if (c.get("data") or {}).get("alert_id") == alert_id), None),
                timeout,
            )
        )

    def task(self, case_id: str, step_name: str, state: str | None = None, timeout: float = 30.0) -> dict[str, Any]:
        return dict(
            until(
                f"the {step_name} task on {case_id}",
                lambda: next(
                    (
                        t
                        for t in self.case(case_id).get("tasks", [])
                        if t["step"] == step_name and (state is None or t["state"] == state)
                    ),
                    None,
                ),
                timeout,
            )
        )

    def work(self, person: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = self.http.get(f"{self.url('dispatch')}/work", params={"for": person}).json()
        return out

    def on_call(self, role: str) -> list[str]:
        """Who Dispatch says holds a role now."""
        [now] = self.http.get(f"{self.url('dispatch')}/api/on-call", params={"role": role}).json()
        people: list[str] = now["people"]
        return people

    def put_on(self, role: str, person: str) -> None:
        """Put someone on a role from now on, in place of its rota and of whoever a drill put on before."""
        base = f"{self.url('dispatch')}/api/on-call/overrides"
        for o in self.http.get(base).json():
            if o["role"] == role:
                self.http.delete(f"{base}/{o['id']}", params={"by": person}).raise_for_status()
        ends = (pd.Timestamp.now(tz="UTC") + pd.Timedelta(hours=8)).isoformat()
        r = self.http.post(base, json={"role": role, "person": person, "by": person, "ends": ends})
        r.raise_for_status()
        assert self.on_call(role) == [person], self.on_call(role)

    def command(self, cmd_id: str) -> dict[str, Any]:
        out: dict[str, Any] = self.http.get(f"{self.url('helm')}/commands/{cmd_id}").json()
        return out

    def request(
        self, target: str, action: str, by: str, reason: str, case: dict[str, Any] | None = None, **params: Any
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"target": target, "action": action, "params": params, "requested_by": by, "reason": reason}
        if case:
            body |= {"case_id": case["id"], "correlation": case["correlation"]}
        r = self.http.post(f"{self.url('helm')}/commands", json=body)
        r.raise_for_status()
        out: dict[str, Any] = r.json()
        return out

    def settled(self, cmd_id: str, timeout: float = 30.0) -> dict[str, Any]:
        return dict(
            until(
                f"command {cmd_id} to settle",
                lambda: (c := self.command(cmd_id)) and c["state"] not in ("pending", "running") and c,
                timeout,
            )
        )

    def chain(self, case_id: str) -> list[str]:
        v = self.http.get(f"{self.url('conn')}/api/case/{case_id}").json()
        return list(dict.fromkeys(m["kind"] for m in v.get("timeline", [])))


class Sigint:
    """Sigint for the drill: its Lattice assets, its alarm records and its event log, publishing on Relay. It runs in
    this process because Sigint has no service that reads Lattice assets and a historian on its own yet."""

    def __init__(self, s: Stack, nats_port: int | None = None, site: str | None = None) -> None:
        self.s = s
        os.environ["LATTICE_URL"] = s.url("lattice")
        os.environ["SIGINT_ALARMS"] = str(s.dir / "sigint" / "alarms.yaml")
        self.state_url = f"sqlite:///{s.state}/sigint.db"
        os.environ["SIGINT_STATE_URL"] = self.state_url
        self.port = nats_port or (s.spec["leaf"]["nats"] if s.spec.get("sigint_at") == "leaf" else s.ports["nats"])
        self.site = site or (s.spec["leaf"]["site"] if s.spec.get("sigint_at") == "leaf" else s.site)

    def onboard(self) -> int:
        from sigint.events import EventLog
        from sigint.lattice_assets import LatticeAssets
        from sigint.relay_link import RelaySink

        self.la = LatticeAssets.from_file(str(self.s.dir / "sigint" / "assets.yaml"), self.state_url)
        rows = self.la.sync()
        bad = [r for r in rows if r.get("result") not in ("added", "updated", "unchanged", "resumed") or r.get("note")]
        assert not bad, bad
        self.assets = {x.id: x for x in self.la.registry.all() if x.status == "active"}
        self.sink = RelaySink.from_url(f"relay+nats://127.0.0.1:{self.port}?site={self.site}")
        self.log = EventLog.from_url(self.state_url, sinks=[self.sink])
        self.sink.listen(lambda eid, lab, n: self.log.set_label(eid, lab, n, self.la.store))
        return len(self.assets)

    def replay(self, data: pd.DataFrame, start: pd.Timestamp | None, end: pd.Timestamp | None) -> list[Any]:
        """Feed every asset the historian's rows in [start, end); returns the events that opened."""
        from sigint.assets import run_assets

        before = {e.id for e in self.log.all()}
        chunk = data.loc[start:end]
        if end is not None:
            chunk = chunk[chunk.index < end]
        run_assets(chunk, self.la.registry, self.la.store, events=self.log)  # causes before what they reach
        return sorted((e for e in self.log.all() if e.id not in before), key=lambda e: pd.Timestamp(e.start))

    def get(self, eid: str) -> Any:
        return self.log.get(eid)

    def label(self, eid: str) -> str | None:
        e = self.log.get(eid)
        return e.label if e is not None else None

    def open(self) -> list[Any]:
        return [e for e in self.log.all() if e.open]

    def kpis(self) -> dict[str, Any]:
        from sigint.alarm_records import AlarmBook

        out: dict[str, Any] = AlarmBook.load().kpis(self.log.all())
        return out

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.sink.close()


def args(doc: str, argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=doc.split("\n\n")[0])
    p.add_argument("--keep", action="store_true", help="leave the stack running at the end, to look at it in Conn")
    p.add_argument("--state", help="the state folder (default: a new temporary one, removed at the end)")
    p.add_argument("--report", help="also write the drill's numbers and findings to this JSON file")
    p.add_argument("--clock", help="end the history at the last time it was HH:MM here, as if run at that time of day")
    return p.parse_args(argv)


@contextlib.contextmanager
def timed(into: dict[str, Any], key: str) -> Iterator[None]:
    t = time.time()
    yield
    into[key] = round(time.time() - t, 2)


def kpis(s: Stack) -> None:
    assert s.sigint
    section("Alarm KPIs")
    k = s.sigint.kpis()
    for rec in k["records"]:
        if rec["events"]:
            step(
                f"{rec['record']} ({rec['priority']}): {rec['events']} alarms, {rec['true']} true, {rec['false']} false, "
                f"{rec['consequential']} consequential"
            )
    s.report["kpis"] = {r["record"]: {x: r[x] for x in ("events", "true", "false", "consequential")} for r in k["records"]}
