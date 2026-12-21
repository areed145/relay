"""Shared chrome for the Ops OS console mockups: the dark tokens, the banner, the splash, and a base app with
numbered tabs, a status line above the footer, a help screen and per-tab keys.

These are mockups: every action only reports on the status line. The look follows Relay's docs/conventions.md
(UI, Terminal console) and the real Sigint and Lattice consoles.
"""

from __future__ import annotations

from collections.abc import Iterable

from rich import box
from rich.console import Group
from rich.padding import Padding
from rich.table import Table
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import DataTable, Footer, Header, Static, TabbedContent, TabPane

CANVAS, PANEL, LINE = "#111217", "#181b1f", "#2c2f35"
INK, DIM = "#f3f1ee", "#9fa1ab"
ACCENT, ACCENT_SOFT = "#36e8ff", "#163237"
GOOD, WARN, BAD = "#4ade80", "#fbbf24", "#f87171"
CHART = ["#36e8ff", "#f17aa6", "#4fc28e", "#fb923c", "#b392f0", "#fbbf24"]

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
        "block-cursor-text-style": "none",
        "footer-key-foreground": ACCENT,
        "border": LINE,
        "border-blurred": LINE,
    },
)


# ------------------------------------------------------------------------------------------------ the banner


def _lerp(a: str, b: str, t: float) -> str:
    pa = [int(a[i : i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb, strict=True))


def ramp(c1: str, c2: str, c3: str, n: int = 6) -> list[str]:
    """the wordmark's three-stop gradient, one color per figlet line"""
    out = []
    for i in range(n):
        t = i / (n - 1)
        out.append(_lerp(c1, c2, t * 2) if t <= 0.5 else _lerp(c2, c3, (t - 0.5) * 2))
    return out


def mark(lines: list[str], paint: list[str], colors: dict[str, str]) -> Text:
    out = Text()
    for i, (line, p) in enumerate(zip(lines, paint, strict=True)):
        assert len(line) == len(p), (line, p)
        for ch, key in zip(line, p, strict=True):
            out.append(ch, style=colors.get(key, ""))
        if i < len(lines) - 1:
            out.append("\n")
    return out


def title(word: str, colors: list[str]) -> Text:
    import pyfiglet

    art = [ln.rstrip() for ln in pyfiglet.figlet_format(word, font="ansi_shadow", width=200).splitlines() if ln.strip()]
    out = Text()
    for i, ln in enumerate(art):
        out.append(ln, style=f"bold {colors[min(i, len(colors) - 1)]}")
        if i < len(art) - 1:
            out.append("\n")
    return out


def banner(brand: dict, version: str = "0.4.0") -> Group:
    head = Table.grid(padding=(0, 3))
    head.add_column(vertical="middle")
    head.add_column(vertical="middle")
    head.add_row(mark(brand["mark"], brand["paint"], brand["colors"]), title(brand["word"], brand["ramp"]))
    sub = Text.assemble(("  ", ""), (brand["tagline"], f"bold {INK}"), (f"  ·  v{version}", DIM), "\n  ", (brand["words"], DIM))
    return Group(Padding(head, (1, 0, 0, 1)), Padding(sub, (0, 0, 1, 1)))


# ------------------------------------------------------------------------------------------------ views


def table(*cols: str, title: str | None = None, wrap: Iterable[str] = ()) -> Table:
    t = Table(
        box=box.SIMPLE_HEAD,
        header_style=f"bold {INK}",
        title=title,
        title_justify="left",
        title_style=f"bold {INK}",
        pad_edge=False,
        border_style=LINE,
        expand=False,
    )
    for c in cols:
        if c in wrap:
            t.add_column(c, overflow="fold", ratio=1, min_width=12)
        else:
            t.add_column(c, no_wrap=True)
    return t


def kv(rows: list[tuple[str, object]], key_width: int = 14) -> Table:
    t = Table.grid(padding=(0, 2))
    t.add_column(style=DIM, width=key_width, no_wrap=True)
    t.add_column(overflow="fold")
    for k, v in rows:
        t.add_row(k, v if isinstance(v, Text) else Text(str(v), style=INK))
    return t


def h(text: str) -> Text:
    return Text(text, style=f"bold {INK}")


def dim(text: str) -> Text:
    return Text(text, style=DIM)


def state(word: str) -> Text:
    """a state word in its state color: color carries state, never decoration"""
    bad = {"open", "critical", "high", "refused", "blocked", "offline", "failed", "P1", "late", "escalated", "bad"}
    warn = {"waiting", "medium", "claimed", "pending", "buffering", "P2", "updated", "requested", "warn", "approving"}
    good = {"closed", "ok", "online", "succeeded", "completed", "approved", "low", "P3", "passed", "good", "done"}
    style = BAD if word in bad else WARN if word in warn else GOOD if word in good else DIM
    return Text(word, style=style)


BLOCKS = "▁▂▃▄▅▆▇█"


def spark(
    values: list[float], bad_from: int | None = None, lo: float | None = None, hi: float | None = None, color: str = ACCENT
) -> Text:
    lo = min(values) if lo is None else lo
    hi = max(values) if hi is None else hi
    out = Text()
    for i, v in enumerate(values):
        k = 0 if hi == lo else round((v - lo) / (hi - lo) * (len(BLOCKS) - 1))
        out.append(BLOCKS[max(0, min(7, k))], style=BAD if bad_from is not None and i >= bad_from else color)
    return out


def axis(labels: list[tuple[int, str]], width: int) -> Text:
    """time labels under a sparkline, each at its sample's column"""
    row = [" "] * (width + 6)
    for col, lab in labels:
        col = min(col, width - len(lab))
        row[col : col + len(lab)] = list(lab)
    return Text("".join(row).rstrip(), style=DIM)


def bar(frac: float, width: int = 20, color: str = ACCENT) -> Text:
    n = round(frac * width)
    return Text.assemble(("█" * n, color), ("░" * (width - n), LINE))


# ------------------------------------------------------------------------------------------------ screens


class SplashScreen(ModalScreen):
    DEFAULT_CSS = f"""
    SplashScreen {{ align: center middle; background: {CANVAS}; }}
    SplashScreen > Static {{ width: auto; height: auto; padding: 1 4; background: {CANVAS}; }}
    """

    def __init__(self, brand: dict):
        super().__init__()
        self.brand = brand

    def compose(self) -> ComposeResult:
        yield Static(banner(self.brand))

    def on_key(self, event) -> None:
        event.stop()
        self.dismiss()


class HelpScreen(ModalScreen):
    DEFAULT_CSS = f"""
    HelpScreen {{ align: center middle; background: {CANVAS} 60%; }}
    HelpScreen > VerticalScroll {{ width: 74; height: auto; max-height: 90%; padding: 1 3; background: {PANEL};
                                   border: round {ACCENT}; }}
    """

    def __init__(self, text: str):
        super().__init__()
        self.text = text

    def compose(self) -> ComposeResult:
        yield VerticalScroll(Static(self.text))

    def on_key(self, event) -> None:
        event.stop()
        self.dismiss()


def keyed(name: str, keys: list[tuple[str, str, str]]) -> type[DataTable]:
    """a DataTable whose keys act on its selected row and show in the footer only on its tab"""
    binds = [Binding(k, f"app.act('{msg}')", label) for k, label, msg in keys]

    def __init__(self, *a, **kw):
        kw.setdefault("cursor_foreground_priority", "renderable")
        DataTable.__init__(self, *a, **kw)

    return type(name, (DataTable,), {"BINDINGS": binds, "__init__": __init__})


def fill(t: DataTable, cols: list[str], rows: list[list]) -> DataTable:
    t.add_columns(*cols)
    for r in rows:
        t.add_row(*[c if isinstance(c, Text) else Text(str(c)) for c in r])
    return t


class Console(App):
    """The base console: header, numbered tabs, a status line above the footer."""

    PIECE = "piece"
    ENABLE_COMMAND_PALETTE = False
    BRAND: dict = {}
    TABS: list[tuple[str, str]] = []
    HELP = ""
    SITE = "wolfcamp"
    WHERE = ""
    AS = "mreyes"
    CSS = f"""
    Screen {{ background: {CANVAS}; }}
    Header {{ background: {PANEL}; color: {ACCENT}; }}
    Footer {{ background: {PANEL}; }}
    TabbedContent {{ height: 1fr; }}
    Tabs {{ background: {PANEL}; }}
    TabPane {{ padding: 0; }}
    DataTable {{ height: auto; max-height: 50%; background: {CANVAS}; border: round {LINE}; }}
    DataTable:focus {{ border: round {ACCENT}; }}
    DataTable > .datatable--header {{ background: {PANEL}; color: {INK}; text-style: bold; }}
    DataTable > .datatable--cursor {{ background: {ACCENT_SOFT}; }}
    Tree {{ background: {CANVAS}; border: round {LINE}; }}
    Tree:focus {{ border: round {ACCENT}; }}
    .head {{ height: auto; padding: 0 1; }}
    .detail {{ height: 1fr; border: round {LINE}; background: {CANVAS}; padding: 0 1; }}
    .page {{ height: 1fr; border: round {LINE}; padding: 0 1; }}
    .page:focus {{ border: round {ACCENT}; }}
    .col {{ width: 1fr; overflow-x: hidden; padding-right: 3; scrollbar-size-vertical: 1; }}
    .detail, .page {{ scrollbar-size-vertical: 1; }}
    .col > Static, .side > Static {{ width: 100%; }}
    .side {{ width: 46%; }}
    #status {{ height: 1; padding: 0 1; background: {PANEL}; color: {DIM}; }}
    """

    def __init__(self, splash: bool = True):
        super().__init__()
        self.register_theme(THEME)
        self.theme = THEME.name
        self.splash = splash
        self.title = self.PIECE
        tabs = [Binding(str(i), f"tab('{tid}')", label.lower(), show=i <= 5) for i, (tid, label) in enumerate(self.TABS, 1)]
        for b in [
            Binding("q", "quit", "quit"),
            Binding("question_mark", "help", "keys"),
            *tabs,
            Binding("r", "act('refreshed')", "refresh"),
            Binding("slash", "act('filter')", "filter", show=False),
        ]:
            self._bindings.bind(b.key, b.action, b.description, show=b.show)

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(initial=self.TABS[0][0], id="tabs"):
            for i, (tid, label) in enumerate(self.TABS, 1):
                with TabPane(f"{i} {label}", id=tid):
                    yield from self.tab(tid)
        yield Static(id="status")
        yield Footer()

    def tab(self, tid: str) -> ComposeResult:
        yield VerticalScroll(Static(dim("(mockup)")), classes="page")

    def on_mount(self) -> None:
        self.sub_title = self.WHERE
        self.say("ready")
        self.fill()
        if self.splash:
            self.push_screen(SplashScreen(self.BRAND))

    def fill(self) -> None:
        pass

    def say(self, msg: str, style: str = "") -> None:
        line = Text.assemble(
            (self.SITE, f"bold {ACCENT}"),
            ("  ·  ", DIM),
            (self.WHERE, DIM),
            ("  ·  as ", DIM),
            (self.AS, INK),
            ("  ·  ", DIM),
            (msg, style or DIM),
        )
        self.query_one("#status", Static).update(line)

    def action_tab(self, tid: str) -> None:
        self.query_one("#tabs", TabbedContent).active = tid
        self.focus_tab(tid)

    def focus_tab(self, tid: str) -> None:
        pane = self.query_one(f"#{tid}")
        for w in pane.query("*"):
            if w.can_focus:
                w.focus()
                return

    def action_help(self) -> None:
        self.push_screen(HelpScreen(self.HELP))

    def action_act(self, msg: str) -> None:
        self.say(msg, GOOD)
