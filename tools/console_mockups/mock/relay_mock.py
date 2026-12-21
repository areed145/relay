"""Relay's console with the cascade: every message under one correlation, and the sites and sources carrying it."""

from __future__ import annotations

import json

from rich.console import Group
from rich.syntax import Syntax
from rich.text import Text
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Static

from . import brands
from . import scenario as S
from .common import ACCENT, BAD, CANVAS, DIM, GOOD, INK, WARN, Console, dim, fill, h, keyed, kv, spark, state, table

MsgTable = keyed(
    "MsgTable",
    [
        ("c", "same correlation", "showing correlation …F2G3H"),
        ("e", "envelope", "envelope shown"),
        ("p", "replay", "replay: 14 messages from 04:47 to consumer conn-dev"),
        ("f", "follow", "following new messages"),
    ],
)

MSGS = [
    ("04:47:12", "sigint.wolfcamp.alert.opened", "sigint@wolfcamp", "GLC-301", "GLC-301 suction pressure falling"),
    ("04:47:13", "work.wolfcamp.case.opened", "dispatch@hub", "GLC-301", "case 2291, P1, gas-lift-starvation"),
    ("04:47:13", "work.wolfcamp.task.created", "dispatch@hub", "GLC-301", "triage → control-room"),
    ("04:49:30", "sigint.wolfcamp.alert.opened", "sigint@wolfcamp", "GLH-3", "header pressure below band"),
    ("04:49:31", "work.wolfcamp.case.repeated", "dispatch@hub", "GLH-3", "occurrence 2 on case 2291"),
    ("04:50:05", "work.wolfcamp.task.claimed", "dispatch@hub", "GLC-301", "triage by mreyes"),
    ("04:51:38", "sigint.wolfcamp.alert.opened", "sigint@wolfcamp", "W-314", "casing pressure falling"),
    ("04:51:40", "work.wolfcamp.case.triaged", "dispatch@hub", "GLC-301", "accepted, label true"),
    ("04:51:41", "work.wolfcamp.task.claimed", "dispatch@hub", "GLC-301", "diagnose by agent:seer"),
    ("04:54:20", "agents.wolfcamp.answer.given", "seer@hub", "GLC-301 FCV-305", "makeup gas lost at FCV-305"),
    ("04:54:21", "work.wolfcamp.task.completed", "dispatch@hub", "GLC-301", "diagnose, result attached"),
    ("04:54:22", "control.wolfcamp.command.requested", "helm@wolfcamp", "FCV-305", "cmd 418 valve.set_position 40"),
    ("04:56:47", "control.wolfcamp.command.blocked", "helm@wolfcamp", "W-314", "cmd 417 choke over limit"),
    ("04:58:10", "sigint.wolfcamp.alert.updated", "sigint@wolfcamp", "GLC-301", "severity high → critical"),
]


class RelayConsole(Console):
    PIECE = "relay"
    BRAND = brands.RELAY
    TABS = [
        ("home", "Home"),
        ("messages", "Messages"),
        ("sources", "Sources"),
        ("values", "Last values"),
        ("kinds", "Kinds"),
        ("dead", "Dead letters"),
        ("sites", "Sites"),
    ]
    WHERE = "leaf wolfcamp → hub nats://hub.ops:4222"
    AS = "mreyes"

    def tab(self, tid: str):
        if tid == "messages":
            with Vertical():
                yield Static(id="mhead", classes="head")
                yield MsgTable(id="msgs", cursor_type="row")
                with Horizontal(classes="detail"):
                    with VerticalScroll(classes="col"):
                        yield Static(id="env")
                    with VerticalScroll(classes="col"):
                        yield Static(id="deliv")
        elif tid == "home":
            with VerticalScroll(classes="page"):
                yield Static(id="home-p")
        else:
            yield from super().tab(tid)

    def fill(self) -> None:
        self.query_one("#mhead", Static).update(
            Text.assemble(
                ("14 messages", f"bold {INK}"),
                ("  ·  correlation ", DIM),
                (S.CORR, ACCENT),
                ("  ·  from sigint.wolfcamp.alert.opened 04:47:12, 15 min", DIM),
            )
        )
        rows = []
        for t, subj, src, ents, what in MSGS:
            d, site, kind, ev = subj.split(".")
            subj_t = Text.assemble(
                (d + ".", INK),
                (site + ".", DIM),
                (kind + ".", INK),
                (ev, ACCENT if ev in ("opened", "requested", "given") else BAD if ev == "blocked" else INK),
            )
            rows.append([t, subj_t, src, ents, what])
        fill(self.query_one("#msgs"), ["time", "subject", "source", "entities", "data"], rows)
        env = {
            "id": "01JFQ8M3K7A2ZB4C9D0E1F2G3H",
            "source": {"service": "sigint", "site": "wolfcamp"},
            "kind": "sigint.alert.opened",
            "schema": "sigint.alert.opened/2",
            "time": "2026-12-21T04:47:11.6-06:00",
            "sent": "2026-12-21T04:47:12.0-06:00",
            "entities": [S.E["GLC-301"]],
            "correlation": S.CORR,
            "data": {
                "alert": "al-7731",
                "severity": "high",
                "class": "alarm",
                "monitor": "glc-301-suction",
                "score": 9.6,
                "details": {"top": ["FCV-305.OUT", "GLC-301.PT-101"], "time_to_limit_s": 660},
            },
        }
        self.query_one("#env", Static).update(
            Group(
                h("Envelope"),
                Syntax(json.dumps(env, indent=2), "json", theme="github-dark", background_color=CANVAS, word_wrap=True),
            )
        )
        dl = table("consumer", "state", "acked", "lag")
        for c, st, ack, lag in [
            ("dispatch-triggers", "delivered", "04:47:12.9", "0"),
            ("seer-context", "delivered", "04:47:13.1", "0"),
            ("conn (HTTP read)", "read", "04:47:15", "-"),
            ("notify-bridge", "delivered", "04:47:13.4", "0"),
            ("pi-writeback", "retrying", "attempt 2", "3"),
        ]:
            dl.add_row(c, state("ok") if st == "delivered" else Text(st, style=WARN if st == "retrying" else DIM), ack, lag)
        path = Text.assemble(
            ("sigint@wolfcamp", INK),
            ("  →  ", DIM),
            ("leaf wolfcamp", INK),
            ("  →  ", DIM),
            ("hub", INK),
            ("   0.41 s end to end, schema checked", DIM),
        )
        self.query_one("#deliv", Static).update(
            Group(
                h("Path"),
                path,
                Text(""),
                h("Deliveries"),
                dl,
                Text(""),
                h("Page"),
                dim("notify-bridge paged kowens and mreyes at 04:47:14"),
                dim("link: conn /m/#/case/2291"),
            )
        )
        self.query_one("#home-p", Static).update(self.home())
        self.say("following new messages  ·  hub link up 41 d")

    def home(self) -> Group:
        from .common import banner

        rate = [38, 41, 40, 39, 42, 40, 41, 43, 40, 39, 41, 44, 52, 61, 66, 70, 68, 72, 69, 71]
        glance = kv(
            [
                ("node", "leaf wolfcamp  ·  hub link up 41 d  ·  buffer 0 messages"),
                ("rate", Text.assemble(spark(rate), ("  71 msg/s  (40 normal)", INK))),
                (
                    "sources",
                    Text.assemble(
                        ("12 online", GOOD), ("  ·  1 offline: ", DIM), ("hvac-bridge@ctb2", BAD), (" since Dec 19", DIM)
                    ),
                ),
                ("dead letters", Text.assemble(("0 new", GOOD), ("  ·  3 kept from Dec 17", DIM))),
                ("kinds", "48 registered  ·  64 schema versions"),
            ]
        )
        busy = table("busiest subjects, 15 min", "messages", "consumers")
        for s, n, c in [
            ("opcua.wolfcamp.state.changed", "38,410", "2"),
            ("sigint.wolfcamp.alert.*", "9", "4"),
            ("work.wolfcamp.case.*", "6", "3"),
            ("control.wolfcamp.command.*", "2", "3"),
            ("agents.wolfcamp.answer.given", "1", "2"),
        ]:
            busy.add_row(s, n, c)
        return Group(banner(self.BRAND), glance, Text(""), busy)


if __name__ == "__main__":
    RelayConsole().run()
