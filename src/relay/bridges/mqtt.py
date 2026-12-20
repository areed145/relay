"""MQTT bridge: MQTT messages become envelopes, and chosen envelopes go back out as MQTT messages.

NATS speaks MQTT itself (``mqtt { port: 1883 }`` in the server config), so devices publish straight to the hub or a
leaf node and their topics appear as NATS subjects, ``/`` turned into ``.``: ``zigbee2mqtt/front_door`` arrives as
``zigbee2mqtt.front_door``. This bridge wraps those raw messages in envelopes::

    - name: zigbee
      type: mqtt
      routes:
        - match: zigbee2mqtt.*            # NATS pattern of the MQTT topic
          kind: z2m.device.reported
          service: zigbee2mqtt
          ref: "{1}"                      # optional: topic token(s) to resolve into Lattice ids
      outbound:
        - match: sigint.*.alert.>         # Relay messages to copy out
          topic: home/alerts/{site}/{event}

Outbound copies are for displays and notifiers. Commands to equipment go through the control piece, not here.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

from nats.aio.msg import Msg

from ..envelope import Envelope, Source
from ..subjects import check_pattern, matches
from . import Bridge


@dataclass(frozen=True, slots=True)
class Route:
    match: str
    kind: str
    service: str
    ref: str | None = None


def topic_of(subject: str) -> str:
    return subject.replace(".", "/")


def fill(template: str, tokens: list[str], extra: dict[str, str] | None = None) -> str:
    return template.format(*tokens, **(extra or {}))


def parse_payload(data: bytes) -> Any:
    text = data.decode(errors="replace")
    try:
        return json.loads(text)
    except ValueError:
        return text


class MqttBridge(Bridge):
    type = "mqtt"

    def routes(self) -> list[Route]:
        out = []
        for r in self.options.get("routes", []):
            out.append(Route(check_pattern(r["match"]), r["kind"], r.get("service", self.name), r.get("ref")))
        return out

    async def translate(self, route: Route, subject: str, payload: bytes) -> Envelope:
        tokens = subject.split(".")
        ref = fill(route.ref, tokens) if route.ref else None
        entities = await self.resolve(ref) if ref else []
        data = {"topic": topic_of(subject), "payload": parse_payload(payload)}
        return Envelope(source=Source(service=route.service, site=self.relay.source.site), kind=route.kind,
                        data=data, entities=entities,
                        schema_version=(self.relay.registry.latest(route.kind) if self.relay.registry else None) or 1)

    async def run(self) -> None:
        for route in self.routes():
            await self.relay.nc.subscribe(route.match, queue=f"relay-bridge-{self.name}", cb=self._inbound(route))
        for out in self.options.get("outbound", []):
            await self.relay.subscribe(check_pattern(out["match"]), self._outbound(out["topic"]),
                                       queue=f"relay-bridge-{self.name}-out")
        await asyncio.Event().wait()

    def _inbound(self, route: Route) -> Any:
        async def cb(msg: Msg) -> None:
            try:
                await self.relay.publish_envelope(await self.translate(route, msg.subject, msg.data))
            except Exception as e:
                self.log.warning("dropped %s: %s", msg.subject, e)

        return cb

    def _outbound(self, template: str) -> Any:
        async def cb(env: Envelope) -> None:
            s = env.subject
            topic = template.format(domain=s.domain, site=s.site, kind=s.noun, event=s.event)
            await self.relay.nc.publish(topic.replace("/", "."), json.dumps(env.to_cloudevent(), default=str).encode())

        return cb


__all__ = ["MqttBridge", "Route", "matches"]
