"""Dispatch's console with the cascade: the work waiting on the control room, and case 2291 step by step."""

from __future__ import annotations

from rich.console import Group
from rich.table import Table
from rich.text import Text
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Static

from . import brands
from . import scenario as S
from .common import ACCENT, BAD, DIM, GOOD, INK, WARN, Console, bar, dim, fill, h, keyed, kv, state, table

TaskTable = keyed(
    "TaskTable",
    [
        ("c", "claim", "claimed"),
        ("enter", "open", "opened"),
        ("d", "complete", "completed: restore lift gas"),
        ("l", "release", "released"),
        ("o", "hand off", "handed off"),
    ],
)
CaseTable = keyed(
    "CaseTable",
    [
        ("a", "accept", "accepted"),
        ("x", "decline", "declined"),
        ("m", "merge", "merged"),
        ("p", "priority", "priority"),
        ("n", "note", "note added"),
    ],
)


def sla(left: str, frac: float, style: str) -> Text:
    return Text.assemble(bar(frac, 10, style), (" " + left, style))


class DispatchConsole(Console):
    PIECE = "dispatch"
    BRAND = brands.DISPATCH
    TABS = [
        ("home", "Home"),
        ("cases", "Cases"),
        ("tasks", "Tasks"),
        ("queues", "Queues"),
        ("processes", "Processes"),
        ("triggers", "Triggers"),
    ]
    WHERE = "http://dispatch.ops:8100 · role control-room"
    AS = "mreyes"

    def tab(self, tid: str):
        if tid == "home":
            with Vertical():
                yield Static(id="hhead", classes="head")
                yield TaskTable(id="mine", cursor_type="row")
                with VerticalScroll(classes="detail"):
                    yield Static(id="task-detail")
        elif tid == "cases":
            with Vertical():
                yield CaseTable(id="cases-t", cursor_type="row")
                with Horizontal(classes="detail"):
                    with VerticalScroll(classes="col"):
                        yield Static(id="case-steps")
                    with VerticalScroll(classes="col"):
                        yield Static(id="case-side")
        else:
            yield from super().tab(tid)

    def fill(self) -> None:
        self.query_one("#hhead", Static).update(
            Text.assemble(
                ("Waiting on you: 3 tasks", f"bold {INK}"),
                ("  ·  1 claimed  ·  2 in your queues  ·  ", DIM),
                ("1 due in 9 min", f"bold {WARN}"),
            )
        )
        fill(
            self.query_one("#mine"),
            ["case", "priority", "task", "entity", "state", "who", "SLA"],
            [
                ["2291", state("P1"), "Restore lift gas", "GLC-301", state("claimed"), "mreyes", sla("9 min", 0.55, WARN)],
                [
                    "2291",
                    state("P1"),
                    "Field check FCV-305 positioner",
                    "FCV-305",
                    Text("waiting", style=DIM),
                    "field-tech",
                    sla("28 min", 0.1, GOOD),
                ],
                [
                    "2287",
                    state("P3"),
                    "Review scrubber dump cycles",
                    "V-301",
                    Text("waiting", style=DIM),
                    "control-room",
                    sla("3 h", 0.2, GOOD),
                ],
            ],
        )
        form = kv(
            [
                ("seer answer", Text.assemble(("makeup gas lost: FCV-305 closed at 04:38 (positioner)", INK))),
                (
                    "proposal",
                    Text.assemble(
                        ("Helm command 418  ", INK), ("FCV-305 valve.set_position 40%  ", DIM), ("waiting for approval", WARN)
                    ),
                ),
                ("form", "lift gas restored at  ____   header psig  ____   wells shut in  ____"),
                ("next", "Verify wells recover → production-engineering (SLA 2 h)"),
            ]
        )
        self.query_one("#task-detail", Static).update(
            Group(
                Text.assemble(
                    ("Restore lift gas", f"bold {INK}"), ("   case 2291 · step 3 of 5 · ", DIM), ("claimed by mreyes 04:54", INK)
                ),
                dim("Bring GLH-3 header back above 1,050 psig before GLC-301 trips on low suction (30 psig)."),
                Text(""),
                form,
                Text(""),
                dim("c claim · d complete with the form · l release · o hand off · enter opens the case"),
            )
        )

        fill(
            self.query_one("#cases-t"),
            ["case", "priority", "title", "entities", "process", "step", "occurrences", "opened"],
            [
                [
                    "2291",
                    state("P1"),
                    "Gas lift compressor GLC-301 starvation",
                    "GLC-301 +7",
                    "gas-lift-starvation",
                    "3 Restore lift gas",
                    "6",
                    "04:47",
                ],
                ["2290", state("P2"), "W-209 rod pump fluid pound", "W-209", "artificial-lift", "2 Diagnose", "1", "02:15"],
                ["2287", state("P3"), "V-301 dump valve cycling", "V-301", "vessel-upset", "1 Triage", "3", "Dec 20"],
                ["2281", Text("P3", style=DIM), "CTB-2 HVAC bridge offline", "CTB-2", "comms", "closed", "1", "Dec 19"],
            ],
        )
        steps = Table.grid(padding=(0, 2))
        steps.add_column(no_wrap=True)
        steps.add_column(no_wrap=True)
        steps.add_column()
        steps.add_column(no_wrap=True, justify="right")
        for mark, name, who, when in [
            (Text("✓", style=GOOD), "1 Triage", Text.assemble(("mreyes  ", INK), ("accepted, label true", DIM)), "04:51"),
            (Text("✓", style=GOOD), "2 Diagnose", Text.assemble(("agent:seer  ", INK), ("answer attached", DIM)), "04:54"),
            (
                Text("●", style=WARN),
                "3 Restore lift gas",
                Text.assemble(("mreyes  ", INK), ("claimed, due 05:11", WARN)),
                "04:54",
            ),
            (Text("○", style=DIM), "4 Field check FCV-305", dim("field-tech queue, starts with step 3"), ""),
            (Text("○", style=DIM), "5 Verify wells recover", dim("production-engineering"), ""),
        ]:
            steps.add_row(mark, Text(name, style=INK), who, Text(when, style=DIM))
        occ = table("time", "occurrence", "entity")
        for t, a, e in [
            ("04:47", "suction pressure falling (opened the case)", "GLC-301"),
            ("04:49", "header pressure below band", "GLH-3"),
            ("04:51", "casing pressure falling", "W-314"),
            ("04:52", "injection under plan", "W-316"),
            ("04:53", "fluid rate down", "W-312"),
            ("04:55", "fluid rate down", "W-317"),
        ]:
            occ.add_row(t, a, e)
        self.query_one("#case-steps", Static).update(
            Group(
                Text.assemble(("Case 2291  ", f"bold {INK}"), ("P1", BAD), ("  ·  opened 04:47 by trigger sigint-alarms", DIM)),
                Text("Gas lift compressor GLC-301 starvation", style=INK),
                Text(""),
                h("Steps"),
                steps,
                Text(""),
                h("Occurrences"),
                occ,
            )
        )
        ents = table("entity", "Lattice id", "why")
        for tag, why in [
            ("GLC-301", "opened it"),
            ("GLH-3", "occurrence"),
            ("FCV-305", "seer answer"),
            ("W-314", "occurrence"),
            ("W-316", "occurrence"),
        ]:
            ents.add_row(tag, Text(S.E[tag], style=DIM), why)
        feed = table("time", "update")
        for t, u in [
            ("04:56", "kowens: called dpatel, en route to CTB-3, 20 min"),
            ("04:54", "Helm command 418 requested by agent:seer"),
            ("04:54", "seer: makeup gas lost at FCV-305; cited lesson L-112"),
            ("04:51", "mreyes: real, W-314 starting to head"),
        ]:
            feed.add_row(t, u)
        self.query_one("#case-side", Static).update(
            Group(
                h("Entities"),
                ents,
                Text(""),
                h("Updates"),
                feed,
                Text(""),
                kv([("correlation", Text(S.CORR, style=ACCENT)), ("on Relay", "work.wolfcamp.case.* · 9 messages")]),
            )
        )
        self.say("claimed Restore lift gas  ·  case 2291 step 3")

    def prepare(self, tid: str) -> None:
        if tid == "cases":
            self.say("accepted case 2291 at 04:51  ·  label true sent to Sigint", GOOD)


if __name__ == "__main__":
    DispatchConsole().run()
