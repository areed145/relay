"""A new site joins: a code that works once, what the new machine asks for, and a person's yes.

    invited ──asked──▶ asked ──a person──▶ approved ──the hub's machine──▶ joined
       │                 └──▶ refused             └──▶ failed (a person can say yes again)
       └──▶ expired

At the hub a person names the site and gets one line to run on the new machine. Its code is an id and a secret. The machine
proves that it has the secret by signing what it says, so the secret itself never crosses the network, and it checks the
hub's answers the same way. That holds without TLS. The first machine that asks to join has the code to itself from then on.

A code lets nobody in. It only makes a request that a person in ``joins.people`` answers. What then changes the hub's files and
starts NATS again is ``deploy/site/ops_os.py let-in``, on the hub's machine and outside any container: it asks here what was
approved, and says how it went. So this process doesn't get to control the machine.

New machines reach a port of its own (``joins.port``), which answers nothing but signed requests about a code.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import re
import secrets
import socket
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from .config import Role, parse_duration
from .envelope import utcnow
from .reach import Changed

if TYPE_CHECKING:
    from .config import Config, JoinsConfig
    from .store import Store

log = logging.getLogger("relay.joins")

SITE = re.compile(r"[a-z][a-z0-9_-]{0,63}")
# The same as in deploy/site/links.py: what NATS's files or YAML take for something else
TAKEN = {"home", "sys", "relay", "devices", "on", "off", "yes", "no", "true", "false", "null"}
KEY = re.compile(r"U[A-Z2-7]{55}")
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # without those that look alike
OPEN = ("invited", "asked", "approved", "failed")  # what a name can have one of
BIGGEST = 8192  # bytes that a new machine may say at once
DECIDE = timedelta(days=7)  # for a person to answer, once it asked
KEPT = timedelta(days=90)  # for the list to show how one went
SEEN_S = 30.0  # the hub's machine asks every few seconds: after this it isn't there
BUSY_S = 600.0  # or this, while it lets one in and doesn't ask


def sign(secret: str, *parts: bytes) -> str:
    return hmac.new(secret.encode(), b"\n".join(parts), hashlib.sha256).hexdigest()


def check(site: str, asked: dict[str, Any]) -> str:
    """Sixteen letters that stand for all that a machine asks for. The hub and the machine show them, so a person can compare."""
    said = [site, asked["key"], asked["readings_key"], "alone" if asked["alone"] else "feeds", ",".join(sorted(asked["domains"]))]
    got = hashlib.sha256("\n".join(said).encode()).hexdigest()
    return " ".join(got[i : i + 4] for i in range(0, 16, 4))  # 64 bits: nobody finds keys that give the same


def _plain(text: object) -> str:
    """A machine's own words, for somebody's terminal: letters only, and nothing that moves the cursor or hides a line."""
    return "".join(c if c.isprintable() else " " for c in str(text)[:80])


def _same(a: str, b: str) -> bool:
    return a.replace("-", "_") == b.replace("-", "_")  # NATS's accounts can't tell them apart


class Refused(Exception):
    """Said to the new machine as it is."""


class Joins:
    def __init__(self, cfg: Config, store: Store) -> None:
        self.cfg = cfg
        self.store = store
        self.seen = time.monotonic()  # when the hub's machine last asked what was approved. It gets its time at the start
        self.door: Door | None = None

    @property
    def own(self) -> JoinsConfig:
        if self.cfg.joins is None or self.cfg.topology.role is not Role.HUB:
            raise LookupError("this Relay doesn't take new sites: its config has no joins")
        return self.cfg.joins

    # -- what is kept ----------------------------------------------------------------------------------------
    def _all(self) -> dict[str, dict[str, Any]]:
        """Every one, with what ran out said so, and without what ended long ago."""
        now, out = utcnow(), {}
        for key, one in self.store.joins().items():
            if one["status"] in ("invited", "asked") and datetime.fromisoformat(one["until"]) <= now:
                one = self._put(key, one | {"status": "expired", "at": one["until"]})
            if one["status"] not in OPEN and datetime.fromisoformat(one["at"]) + KEPT < now:
                self.store.drop_join(key)
                continue
            out[key] = one
        return out

    def _put(self, key: str, one: dict[str, Any]) -> dict[str, Any]:
        if one["status"] in ("expired", "refused") and one.get("asked") is None:
            one = {k: v for k, v in one.items() if k != "secret"}  # nobody has to be told any more
        self.store.put_join(key, one)
        return one

    def _find(self, key: str) -> dict[str, Any]:
        one = self._all().get(key)
        if one is None:
            raise LookupError("there is no such new site")
        return one

    def _view(self, key: str, one: dict[str, Any]) -> dict[str, Any]:
        asked = one.get("asked")
        return {"id": key} | {k: v for k, v in one.items() if k != "secret"} | {
            "check": check(one["site"], asked) if asked else None}  # fmt: skip

    def _may(self, by: str, sure: bool) -> None:
        if not sure and (not by or by not in self.own.people):
            raise PermissionError(f"{by or 'nobody'} may not add a site here. Who may is joins.people in Relay's config")

    # -- for a person ----------------------------------------------------------------------------------------
    def view(self) -> dict[str, Any]:
        own = self.own
        rows = [self._view(k, x) for k, x in self._all().items()]
        problem = self.door.problem if self.door else None
        now = utcnow()
        busy = [r for r in rows if r["status"] == "approved" and r.get("taken")]
        waits = BUSY_S if any((now - datetime.fromisoformat(r["taken"])).total_seconds() < BUSY_S for r in busy) else SEEN_S
        if problem is None and time.monotonic() - self.seen > waits:
            problem = "nothing on the hub's machine lets sites in: ops_os.py let-in has to run there"
        return {"people": own.people, "problem": problem,
                "joins": sorted(rows, key=lambda r: str(r["at"]), reverse=True)}  # fmt: skip

    def invite(self, site: str, *, by: str, sure: bool = False) -> dict[str, Any]:
        """A code for a new site, and the line to run there. The line isn't shown again: for another, ask again.
        ``sure``, here and below: they signed in, and ``sign_in.roles`` lets them, so ``joins.people`` isn't asked."""
        own = self.own
        self._may(by, sure)
        if not SITE.fullmatch(site) or site in TAKEN:
            raise ValueError("a site's name has lowercase letters, digits, - and _, and starts with a letter. "
                             "Some words are taken, such as home and relay")  # fmt: skip
        if there := [s for s in self.cfg.topology.sites if _same(s, site)]:
            raise Changed(f"there is a site {there[0]} already")
        for key, one in self._all().items():
            if _same(one["site"], site) and one["status"] in OPEN:
                if one["status"] != "invited":
                    raise Changed(f"{one['site']} has asked to join already: answer that first")
                self._put(key, one | {"status": "expired", "at": utcnow().isoformat()})  # the new line takes its place
        key = "".join(secrets.choice(LETTERS) for _ in range(6))
        secret = "".join(secrets.choice(LETTERS) for _ in range(28))  # 140 bits: nobody guesses it from what was signed
        now = utcnow()
        one = self._put(key, {"site": site, "status": "invited", "at": now.isoformat(), "by": by, "asked": None, "secret": secret,
                              "until": (now + parse_duration(own.code_lasts)).isoformat()})  # fmt: skip
        log.info("%s asked for a new site, %s", by, site)
        return self._view(key, one) | {"line": f"{own.command} {own.address}:{own.port} {key}-{secret}"}

    def approve(self, key: str, *, by: str, seen: str, sure: bool = False) -> dict[str, Any]:
        """A person's yes, to what they saw: ``seen`` is the ``check`` beside it."""
        self._may(by, sure)
        one = self._find(key)
        if one["status"] not in ("asked", "failed"):
            raise Changed(f"{one['site']} isn't waiting for an answer: it is {one['status']}")
        if not hmac.compare_digest(seen.encode(), check(one["site"], one["asked"]).encode()):
            raise Changed("what it asks for changed since you looked: look again before you answer")
        log.info("%s lets %s in", by, one["site"])
        now = utcnow().isoformat()
        one |= {"status": "approved", "at": now, "decided_by": by, "problem": None, "taken": None}
        return self._view(key, self._put(key, one))

    def refuse(self, key: str, *, by: str, reason: str = "", sure: bool = False) -> dict[str, Any]:
        """A person's no, or a code called off before anybody used it."""
        self._may(by, sure)
        one = self._find(key)
        if one["status"] not in ("invited", "asked", "failed"):
            raise Changed(f"it is too late for that: {one['site']} is {one['status']}")
        now = utcnow().isoformat()
        new = one | {"status": "refused", "at": now, "decided_by": by, "problem": reason.strip()[:300] or None}
        return self._view(key, self._put(key, new))

    # -- for the hub's machine -------------------------------------------------------------------------------
    def approved(self) -> list[dict[str, Any]]:
        """Those to let in now. Asking says that somebody is there to do it."""
        _ = self.own
        self.seen = time.monotonic()
        now = utcnow().isoformat()
        return [self._view(k, self._put(k, x | {"taken": now})) for k, x in self._all().items() if x["status"] == "approved"]

    def done(self, key: str, problem: str | None) -> dict[str, Any]:
        one = self._find(key)
        self.seen = time.monotonic()
        if one["status"] != "approved":
            raise Changed(f"{one['site']} isn't being let in: it is {one['status']}")
        new = one | {"status": "failed" if problem else "joined", "at": utcnow().isoformat(),
                     "problem": problem[:1500] if problem else None}  # fmt: skip
        return self._view(key, self._put(key, new))

    # -- for the new machine ---------------------------------------------------------------------------------
    def hear(self, key: str, signature: str, body: bytes) -> tuple[bytes, str] | None:
        """What a new machine says about its code, and the answer with the hub's signature. None for whoever hasn't the code."""
        try:
            one = self._all().get(key)
        except LookupError:
            return None
        if one is None or "secret" not in one:
            return None
        if not hmac.compare_digest(sign(one["secret"], b"ask", key.encode(), body).encode(), signature.encode()):
            return None
        try:
            answer = self._answer(key, one, json.loads(body))
        except Refused as e:
            answer = {"problem": str(e)}
        except (ValueError, TypeError, KeyError, AttributeError):
            answer = {"problem": "the hub doesn't understand that. Is this machine on another release?"}
        said = json.dumps(answer).encode()
        return said, sign(one["secret"], b"answer", signature.encode(), said)  # for this question and no other

    def _answer(self, key: str, one: dict[str, Any], said: dict[str, Any]) -> dict[str, Any]:
        if one["status"] == "expired":
            raise Refused("This code ran out. Get a new line at the hub")
        if "join" in said:
            asked = self._asked(said["join"])
            had = one["asked"]
            if had and (had["key"], had["readings_key"]) != (asked["key"], asked["readings_key"]):
                raise Refused("Another machine has used this code. If that wasn't you, say no at the hub, and get a new line")
            if one["status"] in ("invited", "asked", "failed") and asked != had:
                now = utcnow()
                one = self._put(key, one | {"status": "asked", "at": now.isoformat(), "asked": asked, "problem": None,
                                            "until": (now + DECIDE).isoformat()})  # fmt: skip
                log.info("%s asks to join", one["site"])
        out = {"status": one["status"], "problem": one.get("problem"), "site": one["site"], "hub": self.cfg.site}
        out |= {"check": check(one["site"], one["asked"])} if one["asked"] else {}
        return out | {"tell": self.own.tell}

    def _asked(self, said: dict[str, Any]) -> dict[str, Any]:
        """What a machine wants, held to what it may say. A person reads it before anything is done with it."""
        keys = [said["key"], said["readings_key"]]
        if not all(isinstance(k, str) and KEY.fullmatch(k) for k in keys) or keys[0] == keys[1]:
            raise ValueError("keys")
        domains = said["domains"]
        if not isinstance(domains, list) or not all(isinstance(d, str) for d in domains) or not isinstance(said["alone"], bool):
            raise ValueError("domains")
        if lacks := sorted(set(domains) - set(self.cfg.topology.domains)):
            raise Refused(f"The hub doesn't carry {', '.join(lacks)[:200]}, which this site would send")
        words = [_plain(x) for x in (said.get("reads") or [])[:10]]
        return {"key": keys[0], "readings_key": keys[1], "domains": sorted(set(domains)), "alone": said["alone"],
                "reads": words, "machine": _plain(said.get("machine") or "")}  # fmt: skip


class _Server(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield  # the node's own server has them


class Door:
    """The port that new machines reach. It says the same to anyone without a code: that there is nothing."""

    def __init__(self, joins: Joins) -> None:
        self.joins = joins
        self.problem: str | None = None
        self.app = Starlette(routes=[Route("/join/{key}", self.hear, methods=["POST"])])
        self._server: uvicorn.Server | None = None
        self._task: asyncio.Task[None] | None = None
        joins.door = self

    async def hear(self, request: Request) -> Response:
        body = b""
        async for part in request.stream():
            body += part
            if len(body) > BIGGEST:
                return Response(status_code=413)
        got = self.joins.hear(request.path_params["key"], request.headers.get("relay-signature", ""), body)
        if got is None:
            return Response("This hub doesn't know that code.\n", 404)
        return Response(got[0], media_type="application/json", headers={"Relay-Signature": got[1]})

    async def start(self, host: str, port: int) -> None:
        sock = socket.socket()
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, port))
        except OSError as e:  # the messages go on without it
            sock.close()
            self.problem = f"new machines can't reach this hub: port {port} can't be opened ({e.strerror})"
            log.error("%s", self.problem)
            return
        self._server = _Server(uvicorn.Config(self.app, log_level="warning", lifespan="off", timeout_graceful_shutdown=2,
                                              limit_concurrency=50))  # fmt: skip
        self._task = asyncio.create_task(self._server.serve(sockets=[sock]), name="joins-door")

    async def stop(self) -> None:
        if self._server and self._task:
            self._server.should_exit = True
            await self._task
