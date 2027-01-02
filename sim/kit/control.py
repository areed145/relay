"""What stands between a world and Ops OS: the site's control system, and the crew's phones.

The control system is the drills' OPC UA server (``drill/kit/scada_sim.py``). Relay reads it, as it would a real one,
and can't write to it. Orders come in by a door of their own, which only Helm's adapter has the token for.

The phones are where the site's Relay sends the crew's pages, in the way of an ntfy server. A page to a phone that
isn't the crew's is kept too, because it should never have come here.
"""

from __future__ import annotations

import copy
import hmac
import sys
from bisect import bisect_left
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pydantic
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "drill" / "kit"))
from scada_sim import Field  # noqa: E402
from world import NotFor, Reading, Refused, World  # noqa: E402

KEEPS = 2 * 86400  # seconds of history the control system has: longer than its Relay looks back
WORDS = 40 * 86400  # and of the words, which change seldom, so that Relay can hear of those it missed
Words = dict[str, list[tuple[float, str]]]  # each tag that says a word, with when it came to say it
SOUND = 3  # ntfy: a page of this priority or more rings


class Order(BaseModel):
    action: str
    thing: str
    params: dict[str, Any] = {}
    only_try: bool = pydantic.Field(False, alias="try")


@dataclass
class Phones:
    pages: list[dict[str, Any]] = field(default_factory=list)

    def take(self, page: dict[str, Any], at: float) -> None:
        self.pages.append(
            {
                "at": at,
                "phone": page["topic"],
                "title": page.get("title", ""),
                "message": page.get("message", ""),
                "link": page.get("click") or "",
                "rings": page.get("priority", SOUND) >= SOUND,
            }
        )


class ControlSystem:
    def __init__(self, world: World, port: int) -> None:
        self.world = world
        now = world.readings()
        words = frozenset(t for t, value in now.items() if isinstance(value, str))
        switches = frozenset(t for t, value in now.items() if isinstance(value, bool))
        self.field = Field(port, dict(world.tags), alarms=switches, words=words)
        self.words: Words = {t: [] for t in words}
        self.said: dict[str, Reading] = {}

    async def start(self) -> None:
        """Open for the site's Relay, with every word there was and no number yet: ``tell`` gives those."""
        await self.field.start()
        for tag, changes in self.words.items():
            for at, word in changes:
                await self.field.set(tag, word, at=datetime.fromtimestamp(at, UTC), live=(at, word) == changes[-1])
                self.said[tag] = word

    def heard(self, at: float, readings: dict[str, Reading]) -> None:
        """Remember each word that changed, for the history that the site's Relay reads when it has missed something."""
        for tag, changes in self.words.items():
            word = str(readings[tag])
            if changes and at <= changes[-1][0]:
                continue  # it is known already
            if not changes or changes[-1][1] != word:
                changes.append((at, word))
            while len(changes) > 1 and changes[1][0] < at - WORDS:
                del changes[0]

    async def tell(self, at: float, readings: dict[str, Reading]) -> None:
        """Pass on the instruments' readings. What isn't a number is said when it changes, as a real one does."""
        self.heard(at, readings)
        when = datetime.fromtimestamp(at, UTC)
        for tag, value in readings.items():
            plain = isinstance(value, bool | str)
            if plain and self.said.get(tag) == value:
                continue
            await self.field.set(tag, value if plain else float(value), at=when)
        self.said |= readings
        old = datetime.fromtimestamp(at - KEEPS, UTC)
        words = {self.field.nodes[t].nodeid for t in self.words}
        for node, rows in self.field.history.rows.items():
            if node in words:
                continue
            del rows[: bisect_left(rows, old, key=lambda d: d.SourceTimestamp)]

    async def order(self, action: str, thing: str, params: dict[str, Any], only_try: bool) -> dict[str, Reading]:
        """Do as told; or with ``only_try``, say what would come of it and leave the world as it was."""
        was = copy.deepcopy(self.world.state)
        try:
            shows = self.world.order(action, thing, **params)
        except BaseException:
            self.world.state = was
            raise
        if only_try:
            self.world.state = was
        return shows

    async def takes(self, thing: str) -> list[dict[str, str | None]]:
        """What a thing can be told, each with why it doesn't take it now. One that would change nothing, such as a start of what
        runs, says so. Given all the same, it still goes through."""
        out: list[dict[str, str | None]] = []
        for action in self.world.orders:
            try:
                was = copy.deepcopy(self.world.state)
                try:
                    self.world.order(action, thing)
                    same = self.world.state == was
                finally:
                    self.world.state = was
                out.append({"action": action, "why_not": f"{thing} is already as this would have it" if same else None})
            except NotFor:
                continue
            except Refused as e:
                out.append({"action": action, "why_not": str(e)})
        return out


def door(system: ControlSystem, phones: Phones, token: str, now: Any) -> Any:
    """What the simulator answers over HTTP. Nothing here tells what is wrong with the world, or what will be."""
    api = FastAPI()

    @api.get("/healthz")
    async def healthz() -> dict[str, bool]:
        return {"ok": True}

    def helm_only(request: Request) -> None:
        if not hmac.compare_digest(request.headers.get("authorization", ""), f"Bearer {token}"):
            raise HTTPException(401, "an order needs the control system's token")

    @api.get("/orders")
    async def takes(thing: str, request: Request) -> list[dict[str, str | None]]:
        helm_only(request)
        return await system.takes(thing)

    @api.post("/orders")
    async def orders(o: Order, request: Request) -> dict[str, Any]:
        helm_only(request)
        try:
            shows = await system.order(o.action, o.thing, o.params, o.only_try)
        except (Refused, TypeError) as e:  # TypeError: params that the action doesn't have
            raise HTTPException(409, str(e)) from e
        return {"thing": o.thing, "shows": shows}

    @api.post("/phones/")
    async def page(body: dict[str, Any]) -> list[Any]:
        phones.take(body, now())
        return []

    @api.delete("/phones/{rest:path}")
    async def withdrawn(rest: str) -> dict[str, bool]:
        return {"ok": True}  # a page that is taken away again rang all the same

    return api
