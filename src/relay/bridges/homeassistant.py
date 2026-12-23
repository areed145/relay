"""Home Assistant bridge: every event on a Home Assistant instance becomes an envelope at that house's site.

Connects to Home Assistant's WebSocket API with a long-lived access token and subscribes to its event bus::

    - name: lake-ha
      type: homeassistant
      url: ws://homeassistant.local:8123/api/websocket
      token_env: HA_TOKEN
      events: [state_changed, automation_triggered, call_service]   # default: state_changed only; "*" for all
      exclude_domains: [sun, weather]                               # entity_id domains to skip
      entities: {lattice: "http://lattice:8095", namespace: home, scheme: ha_entity}
      reread: [door, lock]                                          # read again on each connection
      reread_connect: [temperature]                                 # the same, but never while connected
      reread_every: 1h                                              # and this often while connected

``state_changed`` becomes ``ha.state.changed``; any other event becomes ``ha.event.fired`` with its
``event_type``. A state change also carries ``component``, the kind of fact it is (the entity's ``device_class``,
such as ``temperature`` or ``door``, else its domain), and ``quality``: ``bad`` when Home Assistant says the entity is
``unavailable`` or ``unknown``, otherwise ``good``. The bridge reports itself online once Home Assistant accepts its
token, and offline when the connection drops.

Home Assistant sends changes only, so one that happens while the connection is down is never sent. ``reread`` names the
components or entity ids whose silence would mislead, such as a door that closed meanwhile: on every connection their
current states are published too, as ``ha.state.changed`` with no ``old_state`` and the time they last changed.

A door also says nothing for weeks when all is well, and nothing when its battery is dead. With ``reread_every`` those
states are published again at that pace, as of the time they were read. While a sensor works its readings then keep
coming, and one that is ``unavailable`` has none that say anything, so whoever judges sensors can tell the two apart.

A thermometer whose battery died can keep its last state in Home Assistant, and reading that again each hour would make it
look alive. So it goes in ``reread_connect``: what changed while the connection was down is heard, as of when it changed.

When NATS dies, a message on its way to it is lost. After any that couldn't be published, everything read again on a
connection is read again, until it goes out.

The time on the envelope is Home Assistant's ``time_fired``. Messages are published durably, so
when the house's link to the hub drops they wait in the site's stream and arrive when it comes back.

Calling Home Assistant services (lights, locks, HVAC) is control, and belongs to Helm.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from ..config import parse_duration
from ..envelope import Envelope, Source, utcnow
from . import Bridge

STATE_KIND = "ha.state.changed"
EVENT_KIND = "ha.event.fired"
CATCH_UP_S = 15.0  # after a message couldn't be published, how long until everything is read again
BAD_STATES = frozenset({"unavailable", "unknown"})


def component_of(entity_id: str, new_state: dict[str, Any] | None) -> str:
    """The kind of fact a state is: its ``device_class`` (``temperature``, ``door``), else its domain (``lock``)."""
    attrs = (new_state or {}).get("attributes") or {}
    return str(attrs.get("device_class") or entity_id.split(".", 1)[0])


def quality_of(new_state: dict[str, Any] | None) -> str:
    if new_state is None:
        return "bad"
    return "bad" if str(new_state.get("state")) in BAD_STATES else "good"


def read_at(states: list[dict[str, Any]]) -> str | None:
    """When Home Assistant gave this answer, by its own clock: the newest time on any of its states. Relay's clock could
    be ahead, or a change could come while the answer is on its way, and then an older state would count as newer than
    the change that followed it. Never later than now, though: one entity with a wrong time would put them all ahead."""
    times = []
    for s in states:
        for key in ("last_reported", "last_updated", "last_changed"):
            try:
                t = datetime.fromisoformat(str(s.get(key)))
            except ValueError:
                continue
            times.append(t if t.tzinfo else t.replace(tzinfo=UTC))
    return min(max(times), utcnow()).isoformat() if times else None


class HomeAssistantBridge(Bridge):
    type = "homeassistant"
    reports_liveness = True

    @property
    def service(self) -> str:
        return str(self.options.get("service", "home-assistant"))

    def _every(self) -> float | None:
        """Seconds between reads of the ``reread`` states while connected; None for on connection only."""
        text = self.options.get("reread_every")
        if text is None:
            return None
        if not self.options.get("reread"):
            raise ValueError(f"bridge {self.name!r}: reread_every needs reread, the components or entities to read again")
        if (every := parse_duration(text).total_seconds()) <= 0:
            raise ValueError(f"bridge {self.name!r}: reread_every must be more than zero")
        return every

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

    def current(self, states: list[dict[str, Any]], as_of: str | None = None) -> list[dict[str, Any]]:
        """Home Assistant's answer to ``get_states`` as the events of the entities to read again, oldest first: each at
        the time it last changed, or those to ``reread`` ``as_of`` one time."""
        wanted = set(self.options.get("reread") or []) | set((not as_of and self.options.get("reread_connect")) or [])
        events = [
            {
                "event_type": "state_changed",
                "time_fired": as_of or s.get("last_changed"),
                "context": None if as_of else s.get("context"),  # a repeat is no part of what caused the change
                "data": {"entity_id": s.get("entity_id"), "old_state": None, "new_state": s},
            }
            for s in states
            if {str(s.get("entity_id")), component_of(str(s.get("entity_id") or ""), s)} & wanted
        ]
        return sorted((e for e in events if self.wanted(e)), key=lambda e: str(e["time_fired"]))

    async def run(self) -> None:
        import websockets

        url, token, delay = self.options["url"], self._token(), 1.0
        self._every()  # a mistake in it stops the bridge here, rather than being taken for a lost connection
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
        ids = itertools.count(len(events) + 1)
        whole: set[int] = set()  # the questions whose answer says what changed unheard, not only what is so now
        dropped = asyncio.Event()

        async def ask(missed: bool) -> None:
            n = next(ids)
            if missed:
                whole.add(n)
            await ws.send(json.dumps({"id": n, "type": "get_states"}))

        async def say(events: list[dict[str, Any]]) -> None:
            for event in events:
                if not await self._publish(event):
                    dropped.set()
                    return  # the rest would wait as long for nothing; all of it is asked for again

        every = self._every()
        asking: list[asyncio.Task[None]] = []
        if self.options.get("reread") or self.options.get("reread_connect"):
            await ask(True)  # after subscribing, so a change in between is heard twice rather than never
            asking.append(asyncio.create_task(self._catch_up(ask, dropped, whole)))
            if every:
                asking.append(asyncio.create_task(self._ask(ask, every)))
        try:
            async for raw in ws:
                msg = json.loads(raw)
                if msg.get("type") == "result" and msg.get("id", 0) > len(events):
                    if not msg.get("success"):
                        self.log.warning("could not read the current states: %s", msg.get("error"))
                    states = msg.get("result") or []
                    if msg["id"] in whole:
                        whole.discard(msg["id"])
                        await say(self.current(states))
                    if every and (at := read_at(states)):
                        await say(self.current(states, at))
                elif msg.get("type") == "event" and self.wanted(event := msg.get("event") or {}):
                    await say([event])
        finally:
            for task in asking:
                task.cancel()

    async def _ask(self, ask: Callable[[bool], Awaitable[None]], every: float) -> None:
        """Ask for every state again each ``every`` seconds; the answers arrive among the events."""
        while True:
            await asyncio.sleep(every)
            try:
                await ask(False)
            except Exception as e:  # the connection is gone, and the session that reads it is ending too
                self.log.debug("could not ask for the states again: %s", e)
                return

    async def _catch_up(self, ask: Callable[[bool], Awaitable[None]], dropped: asyncio.Event, whole: set[int]) -> None:
        """After something couldn't be published, as while NATS restarts, ask what is so now, until it all goes out. Never
        twice at once: each failure holds up the reader, so answers would pile up behind the events and all go out later."""
        while True:
            await dropped.wait()
            await asyncio.sleep(CATCH_UP_S)
            if whole:
                continue
            dropped.clear()
            try:
                await ask(True)
            except Exception as e:
                self.log.debug("could not ask for the states again: %s", e)
                return

    async def _publish(self, event: dict[str, Any]) -> bool:
        """Whether that is the end of it: published, or refused for what it says, which no later try would change."""
        try:
            await self.relay.publish_envelope(await self.translate(event))
        except Exception as e:
            self.log.warning("dropped %s: %s", event.get("event_type"), e)
            return isinstance(e, ValueError)
        return True
