"""Helm's console with the cascade: Seer's request to reopen the makeup gas valve, waiting for a person's approval."""

from __future__ import annotations

from rich.console import Group
from rich.table import Table
from rich.text import Text
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Static

from . import brands
from . import scenario as S
from .common import ACCENT, BAD, DIM, GOOD, INK, WARN, Console, dim, fill, h, keyed, kv, state, table

CmdTable = keyed(
    "CmdTable",
    [
        ("a", "approve", "approved command 418  ·  adapter running"),
        ("x", "reject", "rejected"),
        ("p", "preview", "preview: no side effects"),
        ("enter", "open", "opened"),
    ],
)
AuditTable = keyed("AuditTable", [("v", "verify chain", "chain verified: 18,204 rows, no breaks"), ("e", "export", "exported")])

OK = Text("✓", style=GOOD)


class HelmConsole(Console):
    PIECE = "helm"
    BRAND = brands.HELM
    TABS = [
        ("home", "Home"),
        ("commands", "Commands"),
        ("policies", "Policies"),
        ("interlocks", "Interlocks"),
        ("adapters", "Adapters"),
        ("audit", "Audit log"),
    ]
    WHERE = "http://helm.wolfcamp:8102"
    AS = "kowens (approver)"

    def tab(self, tid: str):
        if tid == "home":
            with Vertical():
                yield Static(id="hhead", classes="head")
                yield CmdTable(id="wait", cursor_type="row")
                with Horizontal(classes="detail"):
                    with VerticalScroll(classes="col"):
                        yield Static(id="cmd-left")
                    with VerticalScroll(classes="col"):
                        yield Static(id="cmd-right")
        elif tid == "audit":
            with Vertical():
                yield AuditTable(id="audit-t", cursor_type="row")
                with VerticalScroll(classes="detail"):
                    yield Static(id="audit-d")
        else:
            yield from super().tab(tid)

    def fill(self) -> None:
        self.query_one("#hhead", Static).update(
            Text.assemble(
                ("Waiting for approval: 2", f"bold {INK}"),
                ("  ·  1 blocked in the last hour  ·  ", DIM),
                ("you can approve 2", GOOD),
                ("  ·  never your own requests", DIM),
            )
        )
        fill(
            self.query_one("#wait"),
            ["cmd", "target", "command action", "change", "requested by", "case", "state", "waiting"],
            [
                ["418", "FCV-305", "valve.set_position", "0 → 40 %", "agent:seer", "2291", state("waiting"), "8 min"],
                ["419", "W-316", "gaslift.set_rate", "600 → 350 Mscf/d", "tnguyen", "2291", state("waiting"), "7 min"],
                ["417", "W-314", "choke.set_position", "32 → 64 /64ths", "mreyes", "2291", state("blocked"), "-"],
            ],
        )
        facts = kv(
            [
                ("command", Text.assemble(("418  ", f"bold {INK}"), ("valve.set_position  position=40 %  ramp=90 s", INK))),
                ("target", Text.assemble(("Makeup gas valve FCV-305  ", INK), (S.E["FCV-305"], DIM))),
                ("requested", Text.assemble(("agent:seer", INK), (" at 04:54 for case 2291, task Restore lift gas", DIM))),
                ("reason", "Reopen makeup gas so GLC-301 suction recovers before its 30 psig trip (lesson L-112)."),
                (
                    "policy",
                    Text.assemble(("makeup-gas-valves", INK), ("  ·  one approver, role approver, not the requester", DIM)),
                ),
            ],
            12,
        )
        checks = Table.grid(padding=(0, 2))
        checks.add_column(no_wrap=True)
        checks.add_column()
        checks.add_column(style=DIM)
        for ok, what, detail in [
            (OK, "limit  position ≤ 60 %", "40 %"),
            (OK, "limit  step ≤ 40 % per 5 min", "40 %"),
            (OK, "interlock  sales line pressure > 900 psig", "1,042 psig"),
            (OK, "interlock  GLC-301 not in shutdown", "running, 36 psig suction"),
            (OK, "interlock  no lockout on FCV-305", "none"),
            (Text("!", style=WARN), "positioner fault active", "valve may not follow; field check is case step 4"),
        ]:
            checks.add_row(ok, what, detail)
        self.query_one("#cmd-left", Static).update(
            Group(facts, Text(""), h("Checks at request time"), checks, dim("checked again right before the adapter runs"))
        )
        prev = kv(
            [
                ("adapter", "opcua-ctb3  ·  dry run, no side effects"),
                ("would write", "ns=2;s=CTB3.FCV305.SP  0.0 → 40.0, ramped over 90 s"),
                ("then expect", "FCV305.ZT follows within 5 %, GLC-301 suction above 45 psig in ~6 min"),
                ("if it fails", "no retry; command goes failed and the case is told"),
            ],
            12,
        )
        other = table("other open commands on FCV-305", "state")
        other.add_row("none", "")
        self.query_one("#cmd-right", Static).update(
            Group(
                h("Preview"),
                prev,
                Text(""),
                other,
                Text(""),
                Text.assemble(
                    ("a", f"bold {ACCENT}"),
                    (" approve   ", INK),
                    ("x", f"bold {ACCENT}"),
                    (" reject   ", INK),
                    ("p", f"bold {ACCENT}"),
                    (" preview again", INK),
                ),
                dim("Every event here goes out on Relay as control.wolfcamp.command.*"),
            )
        )

        rows = []
        for i, t, cmd, ev, by, hsh in [
            (18204, "04:56:47", "417", "blocked", "helm", "9e41…c07a"),
            (18203, "04:56:47", "417", "requested", "mreyes", "51d2…88e0"),
            (18202, "04:55:30", "419", "requested", "tnguyen", "a7c3…1f42"),
            (18201, "04:54:22", "418", "previewed", "helm", "0b8e…d913"),
            (18200, "04:54:22", "418", "requested", "agent:seer", "f210…6ab5"),
            (18199, "Dec 20 16:10", "416", "succeeded", "opcua-ctb3", "77aa…02c1"),
            (18198, "Dec 20 16:09", "416", "approved", "kowens", "3c5f…e9d4"),
        ]:
            rows.append([str(i), t, cmd, state(ev), by, Text(hsh, style=DIM), Text("✓ chained", style=GOOD)])
        rows.sort(key=lambda r: int(r[0]), reverse=True)
        fill(self.query_one("#audit-t"), ["row", "time", "cmd", "event", "by", "hash", "chain"], rows)
        self.query_one("#audit-d", Static).update(
            Group(
                Text.assemble(("Row 18204  ", f"bold {INK}"), ("command 417 blocked", BAD)),
                kv(
                    [
                        ("reason", "limit choke-max: position ≤ 48 /64ths on wells with heading alerts; asked 64"),
                        ("requested by", "mreyes at 04:56:47"),
                        ("previous hash", "51d2…88e0  (row 18203)"),
                        ("on Relay", "control.wolfcamp.command.blocked  ·  delivered 04:56:47"),
                    ]
                ),
                Text(""),
                dim("Insert-only: nothing in this log is ever updated or deleted."),
            )
        )
        self.say("previewed command 418  ·  no side effects")

    def prepare(self, tid: str) -> None:
        if tid == "audit":
            self.say("chain verified: 18,204 rows, no breaks", GOOD)


if __name__ == "__main__":
    HelmConsole().run()
