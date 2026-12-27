"""Turning a protocol's own names into Lattice entity ids, for the envelope's ``entities`` field.

Lattice ids are the only keys the pieces share. A bridge knows a Home Assistant ``entity_id`` or an MQTT topic;
a resolver turns that into the Lattice ids it names. Relay never decides identity itself: it asks Lattice, or uses
a fixed map from the config, and caches the answer.

Config, under a bridge's ``entities:``::

    entities: {lattice: "http://lattice:8095", namespace: home, scheme: ha_entity, token_env: LATTICE_TOKEN}
    entities: {lattice: "http://lattice:8095", namespace: home, scheme: ha_entity, ref: "lake/{ref}"}  # qualified
    entities: {map: {"binary_sensor.front_door": ["ent_01J..."]}}
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from .config import KEPT

log = logging.getLogger("relay.entities")

Resolver = Callable[[str], Awaitable[list[str]]]

SLOW = 0.5  # seconds: a lookup that takes longer than this to fail would hold up the messages behind it


async def no_entities(ref: str) -> list[str]:
    return []


class StaticResolver:
    def __init__(self, mapping: dict[str, list[str] | str]) -> None:
        self.mapping = {k: [v] if isinstance(v, str) else list(v) for k, v in mapping.items()}

    async def __call__(self, ref: str) -> list[str]:
        return self.mapping.get(ref, [])


class LatticeResolver:
    """``GET <lattice>/api/ns/<namespace>/lookup?ref=<scheme>=<ref>``, cached for ``ttl`` seconds.

    A bridge waits for each answer before its next message. When Lattice can't be reached (at another house, with the
    link down) every message would wait out the timeout, so after a slow failure nothing is asked for ``retry`` seconds:
    messages go out at once with the last ids known, or with none. A quick failure, such as a Lattice that is just
    restarting, holds nothing up and is asked again for the next message.
    """

    def __init__(
        self,
        url: str,
        namespace: str,
        scheme: str,
        *,
        token: str | None = None,
        ttl: float = 600.0,
        retry: float = 30.0,
        client: httpx.AsyncClient | None = None,
        ref: str = "{ref}",
    ) -> None:
        self.base = f"{url.rstrip('/')}/api/ns/{namespace}"
        self.scheme = scheme
        self.ref = ref  # how the namespace spells a source's name, e.g. "lake/{ref}" when one namespace holds two houses
        self.ttl = ttl
        self.retry = retry
        self._ask_after = 0.0  # Lattice did not answer: not before this, by the monotonic clock
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.client = client or httpx.AsyncClient(headers=headers, timeout=5.0, limits=KEPT)
        self._cache: dict[str, tuple[float, list[str]]] = {}

    async def __call__(self, ref: str) -> list[str]:
        hit = self._cache.get(ref)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        if time.monotonic() < self._ask_after:
            return hit[1] if hit else []
        asked = time.monotonic()
        try:
            value = self.ref.format(ref=ref)
            r = await self.client.get(f"{self.base}/lookup", params={"ref": f"{self.scheme}={value}"})
            r.raise_for_status()
            ids = [str(i) for i in r.json().get("entities", [])]
        except Exception as e:  # Lattice being down must not stop messages: send them without ids
            wait = self.retry if time.monotonic() - asked > SLOW else 0.0
            self._ask_after = max(self._ask_after, time.monotonic() + wait)
            log.warning("lattice lookup failed for %s, asking again in %.0fs: %s", ref, wait, e or type(e).__name__)
            return hit[1] if hit else []
        self._cache[ref] = (time.monotonic() + self.ttl, ids)
        return ids


def resolver_from(spec: dict[str, Any] | None) -> Resolver:
    if not spec or str(spec.get("enabled", True)).strip().lower() in {"false", "0", "no", "off"}:
        return no_entities
    if "map" in spec:
        return StaticResolver(spec["map"])
    if "lattice" in spec:
        token = os.environ.get(spec["token_env"]) if spec.get("token_env") else spec.get("token")
        return LatticeResolver(
            spec["lattice"],
            spec["namespace"],
            spec["scheme"],
            token=token,
            ttl=float(spec.get("ttl", 600)),
            retry=float(spec.get("retry", 30)),
            ref=str(spec.get("ref", "{ref}")),
        )
    raise ValueError("entities: give either 'map' or 'lattice' with 'namespace' and 'scheme'")
