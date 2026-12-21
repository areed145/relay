"""Lattice's console with the cascade: what GLC-301 is, what it connects to, and a review waiting on a person."""

from __future__ import annotations

from rich.console import Group
from rich.text import Text
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Static, Tree

from . import brands
from . import scenario as S
from .common import ACCENT, DIM, GOOD, INK, WARN, Console, dim, fill, h, keyed, kv, table

QueueTable = keyed(
    "QueueTable",
    [
        ("s", "same", "decided same thing: FCV305.ZT joins FCV-305"),
        ("d", "different", "decided different"),
        ("k", "skip", "skipped"),
        ("u", "undo", "undone"),
        ("o", "order", "order: impact"),
    ],
)


class NbrTree(Tree):
    from textual.binding import Binding

    BINDINGS = [
        Binding("g", "app.act('go to')", "go to"),
        Binding("e", "app.act('set values')", "set values"),
        Binding("x", "app.act('split off')", "split off"),
        Binding("j", "app.act('join with')", "join with"),
    ]


def ent(tag: str) -> Text:
    return Text.assemble((S.NAME[tag], INK), ("  ", ""), (S.E[tag], DIM))


class LatticeConsole(Console):
    PIECE = "lattice"
    BRAND = brands.LATTICE
    TABS = [
        ("home", "Home"),
        ("queue", "Queue"),
        ("entities", "Entities"),
        ("tree", "Tree"),
        ("neighbors", "Neighbors"),
        ("ontology", "Ontology"),
        ("issues", "Issues"),
        ("history", "History"),
    ]
    WHERE = "http://lattice.wolfcamp:8095"
    SITE = "field"
    AS = "tnguyen"

    def tab(self, tid: str):
        if tid == "neighbors":
            with Horizontal():
                yield NbrTree("GLC-301", id="nbrs", classes="side")
                with VerticalScroll(classes="detail"):
                    yield Static(id="nbr-side")
        elif tid == "queue":
            with Vertical():
                yield Static(id="qhead", classes="head")
                yield QueueTable(id="q-t", cursor_type="row")
                with VerticalScroll(classes="detail"):
                    yield Static(id="pair")
        else:
            yield from super().tab(tid)

    def fill(self) -> None:
        t = self.query_one("#nbrs", Tree)
        t.show_root = True
        t.root.set_label(Text.assemble(("GLC-301 ", f"bold {INK}"), ("Gas lift compressor", DIM)))
        t.root.expand()

        def group(label: str, items: list[tuple[str, str]], open_: bool = True):
            g = t.root.add(Text(label, style=f"bold {ACCENT}"), expand=open_)
            for tag, note in items:
                g.add(Text.assemble((tag + " ", INK), (note, DIM)), allow_expand=False)
            return g

        group("part_of →", [("CTB-3", "Central tank battery 3")])
        group("← part_of", [("V-301", "Suction scrubber"), ("FCV-305", "Makeup gas valve")])
        group("draws_from →", [("LPS-3", "LP separator, formation gas"), ("FCV-305", "sales line makeup")])
        g = t.root.add(Text("supplies →", style=f"bold {ACCENT}"), expand=True)
        hdr = g.add(Text.assemble(("GLH-3 ", INK), ("Gas lift header", DIM)), expand=True)
        sub = hdr.add(Text("supplies →", style=f"bold {ACCENT}"), expand=True)
        for w in S.WELLS:
            sub.add(Text.assemble((w + " ", INK), ("lift gas", DIM)), allow_expand=False)
        group("located_in →", [("CTB-3 pad", "32.0412, -103.2287")])
        t.move_cursor(t.root)

        recs = table("record source", "key", "name", "updated")
        for r in [
            ("sap", "10004471", "COMPRESSOR, GAS LIFT, 1340HP", "Dec 02"),
            ("pi-af", "\\\\CTB3\\GLC-301", "GLC-301", "today 03:00"),
            ("maximo", "EQ-77812", "GLC 301 Ariel JGK/4 gas lift", "Nov 28"),
            ("scada", "CTB3_GLC301", "GLC301 UNIT", "today 03:00"),
        ]:
            recs.add_row(*r)
        ids = kv(
            [
                ("tag", "GLC-301"),
                ("serial", "F-38817 (Ariel), unique"),
                ("sap_equipment", "10004471"),
                ("maximo_asset", "EQ-77812"),
            ],
            16,
        )
        vals = kv(
            [
                ("entity kind", "equipment / compressor"),
                ("rated", "1,340 hp  ·  4.5 MMscf/d"),
                ("low suction trip", "30 psig  (from sap, wins over scada's 25)"),
                ("installed_at", "CTB-3 since 2021-06-10"),
            ],
            16,
        )
        events = table("when", "event", "by")
        events.add_row("Dec 18", "scada record joined (0.97, auto)", "scoring")
        events.add_row("Nov 28", "maximo EQ-77812 joined", "tnguyen")
        events.add_row("2021-06", "minted from sap 10004471", "sync")
        self.query_one("#nbr-side", Static).update(
            Group(
                Text.assemble(("Gas lift compressor GLC-301", f"bold {INK}"), ("   ", ""), (S.E["GLC-301"], ACCENT)),
                dim("equipment · namespace field · 4 records · 9 relations · nothing in dispute"),
                Text(""),
                ids,
                Text(""),
                vals,
                Text(""),
                h("Records"),
                recs,
                h("History"),
                events,
                Text(""),
                dim("Referenced by: Sigint alert (04:47), Dispatch case 2291, Helm command 418, 1 Seer lesson"),
            )
        )

        self.query_one("#qhead", Static).update(
            Text.assemble(
                ("3 suggestions", f"bold {INK}"), ("  ·  sort: impact  ·  ", DIM), ("1 touches an open case", "bold " + WARN)
            )
        )
        fill(
            self.query_one("#q-t"),
            ["#", "score", "one side", "kind", "the other", "kind ", "evidence"],
            [
                [
                    "1",
                    Text("0.91", style=GOOD),
                    "scada FCV305_ZT",
                    "instrument",
                    "FCV-305 Makeup gas valve",
                    "valve",
                    "tag pattern, same skid, loop 305",
                ],
                [
                    "2",
                    Text("0.74", style=WARN),
                    "maximo EQ-80114",
                    "equipment",
                    "V-301 Suction scrubber",
                    "vessel",
                    "name 0.81, serial missing",
                ],
                ["3", Text("0.58", style=WARN), "pi-af \\\\CTB3\\W-318", "well", "W-317", "well", "name 0.66, API differs"],
            ],
        )
        pair = table("field", "scada FCV305_ZT", "FCV-305 (sap 10006120, pi-af, maximo)", "match")
        for f, a, b, m in [
            ("name", "FCV305 POSITION XMTR", "Makeup gas valve FCV-305", Text("0.72", style=WARN)),
            ("loop", "305", "305", Text("same", style=GOOD)),
            ("skid", "CTB3-GLC301-SKID", "CTB3-GLC301-SKID", Text("same", style=GOOD)),
            ("entity kind", "instrument", "valve", Text("part_of fits", style=GOOD)),
            ("serial", "DVC6200 24A7713", "-", dim("one side only")),
        ]:
            pair.add_row(f, a, b, m)
        self.query_one("#pair", Static).update(
            Group(
                Text.assemble(
                    ("Suggestion 1  ", f"bold {INK}"),
                    ("score 0.91  ", GOOD),
                    ("·  proposed: scada FCV305_ZT is part_of FCV-305, not a new entity", DIM),
                ),
                Text(""),
                pair,
                Text(""),
                Text.assemble(
                    ("Why it matters now  ", f"bold {INK}"),
                    (
                        "FCV-305 is the target of Helm command 418 and in Dispatch case 2291. Joining puts the "
                        "positioner's readings on the same Lattice id, so Sigint and Seer see them together.",
                        DIM,
                    ),
                ),
                Text(""),
                dim("s same thing · d different · k skip · u undo"),
            )
        )
        self.say("decided 2 pairs today  ·  last sync pi-af 03:00 ok, scada 03:00 ok")

    def prepare(self, tid: str) -> None:
        if tid == "neighbors":
            self.query_one("#nbrs").focus()


if __name__ == "__main__":
    LatticeConsole().run()
