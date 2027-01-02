"""The served terminal console: signing in, one process per page, and what happens when either side goes."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import sys
import time
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import pytest
import uvicorn
from conftest import eventually, free_port
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from relay.terminal import People, Person, SignIn, ends, mount

TOKEN = "t0ken"
APP = """
import os, sys
from textual.app import App
from textual.widgets import Static
class Tiny(App):
    BINDINGS = [("q", "quit"), ("x", "crash")]
    def compose(self):
        seen = [k for k in ("RELAY_TOKEN", "RELAY_NATS_PASSWORD") if k in os.environ]
        yield Static(f"args={sys.argv[1:]} secrets={seen} tz={os.environ.get('TZ')} links={os.environ.get('OPS_OS_LINKS')}")
        yield Static(f"who={os.environ.get('WHO')}.")
        yield Static(f"kept={os.environ.get('CONSOLE_KEPT')}.")
    def action_crash(self):
        raise RuntimeError("fell over")
app = Tiny()
app.run()
sys.exit(app.return_code)
"""


@asynccontextmanager
async def serving(tmp_path: Path, **kw: Any) -> AsyncIterator[str]:
    script = tmp_path / "tiny.py"
    script.write_text(APP)
    app = Starlette()
    mount(app, **{"piece": "tiny", "command": [sys.executable, str(script)], "env": {}, "token": TOKEN, "tabs": ["streams"]} | kw)
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    task = asyncio.create_task(server.serve())
    await eventually(lambda: server.started)
    yield f"127.0.0.1:{port}"
    server.should_exit = True
    await task


async def cookie(at: str) -> dict[str, str]:
    async with httpx.AsyncClient() as c:
        r = await c.post(f"http://{at}/terminal/session", json={"token": TOKEN})
        return {"Cookie": r.headers["set-cookie"].split(";")[0]}


async def screen(ws: ClientConnection, until: str) -> str:
    """What the console has drawn, once it has drawn ``until``."""
    drawn = ""
    async with asyncio.timeout(15):
        while until not in drawn:
            got = await ws.recv()
            drawn += got.decode() if isinstance(got, bytes) else ""
    return drawn


async def close_code(ws: ClientConnection) -> int:
    async with asyncio.timeout(15):
        try:
            while True:
                await ws.recv()
        except ConnectionClosed as e:
            assert e.rcvd
            return e.rcvd.code


async def test_a_browser_signs_in_once(tmp_path: Path) -> None:
    async with serving(tmp_path) as at, httpx.AsyncClient(base_url=f"http://{at}") as c:
        page = await c.get("/")
        assert page.status_code == 200 and "<title>tiny</title>" in page.text and "{{" not in page.text
        assert (await c.get("/terminal/static/js/textual.js")).status_code == 200
        assert (await c.get("/terminal/session")).status_code == 401
        assert (await c.post("/terminal/session", json={"token": "nope"})).status_code == 401
        assert (await c.post("/terminal/session", content=b"nonsense")).status_code == 422
        r = await c.post("/terminal/session", json={"token": TOKEN})
        assert r.status_code == 200 and TOKEN not in r.headers["set-cookie"]
        assert "HttpOnly" in r.headers["set-cookie"] and "samesite=strict" in r.headers["set-cookie"].lower()
        assert (await c.get("/terminal/session")).status_code == 200


async def test_the_page_offers_the_other_pieces_when_it_knows_where_they_are(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    button = 'aria-label="Go to another piece" '
    monkeypatch.delenv("OPS_OS_LINKS", raising=False)
    async with serving(tmp_path) as at, httpx.AsyncClient(base_url=f"http://{at}") as c:
        assert button + "hidden>" in (await c.get("/")).text
    monkeypatch.setenv("OPS_OS_LINKS", "conn=:8110")
    async with serving(tmp_path, token=None) as at, httpx.AsyncClient(base_url=f"http://{at}") as c:
        assert button + ">" in (await c.get("/")).text
        async with connect(f"ws://{at}/terminal/ws?width=200") as ws:
            assert "links=conn=:8110" in await screen(ws, "links=conn=:8110")


def test_a_sign_in_cannot_be_forged_or_outlive_its_token() -> None:
    s = SignIn("relay", TOKEN)
    good = s.value()
    assert s.ok({"relay_console": good})
    until, sig = good.split(".")
    for bad in ("", "x", ".", f"{int(until) + 1}.{sig}", f"0.{s._sign('0')}", f"{until}.é"):
        assert not s.ok({"relay_console": bad}), bad
    assert not SignIn("relay", "another").ok({"relay_console": good})
    assert not SignIn("helm", TOKEN).ok({"helm_console": good})  # each piece's sign-in is its own


async def test_the_console_runs_without_the_servers_secrets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RELAY_NATS_PASSWORD", "secret")
    async with serving(tmp_path, env={"RELAY_TOKEN": TOKEN}) as at:
        address = f"ws://{at}/terminal/ws?width=200&height=20&tz=America/Chicago&tab=streams&again=1"
        async with connect(address, additional_headers=await cookie(at), origin=f"http://{at}") as ws:  # type: ignore[arg-type]
            drawn = await screen(ws, "tz=America/Chicago")
            assert "secrets=['RELAY_TOKEN']" in drawn and "args=['--no-splash', '--tab', 'streams']" in drawn
            await ws.send("not json")  # ignored
            await ws.send(json.dumps(["ping", "7"]))
            await ws.send(json.dumps(["stdin", "q"]))
            assert await close_code(ws) == 1000
        async with connect(
            f"ws://{at}/terminal/ws?width=200&tab=;reboot&tz=../etc/passwd", additional_headers=await cookie(at)
        ) as ws:
            assert "args=[]" in await screen(ws, "secrets=")  # only known tabs and zones reach the command


async def test_a_console_starts_with_what_the_browser_kept(tmp_path: Path) -> None:
    async with serving(tmp_path) as at:
        signed = await cookie(at)

        async def starts_with(kept: str) -> str:
            async with connect(f"ws://{at}/terminal/ws?width=100&height=20&kept={quote(kept)}", additional_headers=signed) as ws:
                drawn = await screen(ws, "kept=")
                return drawn if "." in drawn.partition("kept=")[2] else drawn + await screen(ws, ".")

        assert 'kept={"tags":["lake/a °F"]}.' in await starts_with('{"tags":["lake/a °F"]}')
        for wrong in ("", "two\nlines", "nul\0", "x" * 6001):
            assert "kept=None." in await starts_with(wrong)


async def test_who_may_not_open_a_console(tmp_path: Path) -> None:
    async with serving(tmp_path, limit=1) as at:
        url, signed = f"ws://{at}/terminal/ws", await cookie(at)
        async with connect(url) as ws:
            assert await close_code(ws) == 4401
        async with connect(url, additional_headers=signed, origin="http://elsewhere.example") as ws:  # type: ignore[arg-type]
            assert await close_code(ws) == 4403
        async with connect(url, additional_headers=signed) as first:
            await screen(first, "args=")
            async with connect(url, additional_headers=signed) as second:
                assert await close_code(second) == 4429

        async def again() -> bool:  # the first one's process has gone, so there is room
            async with connect(url, additional_headers=signed) as ws:
                try:
                    return isinstance(await ws.recv(), bytes)
                except ConnectionClosed:
                    return False

        await eventually(again)


async def test_a_page_that_goes_at_once_leaves_nothing_behind(tmp_path: Path) -> None:
    def processes() -> int:
        found = 0
        for f in Path("/proc").glob("[0-9]*/cmdline"):
            with contextlib.suppress(OSError):
                found += str(tmp_path / "tiny.py").encode() in f.read_bytes()
        return found

    async with serving(tmp_path, sign_in=False, limit=6) as at:
        for sent in (["ping", "1"], ["stdin", "\ud800"], ["resize", {"width": "x", "height": None}]) * 2:
            async with connect(f"ws://{at}/terminal/ws") as ws:
                await ws.send(json.dumps(sent))
        await eventually(lambda: processes() == 0, timeout=20)
        async with connect(f"ws://{at}/terminal/ws") as ws:
            await screen(ws, "args=")  # and there is still room


async def test_no_sign_in_when_it_is_off(tmp_path: Path) -> None:
    async with serving(tmp_path, sign_in=False) as at:
        async with httpx.AsyncClient() as c:
            assert (await c.get(f"http://{at}/terminal/session")).status_code == 200
        async with connect(f"ws://{at}/terminal/ws") as ws:
            await screen(ws, "args=")


async def test_a_console_that_falls_over_says_so(tmp_path: Path, capfd: pytest.CaptureFixture[str]) -> None:
    async with serving(tmp_path, sign_in=False) as at:
        async with connect(f"ws://{at}/terminal/ws") as ws:
            await screen(ws, "args=")
            await ws.send(json.dumps(["stdin", "x"]))
            assert await close_code(ws) == 4500
    assert "fell over" in capfd.readouterr().out  # in the server's log


async def test_a_console_runs_as_the_person_who_signed_in_and_no_longer(tmp_path: Path) -> None:
    ends = {"ada": time.time() + 3600, "bob": time.time() + 5, "eve": time.time() - 1}

    async def who(cookies: Mapping[str, str]) -> Person | None:
        name = cookies.get("person", "")
        return Person(name, {"WHO": name}, ends[name]) if name in ends else None

    async with (
        serving(tmp_path, people=People(who), env={"WHO": "the piece"}) as at,
        httpx.AsyncClient(base_url=f"http://{at}") as c,
    ):
        url = f"ws://{at}/terminal/ws"
        r = await c.get("/terminal/session")
        assert (r.status_code, r.json()) == (401, {"ok": False, "login": "/login", "name": None})
        # The piece's token opens nothing here: it says nothing about who is there.
        r = await c.post("/terminal/session", json={"token": TOKEN})
        assert r.status_code == 403 and "set-cookie" not in r.headers
        for nobody in (
            {},
            {"Cookie": "person=mallory"},
            {"Cookie": f"tiny_console={SignIn('tiny', TOKEN).value()}"},
            {"Cookie": "person=eve"},
        ):
            async with connect(url, additional_headers=nobody) as ws:
                assert await close_code(ws) == 4401
        r = await c.get("/terminal/session", headers={"Cookie": "person=ada"})
        assert r.status_code == 200 and r.json()["name"] == "ada"
        async with connect(url, additional_headers={"Cookie": "person=ada"}, origin="http://elsewhere.example") as ws:  # type: ignore[arg-type]
            assert await close_code(ws) == 4403
        async with connect(url, additional_headers={"Cookie": "person=ada"}) as ws:
            assert "who=ada." in await screen(ws, "who=ada.")
        async with connect(url, additional_headers={"Cookie": "person=bob"}) as ws:
            assert "who=bob." in await screen(ws, "who=bob.")
            assert await close_code(ws) == 4401 and time.time() >= ends["bob"]


def token(name: str, left: float) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"name": name, "exp": int(time.time() + left)}).encode()).decode().rstrip("=")
    return f"e30.{body}.c2lnbmVk"


async def test_somebody_the_gateway_sends_gets_a_console_of_their_own(tmp_path: Path) -> None:
    """With the token that came with them, until it ends. Everybody else signs in as before."""
    ada, bob = token("ada", 3600), token("bob", 4)
    people = {ada: "ada", bob: "bob"}

    async def brought(got: str) -> Person | None:
        if got == TOKEN:
            return None
        if got == "away":
            raise HTTPException(503, "no telling")
        if got not in people:
            raise HTTPException(401, "not accepted")
        command = [sys.executable, str(tmp_path / "tiny.py"), "--mine"] if got == ada else None
        return Person(people[got], {"WHO": people[got]}, ends(got), command)

    def sends(got: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {got}"}

    async with (
        serving(tmp_path, brought=brought, env={"WHO": "the piece"}) as at,
        httpx.AsyncClient(base_url=f"http://{at}") as c,
    ):
        url, session = f"ws://{at}/terminal/ws", "/terminal/session"
        r = await c.get(session, headers=sends(ada))
        assert (r.status_code, r.json()) == (200, {"ok": True, "name": "ada"})
        for got, status, code in (("made-up", 401, 4401), ("away", 503, 4503), (TOKEN, 401, 4401)):
            assert (await c.get(session, headers=sends(got))).status_code == status
            async with connect(url, additional_headers=sends(got)) as ws:
                assert await close_code(ws) == code
        async with connect(url, additional_headers=sends(ada), origin="http://elsewhere.example") as ws:  # type: ignore[arg-type]
            assert await close_code(ws) == 4403
        async with connect(url, additional_headers=sends(ada)) as ws:
            drawn = await screen(ws, "who=ada.")
            assert "--mine" in drawn
        async with connect(url, additional_headers=sends(bob)) as ws:
            assert "--mine" not in await screen(ws, "who=bob.")
            assert await close_code(ws) == 4401
        async with connect(url, additional_headers=await cookie(at)) as ws:
            assert "who=the piece." in await screen(ws, "who=the piece.")
