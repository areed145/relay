"""Sigint's console with the cascade: GLC-301's alert, charted and explained, and the alerts it pulled in."""

from __future__ import annotations

from rich.console import Group
from rich.table import Table
from rich.text import Text
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Static

from . import brands
from . import scenario as S
from .common import BAD, CHART, DIM, GOOD, INK, WARN, Console, axis, bar, dim, fill, h, keyed, kv, spark, state, table

AlertTable = keyed(
    "AlertTable",
    [
        ("t", "real", "labeled real: GLC-301 suction pressure"),
        ("f", "false alarm", "labeled false alarm"),
        ("k", "expected", "labeled expected"),
        ("o", "open only", "showing open alerts only"),
        ("s", "severity", "minimum severity: medium"),
    ],
)
AssetTable = keyed("AssetTable", [("a", "approve", "approved"), ("z", "pause", "paused"), ("x", "explore", "explore")])

ALERTS = [
    ["04:47", Text("high", style=BAD), "alarm", "GLC-301", "suction pressure falling, 36 psig", state("open"), "1"],
    ["04:49", Text("medium", style=WARN), "alert", "GLH-3", "header pressure below band, 862 psig", state("open"), "2"],
    ["04:51", Text("medium", style=WARN), "alert", "W-314", "casing pressure falling, heading starts", state("open"), "2"],
    ["04:52", Text("medium", style=WARN), "alert", "W-316", "injection rate 41% under plan", state("open"), "2"],
    ["04:53", Text("low", style=DIM), "alert", "W-312", "fluid rate down 18% in 15 min", state("open"), "3"],
    ["04:55", Text("low", style=DIM), "alert", "W-317", "fluid rate down 15% in 15 min", state("open"), "3"],
    ["04:39", Text("low", style=DIM), "event", "FCV-305", "output 0% while demand 42%", Text("kept", style=DIM), "-"],
    ["Dec 20", Text("medium", style=WARN), "alert", "GLC-301", "discharge temperature high", state("closed"), "-"],
]


class SigintConsole(Console):
    PIECE = "sigint"
    BRAND = brands.SIGINT
    TABS = [
        ("home", "Home"),
        ("alerts", "Alerts"),
        ("health", "Health"),
        ("assets", "Assets"),
        ("runs", "Runs"),
        ("sinks", "Sinks"),
        ("detectors", "Detectors"),
    ]
    WHERE = "PI wolfcamp-pi01 · scheduler running"
    AS = "tnguyen"

    def tab(self, tid: str):
        if tid == "alerts":
            with Vertical():
                yield Static(id="ahead", classes="head")
                yield AlertTable(id="alerts-t", cursor_type="row")
                with VerticalScroll(classes="detail"):
                    yield Static(id="alert-detail")
        elif tid == "home":
            with VerticalScroll(classes="page"):
                yield Static(id="home-p")
        elif tid == "assets":
            with Vertical():
                yield AssetTable(id="assets-t", cursor_type="row")
                with VerticalScroll(classes="detail"):
                    yield Static(id="asset-detail")
        else:
            yield from super().tab(tid)

    def fill(self) -> None:
        self.query_one("#ahead", Static).update(
            Text.assemble(
                ("8 alerts", f"bold {INK}"),
                ("  ·  6 open  ·  1 correlated group (GLC-301 and 5 downstream)  ·  ", DIM),
                ("filter: site=wolfcamp since=12h", DIM),
            )
        )
        fill(self.query_one("#alerts-t"), ["opened", "severity", "class", "entity", "what changed", "state", "priority"], ALERTS)
        self.query_one("#alert-detail", Static).update(self.detail())
        self.query_one("#home-p", Static).update(self.home())
        fill(
            self.query_one("#assets-t"),
            ["asset", "Lattice id", "monitors", "health", "last pull", "lag"],
            [
                [k, S.E[k], n, hv, "05:02", lag]
                for k, n, hv, lag in [
                    ("GLC-301", 4, Text("41", style=BAD), "4 s"),
                    ("GLH-3", 2, Text("58", style=WARN), "4 s"),
                    ("FCV-305", 2, Text("62", style=WARN), "4 s"),
                    ("W-314", 3, Text("55", style=WARN), "6 s"),
                    ("W-312", 3, Text("77", style=GOOD), "6 s"),
                    ("LPS-3", 2, Text("88", style=GOOD), "5 s"),
                ]
            ],
        )
        self.query_one("#asset-detail", Static).update(dim("GLC-301: 4 monitors, 11 tags"))
        self.say("labeled 3 alerts this shift  ·  thresholds retuned Dec 18")

    def detail(self) -> Group:
        s = S.CASCADE_AT
        charts = Table.grid(padding=(0, 2))
        charts.add_column(style=DIM, no_wrap=True, width=26)
        charts.add_column(no_wrap=True)
        charts.add_column(style=INK, no_wrap=True, justify="right")
        charts.add_row("GLC-301 suction  psig", spark(S.SUCTION, s, lo=28, hi=72), "62 → 36")
        charts.add_row("GLC-301 discharge  psig", spark(S.DISCHARGE, s, lo=800, hi=1300, color=CHART[1]), "1,180 → 860")
        charts.add_row("GLH-3 injection  MMscf/d", spark(S.INJECTION, s, lo=1.7, hi=4.2, color=CHART[2]), "3.62 → 2.02")
        charts.add_row("FCV-305 position  %", spark(S.FCV_POS, s, lo=0, hi=60, color=CHART[3]), "42 → 0")
        charts.add_row("", axis([(0, "04:22"), (16, "04:38"), (41, "05:02")], 41), "")

        why = table("contributing tag", "share", " ", "first moved")
        for tag, frac, t in [
            ("FCV-305.OUT", 0.38, "04:38"),
            ("GLC-301.PT-101 suction", 0.27, "04:40"),
            ("GLC-301.PT-102 discharge", 0.17, "04:41"),
            ("GLH-3.FT-300 injection", 0.12, "04:41"),
            ("V-301.LT-301 level", 0.06, "-"),
        ]:
            why.add_row(tag, f"{frac:.0%}", bar(frac / 0.4, 14), t)

        facts = kv(
            [
                ("alert", Text.assemble(("GLC-301 suction pressure falling  ", f"bold {INK}"), ("high · alarm", BAD))),
                ("entity", Text.assemble(("Gas lift compressor GLC-301  ", INK), (S.E["GLC-301"], DIM))),
                ("monitor", "glc-301-suction  ·  changepoint + robust z, threshold 4.0"),
                ("score", Text.assemble(("9.6", f"bold {BAD}"), ("  (threshold 4.0)", DIM))),
                ("time to limit", Text.assemble(("~11 min", f"bold {WARN}"), (" to the 30 psig low-suction shutdown", DIM))),
                ("signature", "matches 'makeup gas loss' (0.86), seen 2026-03-14 on GLC-301"),
                ("sent", Text.assemble(("relay  sigint.wolfcamp.alert.opened  04:47:12  ", DIM), ("delivered", GOOD))),
                ("label", dim("none yet: t real · f false alarm · k expected")),
            ]
        )
        return Group(facts, Text(""), h("Last 40 minutes"), charts, Text(""), h("Why it fired"), why)

    def home(self) -> Group:
        from .common import banner

        glance = kv(
            [
                ("site", "wolfcamp  ·  PI wolfcamp-pi01, Kusto wolfcamp-adx"),
                ("assets", "214 watched  ·  209 healthy  ·  5 need attention"),
                ("runner", Text.assemble(("running", GOOD), ("  ·  last pass 05:02:04  ·  1.8 s", DIM))),
                ("alerts", Text.assemble(("6 open", BAD), ("  ·  1 alarm, 5 alerts  ·  0 waiting on a label", DIM))),
                ("sinks", Text.assemble(("relay ", INK), ("delivered", GOOD), ("  ·  pi-af ", INK), ("delivered", GOOD))),
            ]
        )
        att = table("needs attention", "health", "why")
        att.add_row("GLC-301", Text("41", style=BAD), "suction pressure falling, alarm open")
        att.add_row("W-314", Text("55", style=WARN), "heading: casing pressure cycling")
        att.add_row("GLH-3", Text("58", style=WARN), "header pressure below band")
        att.add_row("FCV-305", Text("62", style=WARN), "output does not follow demand")
        return Group(banner(self.BRAND), glance, Text(""), att)


if __name__ == "__main__":
    SigintConsole().run()
