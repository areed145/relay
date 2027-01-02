"""What the terminal console draws and where it reads from: the banner, the shared colors, the views of each thing,
and the client for a running node's HTTP API.

The console keeps nothing and works nothing out: every view takes the API's JSON as it comes back. Brand colors appear
only in the banner; everything else uses the shared areed145 dark tokens (``docs/conventions.md``), where color means
state.
"""

from __future__ import annotations

import json
import math
from collections.abc import AsyncIterator, Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from rich import box
from rich.cells import cell_len
from rich.console import Group, RenderableType
from rich.style import Style
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from . import __version__

Row = dict[str, Any]

CANVAS, PANEL, LINE = "#111217", "#181b1f", "#2c2f35"
INK, DIM = "#f3f1ee", "#9fa1ab"
ACCENT, ACCENT_SOFT = "#36e8ff", "#163237"
# Sources in a stacked chart: the shared series colors, in an order that color-blind readers can tell apart where two touch
STACK = ["#36e8ff", "#4fc28e", "#b392f0", "#fb923c", "#f17aa6", "#fbbf24"]
OTHERS = "#6b6f78"
BLOCKS = " ▁▂▃▄▅▆▇█"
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

    async def tail(self, subject: str, **only: str) -> AsyncIterator[Row | None]:
        """Live messages, until the connection ends. ``None`` comes first, once the node is listening."""
        try:
            async with self.http.stream("GET", "/api/tail", params={"subject": subject, **only},
                                        timeout=httpx.Timeout(15, read=60)) as r:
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


def kinds(registered: list[Row], traffic: Row) -> list[Row]:
    """Each kind with who sent it since the node started: first the ones with a message rejected, then the others that were
    sent. A kind that was sent and never registered has a row too."""
    by: dict[str, list[Row]] = {}
    for p in traffic["publishers"]:
        by.setdefault(p["kind"], []).append(p)
    known = {k["kind"] for k in registered}
    unknown: list[Row] = [{"kind": k, "latest": None, "description": "", "versions": {}} for k in by if k not in known]
    rows = []
    for k in registered + unknown:
        sent = by.get(k["kind"], [])
        rows.append(
            k
            | {
                "publishers": sent,
                "messages": sum(p["count"] for p in sent),
                "rejected": sum(p["rejected"] for p in sent),
                "last": max((p["last"] for p in sent if p["last"]), default=None),
            }
        )
    return sorted(rows, key=lambda k: (not k["rejected"], not k["messages"], k["kind"]))


def kind_view(k: Row) -> RenderableType:
    out: list[RenderableType] = [Text(k["description"] or "no description", style=INK), Text("")]
    if k["publishers"]:
        t = table("source", "messages", "rejected", "last")
        for p in k["publishers"]:
            t.add_row(plain(p["source"]), number(p["count"]), number(p["rejected"], warn=True), ago(p["last"]))
        out += [heading("Who publishes it, since this node started"), t]
    else:
        out.append(dim("nobody has published it since this node started"))
    for v, schema in sorted(k["versions"].items(), key=lambda x: -int(x[0])):
        out += [Text(""), heading(f"v{v}"), as_json(schema)]
    return Group(*out)


def delivery(streams: list[Row], consumers: list[Row], dead: list[Row]) -> list[Row]:
    """What carries the messages, with what fails first: missing streams, consumers that fail or are behind, links that
    are behind, and the last day's dead letters. Then the consumers and streams that are fine, and the older dead letters."""
    first: list[Row] = [s | {"what": "stream"} for s in streams if not s.get("exists")]
    behind = [c for c in consumers if c["redelivered"] or c["pending"] > BEHIND]
    first += [c | {"what": "consumer"} for c in sorted(behind, key=lambda c: (-c["redelivered"], -c["pending"]))]
    late = [s for s in streams if s.get("exists") and _lag(s) > BEHIND]
    first += [s | {"what": "stream"} for s in sorted(late, key=lambda s: -_lag(s))]
    first += [d | {"what": "dead letter"} for d in dead if _today(d)]
    rest = [c | {"what": "consumer"} for c in consumers if c not in behind]
    rest += [s | {"what": "stream"} for s in streams if s.get("exists") and s not in late]
    return first + rest + [d | {"what": "dead letter"} for d in dead if not _today(d)]


def _lag(stream: Row) -> int:
    """How far behind the slowest of the streams it copies from is."""
    return max((int(x["lag"]) for x in stream.get("sources") or []), default=0)


def _today(d: Row) -> bool:
    t = moment(d["time"])
    return t is not None and (datetime.now(UTC) - t).total_seconds() < 86400


def _behind(n: int, fine: str) -> Text:
    return Text(f"{n:,} behind", style=BAD if n > BEHIND else WARN) if n else Text(fine, style=GOOD)


def retried(c: Row) -> tuple[int, int]:
    """Messages NATS sent to a consumer again: how many it still waits for, and how many it gave up on after the last try."""
    waiting = min(c["redelivered"], c["ack_pending"])
    return waiting, c["redelivered"] - waiting


def consumer_state(c: Row) -> Text:
    """NATS sends a message again when its consumer failed on it or didn't answer, and counts it as pending no more."""
    again, lost = retried(c)
    said = [Text(f"{again:,} sent again", style=BAD)] if again else []
    if lost:
        said.append(Text(f"{lost:,} given up on", style=BAD))
    if c["pending"]:
        said.append(_behind(c["pending"], ""))
    if not said and c["ack_pending"]:
        said.append(Text(f"{c['ack_pending']:,} not acknowledged yet"))
    return Text(", ").join(said) if said else Text("up to date", style=GOOD)


REASON = 48  # characters of a dead letter's reason in the table; its detail has all of it


def delivery_text(x: Row) -> str:
    """What a filter looks in: the row as it reads, and a dead letter's whole reason and body."""
    return " ".join([*(str(c) for c in delivery_cells(x)), str(x.get("reason") or ""), str(x.get("body") or "")])


def delivery_cells(x: Row) -> list[Any]:
    """What, its name, its state, where it reads or came from, and when."""
    if x["what"] == "dead letter":
        reason = Text((x["reason"] or "no reason given")[:REASON], style=BAD if _today(x) else DIM)
        return [x["what"], x["subject"] or "", reason, x["consumer"] or "", dim(clock(x["time"]))]
    if x["what"] == "consumer":
        return [x["what"], x["name"], consumer_state(x), x["stream"], ""]
    if not x.get("exists"):
        return [x["what"], x["name"], Text("missing", style=BAD), "", ""]
    state = _behind(lag, "") if (lag := _lag(x)) else Text(f"{x['messages']:,} messages, {size(x['bytes'])}")
    return [x["what"], x["name"], state, ", ".join(s["name"] for s in x["sources"] or []), ""]


def delivery_view(x: Row) -> RenderableType:
    return {"dead letter": dead_view, "consumer": consumer_view, "stream": stream_view}[x["what"]](x)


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


def table(*cols: str) -> Table:
    t = Table(box=box.SIMPLE_HEAD, header_style=f"bold {INK}", border_style=LINE, pad_edge=False)
    for c in cols:
        t.add_column(c, justify="right" if c in ("messages", "behind", "rejected") else "left", overflow="ellipsis", no_wrap=True)
    return t


BEHIND = 100  # messages: a few are only on their way


def attention(
    info: Row, sites: list[Row], sources: list[Row], dead: list[Row], streams: list[Row], consumers: list[Row]
) -> list[tuple[str, Text]]:
    """What needs a person, worst first, each with the tab that has it, if it isn't on Home. Empty when nothing does."""
    out = [] if info["nats"]["connected"] else [("", Text("not connected to NATS: no message moves here", style=BAD))]
    out += [
        ("", Text(f"site {s['site']} is quiet: {s['reason'] or 'no heartbeat'}", style=BAD))
        for s in sites
        if s["status"] == "quiet"
    ]
    out += [("", Text(str(s["low_space"]), style=BAD)) for s in sites if s.get("low_space")]
    out += [
        ("", Text(f"source {s['source']}@{s['site']} is offline: {s['reason'] or 'no reason given'}", style=BAD))
        for s in sources
        if s["status"] == "offline"
    ]
    out += [("delivery", Text(f"stream {s['name']} doesn't exist yet", style=BAD)) for s in streams if not s.get("exists")]
    day = [d for d in dead if _today(d)]
    if day:
        many = f"{len(day)}{'+' if len(day) == len(dead) >= 50 else ''}"
        out.append(("delivery", Text(f"{many} dead letter{'s' if len(day) > 1 else ''} in the last day", style=WARN)))
    for c in consumers:
        again, lost = retried(c)
        if again:
            many = "1 message was" if again == 1 else f"{again:,} messages were"
            out.append(("delivery", Text(f"consumer {c['name']} is failing: {many} sent to it again", style=WARN)))
        if lost:
            says = f"consumer {c['name']} never handled {lost:,} message{'s' if lost > 1 else ''}"
            out.append(("delivery", Text(says, style=WARN)))
    out += [
        ("delivery", Text(f"consumer {c['name']} is {c['pending']:,} messages behind", style=WARN))
        for c in consumers
        if c["pending"] > BEHIND
    ]
    return out


def looks(todo: Iterable[tuple[str, Text]]) -> list[RenderableType]:
    """What needs a person, a line each. One that a tab has is a link to it, in a link's own color."""
    out: list[RenderableType] = []
    for name, says in todo:
        go = Style(meta={"@click": f"app.look({name!r})"}) if name else Style.parse(str(says.style))
        out.append(Text.assemble(("● ", str(says.style)), (says.plain, go)))
    return out or [Text("nothing", style=GOOD)]


# -- messages per second, by source --
def lanes(sources: list[Row], before: list[str]) -> list[str]:
    """The busiest sources, each in the place it had before, so that none changes color while it is shown. "" is a free place."""
    top = [s["source"] for s in sources[: len(STACK)]]
    kept = [s if s in top else "" for s in before] + [""] * (len(STACK) - len(before))
    new = iter([s for s in top if s not in kept])
    return [s or next(new, "") for s in kept]


def per_second(v: float) -> str:
    if 0 < v < 0.01:
        return "<0.01"
    return f"{v:,.0f}" if v >= 10 else f"{v:.1f}" if v >= 1 else f"{v:.2f}" if v else "0"


def ceiling(peak: float) -> float:
    """The round number a chart goes up to."""
    if peak <= 0:
        return 1.0
    ten: float = 10.0 ** math.floor(math.log10(peak))
    return next(n * ten for n in (1, 1.5, 2, 3, 4, 5, 6, 8, 10) if n * ten >= peak * 0.9999)


def _spread(values: list[float | None], columns: int) -> list[float | None]:
    """Minutes over the columns of a chart: each column has the average of the time it covers. None where nothing was counted."""
    out: list[float | None] = []
    each = len(values) / columns
    for c in range(columns):
        at, end = c * each, (c + 1) * each
        total = held = 0.0
        for i in range(int(at), min(math.ceil(end - 1e-9), len(values))):
            v, part = values[i], min(end, i + 1) - max(at, i)
            if v is not None:
                total, held = total + v * part, held + part
        out.append(total / held if held else None)
    return out


def _cell(column: list[int], row: int) -> tuple[str, str]:
    """One character of a stacked column, which has a layer for each eighth of a row. A character has room for two colors: at the
    top of the column for the layer with most of it, at the height the column has, and below for the lowest layer and the one
    that has most of the rest."""
    eighths = column[row * 8 : row * 8 + 8]
    if not eighths:
        return " ", ""
    colors = [*STACK, OTHERS]
    if len(eighths) < 8:
        return BLOCKS[len(eighths)], colors[max(dict.fromkeys(eighths), key=eighths.count)]
    low = eighths[0]
    rest = [x for x in eighths if x != low]
    if not rest:
        return "█", colors[low]
    behind = max(dict.fromkeys(rest), key=rest.count)
    return BLOCKS[8 - len(rest)], f"{colors[low]} on {colors[behind]}"


def rates_view(width: int, history: Row, places: list[str], rows: int = 8) -> RenderableType:
    """A short, wide graph of each source's messages per second, stacked, with the last minute's numbers in its legend."""
    title = heading("Messages per second by source, last hour")
    n, counted = history["minutes"], history["counted"]
    if not counted:
        return Group(title, dim("nothing counted yet: Relay just started, and the first whole minute is on its way"))
    by = {s["source"]: s["per_s"] for s in history["sources"]}
    blank: list[float | None] = [None] * (n - counted) + [0.0] * counted
    rest = [v for s, v in by.items() if s not in places]
    layers = [by.get(s, blank) for s in places]
    layers.append([None if b is None else sum(v[i] or 0 for v in rest) for i, b in enumerate(blank)])

    drawn = [_spread(v, max(width - 7, 10)) for v in layers]
    sums = [sum(v or 0 for v in at) for at in zip(*drawn, strict=True)]
    top = ceiling(max(sums))
    columns: list[list[int]] = []
    for at in zip(*drawn, strict=True):
        column: list[int] = []
        so_far = 0.0
        for i, v in enumerate(at):
            so_far += v or 0
            column += [i] * (round(so_far / top * rows * 8) - len(column))
        columns.append(column)
    lines = []
    for row in reversed(range(rows)):
        says = per_second(top) if row == rows - 1 else "0" if row == 0 else ""
        lines.append(Text.assemble((f"{says:>5} ", DIM), *(_cell(c, row) for c in columns), no_wrap=True))

    until = datetime.fromisoformat(history["until"]).astimezone()
    first = (until - timedelta(seconds=n * history["step_s"])).strftime("%H:%M")
    half = (until - timedelta(seconds=n * history["step_s"] / 2)).strftime("%H:%M")
    wide = len(drawn[0])
    axis = dim(" " * 6 + first + half.center(wide - 10) + until.strftime("%H:%M"))

    key = Text()
    names = [*places, f"{len(rest)} more"]
    for i, (name, v) in enumerate(zip(names, layers, strict=True)):
        if name and (i < len(places) or rest):
            part = Text.assemble(("■ ", [*STACK, OTHERS][i]), (name, INK), (f" {per_second(v[-1] or 0)}", DIM))
            line = key.plain.rpartition("\n")[2]
            if line and cell_len(line) + 3 + part.cell_len > width:
                key.append("\n")
            elif line:
                key.append("   ")
            key.append_text(part)
    return Group(title, *lines, axis, key if key.plain else dim("no messages in that time"))


def home_view(
    width: int,
    info: Row,
    traffic: Row,
    sites: list[Row],
    sources: list[Row],
    attention: list[tuple[str, Text]],
    rates: RenderableType | None = None,
) -> RenderableType:
    connected = info["nats"]["connected"]
    glance: list[tuple[str, RenderableType]] = [
        ("node", f"{info['site']}, {info['role']} of {info['deployment']}, up {span(info['uptime_s'])}"),
        ("NATS", state("online") if connected else Text("not connected", style=BAD)),
        ("rate", f"{info['rate_per_s']:g} messages a second"),
        ("kinds", f"{info['kinds']} registered, {info['registry_mode']} checks"),
        ("domains", ", ".join(info["domains"]) or "none"),
    ]
    busy = table("source", "kind", "messages", "last") if width >= 70 else table("kind", "messages", "last")
    for p in traffic["publishers"][:10]:
        row: list[RenderableType] = [p["kind"], number(p["count"]), ago(p["last"])]
        busy.add_row(*map(plain, [p["source"], *row] if width >= 70 else row))
    heard: list[RenderableType] = []
    if sites or sources:
        heard = [Text(""), heading("Who this node hears"), heard_view(width, sites, sources)]
    return Group(
        heading("Needs a look"),
        *looks(attention),
        Text(""),
        grid(*glance),
        *([Text(""), rates] if rates else []),
        *heard,
        Text(""),
        heading("Who publishes most, since this node started"),
        busy if traffic["publishers"] else dim("nothing yet"),
    )


def heard_view(width: int, sites: list[Row], sources: list[Row]) -> Table:
    """The sites and the sources, the ones that aren't heard first."""
    wide = width >= 70
    t = table("site or source", "status", "last heartbeat", *(["since", "why"] if wide else []))
    for x in sorted([*sites, *sources], key=lambda x: x["status"] == "online"):
        name = plain(f"{x['source']}@{x['site']}") if x.get("source") else Text(x["site"], style=f"bold {INK}")
        more = [clock(x["since"]), plain(x["reason"] or "")] if wide else []
        t.add_row(name, state(x["status"]), ago(x["last_seen"]), *more)
    return t
