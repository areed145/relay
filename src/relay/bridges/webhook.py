"""Webhook bridge: an HTTP POST becomes one envelope.

Each webhook is a ``bridges:`` entry served by ``relay serve`` at ``POST /hooks/<name>``::

    - name: grafana
      type: webhook
      kind: grafana.alert.fired        # the registered kind every POST becomes
      service: grafana                 # source service (default: the bridge name)
      token_env: GRAFANA_HOOK_TOKEN    # optional: has to be set, and requires "Authorization: Bearer <token>" or ?token=
      data: body                       # optional dotted path to the payload inside the body (default: the body)
      ref: commonLabels.entity         # optional dotted path to a name to resolve into Lattice ids
      entities: {map: {...}}           # how to resolve it (see relay.entities)

A body that is already a CloudEvent from Relay (``specversion`` and a ``/relay/<site>/<service>`` source) is taken as it is
if ``cloudevents`` names its kind (``[scada.tag.changed, "plc.*"]``), and refused if not: it says itself what service it is from.
"""

from __future__ import annotations

import asyncio
import hmac
import os
from fnmatch import fnmatchcase
from typing import Any

from ..client import Relay
from ..config import BridgeConfig
from ..envelope import Envelope, Source
from . import Bridge, EntityResolver


def dig(obj: Any, path: str | None) -> Any:
    if not path:
        return obj
    for part in path.split("."):
        if isinstance(obj, dict):
            obj = obj.get(part)
        elif isinstance(obj, list) and part.isdigit() and int(part) < len(obj):
            obj = obj[int(part)]
        else:
            return None
    return obj


class WebhookBridge(Bridge):
    type = "webhook"

    def __init__(self, relay: Relay, config: BridgeConfig, resolve: EntityResolver | None = None) -> None:
        super().__init__(relay, config, resolve)
        env, self.ready = self.options.get("token_env"), self.options.get("cloudevents") or []
        if env and not os.environ.get(env):  # without this it would be open to anyone
            raise ValueError(f"webhook {self.name!r}: its token is in {env}, and that variable isn't set")
        if not isinstance(self.ready, list) or not all(isinstance(k, str) for k in self.ready):
            raise ValueError(f"webhook {self.name!r}: cloudevents has to be a list of kinds")

    @property
    def token(self) -> str | None:
        env = self.options.get("token_env")
        return os.environ.get(env) if env else self.options.get("token")

    def authorized(self, presented: str | None) -> bool:
        want = self.token
        return not want or (presented is not None and hmac.compare_digest(want, presented))

    async def envelope(self, body: Any) -> Envelope:
        if isinstance(body, dict) and body.get("specversion") and str(body.get("source", "")).startswith("/relay/"):
            env = Envelope.from_cloudevent(body)
            if not any(fnmatchcase(env.kind, k) for k in self.ready):
                raise ValueError(f"webhook {self.name!r} takes no ready-made {env.kind}: its config names those it does in "
                                 "'cloudevents'")
            if env.source.site != self.relay.source.site:
                raise ValueError(f"CloudEvent is from site {env.source.site!r}, this node is {self.relay.source.site!r}")
            return env
        kind = self.options.get("kind")
        if not kind:
            raise ValueError(f"webhook {self.name!r} has no 'kind'")
        ref = dig(body, self.options.get("ref"))
        entities = await self.resolve(str(ref)) if ref not in (None, "") else []
        source = Source(service=self.options.get("service", self.name), site=self.relay.source.site)
        return Envelope(source=source, kind=kind, data=dig(body, self.options.get("data")), entities=entities,
                        schema_version=(self.relay.registry.latest(kind) if self.relay.registry else None) or 1)

    async def handle(self, body: Any) -> Envelope:
        return await self.relay.publish_envelope(await self.envelope(body))

    async def run(self) -> None:
        await asyncio.Event().wait()  # served by the HTTP app; nothing to run on its own
