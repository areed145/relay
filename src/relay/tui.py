"""The terminal console: Relay's main interface for a person, opened by ``relay`` with no command and served in the
browser at ``/`` by ``relay serve`` (:mod:`relay.terminal`).

It reads a running node over its HTTP API and changes nothing. ``1`` to ``5`` switch between Home, Messages, Last
values, Delivery and Kinds; the highlighted row is shown in full below its table. Messages follow live traffic. Built on
`Textual <https://textual.textualize.io>`_, and laid out for a phone as well as a wide terminal.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, TypeVar

from rich.cells import cell_len
from rich.console import RenderableType
from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widget import Widget
from textual.widgets import DataTable, Footer, Input, Static, TabbedContent, TabPane

from . import console as C
from .console import ACCENT, ACCENT_SOFT, BAD, CANVAS, DIM, GOOD, INK, LINE, PANEL, WARN, Node, Row, Unreachable
from .projects import Picking
from .switcher import Top

THEME = Theme(
    name="areed145-dark",
    dark=True,
    primary=ACCENT,
    secondary=ACCENT,
    accent=ACCENT,
    foreground=INK,
    background=CANVAS,
    surface=PANEL,
    panel=PANEL,
    success=GOOD,
    warning=WARN,
    error=BAD,
    variables={
        "block-cursor-background": ACCENT_SOFT,
        "block-cursor-foreground": INK,
        "block-cursor-text-style": "none",
        "footer-key-foreground": ACCENT,
        "border": LINE,
        "border-blurred": LINE,
    },
)
W = TypeVar("W", bound=Widget)
NARROW = 70  # columns: below this the tables drop what the detail below them repeats
KEPT = 500  # messages held for scrolling back

HELP = f"""[b {ACCENT}]Keys[/]

[b]1-5[/]    a tab, by its number
[b]\\[ ][/]    the tab before, the tab after
[b]↑ ↓[/]    move; the row is in full below
[b]tab[/]    to the detail below, and back
[b]/[/]      filter this tab
[b]esc[/]    clear the filter
[b]B[/]      the web page
[b]r[/]      refresh now
[b]N[/]      another project, or all of them,
       when there is more than one
[b]0[/]      go to another piece, when it is set up
[b]q[/]      quit

[b {ACCENT}]Messages[/]
[b]/[/]      follow a subject pattern, such as
       ha.*.state.changed or sigint.>
       ([b]*[/] is one part, [b]>[/] is the rest)
[b]c[/]      only the same correlation
[b]space[/]  pause, and carry on

On a phone, tap a tab, a row or a key,
and swipe to scroll.

[dim]any key closes this[/]"""


@dataclass(frozen=True)
class List:
    """One tab: what it reads, its columns (a narrow screen shows only those ``narrow`` names, in order), a row and its detail."""

    label: str
    paths: tuple[str, ...]
    columns: tuple[str, ...]
    narrow: tuple[str, ...]
    cells: Callable[[Row], list[Any]]
    key: Callable[[Row], str]
    detail: Callable[[Row], RenderableType]
    empty: str
    text: Callable[[Row], str] = field(default=C.compact)  # what a filter looks in
    rows: Callable[..., list[Row]] = list  # what the API gave for each path, as the table's rows


def _entity_cells(e: Row) -> list[Any]:
    comps = e["components"] or e["stale"]
    first = next(iter(comps.values()))
    quality = first["quality"] if e["components"] else "stale"
    values = ", ".join(f"{v['value']}" if k == "state" else f"{k} {v['value']}" for k, v in comps.items())
    return [C.entity_name(e), values, C.state(quality), C.span(first["age_s"]), e["site"]]


LISTS: dict[str, List] = {
    "messages": List(
        "Messages",
        ("/api/messages",),
        ("time", "subject", "about", "source", "entities"),
        ("time", "about", "subject"),
        lambda m: [C.dim(C.clock(m["time"])), m["subject"], C.gist(m)[:120], C.source(m), ", ".join(m["entities"])],
        lambda m: str(m["id"]),
        C.message_view,
        "no messages on this subject yet",
    ),
    "values": List(
        "Last values",
        ("/api/state",),
        ("entity", "value", "quality", "age", "site"),
        ("entity", "value", "quality"),
        _entity_cells,
        lambda e: f"{e['site']}/{e['entity']}",
        C.entity_view,
        "no last values yet",
        rows=lambda got: sorted(got, key=C.entity_name),
    ),
    "delivery": List(
        "Delivery",
        ("/api/streams", "/api/consumers", "/api/deadletters"),
        ("what", "name", "state", "from", "time"),
        ("name", "state", "what"),
        C.delivery_cells,
        lambda x: f"{x['what']}/{x.get('stream')}/{x.get('name') or x.get('seq')}",
        C.delivery_view,
        "no streams, consumers or dead letters",
        C.delivery_text,
        rows=C.delivery,
    ),
    "kinds": List(
        "Kinds",
        ("/api/kinds", "/api/traffic"),
        ("kind", "latest", "messages", "rejected", "last", "description"),
        ("kind", "messages", "rejected"),
        lambda k: [
            k["kind"],
            f"v{k['latest']}" if k["latest"] is not None else Text("not registered", style=BAD),
            C.number(k["messages"] or None),
            C.number(k["rejected"], warn=True) if k["rejected"] else "",
            C.ago(k["last"]) if k["last"] else "",
            k["description"],
        ],
        lambda k: str(k["kind"]),
        C.kind_view,
        "no kinds registered",
        lambda k: C.compact([k["kind"], k["description"], [p["source"] for p in k["publishers"]]]),
        rows=C.kinds,
    ),
}
TABS = ["home", *LISTS]
OF_NODE = ("delivery", "kinds")  # the node's own workings, the same whichever project is shown
MOVED = {  # tabs there used to be, and what has their rows now
    "streams": "delivery",
    "consumers": "delivery",
    "dead": "delivery",
    "publishers": "kinds",
    "liveness": "home",
}


class Splash(ModalScreen[None]):
    DEFAULT_CSS = f"""
    Splash {{ align: center middle; background: {CANVAS}; }}
    Splash > Static {{ width: auto; height: auto; }}
    """

    def compose(self) -> ComposeResult:
        yield Static(C.banner(self.app.size.width))

    def on_mount(self) -> None:
        self.set_timer(1.5, self.close)

    def close(self) -> None:
        if self.is_current:
            self.dismiss()

    def on_key(self, event: Any) -> None:
        event.stop()
        self.close()

    def on_click(self) -> None:
        self.close()


class Help(ModalScreen[None]):
    DEFAULT_CSS = f"""
    Help {{ align: center middle; background: {CANVAS} 60%; }}
    Help > VerticalScroll {{ width: 60; max-width: 96%; height: auto; max-height: 96%; padding: 1 2; background: {PANEL};
                             border: round {ACCENT}; }}
    """

    def compose(self) -> ComposeResult:
        yield VerticalScroll(Static(HELP))

    def close(self) -> None:
        if self.is_current:  # a second key can be waiting behind the one that closed it
            self.dismiss()

    def on_key(self, event: Any) -> None:
        event.stop()
        self.close()

    def on_click(self) -> None:
        self.close()


class Rows(DataTable[Any]):
    BINDINGS = [Binding("slash", "app.filter", "filter"), Binding("escape", "app.unfilter", "clear", show=False)]


class MessageRows(Rows):
    BINDINGS = [Binding("c", "app.chain", "same correlation"), Binding("space", "app.pause", "pause")]


HEARD = ("/api/sites", "/api/sources", "/api/deadletters", "/api/streams", "/api/consumers")  # what Home reads from NATS


PLACED = ("/api/sites", "/api/sources", "/api/state")  # what a project has its own of


class RelayConsole(Picking[None]):
    OPEN_SAYS = ("site or source needs a look", "sites and sources need a look")
    TITLE = "relay"
    ENABLE_COMMAND_PALETTE = False
    CSS = f"""
    Screen {{ background: {CANVAS}; }}
    * {{ scrollbar-background: {CANVAS}; scrollbar-background-hover: {CANVAS}; scrollbar-corner-color: {CANVAS};
         scrollbar-color: {LINE}; }}
    Header {{ background: {PANEL}; color: {ACCENT}; }}
    Footer {{ background: {PANEL}; }}
    TabbedContent {{ height: 1fr; }}
    Tabs {{ background: {PANEL}; }}
    TabPane {{ padding: 0; }}
    DataTable {{ height: 1fr; background: {CANVAS}; border: round {LINE}; scrollbar-size: 1 1; }}
    DataTable:focus {{ border: round {ACCENT}; }}
    DataTable > .datatable--header {{ background: {PANEL}; color: {INK}; text-style: bold; }}
    DataTable > .datatable--cursor {{ background: {ACCENT_SOFT}; }}
    .page {{ height: 1fr; border: round {LINE}; padding: 0 1; scrollbar-size: 1 1; }}
    .page:focus {{ border: round {ACCENT}; }}
    #filter {{ display: none; height: 3; border: round {ACCENT}; background: {CANVAS}; }}
    #filter.open {{ display: block; }}
    #status {{ height: 1; padding: 0 1; background: {PANEL}; color: {DIM}; }}
    """
    BINDINGS = [
        Binding("q", "quit", "quit"),
        Binding("question_mark", "help", "keys"),
        *(Binding(str(i), f"tab('{t}')", t, show=False) for i, t in enumerate(TABS, 1)),
        Binding("left_square_bracket", "step(-1)", "tab before", show=False),
        Binding("right_square_bracket", "step(1)", "tab after", show=False),
        Binding("r", "refresh", "refresh"),
    ]

    def __init__(self, node: Node, *, tab: str = "home", splash: bool = True, refresh: float = 5.0) -> None:
        super().__init__()
        self.register_theme(THEME)
        self.theme = THEME.name
        self.node = node
        self.first_tab = MOVED.get(tab, tab)
        self.splash = splash
        self.every = refresh
        self.where = self.switch_base = node.url
        self.rows: dict[str, list[Row]] = {t: [] for t in LISTS}
        self.filters: dict[str, str] = dict.fromkeys(LISTS, "")
        self.pattern = ">"
        self.correlation: str | None = None
        self.paused = False
        self.live: dict[str, Row] = {}  # by id: a live message can arrive more than once
        self.fresh = False  # messages arrived since the table was last drawn
        self.shown: dict[str, tuple[str, Any]] = {}  # the row each detail shows, so it is drawn once
        self.home: Callable[[int], RenderableType] | None = None
        self.needs: list[tuple[str, Text]] = []  # what Home says needs a look
        self.places: list[str] = []  # the sources in Home's graph, each in its color

    # -- layout --
    def compose(self) -> ComposeResult:
        yield Top(icon="")
        with TabbedContent(initial=self.first_tab, id="tabs"):
            with TabPane("1 Home", id="home"):
                yield Static(classes="choices")
                with VerticalScroll(classes="page", id="home-page"):
                    yield Static(C.dim("reading the node"), id="home-view")
            for i, (tid, spec) in enumerate(LISTS.items(), 2):
                with TabPane(f"{i} {spec.label}", id=tid):
                    if tid not in OF_NODE:
                        yield Static(classes="choices")
                    with Vertical():
                        yield (MessageRows if tid == "messages" else Rows)(
                            id=f"{tid}-rows", cursor_type="row", cursor_foreground_priority="renderable"
                        )
                        with VerticalScroll(classes="page"):
                            yield Static(id=f"{tid}-detail")
        yield Input(id="filter")
        yield Static(id="status")
        yield Footer(show_command_palette=False)

    def on_mount(self) -> None:
        self.say("connecting")
        self._focus()
        if self.splash:
            self.push_screen(Splash())
        if self.is_web:  # a page starts without the focus, and the footer would hide the table's keys until a tap
            self.call_after_refresh(setattr, self, "app_focus", True)
        self.follow()
        self.poll()
        self.set_interval(1.0, self._draw_live)

    async def on_unmount(self) -> None:
        await self.node.close()

    @property
    def tab(self) -> str:
        return self._base("#tabs", TabbedContent).active or self.first_tab

    @property
    def narrow(self) -> bool:
        return self.size.width < NARROW

    def _base(self, selector: str, kind: type[W]) -> W:
        """A widget of the main screen, also while the splash or the keys cover it."""
        if not self.screen_stack:
            raise NoMatches("The console has closed")
        return self.screen_stack[0].query_one(selector, kind)

    def say(self, what: str, style: str = "") -> None:
        line = Text.assemble(
            (self.where, f"bold {ACCENT}"), ("  ·  ", DIM), (what, style or DIM), no_wrap=True, overflow="ellipsis"
        )
        self._base("#status", Static).update(line)

    def on_resize(self) -> None:
        for tid in LISTS:
            self.shown.pop(tid, None)
        self.call_after_refresh(self._redraw)

    def _redraw(self) -> None:
        self.draw_choices()
        if self.home:
            view = self._base("#home-view", Static)
            view.update(self.home(self.size.width - 4))
        if self.tab in LISTS:
            self._draw(self.tab)

    # -- reading --
    @work(exclusive=True, group="poll")
    async def poll(self) -> None:
        """Read the current tab now and then every few seconds. Messages arrive on their own."""
        with self._until_closed():
            while True:
                if not self.sub_title:
                    await self._read_name()
                await self._read_projects()
                await self._read(self.tab)
                await asyncio.sleep(self.every)

    async def _read(self, tid: str) -> None:
        try:
            if tid == "home":
                await self._read_home()
            elif tid == "messages":
                return
            else:
                spec = LISTS[tid]
                self.rows[tid] = spec.rows(
                    *await asyncio.gather(*(self.node.get(p, **(self.of_project if p in PLACED else {})) for p in spec.paths))
                )
                self._draw(tid)
            self._summary(tid)
        except Unreachable as e:
            self.say(str(e), BAD)

    async def _read_projects(self) -> None:
        """Which projects there are. An older Relay has none, and shows everything."""
        with contextlib.suppress(Unreachable):  # the tab's own read says why
            before = self.of_project
            self.projects_read(await self.node.get("/api/projects"))
            if self.of_project != before:  # the messages began before it was known which are this project's
                self.follow()

    def project_changed(self) -> None:
        self.rows = {t: [] for t in LISTS}  # the other project's
        self.shown.clear()
        self.correlation = None
        if self.tab in LISTS:
            self._draw(self.tab)
        self.follow()
        self.poll()

    async def _read_name(self) -> None:
        with contextlib.suppress(Unreachable):  # the tab's own read says why
            info = await self.node.get("/api/info")
            self.where = f"{info['site']} ({info['role']})"
            self.sub_title = f"{info['deployment']} · {info['site']}"

    async def _read_home(self) -> None:
        get = self.node.get
        info, traffic = await asyncio.gather(get("/api/info"), get("/api/traffic", **self.of_project))
        lists: list[Any] = [[] for _ in HEARD]
        if info["nats"]["connected"]:  # the node can't say any of these without NATS, and answers with an error after a while
            lists = await asyncio.gather(*(get(p, **(self.of_project if p in PLACED else {})) for p in HEARD))
        sites, sources, dead, streams, consumers = lists  # what delivers the messages is the same for every project
        self.needs = needs = C.attention(info, sites, sources, dead, streams, consumers)
        history: Row | None = None
        with contextlib.suppress(Unreachable):  # an older Relay doesn't count by the minute
            history = await get("/api/traffic/history", **self.of_project)
        if history:
            self.places = C.lanes(history["sources"], self.places)
        places = self.places

        def home(width: int) -> RenderableType:
            return C.home_view(
                width, info, traffic, sites, sources, needs, C.rates_view(width, history, places) if history else None
            )

        self.home = home
        self._base("#home-view", Static).update(self.home(self.size.width - 4))

    @work(exclusive=True, group="follow")
    async def follow(self) -> None:
        """Load the newest stored messages on the pattern, then keep up with live ones, for as long as the tab does."""
        self.live.clear()
        self.fresh = True
        wait = 1.0
        only = {} if self.correlation else self.of_project  # a chain is followed wherever it goes
        with self._until_closed():
            while True:
                try:
                    async for m in self.node.tail(self.pattern, **only):
                        if m is None:  # listening: now the stored ones, so that none falls in between
                            ask = {"subject": self.pattern, "limit": 200, "correlation": self.correlation, **only}
                            stored = await self.node.get("/api/messages", **ask)
                            self.live.update((m["id"], m) for m in stored)
                            self.fresh, wait = True, 1.0
                            if self.tab == "messages":
                                self._summary("messages")
                            continue
                        if self.pattern == ">" and m["kind"] == "relay.site.heartbeat":
                            continue  # live only, every few seconds, and Home says who is heard
                        if self.correlation in (None, m.get("correlation"), m["id"]):
                            self.live[m["id"]] = m
                            self.fresh = True
                except Unreachable as e:
                    if self.tab == "messages":
                        self.say(str(e), BAD)
                await asyncio.sleep(wait)
                wait = min(wait * 2, 15)

    def _draw_live(self) -> None:
        if self.fresh:
            newest = sorted(self.live.values(), key=lambda m: str(m["id"]), reverse=True)[:KEPT]  # ids sort by time
            self.live = {m["id"]: m for m in newest}
            if self.paused:
                return
            self.fresh = False
            self.rows["messages"] = newest
            with self._until_closed():
                if self.tab == "messages":
                    self._draw("messages")

    @contextlib.contextmanager
    def _until_closed(self) -> Iterator[None]:
        """For what comes due by itself. When the console closes, its widgets go before its timers and readings do."""
        try:
            yield
        except NoMatches:
            if self.is_running and self.screen_stack:
                raise

    # -- drawing --
    def _visible(self, tid: str) -> list[Row]:
        want = self.filters[tid].lower().split()
        return [r for r in self.rows[tid] if all(w in LISTS[tid].text(r).lower() for w in want)] if want else self.rows[tid]

    def _draw(self, tid: str) -> None:
        """Fill the tab's table, staying on the selected row; at the top row, stay at the top and follow the newest."""
        spec, rows = LISTS[tid], self._visible(tid)
        t = self._base(f"#{tid}-rows", Rows)
        columns = spec.narrow if self.narrow else spec.columns
        held = self.shown[tid][0] if tid in self.shown and t.cursor_row > 0 else None
        top = t.scroll_y
        cells = [[c if isinstance(c, Text) else Text(str(c)) for c in spec.cells(r)] for r in rows]
        order = [i for i in map(spec.columns.index, columns) if not cells or any(c[i].plain.strip() for c in cells)]
        with self.batch_update(), t.prevent(DataTable.RowHighlighted):
            t.clear(columns=True)
            # The table measures its columns only once it is idle, and a cell painted before then stays cut to its heading.
            for i in order:
                t.add_column(spec.columns[i], width=max([cell_len(spec.columns[i]), *(C.width(c[i]) for c in cells)]))
            for r, c in zip(rows, cells, strict=True):
                t.add_row(*(c[i] for i in order), key=spec.key(r))
            at = next((i for i, r in enumerate(rows) if spec.key(r) == held), 0) if held else 0
            if rows:
                t.move_cursor(row=at, animate=False, scroll=False)
                t.scroll_to(y=top if at else 0, animate=False)
        self._detail(tid, rows[at] if rows else None)

    def _detail(self, tid: str, row: Row | None) -> None:
        view = self._base(f"#{tid}-detail", Static)
        if row is None:
            self.shown.pop(tid, None)
            view.update(C.dim("nothing matches the filter" if self.filters[tid] else LISTS[tid].empty))
            return
        key = LISTS[tid].key(row)
        old = self.shown.get(tid)
        if old == (key, row):
            return
        self.shown[tid] = (key, row)
        view.update(LISTS[tid].detail(row))
        if (old is None or old[0] != key) and isinstance(view.parent, VerticalScroll):
            view.parent.scroll_home(animate=False)

    @on(DataTable.RowHighlighted)
    def _moved(self, ev: DataTable.RowHighlighted) -> None:
        tid = (ev.data_table.id or "").removesuffix("-rows")
        row = next((r for r in self.rows.get(tid, []) if LISTS[tid].key(r) == ev.row_key.value), None)
        if row is not None:
            self._detail(tid, row)

    def _summary(self, tid: str) -> None:
        if tid == "home":
            n = len(self.needs)
            return self.say(f"{n} thing{'s' if n > 1 else ''} to look at" if n else "nothing needs you")
        if tid == "messages":
            what = f"following {self.pattern}" if not self.correlation else f"correlation {self.correlation}"
            return self.say(f"paused on {self.pattern}: space carries on" if self.paused else what, WARN if self.paused else "")
        shown, total = len(self._visible(tid)), len(self.rows[tid])
        of = ", of every project" if tid in OF_NODE and len(self.projects) > 1 else ""
        what = f"{shown:,} of {total:,} match {self.filters[tid]!r}" if self.filters[tid] else f"{total:,}"
        self.say(f"{LISTS[tid].label.lower()}: {what}{of}")

    # -- keys --
    def _focus(self) -> None:
        self._base("#home-page" if self.tab == "home" else f"#{self.tab}-rows", Widget).focus()

    def action_tab(self, tid: str) -> None:
        self._base("#tabs", TabbedContent).active = tid
        self._focus()

    def action_look(self, tid: str) -> None:
        """Open the tab that has the rows a line on Home is about."""
        if tid in LISTS:
            self.filters[tid] = ""  # it could hide the very rows the line is about
        self.action_tab(tid)

    def action_step(self, by: int) -> None:
        self.action_tab(TABS[(TABS.index(self.tab) + by) % len(TABS)])

    @on(TabbedContent.TabActivated)
    def _tab_changed(self) -> None:
        self._close_filter()
        self._focus()  # also after a tap on the tab, so that the table's keys work and show
        if self.is_web:
            self.open_url(f"#{self.tab}", new_tab=False)  # the page puts it in its address (static/terminal.html)
        if self.tab in LISTS:
            self._draw(self.tab)
            self._summary(self.tab)
        self.poll()

    def action_refresh(self) -> None:
        self.say("refreshing")
        if self.tab == "messages":
            self.follow()
        else:
            self.poll()

    def action_help(self) -> None:
        self.push_screen(Help())

    def action_filter(self) -> None:
        box = self._base("#filter", Input)
        live = self.tab == "messages"
        box.placeholder = "a subject pattern, such as ha.*.state.changed" if live else "words to look for"
        box.value = ("" if self.pattern == ">" else self.pattern) if live else self.filters[self.tab]
        box.add_class("open")
        box.focus()

    def _close_filter(self) -> None:
        box = self._base("#filter", Input)
        if box.has_class("open"):
            box.remove_class("open")
            self._focus()

    @on(Input.Submitted, "#filter")
    def _filtered(self, ev: Input.Submitted) -> None:
        self._apply(ev.value.strip())
        self._close_filter()

    def action_unfilter(self) -> None:
        self._apply("")

    def _apply(self, text: str) -> None:
        if self.tab == "messages":
            self.pattern, self.correlation = text or ">", None
            self.shown.pop("messages", None)
            self.follow()
            self.paused = False
        elif self.tab in LISTS:
            self.filters[self.tab] = text
            self._draw(self.tab)
        self._summary(self.tab)

    def on_key(self, event: Any) -> None:
        if event.key == "escape" and self._base("#filter", Input).has_class("open"):
            event.stop()
            self._close_filter()

    def action_chain(self) -> None:
        """Only the messages that carry the selected one's correlation: an alert, its case, its page, its commands."""
        if "messages" not in self.shown:
            return
        m = self.shown["messages"][1]
        self.pattern, self.correlation = ">", m.get("correlation") or m["id"]
        self.paused = False
        self.shown.pop("messages")
        self.follow()

    def action_pause(self) -> None:
        self.paused = not self.paused
        self._summary("messages")
