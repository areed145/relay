"""Sites and streams: what JetStream holds at each node, and how a hub gathers every site's messages.

Every node keeps its own site's messages in a local stream, so a house or a field site keeps working when its link
drops::

    SITE_<SITE>      captures <domain>.<site>.*.*, for every configured domain (every node, its own site only)
    DLQ_<SITE>       captures relay.dlq.<site>.>           (every node)

A hub (or a standalone node) also keeps one stream per domain, *sourced* from every site's local stream. A leaf's
stream is reached through its JetStream domain (``$JS.<site>.API``), so when a link comes back the hub catches up
from where it stopped, in order and without duplicates::

    RELAY_<DOMAIN>   sources SITE_<site> filtered to <domain>.>, for every site
    RELAY_DLQ        sources DLQ_<site>, for every site

Site streams list their domains rather than capturing ``*.<site>.*.*``, which would overlap JetStream's own
``$JS.<domain>.API.*`` subjects. Every node of a deployment shares the same ``topology.domains``.

Live pub/sub crosses the leaf link on interest, so a subscriber at the hub sees a leaf's messages as they happen; the
sourced streams are what make them durable and replayable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from nats.js import JetStreamContext
from nats.js import api as js_api
from nats.js.errors import NotFoundError

from .subjects import DLQ_PREFIX

if TYPE_CHECKING:
    from .config import Config, Retention

DUPLICATE_WINDOW = 120.0  # seconds; a re-sent envelope id inside this window is stored once


def site_stream(site: str) -> str:
    return f"SITE_{site.upper().replace('-', '_')}"


def domain_stream(domain: str) -> str:
    return f"RELAY_{domain.upper().replace('-', '_')}"


def dlq_stream(site: str | None = None) -> str:
    return f"DLQ_{site.upper().replace('-', '_')}" if site else "RELAY_DLQ"


def dlq_subject(site: str, subject: str) -> str:
    return f"{DLQ_PREFIX}.{site}.{subject}"


def js_domain(site: str) -> str:
    """The JetStream domain a site's NATS server runs in (``jetstream { domain: ... }``)."""
    return site


@dataclass(frozen=True, slots=True)
class Planned:
    name: str
    config: js_api.StreamConfig

    def describe(self) -> str:
        c = self.config
        if c.subjects:
            return f"{self.name}: captures {', '.join(c.subjects)}"
        srcs = ", ".join(f"{s.name}" + (f"[{s.filter_subject}]" if s.filter_subject else "")
                         + (f" via {s.external.api}" if s.external else "") for s in c.sources or [])
        return f"{self.name}: sources {srcs}"


def _limits(r: Retention) -> dict[str, object]:
    from .config import parse_duration

    return {"max_age": parse_duration(r.max_age).total_seconds(), "max_bytes": r.max_bytes, "num_replicas": r.replicas,
            "storage": js_api.StorageType.FILE, "duplicate_window": DUPLICATE_WINDOW}


def _source(name: str, site: str, local_site: str, filt: str | None) -> js_api.StreamSource:
    external = None if site == local_site else js_api.ExternalStream(api=f"$JS.{js_domain(site)}.API")
    return js_api.StreamSource(name=name, filter_subject=filt, external=external)


def plan(cfg: Config) -> list[Planned]:
    """The streams this node should have, from its configuration."""
    from .config import Role

    t, site = cfg.topology, cfg.site
    if not t.domains:
        raise ValueError("topology.domains is empty: list the domains this deployment carries")
    out = [
        Planned(site_stream(site), js_api.StreamConfig(
            name=site_stream(site), subjects=[f"{d}.{site}.*.*" for d in sorted(t.domains)],
            description=f"Relay: every message published at {site}, kept so the site works offline",
            **_limits(t.site_buffer))),  # type: ignore[arg-type]
        Planned(dlq_stream(site), js_api.StreamConfig(
            name=dlq_stream(site), subjects=[f"{DLQ_PREFIX}.{site}.>"],
            description=f"Relay: dead letters from consumers at {site}", **_limits(t.site_buffer))),  # type: ignore[arg-type]
    ]
    if t.role is Role.LEAF:
        return out
    for domain in sorted(t.domains):
        out.append(Planned(domain_stream(domain), js_api.StreamConfig(
            name=domain_stream(domain), description=f"Relay: every {domain} message from every site",
            sources=[_source(site_stream(s), s, site, f"{domain}.>") for s in t.sites],
            **_limits(t.retention(domain)))))  # type: ignore[arg-type]
    out.append(Planned(dlq_stream(), js_api.StreamConfig(
        name=dlq_stream(), description="Relay: dead letters from every site",
        sources=[_source(dlq_stream(s), s, site, None) for s in t.sites], **_limits(t.defaults))))  # type: ignore[arg-type]
    return out


async def apply(js: JetStreamContext, cfg: Config, *, dry_run: bool = False) -> list[tuple[str, str]]:
    """Create or update this node's streams. Returns ``(name, "created" | "updated" | "would create" ...)``."""
    done: list[tuple[str, str]] = []
    for p in plan(cfg):
        try:
            await js.stream_info(p.name)
            exists = True
        except NotFoundError:
            exists = False
        if dry_run:
            done.append((p.name, ("would update: " if exists else "would create: ") + p.describe()))
            continue
        if exists:
            await js.update_stream(p.config)
            done.append((p.name, "updated"))
        else:
            await js.add_stream(p.config)
            done.append((p.name, "created"))
    return done
