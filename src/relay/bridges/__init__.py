"""Bridges: plug-ins that translate one protocol into envelopes (and, where that protocol allows, back).

A bridge is a class with a ``type`` name, built from its ``bridges:`` entry in the config and run by ``relay serve``
or ``relay bridge <name>``. Bridges are found through the ``relay.bridges`` entry point group, so a deployment adds
one by installing a package; nothing in Relay's core changes::

    [project.entry-points."relay.bridges"]
    opcua = "my_bridges.opcua:OpcUaBridge"

A bridge only translates. It never decides what a message means; that stays with producers and consumers.
Anything that writes back to equipment belongs to the control piece (Helm), not to a bridge.
"""

from __future__ import annotations

import abc
import logging
from collections.abc import Awaitable, Callable
from importlib.metadata import entry_points
from typing import Any, ClassVar

from ..client import Relay
from ..config import BridgeConfig
from ..entities import resolver_from

log = logging.getLogger("relay.bridges")

EntityResolver = Callable[[str], Awaitable[list[str]]]


class Bridge(abc.ABC):
    """Base class for a bridge. Subclasses set ``type`` and implement ``run``."""

    type: ClassVar[str]

    def __init__(self, relay: Relay, config: BridgeConfig, resolve: EntityResolver | None = None) -> None:
        self.relay = relay
        self.config = config
        self.options: dict[str, Any] = config.options
        self.resolve: EntityResolver = resolve or resolver_from(self.options.get("entities"))
        self.log = logging.getLogger(f"relay.bridge.{config.name}")

    @property
    def name(self) -> str:
        return self.config.name

    @abc.abstractmethod
    async def run(self) -> None:
        """Run until cancelled. Reconnect on your own; raise only for configuration errors."""

    def describe(self) -> dict[str, Any]:
        return {"name": self.name, "type": self.type}


def available() -> dict[str, type[Bridge]]:
    """Every installed bridge type, by name."""
    found: dict[str, type[Bridge]] = {}
    for ep in entry_points(group="relay.bridges"):
        try:
            cls = ep.load()
        except Exception as e:  # a broken plug-in shouldn't take the others down
            log.warning("bridge plug-in %s failed to load: %s", ep.name, e)
            continue
        found[ep.name] = cls
    if not found:  # running from a source tree without installed metadata
        from .homeassistant import HomeAssistantBridge
        from .mqtt import MqttBridge
        from .webhook import WebhookBridge

        found = {"webhook": WebhookBridge, "mqtt": MqttBridge, "homeassistant": HomeAssistantBridge}
    return found


def build(relay: Relay, config: BridgeConfig, resolve: EntityResolver | None = None) -> Bridge:
    types = available()
    if config.type not in types:
        raise ValueError(f"bridge {config.name!r}: unknown type {config.type!r} (installed: {sorted(types)})")
    return types[config.type](relay, config, resolve)
