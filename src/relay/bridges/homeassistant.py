"""Home Assistant bridge: every event on a Home Assistant instance becomes an envelope at that house's site.

Connects to Home Assistant's WebSocket API with a long-lived access token and subscribes to its event bus::

    - name: lake-ha
      type: homeassistant
      url: ws://homeassistant.local:8123/api/websocket
      token_env: HA_TOKEN
      events: [state_changed, automation_triggered, call_service]   # default: state_changed only; "*" for all
      exclude_domains: [sun, weather]                               # entity_id domains to skip
      entities: {lattice: "http://lattice:8095", namespace: home, scheme: ha_entity}

``state_changed`` becomes ``ha.state.changed``; any other event becomes ``ha.event.fired`` with its
``event_type``. A state change also carries ``component``, the kind of fact it is (the entity's ``device_class``,
such as ``temperature`` or ``door``, else its domain), and ``quality``: ``bad`` when Home Assistant says the entity is
``unavailable`` or ``unknown``, otherwise ``good``. The bridge reports itself online once Home Assistant accepts its
token, and offline when the connection drops.

The time on the envelope is Home Assistant's ``time_fired``. Messages are published durably, so
when the house's link to the hub drops they wait in the site's stream and arrive when it comes back.

Calling Home Assistant services (lights, locks, HVAC) is control, and belongs to Helm.
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

from ..envelope import Envelope, Source
from . import Bridge

STATE_KIND = "ha.state.changed"
EVENT_KIND = "ha.event.fired"
BAD_STATES = frozenset({"unavailable", "unknown"})


def component_of(entity_id: str, new_state: dict[str, Any] | None) -> str:
    """The kind of fact a state is: its ``device_class`` (``temperature``, ``door``), else its domain (``lock``)."""
    attrs = (new_state or {}).get("attributes") or {}
    return str(attrs.get("device_class") or entity_id.split(".", 1)[0])


def quality_of(new_state: dict[str, Any] | None) -> str:
    if new_state is None:
        return "bad"
    return "bad" if str(new_state.get("state")) in BAD_STATES else "good"


class HomeAssistantBridge(Bridge):
    type = "homeassistant"
    reports_liveness = True

    @property
    def service(self) -> str:
        return str(self.options.get("service", "home-assistant"))

    def _token(self) -> str:
        env = self.options.get("token_env", "HA_TOKEN")
        token = os.environ.get(env) or self.options.get("token")
        if not token:
            raise ValueError(f"bridge {self.name!r}: set {env} to a Home Assistant long-lived access token")
        return str(token)

    def wanted(self, event: dict[str, Any]) -> bool:
        events = self.options.get("events", ["state_changed"])
        if "*" not in events and event.get("event_type") not in events:
            return False
        entity_id = str((event.get("data") or {}).get("entity_id") or "")
        return not (entity_id and entity_id.split(".")[0] in set(self.options.get("exclude_domains", [])))

    async def translate(self, event: dict[str, Any]) -> Envelope:
        data = event.get("data") or {}
        source = Source(service=self.service, site=self.relay.source.site)
        when = event.get("time_fired")
        entity_id = data.get("entity_id")
        entities = await self.resolve(str(entity_id)) if isinstance(entity_id, str) else []
        if event.get("event_type") == "state_changed":
            new_state = data.get("new_state")
            kind, payload = (
                STATE_KIND,
                {
                    "entity_id": entity_id,
                    "old_state": data.get("old_state"),
                    "new_state": new_state,
                    "component": component_of(str(entity_id or ""), new_state),
                    "quality": quality_of(new_state),
                },
            )
        else:
            kind, payload = EVENT_KIND, {"event_type": event.get("event_type"), "data": data, "origin": event.get("origin", "")}
        kw: dict[str, Any] = {"time": when} if when else {}
        ctx = event.get("context") or {}
        return Envelope(
            source=source,
            kind=kind,
            data=payload,
            entities=entities,
            correlation=ctx.get("id"),
            schema_version=(self.relay.registry.latest(kind) if self.relay.registry else None) or 1,
            **kw,
        )

    async def run(self) -> None:
        import websockets

        url, token, delay = self.options["url"], self._token(), 1.0
        while True:
            try:
                async with websockets.connect(url, max_size=16 * 2**20) as ws:
                    await self._session(ws, token)
                    delay = 1.0
            except asyncio.CancelledError:
                raise
            except PermissionError:
                raise
            except Exception as e:
                self.log.warning("home assistant connection lost (%s); retrying in %.0fs", e, delay)
                await self.offline(f"connection lost: {e}"[:200])
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60.0)

    async def _session(self, ws: Any, token: str) -> None:
        hello = json.loads(await ws.recv())
        if hello.get("type") == "auth_required":
            await ws.send(json.dumps({"type": "auth", "access_token": token}))
            reply = json.loads(await ws.recv())
            if reply.get("type") != "auth_ok":
                raise PermissionError(f"home assistant refused the token: {reply.get('message', reply)}")
        await self.online()
        events = self.options.get("events", ["state_changed"])
        if "*" in events:
            await ws.send(json.dumps({"id": 1, "type": "subscribe_events"}))
        else:
            for i, et in enumerate(events, start=1):
                await ws.send(json.dumps({"id": i, "type": "subscribe_events", "event_type": et}))
        self.log.info("subscribed to %s", events)
        async for raw in ws:
            msg = json.loads(raw)
            if msg.get("type") != "event":
                continue
            event = msg.get("event") or {}
            if not self.wanted(event):
                continue
            try:
                await self.relay.publish_envelope(await self.translate(event))
            except Exception as e:
                self.log.warning("dropped %s: %s", event.get("event_type"), e)
