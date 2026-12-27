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
from world import Reading, Refused, World  # noqa: E402

KEEPS = 2 * 86400  # seconds of history the control system has: longer than its Relay looks back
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
        switches = frozenset(t for t, unit in world.tags.items() if not unit)
        self.field = Field(port, dict(world.tags), alarms=switches)
        self.said: dict[str, Reading] = {}

    async def start(self) -> None:
        await self.field.start()
        await self.tell(self.world.at, self.world.readings())

    async def tell(self, at: float, readings: dict[str, Reading]) -> None:
        """Pass on the instruments' readings. What is only true or false is said when it changes, as a real one does."""
        when = datetime.fromtimestamp(at, UTC)
        for tag, value in readings.items():
            if isinstance(value, bool) and self.said.get(tag) is value:
                continue
            await self.field.set(tag, value if isinstance(value, bool) else float(value), at=when)
        self.said |= readings
        old = datetime.fromtimestamp(at - KEEPS, UTC)
        for rows in self.field.history.rows.values():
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


def door(system: ControlSystem, phones: Phones, token: str, now: Any) -> Any:
    """What the simulator answers over HTTP. Nothing here tells what is wrong with the world, or what will be."""
    api = FastAPI()

    @api.get("/healthz")
    async def healthz() -> dict[str, bool]:
        return {"ok": True}

    @api.post("/orders")
    async def orders(o: Order, request: Request) -> dict[str, Any]:
        if not hmac.compare_digest(request.headers.get("authorization", ""), f"Bearer {token}"):
            raise HTTPException(401, "an order needs the control system's token")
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
