"""Conn's console with the cascade: one screen over all of it, each panel from its owner, every action forwarded."""

from __future__ import annotations

from rich.console import Group
from rich.text import Text
from textual.containers import Grid, Vertical, VerticalScroll
from textual.widgets import Static

from . import brands
from . import scenario as S
from .common import ACCENT, BAD, CHART, DIM, GOOD, INK, LINE, WARN, Console, axis, dim, fill, keyed, kv, spark, state, table

CmdTable = keyed(
    "ConnCmdTable",
    [("a", "approve", "approve forwarded to Helm"), ("x", "reject", "reject forwarded"), ("p", "preview", "preview from Helm")],
)


class ConnPanel(VerticalScroll):
    can_focus = True


class CmdPanel(ConnPanel):
    from textual.binding import Binding

    BINDINGS = [
        Binding("a", "app.act('approve forwarded to Helm')", "approve"),
        Binding("x", "app.act('reject forwarded to Helm')", "reject"),
        Binding("enter", "app.act('opened')", "open"),
    ]


def half(v: list) -> list:
    return v[::2]


class ConnConsole(Console):
    PIECE = "conn"
    BRAND = brands.CONN
    TABS = [
        ("overview", "Overview"),
        ("work", "Work"),
        ("alerts", "Alerts"),
        ("control", "Commands"),
        ("answers", "Answers"),
        ("entities", "Entities"),
        ("messages", "Messages"),
    ]
    WHERE = "http://conn.ops:8090"
    AS = "kowens"
    CSS = (
        Console.CSS
        + f"""
    #grid {{ grid-size: 3 2; grid-columns: 1fr 1fr 1fr; grid-rows: 1fr 1fr; height: 1fr; }}
    ConnPanel {{ border: round {LINE}; padding: 0 1; border-title-color: #f3f1ee; border-title-style: bold;
                 border-subtitle-color: #9fa1ab; }}
    ConnPanel:focus {{ border: round {ACCENT}; }}
    """
    )

    def tab(self, tid: str):
        if tid == "overview":
            with Grid(id="grid"):
                for pid, title, owner in [
                    ("p-alerts", "Alerts", "sigint"),
                    ("p-work", "Work waiting on you", "dispatch"),
                    ("p-cmds", "Commands waiting for approval", "helm"),
                    ("p-trend", "GLC-301 now", "relay · sigint"),
                    ("p-answer", "Latest answer", "seer"),
                    ("p-entity", "GLC-301", "lattice"),
                ]:
                    p = (CmdPanel if pid == "p-cmds" else ConnPanel)(Static(id=pid + "-s"), id=pid)
                    p.border_title = title
                    p.border_subtitle = owner
                    yield p
        elif tid == "control":
            with Vertical():
                yield CmdTable(id="c-t", cursor_type="row")
                with VerticalScroll(classes="detail"):
                    yield Static(id="c-s")
        else:
            yield from super().tab(tid)

    def put(self, pid: str, r) -> None:
        self.query_one(f"#{pid}-s", Static).update(r)

    def fill(self) -> None:
        al = table("", "entity", "what changed", "at", wrap=("what changed",))
        for sev, e, w, t in [
            ("critical", "GLC-301", "suction 36 psig, falling", "04:47"),
            ("medium", "GLH-3", "header below band", "04:49"),
            ("medium", "W-314", "casing pressure falling", "04:51"),
            ("medium", "W-316", "injection under plan", "04:52"),
            ("low", "W-312", "fluid rate down 18%", "04:53"),
            ("low", "W-317", "fluid rate down 15%", "04:55"),
        ]:
            al.add_row(Text("●", style=BAD if sev == "critical" else WARN if sev == "medium" else DIM), e, w, t)
        self.put("p-alerts", Group(Text.assemble(("6 open", BAD), ("  ·  all on case 2291", DIM)), al))

        wk = table("case", "task", "SLA", wrap=("task",))
        wk.add_row(Text("2291 P1", style=BAD), "Restore lift gas  (you)", Text("9 min", style=WARN))
        wk.add_row(Text("2291 P1", style=BAD), "Field check FCV-305", Text("28 min", style=GOOD))
        wk.add_row(Text("2287 P3", style=DIM), "Scrubber dump cycles", Text("3 h", style=GOOD))
        self.put("p-work", Group(wk, Text(""), dim("enter opens · c claim · d complete  → Dispatch")))

        cm = table("cmd", "target", "change", "by", wrap=("change",))
        cm.add_row("418", "FCV-305", "valve 0 → 40%", "agent:seer")
        cm.add_row("419", "W-316", "lift 600 → 350", "tnguyen")
        self.put(
            "p-cmds",
            Group(
                cm,
                Text(""),
                Text.assemble(("Checks pass on 418", GOOD), ("  ·  positioner fault", WARN)),
                Text(""),
                dim("a approve · x reject  → Helm"),
            ),
        )

        tr = kv(
            [
                ("suction", Text.assemble(spark(half(S.SUCTION), S.CASCADE_AT // 2, lo=28, hi=72), ("  36 psig", BAD))),
                (
                    "discharge",
                    Text.assemble(spark(half(S.DISCHARGE), S.CASCADE_AT // 2, lo=800, hi=1300, color=CHART[1]), ("  860", INK)),
                ),
                (
                    "lift gas",
                    Text.assemble(spark(half(S.INJECTION), S.CASCADE_AT // 2, lo=1.7, hi=4.2, color=CHART[2]), ("  2.02", INK)),
                ),
                (
                    "FCV-305",
                    Text.assemble(spark(half(S.FCV_POS), S.CASCADE_AT // 2, lo=0, hi=60, color=CHART[3]), ("  0 %", INK)),
                ),
                ("", axis([(0, "04:22"), (8, "04:38"), (21, "05:02")], 21)),
            ],
            10,
        )
        self.put("p-trend", Group(tr, Text(""), Text.assemble(("Trip at 30 psig in ~11 min", f"bold {WARN}"))))

        self.put(
            "p-answer",
            Group(
                Text("Makeup gas was lost at FCV-305, and the loop is now starving itself.", style=f"bold {INK}"),
                Text(""),
                Text(
                    "FCV-305 went 42 → 0 % from 04:38 with its positioner faulted. GLC-301 reaches its 30 psig trip "
                    "about 05:13. Proposed: reopen FCV-305 to 40 % (command 418) and send a technician.",
                    style=INK,
                ),
                Text(""),
                Text.assemble(("cites L-112", ACCENT), ("  ·  04:54 · 9 tool calls", DIM)),
                dim("? ask a follow-up  → Seer"),
            ),
        )

        rel = table("relation", "entities", wrap=("entities",))
        rel.add_row("part_of", "CTB-3")
        rel.add_row("draws_from", "LPS-3, FCV-305")
        rel.add_row("supplies", "GLH-3 → W-312 … W-317")
        self.put(
            "p-entity",
            Group(
                Text.assemble(("Gas lift compressor  ", INK), (S.E["GLC-301"], DIM)),
                dim("4 records: sap, pi-af, maximo, scada"),
                rel,
                Text(""),
                Text.assemble(("1 review", WARN), (" touches this: FCV305_ZT → FCV-305", DIM)),
            ),
        )

        fill(
            self.query_one("#c-t"),
            ["cmd", "target", "command action", "change", "requested by", "state"],
            [
                ["418", "FCV-305", "valve.set_position", "0 → 40 %", "agent:seer", state("approved")],
                ["419", "W-316", "gaslift.set_rate", "600 → 350 Mscf/d", "tnguyen", state("waiting")],
            ],
        )
        self.put(
            "c",
            Group(
                Text.assemble(
                    ("Command 418  ", f"bold {INK}"), ("approved by kowens 05:02:31", GOOD), ("  ·  Helm is running it", DIM)
                ),
                Text(""),
                kv(
                    [
                        ("you pressed", "a  approve"),
                        ("Conn sent", "POST helm /api/commands/418/approve   as kowens"),
                        ("Helm said", Text.assemble(("200  approved", GOOD), ("  ·  checks passed again at 05:02:31", DIM))),
                        ("next", "opcua-ctb3 ramps FCV-305 to 40 % over 90 s; the result arrives as control.wolfcamp.command.*"),
                    ]
                ),
                Text(""),
                dim("Conn decides nothing: it forwards the action and shows the owner's answer, refusals included."),
            ),
        )
        self.say("6 neighbors answering  ·  refreshed 05:02:04")

    def prepare(self, tid: str) -> None:
        if tid == "control":
            self.say("approve forwarded to Helm  ·  command 418 approved", GOOD)
        if tid == "overview":
            self.query_one("#p-cmds").focus()


if __name__ == "__main__":
    ConnConsole().run()
