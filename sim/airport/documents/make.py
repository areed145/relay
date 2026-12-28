"""Draws the airport's one-line diagram, and writes its deicing instruction: ``python make.py``.

It needs reportlab, python-docx and openpyxl. The other procedure is a Markdown file and the list of spares a CSV file,
both kept as they are.

What is on it agrees with ``register/``, but for what a real drawing gets wrong or knows better. One concourse and the bag lines
are written as people say them, and the tie between the feeders, which can feed concourse A from B, is on no register.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "kit"))
from draw import Sheet  # noqa: E402
from office import instruction  # noqa: E402

s = Sheet(HERE / "drawings" / "HB-E-001.pdf", "HB-E-001", "Concourse power, one-line diagram", "2")
for x, feeder, breaker, concourse, bags in (
    (200, "PWR-A", "52-A1", "CON-A", "BAG LINE 1"),
    (600, "PWR-B", "52-B1", "CONCOURSE B", "BAG LINE 2"),
):
    s.box((x, 470), feeder, "12.47 kV, WITH STANDBY")
    s.line((x, 450), (x, 400))
    s.valve((x, 390), breaker, upright=True)
    s.line((x, 380), (x, 320), arrow=True)
    s.box((x, 300), concourse, w=110)
    s.line((x, 280), (x, 220), arrow=True)
    s.box((x, 200), bags, w=100)
s.line((558, 470), (460, 470))
s.valve((450, 470), "52-T1")
s.line((440, 470), (340, 470), (340, 300), (255, 300), arrow=True, label="NORMALLY OPEN")
s.table(
    (310, 250),
    [50, 110, 60],
    [
        ["BREAKER", "FEEDS", "RATING A"],
        ["52-A1", "CON-A", "1200"],
        ["52-B1", "CONCOURSE B", "1200"],
        ["52-T1", "CON-A from PWR-B", "800"],
    ],
)
s.notes(
    (40, 110),
    "1. 52-T1 is locked open. It is closed only after 52-A1 is open and tagged.",
    "2. On the tie, CON-A has light and gates only: BAG LINE 1 stays off.",
    "3. The runway lights CCR-28R and CCR-28L have a supply of their own, on HB-E-004.",
)
s.save()

instruction(
    HERE / "procedures" / "HB-OP-011 Deice at the gate.docx",
    "HB-OP-011 Deice at the gate",
    "1",
    [
        (
            "When to use this",
            ["Snow, ice or frost on an aircraft at CON-A or CON-B, and the runway pads are full or shut."],
        ),
        (
            "How long the fluid holds",
            [
                "The shortest time in the range counts. A pilot may ask for less, and never for more.",
                (
                    ("Weather", "Fluid", "Holds, minutes"),
                    ("Frost", "Type I", "35 to 45"),
                    ("Light snow", "Type IV", "50 to 95"),
                    ("Freezing rain", "Type IV", "25 to 40"),
                ),
            ],
        ),
        (
            "Before the first truck",
            [
                [
                    "Read the level of DEICE. Below 30 %, one aircraft at a time, and order fluid.",
                    "Shut the drains at the gates:",
                    ["A1 to A4 at the valve box by A2;", "B1 to B4 at the valve box by B3."],
                    "Send away everyone who has no work at the aircraft.",
                ]
            ],
        ),
        (
            "At the aircraft",
            [
                [
                    "Engines off, or the crew's word that the air inlets are shut.",
                    "Begin at the nose. Both wings get the same fluid.",
                    "Tell the crew the fluid, and the time the last coat was begun.",
                ]
            ],
        ),
    ],
)
