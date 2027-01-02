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
import json
import os
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from email import message_from_bytes, policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import yaml

KIT = Path(__file__).resolve().parent
DRILLS = KIT.parent
RELAY = DRILLS.parent
SRC = Path(os.environ.get("OPS_OS_SRC", RELAY.parent))
KINDS = RELAY / "examples" / "kinds"  # every piece's kinds, Relay's copies: the only kinds a drill pushes
TOKEN, ONBOARD = "drill", "drill-onboard"  # Helm's tokens on this machine: Conn's and the drill's, and the onboarding tool's

sys.path.insert(0, str(RELAY / "tools"))
import onboard  # noqa: E402
from onboard import load_module  # noqa: E402, F401 - the drills use it too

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
    if "topic" in body:  # ntfy: 2 and under make no sound
        data = {"url": body.get("click"), "tag": body["sequence_id"]}
        return {"service": body["topic"], "at": time.time(), "quiet": body["priority"] <= 2, **body, "data": data}
    if "attachments" in body:  # Teams: a card, which is never quiet and replaces nothing
        card = body["attachments"][0]["content"]
        title, message, *_ = [x["inlines"][0]["text"] for x in card["body"]] + [""]
        data = {"url": card["actions"][0]["url"], "tag": None}
        return {"service": path.rsplit("/", 1)[-1], "at": time.time(), "quiet": False, "title": title, "message": message} | {
            "data": data
        }
    if "address" in body:  # the webhook's own shape
        return {"service": body["address"], "at": time.time(), **body, "data": {"url": body.get("link"), "tag": body.get("tag")}}
    level = ((body.get("data") or {}).get("push") or {}).get("interruption-level")
    quiet = level == "passive" or body.get("message") == "clear_notification"
    return {"service": path.rsplit("/", 1)[-1], "at": time.time(), "quiet": quiet, **body}


@dataclass
class Pager:
    """Stands in for the services behind Relay's notify bridge (Home Assistant's ``/api/services/notify/<service>``,
    ntfy at ``/ntfy``, a Teams webhook, any other webhook, and a mail server when it has a ``mail`` port), keeping each
    page with the phone or address it went to and whether it made a sound. The paths in ``down`` answer 503."""

    port: int
    mail: int | None = None
    down: set[str] = field(default_factory=set)
    pages: list[dict[str, Any]] = field(default_factory=list)

    def start(self) -> Pager:
        pages, down = self.pages, self.down

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - the stdlib's name
                body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
                if any(self.path.startswith(p) for p in down):
                    self.send_response(503)
                    self.end_headers()
                    return
                pages.append(_page(self.path, body))
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.end_headers()
                self.wfile.write(b"[]")

            def do_DELETE(self) -> None:  # noqa: N802 - ntfy takes a page away
                topic, tag = self.path.split("/")[-2:]
                pages.append({"service": topic, "at": time.time(), "quiet": True, "title": "", "data": {"url": None, "tag": tag}})
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args: Any) -> None:
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.smtp = _mail_server(self.mail, pages) if self.mail else None
        return self

    def since(self, n: int) -> list[dict[str, Any]]:
        return self.pages[n:]

    def rings(self, n: int = 0) -> list[dict[str, Any]]:
        """The pages since the first ``n`` that made a sound: not a quiet update or a "cleared" note."""
        return [p for p in self.pages[n:] if not p["quiet"]]

    def about(self, text: str, start: int = 0, service: str | None = None) -> dict[str, Any] | None:
        """The first page that says it, or the first at ``service``: one for both a phone and Teams has no order."""
        return next((p for p in self.pages[start:] if text in json.dumps(p) and service in (None, p["service"])), None)

    def stop(self) -> None:
        self.srv.shutdown()
        if self.smtp:
            self.smtp.shutdown()


class Provider:
    """Stands in for the OpenID Connect provider that people sign in with, such as Pocket ID: its addresses, its key, and the
    token each person gets."""

    def __init__(self, port: int) -> None:
        import jwt  # Sigint's, for its own sign-in; only a drill where people sign in needs it
        from cryptography.hazmat.primitives.asymmetric import rsa

        self.issuer, self._jwt = f"http://127.0.0.1:{port}", jwt
        self._key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self._key.public_key())) | {"kid": "drill", "alg": "RS256"}
        says = {
            "/.well-known/openid-configuration": {"issuer": self.issuer, "jwks_uri": f"{self.issuer}/jwks"},
            "/jwks": {"keys": [jwk]},
        }

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 - the stdlib's name
                found = says.get(self.path)
                self.send_response(200 if found else 404)
                self.send_header("content-type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(found or {}).encode())

            def log_message(self, *args: Any) -> None:
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def token(self, name: str, groups: list[str]) -> str:
        t = int(time.time())
        claims = {"iss": self.issuer, "aud": "conn", "sub": f"id-{name}", "iat": t, "exp": t + 3600}
        claims |= {"preferred_username": name, "groups": groups}
        return str(self._jwt.encode(claims, self._key, algorithm="RS256", headers={"kid": "drill"}))

    def stop(self) -> None:
        self.srv.shutdown()


def _mail_server(port: int, pages: list[dict[str, Any]]) -> socketserver.BaseServer:
    """Just enough SMTP to take a page: no sign-in, no TLS, nothing sent on."""

    class Mail(socketserver.StreamRequestHandler):
        def say(self, line: str) -> None:
            self.wfile.write(f"{line}\r\n".encode())

        def handle(self) -> None:
            self.say("220 drill")
            to = ""
            while line := self.rfile.readline().decode().strip():
                verb = line.split(" ")[0].split(":")[0].upper()
                if verb == "RCPT":
                    to = line.partition("<")[2].partition(">")[0]
                if verb == "DATA":
                    self.say("354 go on")
                    raw = b""
                    while (part := self.rfile.readline()) not in (b".\r\n", b""):
                        raw += part.removeprefix(b".") if part.startswith(b"..") else part
                    msg: Any = message_from_bytes(raw, policy=policy.default)
                    message, _, link = msg.get_body(("plain",)).get_content().strip().partition("\n\n")
                    page = {"service": to, "at": time.time(), "title": str(msg["subject"]), "message": message}
                    pages.append(page | {"quiet": msg["importance"] == "low", "data": {"url": link, "tag": msg["references"]}})
                self.say("221 bye" if verb == "QUIT" else "250 ok")
                if verb == "QUIT":
                    return

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address, daemon_threads = True, True

    srv = Server(("127.0.0.1", port), Mail)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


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
def _found(piece: str) -> str | None:
    own = SRC / piece / ".venv" / "bin" / piece
    return str(own) if own.exists() else shutil.which(piece)


def _bin(piece: str) -> str:
    found = _found(piece)
    if not found:
        raise SystemExit(f"  ✗ no {piece}: run `make install` in {SRC / piece}, or put `{piece}` on the PATH")
    return found


class Stack:
    """One scenario's Ops OS on this machine, from a fresh state folder, and the calls a drill makes on it."""

    def __init__(self, folder: Path, args: argparse.Namespace | None = None) -> None:
        self.dir = folder
        self.spec: dict[str, Any] = yaml.safe_load((folder / "scenario.yaml").read_text())
        self.site: str = self.spec["site"]
        self.onboarding = onboard.Site(folder)  # the site being onboarded: at the outage, the hub's leaf
        self.ns = str(self.onboarding.ns)
        self.ports: dict[str, int] = dict(self.spec["ports"])
        if "badge" in self.ports and not _found("badge"):  # its repository is private, so it isn't on every machine
            step("no badge here, so who acts is what Dispatch's setup says")
            del self.ports["badge"]
        self.args = args or argparse.Namespace(keep=False, state=None, report=None, clock=None)
        self.state = Path(self.args.state or tempfile.mkdtemp(prefix=f"ops-os-{folder.name}-"))
        self.state.mkdir(parents=True, exist_ok=True)
        self.procs: dict[str, subprocess.Popen[bytes]] = {}
        self.envs: dict[str, dict[str, str]] = {}
        self.sigint_state = f"sqlite:///{self.state}/sigint.db"
        self.http = httpx.Client(timeout=15, event_hooks={"request": [self._sign]})
        self.pager = Pager(self.ports["pager"], self.ports.get("mail"))
        leaf = self.spec.get("leaf") or {}
        self.leaf_pager = Pager(leaf["pager"]) if "pager" in leaf else None  # what the leaf's own Relay reaches
        self.link: Link | None = None
        self.radio: Link | None = None  # to the field's control system, when the drill has one
        self.report: dict[str, Any] = {"scenario": folder.name, "site": self.site}
        self.sigint: Sigint | None = None
        # where people sign in, what each comes with: a real person's sign-in, a made-up one's own token
        self.provider: Provider | None = None
        self.people = {p: f"drill-{p}" for p in self.spec.get("callers", [])}

    # urls
    def url(self, piece: str) -> str:
        return f"http://127.0.0.1:{self.ports[piece]}"

    def _sign(self, r: httpx.Request) -> None:
        """Helm and Badge have callers and Sigint a key, so they ask for one, and so does a Conn with sign-in. The drill's
        calls carry what Conn has, unless somebody makes them."""
        asks = [self.ports.get(p) for p in ("helm", "sigint", "badge", *(["conn"] if self.people else []))]
        if r.url.port in asks:
            r.headers.setdefault("Authorization", f"Bearer {TOKEN}")

    def _as(self, who: str) -> dict[str, str]:
        """What somebody's own requests carry, where people sign in."""
        return {"Authorization": f"Bearer {self.people[who]}"} if who in self.people else {}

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
        if name.startswith("dispatch") and "badge" not in self.ports and "badge" in (said := yaml.safe_load(text)):
            text = yaml.safe_dump({k: v for k, v in said.items() if k != "badge"})  # without one it goes by the setup alone
        out = self.state / name
        out.write_text(text)
        return out

    def _run(self, name: str, cmd: list[str], env: dict[str, str] | None = None) -> None:
        log = (self.state / f"{name}.log").open("wb")
        self.envs[name] = {**os.environ, **(env or {})}
        self.procs[name] = subprocess.Popen(
            cmd, stdout=log, stderr=subprocess.STDOUT, env=self.envs[name], start_new_session=True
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
        known = self.state / "lattice.yaml"
        known.write_text(yaml.safe_dump({"relay": {"url": self.url("relay"), "every": 1}}))  # it says there what is new or gone
        self._run(
            "lattice",
            [
                _bin("lattice"),
                "serve",
                "--config",
                str(known),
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
        tokens = {"HELM_TOKEN": TOKEN, "ONBOARD_HELM_TOKEN": ONBOARD, "DISPATCH_HELM_TOKEN": "drill-dispatch"}
        tokens |= {"BADGE_TOKEN": TOKEN, "ONBOARD_BADGE_TOKEN": ONBOARD, "DISPATCH_BADGE_TOKEN": "drill-dispatch"}
        tokens |= {"SIGINT_API_KEY": TOKEN, "CONN_TOKEN": TOKEN if self.people else ""}
        tokens |= {f"CREW_{p.upper()}": token for p, token in self.people.items()}
        if "id" in self.ports:
            self.provider = Provider(self.ports["id"])
            self.people |= {p: self.provider.token(p, groups) for p, groups in self.spec["signed_in"].items()}
        if "dispatch" in (leaf or {}):  # the leaf works its own cases
            self.ports["dispatch-leaf"] = leaf["dispatch"]
            self._run("dispatch-leaf", [_bin("dispatch"), "-c", str(self.render("dispatch-leaf.yaml")), "serve"])
            self._wait("dispatch-leaf", f"{self.url('dispatch-leaf')}/healthz")
        for piece in ("badge", "dispatch", "helm", "seer", "conn"):
            if piece in self.ports:
                self._run(piece, [_bin(piece), "--config", str(self.render(f"{piece}.yaml")), "serve"], tokens)
                self._wait(piece, f"{self.url(piece)}/healthz")
        self._serve_sigint()
        self.pager.start()
        if self.leaf_pager:
            self.leaf_pager.start()
        up = ", ".join(
            f"{p.title()} :{self.ports[p]}"
            for p in ("lattice", "relay", "badge", "dispatch", "helm", "sigint", "seer", "conn")
            if p in self.ports
        )
        step(
            f"up: NATS :{self.ports['nats']}, {up}"
            + (
                f"; {leaf['site']}'s NATS :{leaf['nats']} and Relay :{leaf['relay']}, linked through :{leaf['link']}"
                if leaf
                else ""
            )
        )

    def _serve_sigint(self, *more: str) -> None:
        env = {k: v for k, v in os.environ.items() if not k.startswith("SIGINT_")}
        env |= {"LATTICE_URL": self.url("lattice"), "SIGINT_STATE_URL": self.sigint_state, "SIGINT_CONSOLE": "off"}
        env["SIGINT_API_KEY"] = TOKEN  # as at the lake, where a Conn without it could make no alarm
        self._run("sigint", [_bin("sigint"), "serve", "--port", str(self.ports["sigint"]), *more], env)
        self._wait("sigint", f"{self.url('sigint')}/health")

    def sigint_watches(self, historian: pd.DataFrame) -> None:
        """From here on ``sigint serve`` reads this historian itself on its own schedule, as it does at a site, in place of the
        drill's runner. For what only the service does. It takes the place of the one that is running, on the same state."""
        assert self.sigint
        self.sigint.close()
        was = self.procs["sigint"]
        os.killpg(was.pid, signal.SIGTERM)
        was.wait(15)
        kept = self.state / "historian.csv"
        historian.to_csv(kept, index_label="time")
        relay = f"relay+nats://127.0.0.1:{self.sigint.port}?site={self.sigint.site}"
        self._serve_sigint("--source", str(kept), "--every", "1min", "--sink", relay)

    def kill(self, name: str) -> Callable[[], None]:
        """Stop one piece as a crash would, and give what starts it again as it was."""
        was = self.procs[name]
        os.killpg(was.pid, signal.SIGKILL)
        was.wait(5)

        def again() -> None:
            log = (self.state / f"{name}.log").open("ab")
            self.procs[name] = subprocess.Popen(
                was.args, stdout=log, stderr=subprocess.STDOUT, env=self.envs[name], start_new_session=True
            )
            self._wait(name, f"{self.url(name)}/healthz")

        return again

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
        if self.radio:
            self.radio.close()
        if self.provider:
            self.provider.stop()
        with contextlib.suppress(Exception):
            self.pager.stop()
        if self.leaf_pager:
            with contextlib.suppress(Exception):
                self.leaf_pager.stop()
        if not self.args.state:
            shutil.rmtree(self.state, ignore_errors=True)

    # the field's control system --------------------------------------------------------------------------------
    def control_system(self) -> None:
        """Start the simulated one (``scada_sim.py``), with the register's tags and a radio to it that a drill can cut."""
        tool, tags = Path(__file__).with_name("scada_sim.py"), self.dir / "register" / "attributes.csv"
        python = Path(_bin("relay")).with_name("python")  # Relay's own, which has the opcua extra
        ports = [f"--port={self.ports['scada']}", f"--control={self.ports['scada_control']}", f"--tags={tags}"]
        self._run("scada", [str(python), str(tool), *ports])
        self._wait("scada", f"{self.url('scada_control')}/healthz")
        self.radio = Link(self.ports["scada_radio"], self.ports["scada"])

    def tags_say(self, *rows: dict[str, Any]) -> None:
        """Give tags of the control system a value: ``tag``, ``value``, and ``status``, ``at`` and ``live``."""
        self.http.post(f"{self.url('scada_control')}/set", json=list(rows)).raise_for_status()

    # onboarding ------------------------------------------------------------------------------------------------
    def onboard(self) -> None:
        """Give each piece what it owns about this site with ``tools/onboard.py``, as a real site is onboarded: over
        each piece's own API, from the scenario's ``site.yaml``. Then once more, which must change nothing."""
        section("Onboard the site")
        relays = [self.url("relay")] + ([f"http://127.0.0.1:{self.spec['leaf']['relay']}"] if self.spec.get("leaf") else [])
        others = ("nats", "pager", "mail", "scada", "scada_control", "scada_radio")
        urls = {p: self.url(p) for p in self.ports if p not in others} | {"relay": ",".join(relays)}
        hub = onboard.Site(self.dir / "hub") if (self.dir / "hub").exists() else None  # when the site isn't the hub's to work
        own = self.ports.get("dispatch-leaf")
        self._empty()

        def send(say: Callable[[str], None]) -> Any:
            tokens = {"helm": ONBOARD, "sigint": TOKEN, "badge": ONBOARD}
            try:
                if hub:
                    more = onboard.Onboarding(hub, urls, tokens, say).run()
                    assert not more.warnings, more.warnings
                to = urls | ({"dispatch": self.url("dispatch-leaf")} if own else {})
                return onboard.Onboarding(self.onboarding, to, tokens, say).run()
            except onboard.OnboardError as e:
                raise SystemExit(f"  ✗ {e}") from e

        done = send(step)
        assert not done.warnings, done.warnings
        self.lessons: dict[str, str] = done.lessons
        again = send(lambda line: None)
        assert not again.warnings and again.lessons == self.lessons, (again.warnings, again.lessons)
        assert {r["result"] for r in again.assets} == {"unchanged"}, again.assets
        for piece in ("dispatch", "helm", "dispatch-leaf"):
            if piece in self.ports:
                info = self.http.get(f"{self.url(piece)}/api/info").json()
                whose = hub if hub and piece == "dispatch" else self.onboarding
                want = [whose.site] if whose.has(piece.removesuffix("-leaf")) else []
                assert info["setups"] == want and not info.get("refused_events"), info
        step("sent a second time, it changes nothing: no asset, no lesson twice")
        self.sigint = Sigint(self)

    def _empty(self) -> None:
        """Every piece starts knowing nothing of the site: what it does later, it was told over its API."""
        for piece in ("dispatch", "dispatch-leaf"):
            if piece in self.ports:
                assert self.http.get(f"{self.url(piece)}/api/info").json()["triggers"] == []
        assert self.http.get(f"{self.url('sigint')}/ops/assets").json() == []
        if "helm" in self.ports:
            assert self.http.get(f"{self.url('helm')}/api/policies").json() == []

    def entity(self, ref: str) -> str:
        """The Lattice id for an identifier (``element=harbor/GS-28R``)."""
        url = f"{self.url('lattice')}/api/ns/{self.ns}/lookup"
        got = until(f"Lattice to know {ref}", lambda: self.http.get(url, params={"ref": ref}).json()["entities"], 10)
        return str(got[0])

    def lattice(self, path: str, **params: str) -> Any:
        """What Lattice answers for a path in this site's namespace."""
        r = self.http.get(f"{self.url('lattice')}/api/ns/{self.ns}/{path}", params=params)
        r.raise_for_status()
        return r.json()

    def neighbors(self, eid: str, rtype: str, direction: str = "in") -> list[dict[str, Any]]:
        got = self.http.get(
            f"{self.url('lattice')}/api/ns/{self.ns}/entities/{eid}/neighbors", params={"type": rtype, "direction": direction}
        ).json()["entities"]
        return [e for e in got if e["id"] != eid]  # Lattice lists the entity itself among its neighbors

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
    def act(self, action: str, target: str, viewer: str, /, **fields: Any) -> httpx.Response:
        """What a person does in Conn (``POST /api/act``), forwarded to the owner."""
        body = {"action": action, "target": target, "viewer": viewer, "fields": fields}
        return self.http.post(f"{self.url('conn')}/api/act", json=body, headers=self._as(viewer))

    def cases(self, dispatch: str = "dispatch", **q: Any) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = self.http.get(f"{self.url(dispatch)}/cases", params={"limit": 500, **q}).json()
        return out

    def case(self, case_id: str, dispatch: str = "dispatch") -> dict[str, Any]:
        out: dict[str, Any] = self.http.get(f"{self.url(dispatch)}/cases/{case_id}").json()
        return out

    def case_for(self, alert_id: str, timeout: float = 30.0, dispatch: str = "dispatch") -> dict[str, Any]:
        return dict(
            until(
                f"Dispatch's case for alert {alert_id[:12]}",
                lambda: next((c for c in self.cases(dispatch) if (c.get("data") or {}).get("alert_id") == alert_id), None),
                timeout,
            )
        )

    def task(
        self, case_id: str, step_name: str, state: str | None = None, timeout: float = 30.0, dispatch: str = "dispatch"
    ) -> dict[str, Any]:
        return dict(
            until(
                f"the {step_name} task on {case_id}",
                lambda: next(
                    (
                        t
                        for t in self.case(case_id, dispatch).get("tasks", [])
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
        self, target: str, action: str, by: str, reason: str, case: dict[str, Any] | None = None,
        checked: list[str] | None = None, **params: Any,
    ) -> dict[str, Any]:  # fmt: skip
        body: dict[str, Any] = {"target": target, "action": action, "params": params, "requested_by": by, "reason": reason}
        if case:
            body |= {"case_id": case["id"], "correlation": case["correlation"]}
        if checked:
            body["checked"] = checked
        r = self.http.post(f"{self.url('helm')}/commands", json=body, headers=self._as(by))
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
    """Sigint's runner for the drill. ``sigint serve`` holds the site's assets and alarm records, which it was given over
    its API; this feeds them the recorded history on the same state store and publishes on Relay. It runs in this
    process because the history is replayed faster than any schedule."""

    def __init__(self, s: Stack) -> None:
        from sigint.assets import AssetRegistry
        from sigint.headless import watch_modes
        from sigint.relay_link import RelaySink
        from sigint.runner import FrameSource, Runner
        from sigint.state import make_store

        self.s = s
        self.state_url = os.environ["SIGINT_STATE_URL"] = s.sigint_state
        leaf = s.spec["leaf"] if s.spec.get("sigint_at") == "leaf" else None
        self.port, self.site = (leaf["nats"], leaf["site"]) if leaf else (s.ports["nats"], s.site)
        self.registry, self.store = AssetRegistry.from_url(self.state_url), make_store(self.state_url)
        self.assets = {x.id: x for x in self.registry.all() if x.status == "active"}
        self.sink = RelaySink.from_url(f"relay+nats://127.0.0.1:{self.port}?site={self.site}")
        self.runner = Runner.from_url(self.state_url, FrameSource(pd.DataFrame()), sinks=[self.sink])
        self.log = self.runner.events
        self.sink.listen(lambda eid, lab, n: self.log.set_label(eid, lab, n, self.store))
        watch_modes(self.runner)  # hears nothing at a leaf

    def sync(self) -> list[dict[str, Any]]:
        """Send the site's setup again, so Sigint reads its assets from Lattice now rather than at the next refresh."""
        r = self.s.http.put(
            f"{self.s.url('sigint')}/ops/setups/{self.s.onboarding.site}", json=self.s.onboarding.setup("sigint"), timeout=60
        )
        r.raise_for_status()
        rows: list[dict[str, Any]] = r.json()["assets"]
        return rows

    def reread(self) -> None:
        """Take in what was changed over Sigint's API since: it keeps its own copy of the alarm records, as this does."""
        from sigint.setups import alarm_book

        new, book = alarm_book(self.state_url), self.sink.book  # the event log has the same book, so it is changed in place
        book.records, book.owner, book.words, book.site = new.records, new.owner, new.words, new.site

    def replay(self, data: pd.DataFrame, start: pd.Timestamp | None, end: pd.Timestamp | None) -> list[Any]:
        """Feed every asset the historian's rows in [start, end); returns the events that opened."""
        from sigint.assets import run_assets

        before = {e.id for e in self.log.all()}
        chunk = data.loc[start:end]
        if end is not None:
            chunk = chunk[chunk.index < end]
        run_assets(chunk, self.registry, self.store, events=self.log)  # causes before what they reach
        return sorted((e for e in self.log.all() if e.id not in before), key=lambda e: pd.Timestamp(e.start))

    def get(self, eid: str) -> Any:
        return self.log.get(eid)

    def label(self, eid: str) -> str | None:
        e = self.log.get(eid)
        return e.label if e is not None else None

    def open(self) -> list[Any]:
        return [e for e in self.log.all() if e.open]

    def kpis(self) -> dict[str, Any]:
        out: dict[str, Any] = self.sink.book.kpis(self.log.all())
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


ENDS = {"done": "work.task.completed", "cancelled": "work.task.cancelled"}


def ended(s: Stack) -> None:
    """Every task that has ended says so once, and how, in its case's history and on Relay; an open one doesn't (#211)."""
    section("Every step's end is on record")
    cases = s.cases()
    assert 0 < len(cases) < 500, len(cases)  # all of them, not a page of them
    counts = dict.fromkeys(ENDS, 0)
    for c in cases:
        until(f"{c['id']}'s events to be sent", lambda c=c: all(h.get("sent", True) for h in s.case(c["id"])["history"]))
        case = s.case(c["id"])
        for t in case["tasks"]:
            said = [h for h in case["history"] if h["kind"] in ENDS.values() and h["data"]["task_id"] == t["id"]]
            want = [ENDS[t["state"]]] if t["state"] in ENDS else []
            assert [h["kind"] for h in said] == want, (t, said)
            if t["state"] == "cancelled":
                told = (t.get("command") or {}).get("said")  # its command wasn't done, or its case ended
                why = said[0]["data"]["reason"] if told and said[0]["data"]["reason"] == told else case["outcome"]
                has = {k: said[0]["data"][k] for k in ("step", "assignee", "queue", "reason")}
                assert has == {"step": t["step"], "assignee": t["assignee"], "queue": t["queue"], "reason": why}, has
            if want:
                counts[t["state"]] += 1
    assert counts["cancelled"], counts  # every drill leaves at least one step undone, or this checks nothing
    step(f"{counts['done']} steps done and {counts['cancelled']} cancelled, each with its own event")
    s.report["steps_ended"] = counts


def measured(s: Stack) -> None:
    """The numbers Conn shows about how the alarms were handled are what this drill just did (relay#64)."""
    from sigint.measures import told_at

    assert s.sigint
    section("How the alarms were handled, in Conn")
    s.sigint.reread()  # an alarm that the drill removed is none now, to Sigint either
    book = s.sigint.sink.book

    def went_off() -> int:
        """The alarms so far, one that two systems raise once: a drill may replay hours that are still to come."""
        now = pd.Timestamp.now(tz="UTC")
        told = [e for e in s.sigint.log.all() if e.sent and not e.same_as and told_at(e) <= now]
        return sum(
            book.classify(asset=e.asset, monitor=e.monitor, entity=e.entity, name=e.name)["class"] == "alarm" for e in told
        )

    before = went_off()
    r = s.http.get(f"{s.url('conn')}/api/measures", params={"days": 90}, timeout=30)
    r.raise_for_status()
    after = went_off()
    parts = {p["owner"]: p for p in r.json()["parts"]}
    assert not [p["error"] for o, p in parts.items() if o in s.ports and p["error"]], parts
    rows = {row["measure"]: row for p in parts.values() for row in p["rows"]}
    alarms = int(rows["Alarms a day"]["note"].split(" in all")[0])
    assert 0 < before <= alarms <= after, (before, alarms, after)
    own = [c for c in s.cases() if not c.get("copied")]  # a site that works its own cases counts them itself
    opened = [c for c in own if c["triage"]]
    passed = [c for c in opened if c["triage"] == "pending" and c["state"] != "open"]
    row = rows.get("Over before anyone accepted")
    assert (row and row["value"]) == (f"{len(passed)} of {len(opened)}" if opened else None), (row, len(passed), len(opened))
    late = sum(t["escalated"] for c in own for t in s.case(c["id"])["tasks"])
    assert int(rows["Steps that ran late"]["value"]) >= late, (rows["Steps that ran late"], late)
    if "helm" in s.ports:
        asked = s.http.get(f"{s.url('helm')}/commands", params={"limit": 1000}).json()
        assert int(rows["Commands asked for"]["value"]) == len(asked), rows
    for name in ("Alarms a day", "Most in 10 minutes", "Over before anyone accepted", "Closed with no decision"):
        if name in rows:
            step(f"{name}: {rows[name]['value']}" + (f" ({rows[name]['note']})" if rows[name]["note"] else ""))
    s.report["measures"] = {k: v["value"] for k, v in rows.items()}
