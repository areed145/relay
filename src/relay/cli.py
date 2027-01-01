"""``relay``: open the terminal console, run a node, manage its streams and kinds, and publish, tail or replay messages."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from nats.errors import Error as NatsError
from rich.console import Console
from rich.table import Table
from rich.text import Text
from rich_argparse import RichHelpFormatter

from . import __version__
from .client import Relay, RelayError, holds_links, shown
from .config import Config, ConfigError, Role, load_config, parse_duration
from .envelope import Envelope
from .registry import Registry, ValidationFailed
from .store import open_store
from .topology import apply, plan

out = Console()
err = Console(stderr=True)


def _registry(cfg: Config) -> Registry:
    reg = Registry(open_store(cfg.store), cfg.registry.mode)
    if cfg.registry.paths:
        reg.load_files(cfg.registry.paths)
    return reg


def _since(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return datetime.now(UTC) - parse_duration(text)
    except ValueError:
        return datetime.fromisoformat(text)


def _line(env: Envelope) -> str:
    ents = f" [cyan]{' '.join(env.entities)}[/]" if env.entities else ""
    data = json.dumps(env.data, default=str)
    return f"[dim]{env.time.astimezone().strftime('%H:%M:%S')}[/] [bold]{env.subject}[/] [dim]{env.source}[/]{ents} {data[:200]}"


# -- commands ------------------------------------------------------------------------------------------------
def cmd_console(cfg: Config, a: argparse.Namespace) -> int:
    try:
        from .console import Node
        from .tui import MOVED, TABS, RelayConsole
    except ImportError as e:
        err.print(f"[red]the console needs the tui extra:[/] pip install 'relay-bus\\[tui]' ({e})")
        return 1
    if a.tab not in (*TABS, *MOVED):
        err.print(f"[red]no tab {a.tab!r}[/]: one of {', '.join(TABS)}", highlight=False)
        return 2
    url = a.url or os.environ.get("RELAY_URL") or f"http://127.0.0.1:{cfg.http.port}"
    app = RelayConsole(Node(url, cfg.http.token), tab=a.tab, splash=not a.no_splash and "NO_COLOR" not in os.environ)
    app.run()
    return app.return_code or 0


def cmd_serve(cfg: Config, a: argparse.Namespace) -> int:
    import uvicorn

    from .app import Runtime, create_app

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    rt = Runtime(cfg)
    if a.no_bridges:
        cfg.bridges = []
    cfg.http.host, cfg.http.port = a.host or cfg.http.host, a.port or cfg.http.port  # the served console reads them
    app = create_app(cfg, rt)
    uvicorn.run(app, host=cfg.http.host, port=cfg.http.port, log_level="info")
    return 0


async def cmd_streams(cfg: Config, a: argparse.Namespace) -> int:
    if not a.apply:
        for p in plan(cfg):
            out.print(f"  {p.describe()}", soft_wrap=True, highlight=False, markup=False)
        if not a.status:
            return 0
    async with Relay.from_config(cfg) as relay:
        if a.apply or a.dry_run:
            for name, what in await apply(relay.js, cfg, dry_run=a.dry_run):
                out.print(f"  [bold]{name}[/] {what}")
        from .service import RelayService

        svc = RelayService(cfg, Registry())
        svc.relay = relay
        t = Table("stream", "messages", "bytes", "sources", box=None, header_style="dim")
        for s in await svc.streams():
            srcs = ", ".join(f"{x['name']} lag {x['lag']}" for x in s.get("sources", []))
            t.add_row(s["name"], str(s.get("messages", "missing")), str(s.get("bytes", "")), srcs)
        out.print(t)
    return 0


def cmd_kinds(cfg: Config, a: argparse.Namespace) -> int:
    if a.push:
        from .registry import push_kinds

        if not a.load:
            err.print("[red]--push needs --load with the kind files to push[/]")
            return 1
        for k in push_kinds(a.push, a.load, token=os.environ.get("RELAY_TOKEN")):
            out.print(f"  pushed {k}")
        return 0
    reg = _registry(cfg)
    if a.load:
        for k in reg.load_files(a.load):
            out.print(f"  loaded {k}")
        return 0
    if a.kind:
        kd = reg.get(a.kind)
        if kd is None:
            err.print(f"[red]kind {a.kind!r} is not registered[/]")
            return 1
        out.print_json(json.dumps(kd.as_dict()))
        return 0
    t = Table("kind", "latest", "description", box=None, header_style="dim")
    for kd in reg.kinds():
        t.add_row(kd.kind, f"v{kd.latest}", kd.description)
    out.print(t)
    return 0


async def cmd_pub(cfg: Config, a: argparse.Namespace) -> int:
    data: Any = json.loads(a.data) if a.data else None
    async with Relay.from_config(cfg, _registry(cfg), service=a.service) as relay:
        try:
            env = await relay.publish(
                a.kind, data, entities=a.entity or [], correlation=a.correlation, causation=a.causation, durable=not a.live
            )
        except ValidationFailed as e:
            err.print(f"[red]rejected:[/] {e}")
            return 2
        out.print(f"published {env.id} on {env.subject}")
    return 0


async def cmd_sub(cfg: Config, a: argparse.Namespace) -> int:
    async with Relay.from_config(cfg, service=a.service) as relay:

        async def show(env: Envelope) -> None:
            out.print(_line(env), markup=True, highlight=False, soft_wrap=True)

        if a.durable:
            await relay.consume(a.pattern, a.durable, show, deliver="all" if a.all else "new")
        else:
            await relay.subscribe(a.pattern, show)
        err.print(f"[dim]listening on {a.pattern} (ctrl-c to stop)[/]")
        await asyncio.Event().wait()
    return 0


async def cmd_replay(cfg: Config, a: argparse.Namespace) -> int:
    async with Relay.from_config(cfg, service="cli") as relay:
        envs = await relay.replay(a.pattern, since=_since(a.since), limit=a.limit, last=a.since is None)
        for env in envs:
            if a.json:
                print(env.encode().decode())
            else:
                out.print(_line(env), highlight=False, soft_wrap=True)
    return 0


async def cmd_state(cfg: Config, a: argparse.Namespace) -> int:
    from .state import StateView

    async with Relay.from_config(cfg, service="cli") as relay:
        view = StateView(relay)
        rows = await (view.entity(a.entity, a.at_site) if a.entity else view.entities(a.at_site))
    if a.json:
        print(json.dumps(rows, indent=2, default=str))
        return 0
    if not rows:
        err.print(f"[yellow]no state for {a.entity or 'any entity'}[/]")
        return 1
    colors = {"good": "green", "uncertain": "yellow", "bad": "red"}
    t = Table("site", "entity", "component", "value", "quality", "age", "source", box=None, header_style="dim")
    for e in rows:
        name = e["entity"] + (f" ({', '.join(e['refs'])})" if e["refs"] and e["refs"] != [e["entity"]] else "")
        for comp, v in e["components"].items():
            q = v["quality"]
            t.add_row(e["site"], name, comp, str(v["value"]), f"[{colors[q]}]{q}[/]", f"{v['age_s']:.0f}s", v["source"])
        for comp, v in e["stale"].items():
            t.add_row(e["site"], name, comp, str(v["value"]), "[red]stale[/]", f"{v['age_s']:.0f}s", v["source"])
    out.print(t)
    return 0


async def cmd_sources(cfg: Config, a: argparse.Namespace) -> int:
    from .state import StateView

    async with Relay.from_config(cfg, service="cli") as relay:
        rows = await StateView(relay).sources(a.at_site)
    t = Table("site", "source", "status", "since", "last heartbeat", "reason", box=None, header_style="dim")
    for r in rows:
        color = "green" if r["status"] == "online" else "red"
        t.add_row(r["site"], r["source"], f"[{color}]{r['status']}[/]", r["since"], r["last_seen"], r["reason"] or "")
    out.print(t)
    return 0


async def cmd_sites(cfg: Config, a: argparse.Namespace) -> int:
    async with Relay.from_config(cfg, service="cli") as relay:
        rows = await relay.sites()
    if a.json:
        print(json.dumps(rows, indent=2))
        return 0
    if not rows:
        err.print("[yellow]no site liveness here: only a hub running `relay serve` keeps it[/]")
        return 1
    colors = {"online": "green", "quiet": "red", "unknown": "yellow"}
    t = Table("site", "status", "since", "last heartbeat", "reason", box=None, header_style="dim")
    for r in rows:
        t.add_row(r["site"], f"[{colors[r['status']]}]{r['status']}[/]", r["since"], r["last_seen"] or "", r["reason"] or "")
    out.print(t)
    return 0


def cmd_pieces(cfg: Config, a: argparse.Namespace) -> int:
    from .service import RelayService

    rows = RelayService(cfg).piece_rows()
    if a.json:
        print(json.dumps(rows, indent=2))
        return 0
    if not rows:
        err.print("[yellow]no pieces are watched here: name them under `pieces.watch` in the config[/]")
        return 1
    colors = {"up": "green", "stopped": "red", "unknown": "yellow"}
    t = Table("watched by", "piece", "status", "since", "problem", "who is told", box=None, header_style="dim")
    for r in rows:
        told = "nobody: it is off" if not r["on"] else ", ".join(r["to"]) if r["to"] else "Dispatch"
        t.add_row(
            r["site"], r["piece"], f"[{colors.get(r['status'], 'yellow')}]{r['status']}[/]", r["since"], r["problem"] or "", told
        )
    out.print(t)
    return 0


async def cmd_modes(cfg: Config, a: argparse.Namespace) -> int:
    from .modes import ModeKeeper

    async with Relay.from_config(cfg, service="cli") as relay:
        keeper = ModeKeeper(relay, cfg)
        rows = await keeper.all() + await keeper.things()
    if a.json:
        print(json.dumps(rows, indent=2))
        return 0
    if not rows:
        err.print("[yellow]no modes here: `modes` in the hub's config names the readings that are one, each shown once heard[/]")
        return 1
    t = Table("site", "thing", "mode", "since", "one of", box=None, header_style="dim")
    for r in rows:
        t.add_row(r["site"], r.get("entity", ""), r["mode"] or "[yellow]unknown[/]", r["since"], ", ".join(r["modes"]))
    out.print(t)
    return 0


def cmd_reach(cfg: Config, a: argparse.Namespace) -> int:
    from .service import RelayService

    try:
        rows = RelayService(cfg).reach().people(a.person or None)
    except LookupError as e:
        err.print(f"[yellow]{e}[/]")
        return 1
    if a.json:
        print(json.dumps(rows, indent=2))
        return 0
    colors = {"confirmed": "green", "untested": "yellow"}
    t = Table("person", "reached", "by", "set by", "what is wrong", box=None, header_style="dim")
    for r in rows:
        color = colors.get(r["reached"], "red")
        t.add_row(r["person"], f"[{color}]{r['reached']}[/]", ", ".join(r["channels"]), r["set_by"], r["problem"] or "")
    out.print(t)
    return 0


async def cmd_bridge(cfg: Config, a: argparse.Namespace) -> int:
    from .bridges import build

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    match = [b for b in cfg.bridges if b.name == a.name]
    if not match:
        err.print(f"[red]no bridge named {a.name!r}[/] (configured: {', '.join(b.name for b in cfg.bridges)})")
        return 1
    registry = _registry(cfg)
    async with Relay.from_config(cfg, registry, service=match[0].name) as relay:
        bridge = build(relay, match[0])
        bridge.store = registry.store
        await bridge.run()
    return 0


def cmd_mcp(cfg: Config, a: argparse.Namespace) -> int:
    from .mcp_server import build_server
    from .service import RelayService

    server = build_server(RelayService(cfg))
    if a.transport == "stdio":
        server.run()
    else:
        server.run(transport="http", host=a.host, port=a.port)
    return 0


async def cmd_demo(cfg: Config, a: argparse.Namespace) -> int:
    import math
    import random

    async with Relay.from_config(cfg, _registry(cfg), service="demo") as relay:
        n = 0
        while a.count == 0 or n < a.count:
            value = round(20 + 3 * math.sin(n / 10) + random.gauss(0, 0.3), 2)
            env = await relay.publish("demo.reading.taken", {"sensor": "demo-1", "value": value, "unit": "C"})
            out.print(_line(env), highlight=False)
            n += 1
            await asyncio.sleep(a.every)
    return 0


async def cmd_check(cfg: Config, a: argparse.Namespace) -> int:
    reg = _registry(cfg)
    out.print(
        f"[bold]{cfg.deployment}[/] site [bold]{cfg.site}[/] ({cfg.topology.role.value}), "
        f"{len(reg.kinds())} kinds, domains {', '.join(sorted(cfg.topology.domains)) or 'none'}"
    )
    try:
        async with await Relay.from_config(cfg, reg).connect(wait=3) as relay:
            acct = await relay.js.account_info()
            out.print(
                f"[green]connected[/] to {shown([relay.nc.connected_url.netloc])[0] if relay.nc.connected_url else '?'}; "
                f"JetStream domain {acct.domain or '(none)'}, {acct.streams} streams"
            )
            v = relay.nc.connected_server_version
            version = f"{v.major}.{v.minor}.{v.patch}"
            if cfg.topology.role is Role.HUB and not holds_links(version):
                out.print(f"[yellow]NATS {version} doesn't hold a site's link to its limits:[/] 2.14.10 and 2.15.3 do")
    except RelayError:  # it says which address, or why it can't
        raise
    except Exception as e:
        err.print(f"[red]cannot reach NATS at {', '.join(shown(cfg.nats.servers))}:[/] {e}")
        return 1
    return 0


# -- parser --------------------------------------------------------------------------------------------------
def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="relay",
        formatter_class=RichHelpFormatter,
        description="Relay: how the pieces reach each other, with events on NATS and requests over HTTP. "
        "With no command, opens the terminal console on a running node.",
    )
    p.add_argument("-c", "--config", help="config file (default $RELAY_CONFIG)")
    p.add_argument("--site", help="override the config's site")
    p.add_argument("--version", action="version", version=f"relay {__version__}")
    c = p.add_argument_group("console (the default)")
    c.add_argument("--url", help="the node to open (default $RELAY_URL, else this machine's)")
    c.add_argument("--tab", default="home", help="the tab to open on, such as messages or delivery")
    c.add_argument("--no-splash", action="store_true", help="skip the banner")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser(
        "serve", help="run this node: streams, guard, bridges, HTTP API and console", formatter_class=RichHelpFormatter
    )
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    s.add_argument("--no-bridges", action="store_true")

    s = sub.add_parser(
        "streams", help="show this node's streams; --apply creates or updates them", formatter_class=RichHelpFormatter
    )
    s.add_argument("--apply", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--status", action="store_true", help="also show live counts and source lag")

    s = sub.add_parser("kinds", help="list registered kinds, show one, or load files", formatter_class=RichHelpFormatter)
    s.add_argument("kind", nargs="?")
    s.add_argument("--load", nargs="+", metavar="PATH")
    s.add_argument("--push", metavar="URL", help="with --load, register the files with the Relay at URL over HTTP")

    s = sub.add_parser("state", help="what an entity is now: its components, quality and age", formatter_class=RichHelpFormatter)
    s.add_argument("entity", nargs="?", help="Lattice id or the source's name for it (default: every entity)")
    s.add_argument("--at", dest="at_site", metavar="SITE", help="only this site")
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("sources", help="which sources are online", formatter_class=RichHelpFormatter)
    s.add_argument("--at", dest="at_site", metavar="SITE", help="only this site")

    s = sub.add_parser("sites", help="which sites the hub is hearing from", formatter_class=RichHelpFormatter)
    s.add_argument("--json", action="store_true")

    s = sub.add_parser(
        "pieces", help="which pieces of Ops OS are up, and who is told when one stops", formatter_class=RichHelpFormatter
    )
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("modes", help="the operating mode of each site, and of things at it", formatter_class=RichHelpFormatter)
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("pub", help="publish one message", formatter_class=RichHelpFormatter)
    s.add_argument("kind")
    s.add_argument("data", nargs="?", help="JSON payload")
    s.add_argument("--entity", action="append")
    s.add_argument("--correlation")
    s.add_argument("--causation", help="the id of the message that caused this one")
    s.add_argument("--service", default="cli")
    s.add_argument("--live", action="store_true", help="fire and forget, not stored")

    s = sub.add_parser("sub", help="tail messages live, or through a durable consumer", formatter_class=RichHelpFormatter)
    s.add_argument("pattern", nargs="?", default=">")
    s.add_argument("--durable", help="consumer name: resumes where it left off")
    s.add_argument("--all", action="store_true", help="with --durable, start from the beginning")
    s.add_argument("--service", default="cli")

    s = sub.add_parser("replay", help="read stored messages", formatter_class=RichHelpFormatter)
    s.add_argument("pattern")
    s.add_argument("--since", help="15m, 2h, 7d or an ISO time (default: the newest --limit)")
    s.add_argument("--limit", type=int, default=50)
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("reach", help="whether each person has a working way to be reached", formatter_class=RichHelpFormatter)
    s.add_argument("person", nargs="*", help="default: everyone Relay has a way for")
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("bridge", help="run one configured bridge on its own", formatter_class=RichHelpFormatter)
    s.add_argument("name")

    s = sub.add_parser("mcp", help="MCP server for agents", formatter_class=RichHelpFormatter)
    s.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8097)

    s = sub.add_parser("demo", help="publish demo readings", formatter_class=RichHelpFormatter)
    s.add_argument("--every", type=float, default=1.0)
    s.add_argument("--count", type=int, default=0)

    sub.add_parser("check", help="check the config and the connection to NATS", formatter_class=RichHelpFormatter)
    return p


COMMANDS = {
    None: cmd_console,
    "serve": cmd_serve,
    "streams": cmd_streams,
    "kinds": cmd_kinds,
    "pub": cmd_pub,
    "sub": cmd_sub,
    "replay": cmd_replay,
    "state": cmd_state,
    "sources": cmd_sources,
    "sites": cmd_sites,
    "modes": cmd_modes,
    "pieces": cmd_pieces,
    "reach": cmd_reach,
    "bridge": cmd_bridge,
    "mcp": cmd_mcp,
    "demo": cmd_demo,
    "check": cmd_check,
}


def main(argv: Sequence[str] | None = None) -> int:
    a = parser().parse_args(argv)
    try:
        cfg = load_config(a.config, site=a.site)
    except ConfigError as e:
        err.print(Text(str(e), style="red"))
        return 1
    fn: Any = COMMANDS[a.cmd]
    try:
        if asyncio.iscoroutinefunction(fn):
            return int(asyncio.run(fn(cfg, a)))
        return int(fn(cfg, a))
    except KeyboardInterrupt:
        return 130
    except (RelayError, ValueError, NatsError) as e:
        err.print(f"[red]{e}[/]", markup=True, highlight=False)
        return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
