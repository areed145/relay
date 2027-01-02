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
    RELAY_RELAY      captures relay.<hub>.site.quiet and .back, .space.low and .ok, the hub's word on its sites,
                     relay.<hub>.piece.stopped and .back, relay.<hub>.mode.changed and
                     relay.<hub>.entity_mode.changed

A leaf can keep chosen messages from the hub too (``topology.from_hub``), such as the triage decisions that a detector
at the site learns from. It gets the domain's stream under the same name as at the hub, holding its own messages and
the chosen ones from every other site, so a consumer reads the same stream wherever it runs::

    RELAY_<DOMAIN>   at a leaf: sources its own SITE_<SITE>, and the hub's RELAY_<DOMAIN> filtered to the other sites

After an outage a site's stored readings can be more than its link carries in minutes, and NATS puts nothing on a link ahead of
what is already waiting for it. So the domains in ``topology.readings`` are copied on subjects of their own, which a site can
give a link of their own.

Site streams list their domains rather than capturing ``*.<site>.*.*``, which would overlap JetStream's own
``$JS.<domain>.API.*`` subjects. Every node of a deployment shares the same ``topology.domains``.

Live pub/sub crosses the leaf link on interest, so a subscriber at the hub sees a leaf's messages as they happen; the
sourced streams are what make them durable and replayable.
"""

from __future__ import annotations

import time
from contextlib import suppress
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from nats.js import JetStreamContext
from nats.js import api as js_api
from nats.js.errors import NotFoundError

from .subjects import DLQ_PREFIX, STORED_SYSTEM_KINDS, Kind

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

    return {"max_age": parse_duration(r.max_age).total_seconds(), "max_bytes": r.max_bytes,
            "max_msgs_per_subject": r.max_msgs_per_subject, "num_replicas": r.replicas,
            "storage": js_api.StorageType.FILE, "duplicate_window": DUPLICATE_WINDOW}


def _source(name: str, site: str, local_site: str, filt: str | None, *, readings: bool = False) -> js_api.StreamSource:
    """Another site's copies come in on subjects that are only for that site, so its link needs no more than those.
    Its readings have their own among them, so a site can send those on a second link (``deploy/nats/leaf.twolinks.conf``)."""
    domain = js_domain(site)
    deliver = f"$JS.S.{domain}.readings" if readings else f"$JS.S.{domain}"
    external = None if site == local_site else js_api.ExternalStream(api=f"$JS.{domain}.API", deliver=deliver)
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
            description=f"Relay: dead letters from consumers at {site}", **_limits(t.dead_letters or t.site_buffer))),  # type: ignore[arg-type]
    ]
    if t.role is Role.LEAF:
        for domain in sorted({p.split(".")[0] for p in t.from_hub}):
            assert t.hub_site is not None  # checked by Config
            chosen = [p.split(".") for p in t.from_hub if p.startswith(f"{domain}.")]
            # One filter per other site: this site's own messages come from its own stream, link or no link.
            down = [_source(domain_stream(domain), t.hub_site, site, ".".join([domain, s, noun, event]))
                    for _, _, noun, event in chosen for s in t.sites if s != site]
            out.append(Planned(domain_stream(domain), js_api.StreamConfig(
                name=domain_stream(domain), description=f"Relay: {domain} messages from {site}, and chosen ones from the hub",
                sources=[_source(site_stream(site), site, site, f"{domain}.>"), *down],
                **_limits(t.retention(domain)))))  # type: ignore[arg-type]
        return out
    out.append(Planned(domain_stream("relay"), js_api.StreamConfig(
        name=domain_stream("relay"), subjects=sorted(str(Kind.parse(k).subject(site)) for k in STORED_SYSTEM_KINDS),
        description="Relay: sites going quiet or running out of room, pieces stopping, changes of mode", **_limits(t.defaults))))  # type: ignore[arg-type]
    for domain in sorted(t.domains):
        out.append(Planned(domain_stream(domain), js_api.StreamConfig(
            name=domain_stream(domain), description=f"Relay: every {domain} message from every site",
            sources=[_source(site_stream(s), s, site, f"{domain}.>", readings=domain in t.readings) for s in t.sites],
            **_limits(t.retention(domain)))))  # type: ignore[arg-type]
    out.append(Planned(dlq_stream(), js_api.StreamConfig(
        name=dlq_stream(), description="Relay: dead letters from every site",
        sources=[_source(dlq_stream(s), s, site, None) for s in t.sites],
        **_limits(t.dead_letters or t.defaults))))  # type: ignore[arg-type]
    return out


def _ahead() -> int:
    """Where a new stream's numbers start: the time in milliseconds. The hub goes on from the last number it copied from a site,
    so a new machine there has to start above what the old one got to, or the hub would skip what it says, without a word. This is
    only for what a node captures itself: NATS doesn't copy every source into a stream that starts high."""
    return int(time.time() * 1000)


async def apply(js: JetStreamContext, cfg: Config, *, dry_run: bool = False) -> list[tuple[str, str]]:
    """Create or update this node's streams. Returns ``(name, "created" | "updated" | "would create" ...)``."""
    done: list[tuple[str, str]] = []
    planned = plan(cfg)
    capped = sum(max(p.config.max_bytes or 0, 0) for p in planned)
    if cfg.space.max_store and capped > cfg.space.max_store:  # NATS sets each limit aside, and would refuse the last ones
        raise ValueError(f"the streams' max_bytes add up to {capped / 1e9:.1f} GB, more than space.max_store "
                         f"({cfg.space.max_store / 1e9:.1f} GB): lower them, or raise it with NATS's max_file_store")
    there: dict[str, js_api.StreamConfig] = {}
    for p in planned:
        with suppress(NotFoundError):
            there[p.name] = (await js.stream_info(p.name)).config

    def turn(p: Planned) -> int:
        """A consumer reads the domain's stream if there is one, and this site's own if not. So the domains' come first: a piece
        that starts while this runs would otherwise stay on the site's own, and never hear another site (#815). Before them comes
        one that gets smaller, since another may need its room."""
        was = there.get(p.name)
        if was and (was.max_bytes or 0) > (p.config.max_bytes or 0) and set(was.subjects or []) == set(p.config.subjects or []):
            return 0
        return 1 if p.config.sources else 2

    for p in sorted(planned, key=turn):
        exists = p.name in there
        if dry_run:
            done.append((p.name, ("would update: " if exists else "would create: ") + p.describe()))
            continue
        if exists:
            await js.update_stream(p.config)
            done.append((p.name, "updated"))
        else:
            await js.add_stream(replace(p.config, first_seq=_ahead()) if p.config.subjects else p.config)
            done.append((p.name, "created"))
    return done
