"""What the terminal console draws and where it reads from: the banner, the shared colors, the views of each thing,
and the client for a running node's HTTP API.

The console keeps nothing and works nothing out: every view takes the API's JSON as it comes back. Brand colors appear
only in the banner; everything else uses the shared areed145 dark tokens (``docs/conventions.md``), where color means
state.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
from rich import box
from rich.cells import cell_len
from rich.console import Group, RenderableType
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from . import __version__

Row = dict[str, Any]

CANVAS, PANEL, LINE = "#111217", "#181b1f", "#2c2f35"
INK, DIM = "#f3f1ee", "#9fa1ab"
ACCENT, ACCENT_SOFT = "#36e8ff", "#163237"
GOOD, WARN, BAD = "#4ade80", "#fbbf24", "#f87171"
STATE = {"online": GOOD, "good": GOOD, "quiet": BAD, "offline": BAD, "bad": BAD, "stale": BAD, "uncertain": WARN, "unknown": WARN}

# -- the banner: the field switchboard, a riveted jack field with patch cords between lit jacks --
TITLE_RAMP = ["#f0975a", "#eda960", "#eabb67", "#c5cb88", "#7edac3", "#36e8ff"]
MARK_COLORS = {
    "f": "#6b6f78",
    "r": "#b8913a",
    "j": "#c9c2a8",
    "l": "bold #36e8ff",
    "c": "#f0975a",
    "k": "#e9c46a",
    "g": "#3a3d44",
    "p": "#e9c46a",
    "L": "bold #36e8ff",
}
MARK = [
    ("◘═════════════════◘", "rfffffffffffffffffr"),
    ("║ ◎ ◉ ◎ ◎ ◎ ◉ ◎ ◎ ║", "f j l j j j l j j f"),
    ("║ ┆ ╰─╮ ┆ ╭─╯ ┆ ┆ ║", "f g ccc g ccc g g f"),
    ("║ ┆ ╭─┼─┼─╯ ┆ ┆ ┆ ║", "f g kkkkkkk g g g f"),
    ("║ ◎ ◉ ◎ ◉ ◎ ◎ ◎ ◎ ║", "f j l j l j j j j f"),
    ("║ ▪ ▪ ▪ ▪ ▪ ▪ ▪ ● ║", "f p p p p p p p L f"),
    ("◘═════════════════◘", "rfffffffffffffffffr"),
]


def banner(width: int = 100) -> Group:
    """The mark beside the name, or above it where both don't fit."""
    import pyfiglet

    mark = Text("\n").join(
        Text.assemble(*((ch, MARK_COLORS.get(p, "")) for ch, p in zip(line, paint, strict=True))) for line, paint in MARK
    )
    art = [ln.rstrip() for ln in pyfiglet.figlet_format("RELAY", font="ansi_shadow", width=200).splitlines() if ln.strip()]
    title = Text("\n").join(Text(ln, style=f"bold {c}") for ln, c in zip(art, TITLE_RAMP, strict=False))
    says = Text.assemble(("Messages, reliably", f"bold {INK}"), (f"  ·  v{__version__}", DIM))
    words = Text("envelopes · subjects · schemas · replay", style=DIM)
    if width < 70:
        return Group(mark, Text(""), title, Text(""), says, words)
    head = Table.grid(padding=(0, 3))
    head.add_column(vertical="middle")
    head.add_column(vertical="middle")
    head.add_row(mark, title)
    return Group(head, Text(""), says, words)

# Control characters, apart from tab and newline: in a terminal they are commands, and other people's text has none to give.
CONTROL = dict.fromkeys([*range(9), 11, 12, *range(13, 32), *range(127, 160)])


def clean(v: Any) -> Any:
    """What the API answered, with the control characters taken out of its text."""
    if isinstance(v, str):
        return v.translate(CONTROL)
    if isinstance(v, list):
        return [clean(x) for x in v]
    return {clean(k): clean(x) for k, x in v.items()} if isinstance(v, dict) else v


# -- reading a node --
class Unreachable(Exception):
    """The node didn't answer, or refused; the message is for the status line."""


class Node:
    """A running ``relay serve``, over its HTTP API."""

    def __init__(self, url: str, token: str | None = None, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.url = url.rstrip("/")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.http = httpx.AsyncClient(base_url=self.url, headers=headers, timeout=15, transport=transport)

    async def get(self, path: str, **params: Any) -> Any:
        try:
            r = await self.http.get(path, params={k: v for k, v in params.items() if v is not None})
        except httpx.HTTPError as e:
            raise Unreachable(f"no answer from {self.url}: {type(e).__name__}") from e
        self._check(r, r.text)
        return clean(r.json())

    async def tail(self, subject: str) -> AsyncIterator[Row | None]:
        """Live messages, until the connection ends. ``None`` comes first, once the node is listening."""
        try:
            async with self.http.stream("GET", "/api/tail", params={"subject": subject}, timeout=httpx.Timeout(15, read=60)) as r:
                self._check(r, "")
                async for line in r.aiter_lines():
                    if line == ": connected":
                        yield None
                    if line.startswith("data: "):
                        yield clean(json.loads(line[6:]))
        except httpx.HTTPError as e:
            raise Unreachable(f"no answer from {self.url}: {type(e).__name__}") from e

    def _check(self, r: httpx.Response, body: str) -> None:
        if r.status_code == 401:
            raise Unreachable("this node needs its token: set RELAY_TOKEN")
        if r.is_error:
            try:
                detail = clean(json.loads(body)["detail"])
            except (ValueError, KeyError, TypeError):
                detail = clean(body[:200])
            raise Unreachable(f"{r.status_code}: {detail or r.reason_phrase}")

    async def close(self) -> None:
        await self.http.aclose()


# -- small parts --
def width(t: Text) -> int:
    """How wide a text is: its longest line, however many there are."""
    return max((cell_len(line) for line in t.plain.splitlines()), default=0)


def dim(s: object) -> Text:
    return Text(str(s), style=DIM)


def state(word: str) -> Text:
    return Text(word, style=STATE.get(word, DIM))


def number(n: int | None, warn: bool = False) -> Text:
    return Text("" if n is None else f"{n:,}", style=WARN if warn and n else "", justify="right")


def size(n: float | None) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1000
    raise AssertionError


def moment(iso: str | None) -> datetime | None:
    return datetime.fromisoformat(iso).astimezone() if iso else None


def clock(iso: str | None) -> str:
    """The time, with the day when it isn't today."""
    t = moment(iso)
    if t is None:
        return ""
    return t.strftime("%H:%M:%S" if t.date() == datetime.now().astimezone().date() else "%b %d %H:%M")


def span(seconds: float) -> str:
    s = max(0, int(seconds))
    for size_s, unit in ((86400, "d"), (3600, "h"), (60, "min")):
        if s >= size_s * (2 if unit == "d" else 1):
            return f"{s // size_s} {unit}"
    return f"{s} s"


def ago(iso: str | None) -> str:
    t = moment(iso)
    return f"{span((datetime.now(UTC) - t).total_seconds())} ago" if t else "never"


def compact(data: Any) -> str:
    return json.dumps(data, default=str, ensure_ascii=False, separators=(", ", ": "))


def plain(v: RenderableType) -> RenderableType:
    """A string as it is: Rich would read ``[/x]`` in one as markup, and other people's text has brackets."""
    return Text(v) if isinstance(v, str) else v


def grid(*rows: tuple[str, RenderableType]) -> Table:
    t = Table.grid(padding=(0, 2))
    t.add_column(style=DIM, no_wrap=True)
    t.add_column(overflow="fold")
    for k, v in rows:
        t.add_row(k, plain(v))
    return t


def as_json(data: Any) -> Syntax:
    text = data if isinstance(data, str) else json.dumps(data, indent=2, default=str, ensure_ascii=False)
    return Syntax(text, "json", theme="github-dark", background_color=CANVAS, word_wrap=True)


def heading(s: str) -> Text:
    return Text(s, style=f"bold {INK}")


def source(m: Row) -> str:
    s = m.get("source") or {}
    return f"{s.get('service')}@{s.get('site')}"


def gist(m: Row) -> str:
    """The few words of a message a person looks for first: what it is about and its new value, or its payload."""
    d = m.get("data")
    if not isinstance(d, dict):
        return compact(d)
    new = d.get("new_state")
    if isinstance(new, dict) and "state" in new:
        return f"{d.get('entity_id', '')} {new['state']}".strip()
    for k in ("title", "summary", "message", "reason", "name"):
        if isinstance(d.get(k), str) and d[k]:
            return str(d[k])
    return compact(d)


# -- one view per kind of row --
def message_view(m: Row) -> RenderableType:
    schema = m.get("schema")
    rows: list[tuple[str, RenderableType]] = [
        ("subject", Text(m["subject"], style=ACCENT)),
        ("time", f"{clock(m.get('time'))}  ({ago(m.get('time'))})"),
        ("source", source(m)),
        ("kind", f"{m.get('kind')}  v{schema}"),
        ("id", m["id"]),
    ]
    for k in ("correlation", "causation"):
        if m.get(k):
            rows.append((k, m[k]))
    if m.get("entities"):
        rows.append(("entities", ", ".join(m["entities"])))
    return Group(grid(*rows), Text(""), as_json(m.get("data")))


def entity_name(e: Row) -> str:
    refs = [r for r in e.get("refs") or [] if r != e["entity"]]
    return refs[0] if refs else str(e["entity"])


def entity_view(e: Row) -> RenderableType:
    out: list[RenderableType] = [grid(("entity", e["entity"]), ("site", e["site"]), ("known as", ", ".join(e["refs"]) or "-"))]
    for comps, stale in ((e["components"], False), (e["stale"], True)):
        for name, v in comps.items():
            rows: list[tuple[str, RenderableType]] = [
                ("value", Text(str(v["value"]), style=f"bold {INK}")),
                ("quality", state("stale" if stale else v["quality"])),
                ("age", span(v["age_s"])),
                ("source", v["source"]),
            ]
            if v.get("why"):
                rows.insert(2, ("why", v["why"]))
            out += [Text(""), heading(name), grid(*rows)]
            if v.get("attributes"):
                out.append(as_json(v["attributes"]))
    return Group(*out)


def stream_view(s: Row) -> RenderableType:
    if not s.get("exists"):
        return Group(Text(f"{s['name']} doesn't exist yet: run relay streams --apply", style=BAD), dim(s["plan"]))
    rows = grid(
        ("holds", f"{s['messages']:,} messages, {size(s['bytes'])}"),
        ("sequence", f"{s['first_seq']:,} to {s['last_seq']:,}"),
        ("consumers", str(s["consumers"])),
        ("plan", s["plan"]),
    )
    out: list[RenderableType] = [rows]
    if s["sources"]:
        t = table("source", "behind", "last heard")
        for x in s["sources"]:
            heard = x.get("active_s")
            t.add_row(plain(x["name"]), number(x["lag"], warn=True), "" if heard is None else f"{span(_seconds(heard))} ago")
        out += [Text(""), t]
    return Group(*out)


def _seconds(v: Any) -> float:
    """NATS gives nanoseconds; its client gives seconds or a timedelta, by version."""
    if hasattr(v, "total_seconds"):
        return float(v.total_seconds())
    return float(v) / 1e9 if float(v) > 1e7 else float(v)


def consumer_view(c: Row) -> RenderableType:
    return grid(
        ("consumer", c["name"]),
        ("stream", c["stream"]),
        ("reads", c["filter"] or "everything"),
        ("behind", number(c["pending"], warn=True)),
        ("not acknowledged", number(c["ack_pending"], warn=True)),
        ("sent again", number(c["redelivered"], warn=True)),
        ("read up to", number(c["delivered_seq"])),
    )


def publisher_view(p: Row) -> RenderableType:
    return grid(
        ("source", p["source"]),
        ("kind", p["kind"]),
        ("messages", number(p["count"])),
        ("rejected", number(p["rejected"], warn=True)),
        ("last", f"{clock(p['last'])}  ({ago(p['last'])})"),
        ("counted", "by the guard, since this node started"),
    )


def kind_view(k: Row) -> RenderableType:
    out: list[RenderableType] = [Text(k["description"] or "no description", style=INK)]
    for v, schema in sorted(k["versions"].items(), key=lambda x: -int(x[0])):
        out += [Text(""), heading(f"v{v}"), as_json(schema)]
    return Group(*out)


def dead_view(d: Row) -> RenderableType:
    try:
        body: Any = json.loads(d["body"])
    except ValueError:
        body = d["body"]
    return Group(
        Text(d["reason"] or "no reason given", style=BAD),
        grid(
            ("subject", d["subject"] or ""),
            ("consumer", d["consumer"] or ""),
            ("site", d["site"] or ""),
            ("time", f"{clock(d['time'])}  ({ago(d['time'])})"),
            ("id", d["id"] or ""),
        ),
        Text(""),
        as_json(body),
    )


def liveness_view(x: Row) -> RenderableType:
    name = x.get("source")
    return grid(
        ("source" if name else "site", name or x["site"]),
        ("site", x["site"]),
        ("status", state(x["status"])),
        ("since", f"{clock(x['since'])}  ({ago(x['since'])})"),
        ("last heartbeat", ago(x["last_seen"])),
        ("heartbeat every", f"{x['interval_s']:g} s"),
        ("why", x["reason"] or "-"),
    )


def table(*cols: str) -> Table:
    t = Table(box=box.SIMPLE_HEAD, header_style=f"bold {INK}", border_style=LINE, pad_edge=False)
    for c in cols:
        t.add_column(c, justify="right" if c in ("messages", "behind", "rejected") else "left", overflow="ellipsis", no_wrap=True)
    return t


def attention(sites: list[Row], sources: list[Row], dead: list[Row], streams: list[Row], consumers: list[Row]) -> list[Text]:
    """What needs a person, worst first. Empty when nothing does."""
    out = [
        Text(f"site {s['site']} is quiet: {s['reason'] or 'no heartbeat'}", style=BAD) for s in sites if s["status"] == "quiet"
    ]
    out += [Text(str(s["low_space"]), style=BAD) for s in sites if s.get("low_space")]
    out += [
        Text(f"source {s['source']}@{s['site']} is offline: {s['reason'] or 'no reason given'}", style=BAD)
        for s in sources
        if s["status"] == "offline"
    ]
    out += [Text(f"stream {s['name']} doesn't exist yet", style=BAD) for s in streams if not s.get("exists")]
    day = [d for d in dead if (t := moment(d["time"])) and (datetime.now(UTC) - t).total_seconds() < 86400]
    if day:
        many = f"{len(day)}{'+' if len(day) == len(dead) >= 50 else ''}"
        out.append(Text(f"{many} dead letter{'s' if len(day) > 1 else ''} in the last day", style=WARN))
    out += [
        Text(f"consumer {c['name']} is {c['pending']:,} messages behind", style=WARN) for c in consumers if c["pending"] > 100
    ]
    return out


def home_view(width: int, info: Row, traffic: Row, sites: list[Row], sources: list[Row], attention: list[Text]) -> RenderableType:
    connected = info["nats"]["connected"]
    glance: list[tuple[str, RenderableType]] = [
        ("node", f"{info['site']}, {info['role']} of {info['deployment']}, up {span(info['uptime_s'])}"),
        ("NATS", state("online") if connected else Text("not connected", style=BAD)),
        ("rate", f"{info['rate_per_s']:g} messages a second"),
        ("kinds", f"{info['kinds']} registered, {info['registry_mode']} checks"),
        ("domains", ", ".join(info["domains"]) or "none"),
    ]
    if sites:
        glance.append(("sites", _tally(sites, "site")))
    if sources:
        glance.append(("sources", _tally(sources, "source")))
    busy = table("source", "kind", "messages", "last") if width >= 70 else table("kind", "messages", "last")
    for p in traffic["publishers"][:10]:
        row: list[RenderableType] = [p["kind"], number(p["count"]), ago(p["last"])]
        busy.add_row(*map(plain, [p["source"], *row] if width >= 70 else row))
    todo: list[RenderableType] = [Text("•", style=DIM) + Text(" ") + a for a in attention]
    return Group(
        banner(width),
        Text(""),
        heading("Needs a look"),
        *(todo or [Text("nothing", style=GOOD)]),
        Text(""),
        grid(*glance),
        Text(""),
        heading("Who publishes most, since this node started"),
        busy if traffic["publishers"] else dim("nothing yet"),
    )


def _tally(rows: list[Row], name: str) -> Text:
    return Text(", ").join(Text.assemble(f"{r[name]} ", state(r["status"])) for r in rows)
