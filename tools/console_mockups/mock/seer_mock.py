"""Seer's console with the cascade: the diagnose task's answer, the tool calls behind it, and the lesson it cited."""

from __future__ import annotations

from rich.console import Group
from rich.markdown import Markdown
from rich.text import Text
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Static

from . import brands
from . import scenario as S
from .common import ACCENT, DIM, GOOD, INK, WARN, Console, dim, fill, h, keyed, kv, state, table

AnsTable = keyed(
    "AnsTable",
    [
        ("enter", "open", "opened"),
        ("f", "follow up", "follow-up question"),
        ("l", "save lesson", "lesson drafted from answer"),
        ("c", "case", "case 2291"),
    ],
)
LessonTable = keyed("LessonTable", [("n", "new", "new lesson"), ("e", "edit", "edit"), ("x", "retire", "retired")])

ANSWER = """\
**Makeup gas was lost at FCV-305, and the loop is now starving itself.**

1. FCV-305's output fell from 42 % to 0 % between 04:38 and 04:46 while its demand stayed at 42 %. The positioner
   (scada `FCV305_ZT`, not yet joined in Lattice) reports a fault since 04:37.
2. With no makeup gas, GLC-301 suction fell 62 → 36 psig, so discharge and lift gas to GLH-3 fell 44 %.
3. The six wells on GLH-3 now lift less fluid and make less formation gas, GLC-301's other suction source.
   W-314 has started heading.

At the current slope GLC-301 reaches its **30 psig low-suction trip at about 05:13**. A trip would shut in all six wells.

**Proposed:** reopen FCV-305 to 40 % (Helm command 418, waiting for a person's approval), and send a field
technician to the positioner. If FCV-305 does not follow, cut injection to W-316 and W-317 first, as on 2026-03-14.
"""


class SeerConsole(Console):
    PIECE = "seer"
    BRAND = brands.SEER
    TABS = [
        ("home", "Home"),
        ("ask", "Ask"),
        ("answers", "Answers"),
        ("lessons", "Lessons"),
        ("tasks", "Tasks"),
        ("providers", "Providers"),
    ]
    WHERE = "http://seer.ops:8104 · claude-opus-5-5"
    AS = "tnguyen"

    def tab(self, tid: str):
        if tid == "answers":
            with Vertical():
                yield AnsTable(id="ans-t", cursor_type="row")
                with Horizontal(classes="detail"):
                    with VerticalScroll(classes="col"):
                        yield Static(id="ans")
                    with VerticalScroll(classes="side"):
                        yield Static(id="ans-side")
        elif tid == "lessons":
            with Vertical():
                yield LessonTable(id="les-t", cursor_type="row")
                with VerticalScroll(classes="detail"):
                    yield Static(id="les")
        else:
            yield from super().tab(tid)

    def fill(self) -> None:
        fill(
            self.query_one("#ans-t"),
            ["time", "asked by", "question", "entities", "lessons", "confidence"],
            [
                [
                    "04:54",
                    "agent:seer · task Diagnose",
                    "Why is GLC-301 suction falling, and what should we do?",
                    "GLC-301 +3",
                    "L-112",
                    Text("high", style=GOOD),
                ],
                [
                    "04:58",
                    "tnguyen",
                    "Which wells lose the least oil per Mscf of lift gas cut?",
                    "GLH-3 +6",
                    "L-087",
                    Text("medium", style=WARN),
                ],
                [
                    "02:31",
                    "agent:seer · task Diagnose",
                    "W-209 fluid pound: pump off or gas interference?",
                    "W-209",
                    "-",
                    Text("medium", style=WARN),
                ],
            ],
        )
        self.query_one("#ans", Static).update(
            Group(
                Text.assemble(("Answer 04:54  ", f"bold {INK}"), ("case 2291 · task Diagnose · 34 s · 9 tool calls", DIM)),
                Text(""),
                Markdown(ANSWER),
            )
        )
        calls = table("tool call", "neighbor", "ms")
        for c, n, ms in [
            ("get_alert al-7731", "sigint", "88"),
            ("neighbors GLC-301 depth 2", "lattice", "41"),
            ("tag_history FCV-305.OUT, .SP", "sigint", "310"),
            ("last_values FCV-305", "relay", "22"),
            ("search suggestions FCV305", "lattice", "35"),
            ("get_case 2291", "dispatch", "19"),
            ("tag_history GLC-301 PT-101", "sigint", "290"),
            ("preview valve 40 %", "helm", "140"),
            ("request_command FCV-305", "helm", "61"),
        ]:
            calls.add_row(c, n, ms)
        self.query_one("#ans-side", Static).update(
            Group(
                h("Cited"),
                Text.assemble(("L-112  ", ACCENT), ("Makeup gas loss starves GLC-301", INK)),
                dim("from case 1804, 2026-03-14, confirmed by tnguyen"),
                Text(""),
                h("Proposal"),
                Text.assemble(("Helm command 418  ", INK), ("waiting for approval", WARN)),
                dim("Seer may request, never approve."),
                Text(""),
                h("Tool calls"),
                calls,
            )
        )

        fill(
            self.query_one("#les-t"),
            ["lesson", "about", "learned", "from", "cited", "state"],
            [
                ["L-112", "GLC-301, FCV-305, GLH-3", "Makeup gas loss starves GLC-301", "case 1804", "4", state("ok")],
                ["L-087", "GLH-3 wells", "Lift gas response ranking on GLH-3", "tnguyen", "11", state("ok")],
                ["L-131", "W-314", "W-314 heads below 700 Mscf/d injection", "case 2140", "2", state("ok")],
                ["L-040", "V-301", "Scrubber dump valve sticks in cold weather", "dpatel", "6", Text("review", style=WARN)],
            ],
        )
        self.query_one("#les", Static).update(
            Group(
                Text.assemble(
                    ("L-112  Makeup gas loss starves GLC-301", f"bold {INK}"),
                    ("   learned 2026-03-14 · case 1804 · confirmed by tnguyen", DIM),
                ),
                Text(""),
                Markdown(
                    "When FCV-305 closes, GLC-301 loses makeup gas and its suction falls about 2 psig a minute. "
                    "Less lift gas means less formation gas, so the fall speeds up: a **starvation cascade**. "
                    "Reopen FCV-305 first. If it won't open, cut injection to **W-316 and W-317** (lowest oil per "
                    "Mscf, see L-087) to hold GLH-3 above 1,000 psig until the valve is fixed. Don't open chokes "
                    "on heading wells; it loads them up."
                ),
                Text(""),
                kv(
                    [
                        ("entities", ", ".join(f"{t} {S.E[t]}" for t in ["GLC-301", "FCV-305", "GLH-3"])),
                        ("cited by", "answers 04:54 today, Nov 02, Jun 19, Mar 14"),
                        ("on Relay", "agents.wolfcamp.lesson.* when it changes"),
                    ]
                ),
            )
        )
        self.say("answered for task Diagnose  ·  answer sent as agents.wolfcamp.answer.given")


if __name__ == "__main__":
    SeerConsole().run()
