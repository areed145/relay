"""Each piece's terminal logo mark and wordmark colors: the only place brand colors appear.

Lattice's and Sigint's are copied from their consoles (src/<piece>/console.py). The other five are drawn here from
each repo's docs/stylesheets/brand.css and logo, in the same seven-line, nineteen-column format.
"""

from __future__ import annotations

from .common import ramp


def _pad(lines: list[str], w: int = 19) -> list[str]:
    for ln in lines:
        assert len(ln) <= w, (len(ln), ln)
    return [ln.ljust(w) for ln in lines]


def _paint(lines: list[str], classes: dict[str, str], overrides: list[tuple[int, int, int, str]] = ()) -> list[str]:
    """a paint string per line from character classes, then (row, from, to, key) overrides"""
    out = []
    for ln in lines:
        out.append("".join(next((k for k, chars in classes.items() if ch in chars), " ") for ch in ln))
    for r, a, b, k in overrides:
        row = list(out[r])
        for i in range(a, b):
            if lines[r][i] != " ":
                row[i] = k
        out[r] = "".join(row)
    return out


LATTICE = {
    "word": "LATTICE",
    "tagline": "Entity resolution and relationships",
    "words": "records · identifiers · entities · relations · any domain",
    "mark": [
        "─┼───┼───┼───┼───┼─",
        " │ ○⣀│   │  (○━○)│ ",
        " │ ⢸⠈⠑⠦⣄ │ ⡠⠊│   │ ",
        " │ ⢸ │  ⢙●⠮⠤⠤⠤⠤○ │ ",
        " │ ⢸ ⢀⡤⠖⠉│   ⡠⠊  │ ",
        " │ ○⠾⠥⠤⠤⠤⠤⠤○⠊│   ● ",
        "─┼───┼───┼───┼───┼─",
    ],
    "paint": [
        "ggggggggggggggggggg",
        " g ccg   g  yyyyyg ",
        " g ccccc g ccg   g ",
        " g c g  chcccccc g ",
        " g c ccccg   cc  g ",
        " g ccccccccccg   l ",
        "ggggggggggggggggggg",
    ],
    "colors": {"g": "#4a3d78", "c": "#f4ecd0", "h": "bold #9b7bf7", "y": "bold #ffcf3a", "l": "bold #a98bff"},
    "ramp": ["#dbe4ee", "#b4c3d3", "#8aa6c4", "#5b8fe0", "#6d5ff0", "#9b7bf7"],
}

SIGINT = {
    "word": "SIGINT",
    "tagline": "Behavior over time",
    "words": "normal · changed · why · what comes next",
    "mark": [
        "◦─┄──╌───┄───╌─┄──◦",
        "│     ⣠⠴⠒│⠒⠲⢤⡀    │",
        "│    ⡼⠁⢠⠴│⠲[●]⡄   │",
        "│    ⡇───┼━━━╸⡇   │",
        "│    ⢧ ⠹⢤│⣠⠼⠁⢠⠇   │",
        "│    ⠈⠳⢤⣀│⣀⣠⠴⠋  ● │",
        "╰─╌──┄───╌───┄─╌──╯",
    ],
    "paint": [
        "bbbbbbbbbbbbbbbbbbb",
        "b     rrrxrrrr    b",
        "b    rrrrxrLCLr   b",
        "b    rxxxxssssr   b",
        "b    r rrxrrrrr   b",
        "b    rrrrxrrrr  A b",
        "bbbbbbbbbbbbbbbbbbb",
    ],
    "colors": {
        "b": "#8a8570",
        "r": "#5f9e2a",
        "x": "#a8ff3e",
        "s": "bold #f2ffc4",
        "L": "bold #c8ff4d",
        "C": "bold #f2ffc4",
        "A": "bold #ffa31a",
    },
    "ramp": ["#f2ffc4", "#c8ff4d", "#a8ff3e", "#94e03a", "#76b82e", "#5f9e2a"],
}

# Relay: the field switchboard, a riveted jack field with patch cords between lit jacks.
_relay = _pad(
    [
        "◘═════════════════◘",
        "║ ◎ ◉ ◎ ◎ ◎ ◉ ◎ ◎ ║",
        "║ ┆ ╰─╮ ┆ ╭─╯ ┆ ┆ ║",
        "║ ┆ ╭─┼─┼─╯ ┆ ┆ ┆ ║",
        "║ ◎ ◉ ◎ ◉ ◎ ◎ ◎ ◎ ║",
        "║ ▪ ▪ ▪ ▪ ▪ ▪ ▪ ● ║",
        "◘═════════════════◘",
    ]
)
RELAY = {
    "word": "RELAY",
    "tagline": "Messages, reliably",
    "words": "envelopes · subjects · schemas · replay · dead letters",
    "mark": _relay,
    "paint": _paint(
        _relay,
        {"f": "═║", "r": "◘", "j": "◎", "l": "◉", "c": "╭╮╰╯─┼", "g": "┆", "p": "▪", "L": "●"},
        [(2, 0, 19, "c"), (3, 0, 19, "k")],
    ),
    "colors": {
        "f": "#6b6f78",
        "r": "#b8913a",
        "j": "#c9c2a8",
        "l": "bold #36e8ff",
        "c": "#f0975a",
        "k": "#e9c46a",
        "g": "#3a3d44",
        "p": "#e9c46a",
        "L": "bold #36e8ff",
    },
    "ramp": ramp("#f0975a", "#e9c46a", "#36e8ff"),
}
RELAY["paint"] = [
    p
    if i not in (2, 3)
    else "".join(
        ("g" if ch == "┆" else ("f" if ch == "║" else k)) if ch != " " else " " for ch, k in zip(_relay[i], p, strict=True)
    )
    for i, p in enumerate(RELAY["paint"])
]

# Dispatch: a work board of T-cards in a stenciled steel case, one urgent card pulled from its slot.
_dispatch = _pad(
    [
        "▛▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▜",
        "▌ ▀█▀ ▀█▀ ┄┄┄ ▀█▀ ▐",
        "▌ ▀█▀ ▀█▀ ▛▀▜ ▀█▀ ▐",
        "▌ ▀█▀ ▀█▀ ▌!▐ ▀█▀ ▐",
        "▌ ▀█▀ ▀█▀ ▙▄▟ ▀█▀ ▐",
        "▌ ▔▔▔ ▔▔▔ ▔▔▔ ▔●  ▐",
        "▙▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▟",
    ]
)
DISPATCH = {
    "word": "DISPATCH",
    "tagline": "Who does what, and by when",
    "words": "cases · tasks · queues · SLAs · processes",
    "mark": _dispatch,
    "paint": [
        "sssssssssssssssssss",
        "s ccc ccc ooo ccc s",
        "s ccc ccc uuu ccc s",
        "s ccc ccc uuu ccc s",
        "s ccc ccc uuu ccc s",
        "s ttt ttt ttt tL  s",
        "sssssssssssssssssss",
    ],
    "colors": {"s": "#8a4a2e", "c": "#efe6cc", "t": "#b8913a", "L": "bold #ff4b3a", "u": "bold #ff4b3a", "o": "#5a5d64"},
    "ramp": ramp("#c4754f", "#b8913a", "#ff4b3a"),
}

# Helm: a brass engine-order telegraph in a walnut case, its handle set and a green lamp lit.
_helm = _pad(
    [
        "╭─────────────────╮",
        "│   ⢀⡠⠔⠒⠒⠒⠒⠒⠢⢄⡀   │",
        "│ ⢀⠎ ┊ ┊ ┊ ┊ ┊ ⠱⡀ │",
        "│ ⡇ ⠈⠢⡀  ┊  ⢀⠔⠁ ⢸ │",
        "│ ⢣    ⠈⠢◉⠔⠁   ⡜ │",
        "│  ⠑⠤⣀⣀⣀⣀⣀⣀⣀⠤⠊ ● │",
        "╰─────────────────╯",
    ]
)
HELM = {
    "word": "HELM",
    "tagline": "Changing the world safely",
    "words": "commands · policies · approvals · interlocks · audit log",
    "mark": _helm,
    "paint": _paint(
        _helm, {"w": "╭╮╰╯─│", "b": "⢀⡠⠔⠒⠢⢄⡀⠎⠱⡇⢸⢣⡜⠑⠤⣀⠊", "t": "┊", "L": "●", "h": "◉"}, [(3, 4, 15, "a"), (4, 5, 13, "a")]
    ),
    "colors": {"w": "#6b4a2e", "b": "#e0b860", "t": "#8a7a5a", "L": "bold #3be86a", "h": "bold #f5f0e0", "a": "bold #f5f0e0"},
    "ramp": ramp("#7fa39d", "#b8913a", "#3be86a"),
}
# the handle points to one order; keep the dial's ticks dim
HELM["paint"][3] = "".join("t" if ch == "┊" else k for ch, k in zip(_helm[3], HELM["paint"][3], strict=True))

# Seer: a brass-ringed lens in a black crinkle case, a glowing eye behind the iris.
_seer = _pad(
    [
        "▛▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▜",
        "▌     ⢀⡴⠚⠉⠉⠓⢦⡀    ▐",
        "▌    ⢰⠃ ⣠⣤⣄ ⠘⡆   ▐",
        "▌    ⡇ ⣾⣿◉⣿⣷ ⢸   ▐",
        "▌    ⠸⡄ ⠙⠛⠋ ⢠⠇   ▐",
        "▌     ⠈⠳⢤⣀⣀⡤⠞⠁  ● ▐",
        "▙▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▟",
    ]
)
SEER = {
    "word": "SEER",
    "tagline": "Reasoning and lessons",
    "words": "questions · answers · lessons · tool calls · providers",
    "mark": _seer,
    "paint": _paint(_seer, {"k": "▛▀▜▌▐▙▄▟", "b": "⢀⡴⠚⠉⠓⢦⡀⢰⠃⠘⡆⡇⢸⠸⡄⢠⠇⠈⠳⢤⣀⡤⠞⠁", "i": "⣠⣤⣄⣾⣿⣷⠙⠛⠋", "e": "◉", "L": "●"}),
    "colors": {"k": "#4a4540", "b": "#d9ad55", "i": "#a8186b", "e": "bold #ff1d9b", "L": "bold #ff1d9b"},
    "ramp": ramp("#a89670", "#b8913a", "#ff1d9b"),
}

# Conn: a four-pane console screen in a riveted aluminum case, one pane for each piece.
_conn = _pad(
    [
        "◘═════════════════◘",
        "║ ┌──────┬──────┐ ║",
        "║ │▁▃▅▃▂▅│ ▮▮▯▮ │ ║",
        "║ ├──────┼──────┤ ║",
        "║ │ ≡≡≡≡ │ ◆──○ │ ║",
        "║ └──────┴──────┘●║",
        "◘═════════════════◘",
    ]
)
CONN = {
    "word": "CONN",
    "tagline": "One screen over all of it",
    "words": "panels · alerts · work · commands · answers · entities",
    "mark": _conn,
    "paint": _paint(
        _conn,
        {"a": "═║", "r": "◘", "s": "┌┐└┘─┬┴├┤┼│", "L": "●"},
        [(2, 3, 9, "1"), (2, 10, 15, "2"), (4, 4, 9, "3"), (4, 10, 15, "4")],
    ),
    "colors": {
        "a": "#8c8f96",
        "r": "#b8913a",
        "s": "#3d4048",
        "L": "bold #2e96ff",
        "1": "#2e96ff",
        "2": "#e0b860",
        "3": "#c9c2a8",
        "4": "#2e96ff",
    },
    "ramp": ramp("#9a9ca3", "#b8913a", "#2e96ff"),
}

ALL = {"lattice": LATTICE, "relay": RELAY, "sigint": SIGINT, "dispatch": DISPATCH, "helm": HELM, "seer": SEER, "conn": CONN}
