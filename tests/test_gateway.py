"""The gateway in deploy/gateway, run with a real Caddy in front of stand-ins for the pieces (#737)."""

from __future__ import annotations

import json
import os
import shutil
import ssl
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from conftest import free_port, wait_port

GATEWAY = Path(__file__).resolve().parents[1] / "deploy" / "gateway"
CADDY = os.environ.get("CADDY") or shutil.which("caddy")
PIECES = {
    "conn": 8090,
    "lattice": 8095,
    "relay": 8096,
    "sigint": 8098,
    "dispatch": 8100,
    "helm": 8102,
    "seer": 8104,
    "dossier": 8106,
    "badge": 8112,
}

needs_caddy = pytest.mark.skipif(CADDY is None, reason="caddy not on PATH (set CADDY)")


class Piece:
    """Answers with what it was asked, and refuses whoever has no token of its own."""

    def __init__(self, name: str) -> None:
        self.asked: list[dict[str, Any]] = []
        self.hang_up = False
        piece = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def answer(self) -> None:
                body = self.rfile.read(int(self.headers.get("content-length") or 0)).decode()
                token = self.headers.get("authorization")
                piece.asked.append({"piece": name, "path": self.path, "token": token, "body": body, "host": self.headers["host"]})
                if piece.hang_up:
                    self.close_connection = True
                    return
                say = json.dumps(
                    piece.asked[-1] if token == f"Bearer {name}" else {"detail": f"{name} doesn't know this token"}
                ).encode()
                self.send_response(200 if token == f"Bearer {name}" else 401)
                self.send_header("content-length", str(len(say)))
                self.end_headers()
                self.wfile.write(say)

            do_GET = do_POST = answer

            def log_message(self, *args: Any) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    @property
    def at(self) -> str:
        return f"127.0.0.1:{self.http.server_address[1]}"


Call = Callable[..., httpx.Response]


@contextmanager
def gateway(tmp: Path, **settings: str) -> Iterator[tuple[Call, int]]:
    """A call to ``https://<name>.harbor.test`` through it, and the port that says whether it works."""
    assert CADDY
    https, health = free_port(), free_port()
    env = {
        "PATH": os.environ["PATH"], "HOME": str(tmp), "XDG_DATA_HOME": str(tmp), "XDG_CONFIG_HOME": str(tmp),
        "GATEWAY_ADDRESS": "harbor.test", "GATEWAY_HTTP_PORT": str(free_port()), "GATEWAY_HTTPS_PORT": str(https),
        "GATEWAY_HEALTH_PORT": str(health),
    }  # fmt: skip
    proc = subprocess.Popen(
        [CADDY, "run", "--config", "Caddyfile"],
        cwd=GATEWAY,
        env=env | settings,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait_port(health)
        root = tmp / "caddy" / "pki" / "authorities" / "local" / "root.crt"
        until(root.exists)
        with httpx.Client(verify=ssl.create_default_context(cafile=str(root))) as http:

            def call(
                method: str, name: str, path: str, token: str | None = None, cookie: str = "", **more: Any
            ) -> httpx.Response:
                host = f"{name}.harbor.test"
                headers = {"host": host} | ({"authorization": f"Bearer {token}"} if token else {}) | more.pop("extra", {})
                headers |= {"cookie": cookie} if cookie else {}
                url = f"https://127.0.0.1:{https}{path}"
                return http.request(method, url, headers=headers, extensions={"sni_hostname": host}, **more)

            until(lambda: _works(call))  # its certificate takes a moment
            yield call, health
    finally:
        proc.terminate()
        proc.wait(10)


def until(check: Callable[[], bool], timeout: float = 10.0) -> None:
    end = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < end, "condition never became true"
        time.sleep(0.05)


def _works(call: Call) -> bool:
    try:
        call("GET", "nobody", "/")
    except httpx.RemoteProtocolError:  # it dropped us, as it should somebody from outside
        return True
    except httpx.ConnectError:
        return False
    return True


@needs_caddy
def test_each_name_leads_to_its_piece_with_the_callers_own_token(tmp_path: Path) -> None:
    pieces = {name: Piece(name) for name in PIECES}
    with gateway(tmp_path, **{f"{n.upper()}_AT": p.at for n, p in pieces.items()}) as (call, health):
        for name in PIECES:
            r = call("POST", name, "/api/things?limit=3", token=name, content="hello")
            assert r.status_code == 200
            assert r.json() == {
                "piece": name, "path": "/api/things?limit=3", "token": f"Bearer {name}",
                "body": "hello", "host": f"{name}.harbor.test",
            }  # fmt: skip
        r = call("GET", "helm", "/api/commands", token="dispatch")
        assert (r.status_code, r.json()) == (401, {"detail": "helm doesn't know this token"})
        assert call("GET", "fuzer", "/").status_code == 404
        assert httpx.get(f"http://127.0.0.1:{health}/healthz").text == "ok"


@needs_caddy
def test_an_mcp_server_is_reached_only_where_a_setting_names_one(tmp_path: Path) -> None:
    dispatch, mcp, helm = Piece("dispatch"), Piece("dispatch-mcp"), Piece("helm")
    with gateway(tmp_path, DISPATCH_AT=dispatch.at, DISPATCH_MCP_AT=mcp.at, HELM_AT=helm.at) as (call, _):
        r = call("POST", "dispatch", "/mcp", token="dispatch-mcp", content="{}")
        assert (r.status_code, r.json()["piece"], r.json()["path"]) == (200, "dispatch-mcp", "/mcp")
        assert r.json()["host"] == mcp.at  # a server refuses a name that it doesn't know as its own
        assert call("POST", "dispatch", "/mcp", content="{}").status_code == 401
        assert call("GET", "dispatch", "/api/cases", token="dispatch").json()["piece"] == "dispatch"
        assert call("GET", "dispatch", "/mcprint", token="dispatch").json()["piece"] == "dispatch"
        assert call("POST", "helm", "/mcp", token="helm", content="{}").json()["piece"] == "helm"  # which has no such page


@needs_caddy
def test_a_request_is_never_sent_twice(tmp_path: Path) -> None:
    helm = Piece("helm")
    helm.hang_up = True
    with gateway(tmp_path, HELM_AT=helm.at, SEER_AT=f"127.0.0.1:{free_port()}") as (call, _):
        assert call("POST", "helm", "/api/commands", token="helm", content="{}").status_code == 502
        assert len(helm.asked) == 1
        assert call("GET", "seer", "/").status_code == 502  # not there at all


@needs_caddy
def test_who_is_outside_is_dropped(tmp_path: Path) -> None:
    helm = Piece("helm")
    with gateway(tmp_path, HELM_AT=helm.at, GATEWAY_ALLOW="192.0.2.0/24 198.51.100.0/24") as (call, _):
        with pytest.raises(httpx.RemoteProtocolError):
            call("GET", "helm", "/", token="helm")
        assert helm.asked == []


class Door:
    """Badge's door: it knows one cookie, and sends anybody else to sign in."""

    def __init__(self) -> None:
        self.asked: list[dict[str, str | None]] = []
        door = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def answer(self) -> None:
                h = self.headers
                door.asked.append({"path": self.path, "host": h["host"], "name": h["x-forwarded-host"]})
                door.asked[-1] |= {"uri": h["x-forwarded-uri"], "method": h["x-forwarded-method"], "origin": h["origin"]}
                check = self.path.partition("?")[0] == "/check"  # Caddy keeps the query of what was asked for
                known = not check or h["cookie"] == "who=bea"
                self.send_response(200 if known else 401)
                if check and known:
                    self.send_header("authorization", "Bearer relay")
                self.send_header("content-length", "0")
                self.end_headers()

            do_GET = do_POST = answer

            def log_message(self, *args: Any) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.at = f"127.0.0.1:{self.http.server_address[1]}"


@needs_caddy
def test_people_sign_in_at_a_name_and_the_piece_gets_their_token(tmp_path: Path) -> None:
    relay, door = Piece("relay"), Door()
    with gateway(tmp_path, RELAY_AT=relay.at, DOOR_AT=door.at) as (call, _):
        for path in ("/web", "/docs", "/openapi.json", "/healthz", "/", "/api/info", "/terminal/ws"):
            assert call("GET", "relay", path).status_code == 401
        assert relay.asked == []  # nobody who isn't signed in gets to the piece

        ours = {"origin": "https://relay.harbor.test"}
        r = call("POST", "relay", "/api/things?limit=3", content="hello", cookie="who=bea", extra=ours)
        assert r.status_code == 200 and (r.json()["token"], r.json()["body"]) == ("Bearer relay", "hello")
        assert r.headers["x-frame-options"] == "SAMEORIGIN"
        assert door.asked[-1] | {"host": ""} == ours | {
            "path": "/check?limit=3", "host": "", "name": "relay.harbor.test", "uri": "/api/things?limit=3", "method": "POST",
        }  # fmt: skip

        for path in ("/login?next=/web", "/login/callback?code=c", "/logout"):
            call("GET", "relay", path)
            assert (door.asked[-1]["path"], door.asked[-1]["host"]) == (path, "relay.harbor.test")
        assert len(relay.asked) == 1


@needs_caddy
def test_a_piece_that_cannot_check_a_sign_in_stays_as_it_was(tmp_path: Path) -> None:
    seer, door = Piece("seer"), Door()
    with gateway(tmp_path, SEER_AT=seer.at, DOOR_AT=door.at) as (call, _):
        assert call("GET", "seer", "/lessons", token="seer").status_code == 200
        assert door.asked == []


@needs_caddy
@pytest.mark.parametrize(
    ("name", "api", "pages"),
    [
        ("dispatch", ["/cases", "/cases/c1/notes", "/tasks/t1/claim", "/work", "/api/info"], ["/", "/web", "/casesx", "/docs"]),
        ("helm", ["/commands", "/commands/c1/approve", "/audit/verify", "/api/info"], ["/", "/web", "/terminal/ws", "/docs"]),
        ("sigint", ["/ops/setups/harbor", "/monitors/m1/ws", "/air"], ["/", "/ui", "/ui/alerts", "/airs", "/docs"]),
        ("badge", ["/scim/v2/Users", "/api/actors"], ["/", "/web", "/scim", "/docs"]),
    ],
)
def test_a_piece_with_an_api_outside_api(tmp_path: Path, name: str, api: list[str], pages: list[str]) -> None:
    """A program's token goes to the piece at each path of its API, and at no page. A person signs in for all of them."""
    piece, door = Piece(name), Door()
    with gateway(tmp_path, **{f"{name.upper()}_AT": piece.at, "DOOR_AT": door.at}) as (call, _):
        for path in api:
            assert call("POST", name, path, token=name).status_code == 200, path
            assert call("POST", name, path, token="made-up").json() == {"detail": f"{name} doesn't know this token"}, path
        assert door.asked == []
        been = len(piece.asked)
        for path in pages:
            assert call("GET", name, path, token="made-up").status_code == 401, path
        for path in api:
            assert call("GET", name, path).status_code == 401, path
        assert len(piece.asked) == been and len(door.asked) == len(pages) + len(api)


@needs_caddy
def test_a_programs_own_token_goes_to_the_piece_and_only_to_its_api(tmp_path: Path) -> None:
    relay, door = Piece("relay"), Door()
    with gateway(tmp_path, RELAY_AT=relay.at, DOOR_AT=door.at) as (call, _):
        assert call("GET", "relay", "/api/info", token="relay").status_code == 200
        assert call("GET", "relay", "/api/info", token="made-up").json() == {"detail": "relay doesn't know this token"}
        assert door.asked == []
        been = len(relay.asked)
        for path in ("/", "/web", "/docs", "/terminal/ws", "/apis", "/x/../web"):
            assert call("GET", "relay", path, token="relay").status_code == 401
        assert len(relay.asked) == been


@needs_caddy
def test_nobody_says_who_they_are_past_the_sign_in(tmp_path: Path) -> None:
    relay, door = Piece("relay"), Door()
    with gateway(tmp_path, RELAY_AT=relay.at, DOOR_AT=door.at) as (call, _):
        r = call("GET", "relay", "/web", token="somebody", cookie="who=bea")
        assert r.json()["token"] == "Bearer relay"  # the door's word, in place of what the caller sent


@needs_caddy
def test_an_idle_connection_ends_before_the_piece_ends_it() -> None:
    assert CADDY
    env = {"PATH": os.environ["PATH"], "GATEWAY_ADDRESS": "harbor.test"}
    out = subprocess.run(
        [CADDY, "adapt", "--config", "Caddyfile"], cwd=GATEWAY, env=env, capture_output=True, check=True, text=True
    ).stdout
    found: dict[str, int] = {}

    def look(x: Any) -> None:
        if isinstance(x, dict):
            if x.get("handler") == "reverse_proxy":
                [up] = x["upstreams"]
                found[up["dial"]] = x["transport"]["keep_alive"]["idle_timeout"]
            for v in x.values():
                look(v)
        elif isinstance(x, list):
            for v in x:
                look(v)

    look(json.loads(out))
    off = {"off:80"}  # where no MCP server is, until a setting names one
    assert found == {at: 2_000_000_000 for at in off | {f"127.0.0.1:{port}" for port in PIECES.values()}}


def test_the_container_is_given_what_the_caddyfile_reads() -> None:
    compose = yaml.safe_load((GATEWAY / "docker-compose.gateway.yml").read_text())
    gw = compose["services"]["gateway"]
    assert gw["network_mode"] == "host"  # else every caller would look like one from the private network that Docker makes
    for name in ("Caddyfile", "pieces.caddy"):
        assert f"./{name}:/etc/caddy/{name}:ro" in gw["volumes"] and (GATEWAY / name).exists()
