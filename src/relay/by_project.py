"""Lists of one project at a time (areed145/relay#554). A project is a namespace in Lattice and the sites whose things are in it.

A site's own Relay says in its heartbeat which project the site is part of (``namespace`` in its config), and the hub keeps it
with the site's liveness. A message is part of the project of the site it is about: the one its payload names, since a piece at
the hub works for several, or else the one it came from. A site that doesn't say is part of the node's own project, so that
nothing is ever in none.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from .config import Role
from .envelope import utcnow
from .state import SiteStatus
from .subjects import check_pattern

if TYPE_CHECKING:
    from datetime import datetime

    from .envelope import Envelope
    from .service import RelayService

OWN = "home"  # as namespace, on a node whose config doesn't say one
MOST = 2000  # messages read in each domain to find a project's: NATS can't pick them by what the payload says


class ByProject:
    """One project's rows of each list. Make one with :meth:`read` for each request: it holds the sites as they are then."""

    def __init__(self, svc: RelayService, heard: dict[str, SiteStatus]) -> None:
        self.svc = svc
        self.own = svc.cfg.namespace or OWN
        self.heard = {s: st for s, st in heard.items() if s != svc.cfg.site}  # what this node is, its own config says
        self.names = {self.own, *(st.namespace for st in self.heard.values() if st.namespace)}

    @classmethod
    async def read(cls, svc: RelayService) -> ByProject:
        """The running hub keeps them itself, so that this answers while NATS is away. Another process reads what it stored."""
        if svc.cfg.topology.role is not Role.HUB:
            return cls(svc, {})  # it hears nobody else
        return cls(svc, svc.site_keeper.sites or await svc.state.site_statuses())

    def of_site(self, site: str) -> str:
        st = self.heard.get(site)
        return (st.namespace if st else None) or self.own

    def of_message(self, env: Envelope) -> str:
        came = self.of_site(env.source.site)
        if came != self.own:
            return came  # that site's Relay speaks for nobody else
        about = env.data if isinstance(env.data, dict) else {}
        if about.get("namespace") in self.names:
            return str(about["namespace"])
        site = about.get("site")
        return self.of_site(site) if isinstance(site, str) and site in self.heard else came

    # -- lists -----------------------------------------------------------------------------------------------
    def rows(self, project: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Those at a project's sites: values, sources or sites."""
        return [r for r in rows if self.of_site(r["site"]) == project]

    async def messages(self, project: str, pattern: str, since: datetime | None, limit: int, last: bool) -> list[Envelope]:
        """A project's messages, as many as ``limit`` of its own however busy the others are: each of its sites is read by
        itself. What the hub's pieces say about it is looked for in the ``MOST`` nearest messages of each domain."""
        check_pattern(pattern)
        newest = last and since is None
        hub = self.svc.cfg.site

        async def read(p: str, most: tuple[int, ...]) -> list[Envelope]:
            found: list[Envelope] = []
            for n in most:
                envs = await self.svc.relay.replay(p, since=since, limit=n, last=newest)
                found = [e for e in envs if self.of_message(e) == project]
                if len(found) >= limit or len(envs) < n:
                    break
            return found

        reads = []
        for site in self.svc.cfg.topology.sites:
            mine, at_site = self.of_site(site) == project, narrowed(pattern, site)
            if at_site is None or not (mine or site == hub):
                continue
            most = (limit, MOST) if mine and limit < MOST else (max(limit, MOST),)
            # only the hub says anything in Relay's own domain that is stored
            reads += [read(p, most) for p in self.svc.by_domain(at_site) if site == hub or not p.startswith("relay.")]
        got = sorted((e for some in await asyncio.gather(*reads) for e in some), key=lambda e: e.id)
        return got[-limit:] if last else got[:limit]

    # -- which there are -------------------------------------------------------------------------------------
    async def listed(self) -> list[dict[str, Any]]:
        """Each project with its sites and how much of it isn't heard or runs out of room, this node's own first."""
        now = utcnow()
        sites = [st.view(now) for st in self.heard.values()]
        sources = await self.svc.sources() if self.svc.relay.connected else []  # without NATS nobody knows
        quiet = [s["site"] for s in sites if s["status"] == "quiet"]
        full = [s["site"] for s in sites if s["low_space"]]
        silent = [s["site"] for s in sources if s["status"] == "offline"]
        out = []
        for name in [self.own, *sorted(self.names - {self.own})]:
            there = sorted(s for s in self.svc.cfg.topology.sites if self.of_site(s) == name)
            if not there:
                continue
            out.append(
                {
                    "name": name,
                    "sites": there,
                    "exercise": name != self.own and any(self.heard[s].exercise for s in there),
                    "own": name == self.own,
                    "open": sum(s in there for s in [*quiet, *full, *silent]),
                    "urgent": sum(s in there for s in quiet),
                }
            )
        return out


def narrowed(pattern: str, site: str) -> str | None:
    """``pattern`` for one site's subjects only, or None when it is about another's."""
    parts = pattern.split(".")
    if parts[-1] == ">":
        parts[-1:] = ["*"] * max(1, 5 - len(parts))
    if len(parts) != 4 or parts[1] not in ("*", site):
        return None
    return ".".join([parts[0], site, *parts[2:]])
