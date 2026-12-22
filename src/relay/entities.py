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

log = logging.getLogger("relay.entities")

Resolver = Callable[[str], Awaitable[list[str]]]


async def no_entities(ref: str) -> list[str]:
    return []


class StaticResolver:
    def __init__(self, mapping: dict[str, list[str] | str]) -> None:
        self.mapping = {k: [v] if isinstance(v, str) else list(v) for k, v in mapping.items()}

    async def __call__(self, ref: str) -> list[str]:
        return self.mapping.get(ref, [])


class LatticeResolver:
    """``GET <lattice>/api/ns/<namespace>/lookup?ref=<scheme>=<ref>``, cached for ``ttl`` seconds."""

    def __init__(
        self,
        url: str,
        namespace: str,
        scheme: str,
        *,
        token: str | None = None,
        ttl: float = 600.0,
        client: httpx.AsyncClient | None = None,
        ref: str = "{ref}",
    ) -> None:
        self.base = f"{url.rstrip('/')}/api/ns/{namespace}"
        self.scheme = scheme
        self.ref = ref  # how the namespace spells a source's name, e.g. "lake/{ref}" when one namespace holds two houses
        self.ttl = ttl
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.client = client or httpx.AsyncClient(headers=headers, timeout=5.0)
        self._cache: dict[str, tuple[float, list[str]]] = {}

    async def __call__(self, ref: str) -> list[str]:
        hit = self._cache.get(ref)
        if hit and hit[0] > time.monotonic():
            return hit[1]
        try:
            value = self.ref.format(ref=ref)
            r = await self.client.get(f"{self.base}/lookup", params={"ref": f"{self.scheme}={value}"})
            r.raise_for_status()
            ids = [str(i) for i in r.json().get("entities", [])]
        except Exception as e:  # Lattice being down must not stop messages: send them without ids
            log.warning("lattice lookup failed for %s: %s", ref, e)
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
            ref=str(spec.get("ref", "{ref}")),
        )
    raise ValueError("entities: give either 'map' or 'lattice' with 'namespace' and 'scheme'")
