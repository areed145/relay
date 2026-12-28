"""MCP server, so agents can read and publish on Relay with the same operations as the HTTP API.

    relay mcp                                   # stdio, for Claude Code / Claude Desktop
    relay mcp --transport http --port 8097      # streamable HTTP

Claude Code: ``claude mcp add relay -- relay mcp -c /etc/relay/relay.yaml``
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .service import RelayService

INSTRUCTIONS = """Relay is the messaging layer: every message is an envelope (id, source service@site, kind, schema,
time, Lattice entity ids, correlation, data) on a subject <domain>.<site>.<kind>.<event>.
Typical flow: info -> list_kinds / get_kind to learn what exists -> recent_messages with a subject pattern
(* is one token, > the rest, e.g. 'sigint.*.alert.>') -> publish only kinds that are registered, with data that
fits the schema (check with validate first). Relay carries messages; it does not decide what they mean."""


def build_server(service: RelayService) -> Any:
    from fastmcp import FastMCP

    mcp = FastMCP(name="relay", instructions=INSTRUCTIONS)
    svc = service

    async def _ready() -> None:
        if not svc.relay.connected:
            await svc.relay.connect()

    @mcp.tool
    async def info() -> dict[str, Any]:
        """This node: deployment, site, role (hub, leaf or standalone), sites, domains and connection state."""
        await _ready()
        return svc.info()

    @mcp.tool
    def list_kinds() -> list[dict[str, Any]]:
        """Every registered message kind with its description and latest schema version."""
        return [{k: v for k, v in kd.items() if k != "versions"} for kd in svc.kinds()]

    @mcp.tool
    def get_kind(kind: str) -> dict[str, Any]:
        """One kind's JSON Schemas, by version. kind is '<domain>.<kind>.<event>', e.g. 'sigint.alert.opened'."""
        k = svc.kind(kind)
        if k is None:
            raise ValueError(f"kind {kind!r} is not registered")
        return k

    @mcp.tool
    def get_schema(kind: str, version: int | None = None) -> dict[str, Any]:
        """One version of a kind's JSON Schema (default the latest), with $id relay:<kind>/v<n>."""
        s = svc.schema(kind, version)
        if s is None:
            raise ValueError(f"kind {kind!r} has no schema version {version or 'at all'}")
        return s

    @mcp.tool
    async def get_state(entity: str, site: str | None = None) -> list[dict[str, Any]]:
        """What an entity is now: its live components (value, quality, source, age) and any stale ones.
        entity is a Lattice id or the source's own name for it, e.g. 'sensor.freezer_temperature'."""
        await _ready()
        return await svc.entity_state(entity, site)

    @mcp.tool
    async def list_projects() -> list[dict[str, Any]]:
        """The projects whose sites this Relay hears: the namespace in Lattice (name), its sites, whether it is an exercise (not
        real), and how many of its sites and sources aren't heard or are nearly out of room (open)."""
        await _ready()
        return await svc.projects()

    @mcp.tool
    async def sources(site: str | None = None, project: str | None = None) -> list[dict[str, Any]]:
        """Each source's liveness (online or offline, since when), optionally only of one project from list_projects. Values
        from an offline source are uncertain."""
        await _ready()
        return await svc.sources(site, project)

    @mcp.tool
    async def sites(project: str | None = None) -> list[dict[str, Any]]:
        """Each site's liveness as this hub hears it: online, quiet (heartbeats stopped, so there is no news from it,
        not good news) or unknown (never heard)."""
        await _ready()
        return await svc.sites(project)

    @mcp.tool
    def pieces() -> list[dict[str, Any]]:
        """Each piece of Ops OS that is watched: up, stopped or unknown, since when, what is wrong, whether anyone is told
        when it stops (on) and who. As last kept by the running Relay. Only a person can change a watch, in Conn."""
        return svc.piece_rows()

    @mcp.tool
    async def modes() -> list[dict[str, Any]]:
        """Each site's operating mode (such as home or away), since when, and the names it chooses from. mode is null when
        its source no longer has it; a site that isn't listed has none configured, or it hasn't been heard. A row with
        an entity is about that one thing, such as a well in workover, and not about its site."""
        await _ready()
        return await svc.site_modes() + await svc.thing_modes()

    @mcp.tool
    def validate(kind: str, data: Any, schema: int | None = None) -> dict[str, Any]:
        """Check a payload against a kind's schema without publishing it."""
        return svc.validate(kind, data, schema)

    @mcp.tool
    async def publish(
        kind: str,
        data: Any,
        entities: list[str] | None = None,
        correlation: str | None = None,
        service: str = "agent",
        causation: str | None = None,
    ) -> dict[str, Any]:
        """Publish one message at this node's site. The payload must fit the kind's latest schema."""
        await _ready()
        env = await svc.publish(
            kind, data, service=service, entities=entities or [], correlation=correlation, causation=causation
        )
        return {"id": env.id, "subject": str(env.subject)}

    @mcp.tool
    async def recent_messages(
        subject: str = ">", limit: int = 20, since: str | None = None, project: str | None = None
    ) -> list[dict[str, Any]]:
        """Stored messages matching a subject pattern, newest last. since is an ISO 8601 time, and project keeps only what is
        about one of list_projects."""
        await _ready()
        start = datetime.fromisoformat(since) if since else None
        return await svc.messages(subject, since=start, limit=max(1, min(limit, 500)), project=project)

    @mcp.tool
    def reachable(people: list[str] | None = None) -> list[dict[str, Any]]:
        """Whether each person has a working way to be paged: confirmed, untested, failing or none, and what is wrong.
        Only a person can change how they are reached, in Conn."""
        return svc.reach().people(people)

    @mcp.tool
    async def streams() -> list[dict[str, Any]]:
        """JetStream streams on this node: message counts, and how far behind each source site is."""
        await _ready()
        return await svc.streams()

    @mcp.tool
    async def consumers() -> list[dict[str, Any]]:
        """Durable consumers and how many messages each has yet to handle (lag)."""
        await _ready()
        return await svc.consumers()

    @mcp.tool
    async def dead_letters(limit: int = 20) -> list[dict[str, Any]]:
        """Messages a consumer or the guard could not handle, with the reason."""
        await _ready()
        return await svc.dead_letters(limit)

    return mcp
