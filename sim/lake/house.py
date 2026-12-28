"""A stand-in for the house's Home Assistant, as far as Ops OS uses it: the WebSocket API (sign in, subscribe, read the
states and the registries), and the notify service, which keeps each page in place of a phone.

The things in it are the freezer drill's sample registry. ``POST /sim/set`` changes one: its ``state``, what a
thermometer hovers ``around``, or whether it is ``silent``. ``GET /sim/pages`` lists what the phone got. The thermometers
drift by themselves every few minutes, as real ones do. ``POST /sim/break`` breaks Home Assistant itself: ``down`` (nobody
gets in, and whoever is in is cut off), ``mute`` (it runs, but can't send to the phone), or neither, which mends it. The
house goes on by itself while it is broken.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import uvicorn
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect

SAMPLE = Path("/stack/sample/ha-lake")
TOKEN = os.environ["LAKE_HA_TOKEN"]
START = {"sensor.bedroom_temperature": "66.4", "sensor.chest_freezer_battery": "97", "sensor.sump_pump_power": "0"}
DRIFT_S = 240  # how often the thermometers report
DRIFTS = {  # what each one hovers around, and by how much
    "sensor.kitchen_temperature": (67.8, 0.6),
    "sensor.bedroom_temperature": (66.4, 0.5),
    "sensor.outdoor_temperature": (48.2, 2.0),
    "sensor.kitchen_fridge_temperature": (3.1, 0.4),
    "sensor.chest_freezer_temperature": (-18.2, 0.5),
}


def now() -> str:
    return datetime.now(UTC).isoformat()


class House:
    def __init__(self) -> None:
        born = now()
        self.states: dict[str, dict[str, Any]] = {}
        for s in json.loads((SAMPLE / "states.json").read_text()):
            times = {"last_changed": born, "last_updated": born, "last_reported": born}
            self.states[s["entity_id"]] = (
                s | {"state": START.get(s["entity_id"], s["state"]), "context": {"id": uuid4().hex}} | times
            )
        self.middles = {k: middle for k, (middle, _) in DRIFTS.items()}
        self.silent: set[str] = set()  # thermometers whose battery is dead
        self.beat = 0
        self.pages: list[dict[str, Any]] = []
        self.broken = ""
        self.lines: set[WebSocket] = set()
        self.listening: set[asyncio.Queue[dict[str, Any]]] = set()

    def set(self, entity_id: str, state: str) -> None:
        old, at = self.states[entity_id], now()
        new = old | {"last_reported": at}
        self.states[entity_id] = new
        if state == old["state"]:  # Home Assistant tells nobody of a sensor that says the same again
            return
        new |= {"state": state, "last_changed": at, "last_updated": at, "context": {"id": uuid4().hex}}
        data = {"entity_id": entity_id, "old_state": old, "new_state": new}
        event = {"event_type": "state_changed", "time_fired": at, "origin": "LOCAL", "context": new["context"], "data": data}
        for q in self.listening:
            q.put_nowait(event)

    def around(self, entity_id: str, middle: float | None) -> None:
        """From now on this thermometer hovers around ``middle``, or its usual if None, and says so at once."""
        self.middles[entity_id] = DRIFTS[entity_id][0] if middle is None else middle
        self.report(entity_id)

    def report(self, entity_id: str) -> None:
        if entity_id not in self.silent:
            wave = DRIFTS[entity_id][1] * math.sin(self.beat / 7 + list(DRIFTS).index(entity_id))
            self.set(entity_id, f"{self.middles[entity_id] + wave:.1f}")

    async def drift(self) -> None:
        while True:
            await asyncio.sleep(DRIFT_S)
            self.beat += 1
            for entity_id in DRIFTS:
                self.report(entity_id)


@contextlib.asynccontextmanager
async def life(app: FastAPI) -> AsyncIterator[None]:
    app.state.house = House()
    task = asyncio.create_task(app.state.house.drift())
    yield
    task.cancel()


app = FastAPI(lifespan=life)


def signed_in(req: Request) -> House:
    if req.headers.get("authorization") != f"Bearer {TOKEN}":
        raise HTTPException(401)
    house: House = req.app.state.house
    return house


@app.websocket("/api/websocket")
async def websocket(ws: WebSocket) -> None:
    house: House = ws.app.state.house
    if house.broken == "down":
        await ws.close()
        return
    await ws.accept()
    await ws.send_json({"type": "auth_required", "ha_version": "2026.12.1"})
    if (await ws.receive_json()).get("access_token") != TOKEN:
        await ws.send_json({"type": "auth_invalid", "message": "Invalid access token"})
        await ws.close()
        return
    await ws.send_json({"type": "auth_ok", "ha_version": "2026.12.1"})
    heard: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    wants: dict[str, int] = {}

    async def tell() -> None:
        while True:
            event = await heard.get()
            if event["event_type"] in wants:
                await ws.send_json({"id": wants[event["event_type"]], "type": "event", "event": event})

    house.listening.add(heard)
    house.lines.add(ws)
    teller = asyncio.create_task(tell())
    try:
        while True:
            ask = await ws.receive_json()
            answer: dict[str, Any] = {"id": ask["id"], "type": "result", "success": True, "result": None}
            if ask["type"] == "subscribe_events":
                wants[ask["event_type"]] = ask["id"]
            elif ask["type"] == "get_states":
                answer["result"] = list(house.states.values())
            elif ask["type"] == "get_config":
                answer["result"] = {"state": "RUNNING"}
            elif ask["type"].startswith("config/") and ask["type"].endswith("_registry/list"):
                answer["result"] = json.loads((SAMPLE / f"{ask['type'].split('/')[1]}.json").read_text())
            else:
                answer |= {"success": False, "error": {"code": "unknown_command", "message": "Unknown command."}}
            await ws.send_json(answer)
    except (WebSocketDisconnect, RuntimeError):  # RuntimeError: /sim/break closed it from here
        pass
    finally:
        teller.cancel()
        house.listening.discard(heard)
        house.lines.discard(ws)


@app.get("/api/services")
def services(req: Request) -> list[dict[str, Any]]:
    signed_in(req)
    return [{"domain": "notify", "services": {"mobile_app_adams_phone": {}}}]


@app.post("/api/services/notify/{phone}")
async def notify(phone: str, req: Request) -> list[Any]:
    if (house := signed_in(req)).broken:
        raise HTTPException(503)
    house.pages.append({"phone": phone, "at": now(), **await req.json()})
    return []


@app.post("/sim/set")
async def change(req: Request) -> dict[str, str]:
    body = await req.json()
    house, entity_id = signed_in(req), body["entity_id"]
    if "silent" in body:
        (house.silent.add if body["silent"] else house.silent.discard)(entity_id)
    if "around" in body:
        house.around(entity_id, body["around"])
    if "state" in body:
        house.set(entity_id, body["state"])
    return {"at": now()}


@app.post("/sim/break")
async def break_it(req: Request) -> dict[str, str]:
    house = signed_in(req)
    house.broken = (await req.json())["how"]
    if house.broken == "down":
        for ws in list(house.lines):
            with contextlib.suppress(RuntimeError):
                await ws.close(1012)
    return {"at": now()}


@app.get("/sim/pages")
def pages(req: Request) -> list[dict[str, Any]]:
    return signed_in(req).pages


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8123, log_level="warning")
