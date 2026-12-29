"""Draws the field's P&ID and its restart procedure, and writes its list of permits and how to shut in a well by hand.

``python make.py``, with what `sim/kit` asks for installed: reportlab, python-docx, openpyxl, pypdfium2, pillow and numpy.

What is on them agrees with ``register/``, but for what a real drawing gets wrong or knows better. The pump is written as people
say it, a well that was never drilled is still on the sheet, and a crossover from the south station is on no register.
"""

import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "kit"))
from draw import Sheet, procedure  # noqa: E402
from office import instruction, workbook  # noqa: E402
from scan import scan  # noqa: E402

s = Sheet(HERE / "drawings" / "NF-PID-003.pdf", "NF-PID-003", "Pad 1 lift gas and water", "C")
s.box((90, 470), "NCS", "NORTH STATION")
s.box((760, 470), "SCS", "SOUTH STATION")
wells = {"W-101": 200, "W-102": 320, "W-103": 440, "W-104": 560, "W-109": 680}
s.line((132, 470), (560, 470), label='6"-LG-101-B1')
for n, (tag, x) in enumerate(wells.items(), 1):
    if tag == "W-109":
        s.box((x, 360), tag, "FUTURE")
        continue
    s.box((x, 360), tag, "GAS LIFT WELL")
    s.line((x, 470), (x, 437))
    s.valve((x, 427), f"FCV-10{n}", upright=True)
    s.line((x, 417), (x, 380), arrow=True)
    s.line((x, 340), (x, 270))
s.bubble((480, 505), "PT", "210")
s.line((480, 492), (480, 470))
s.line((718, 470), (690, 470))
s.valve((680, 470), "XV-210")
s.line((670, 470), (650, 470), (650, 410), (590, 410), (590, 380), arrow=True)
s.line((560, 270), (170, 270), (170, 200), arrow=True, label='8"-PW-301-A1')
s.box((170, 175), "SWD", "WATER TANK", w=100, h=50)
s.bubble((80, 205), "LT", "301")
s.line((93, 205), (120, 190), dashed=True)
s.line((220, 175), (290, 175))
s.valve((300, 175), "XV-301")
s.line((310, 175), (380, 175), arrow=True)
s.pump((400, 175), "SWD PUMP")
s.line((420, 175), (520, 175), label='4"-PW-302-D2')
s.text((524, 172), "TO THE DISPOSAL WELLS", 7)
s.table(
    (530, 240),
    [50, 104, 40, 40, 30],
    [
        ["TAG", "SERVICE", "ALARM", "TRIP", "UNIT"],
        ["LT-301", "Level of SWD, high", "85", "95", "%"],
        ["PT-210", "Lift gas header, low", "900", "820", "psi"],
    ],
)
s.notes(
    (40, 110),
    "1. At the trip of LT-301 every well that sends its water to SWD is shut in.",
    "2. XV-210 is shut unless the north station is down. Open it only with the control room's yes.",
    "3. SWD PUMP must not be started against a shut XV-301.",
)
s.save()

procedure(
    HERE / "procedures" / "NF-OP-012 Restart the disposal pump.pdf",
    "NF-OP-012",
    "Restart the disposal pump",
    "4",
    [
        (
            "When to use this",
            [
                "SWD-P has stopped and the level in SWD is rising. From half full, the tank reaches its",
                "trip in about two hours, and then every well in the field is shut in.",
            ],
        ),
        (
            "Before you start",
            [
                "Tell the control room. Take a second person: the pump house has no radio cover.",
                "Read the level at the tank as well as on the screen. If they differ by more than 5 %, believe",
                "the higher one and report LT-301.",
                "Check that the pump is off, locked and tagged before you open the strainer.",
            ],
        ),
        (
            "Clear and start the pump",
            [
                "Shut XV-301 and drain the strainer. Clean it, close it, and take off your lock.",
                "Open XV-301 fully. SWD-P must not be started against a shut valve.",
                "Ask the control room to start SWD-P. Stay clear of the coupling.",
                "The discharge should come up within 30 seconds. If it does not, stop the pump: do not try",
                "a third start without a mechanic.",
            ],
        ),
        (
            "If it will not run",
            [
                "Above 85 % in SWD, ask the control room to shut in wells, the ones with the most water first.",
                "W-104 and W-106 come last: their lines freeze when they stand.",
            ],
        ),
        (
            "Afterwards",
            ["Stay until the level has fallen for ten minutes. Write down the strainer's state in the work order."],
        ),
    ],
)

columns = ["Permit", "Covers", "What for", "Limit", "Unit", "Until", "Remark"]
workbook(
    HERE / "lists" / "Permits.xlsx",
    "Northfield permits and what they allow",
    {
        "In force": [
            columns,
            [
                "NF-D-07",
                "SWD-P",
                "Water put down the disposal wells",
                9000,
                "bbl/d",
                date(2027, 6, 30),
                "Counted by the month",
            ],
            ["NF-D-08", "SWD-P", "Pressure at the disposal wells", 1450, "psi", date(2027, 6, 30), None],
            ["NF-A-02", "NCS", "Run hours of the three engines together", 20000, "h", date(2028, 1, 31), "NCS-C counts double"],
            ["NF-A-03", "SCS", "Run hours of the engines", 14000, "h", date(2028, 1, 31), None],
            ["NF-F-01", "NCS-FL", "Flaring when the buyer refuses the gas", 24, "h", date(2027, 3, 31), "Tell the state first"],
            [],
            [None, None, "Look at this list every January"],
        ],
        "Ended": [columns, ["NF-D-03", "SWD-P", "Water put down the disposal wells", 6000, "bbl/d", date(2025, 6, 30), None]],
    },
)

instruction(
    HERE / "procedures" / "NF-OP-021 Shut in a well by hand.docx",
    "NF-OP-021 Shut in a well by hand",
    "2",
    [
        (
            "When to use this",
            ["The control room can't shut a well in, because TWR-N or TWR-S is down or the pad has no power."],
        ),
        (
            "Which wells first",
            [
                "Take the wells in this order when SWD is above 85 %.",
                (
                    ("Order", "Well", "Why"),
                    ("1", "W-103", "Makes the most water"),
                    ("2", "W-101", "Makes the second most"),
                    ("3", "W-104", "Its line freezes when it stands: only if the others weren't enough"),
                ),
            ],
        ),
        (
            "Shut in the well",
            [
                [
                    "Tell the control room which well, and wait for their yes.",
                    "Shut the lift gas first:",
                    ["at the pad, shut the well's FCV by its handwheel;", "read the casing pressure, and wait until it falls."],
                    "Shut the wing valve, and count the turns.",
                    "Hang the card on the wing valve, with your name and the time.",
                ]
            ],
        ),
        (
            "Bring it back",
            [
                [
                    "Take off your own card only.",
                    "Open the wing valve, then the lift gas, and stay until the well flows.",
                ]
            ],
        ),
    ],
)

# The pump's datasheet is from before the field had its own drawings: only a scan of it is left.
s = Sheet(old := HERE / "scans" / "Disposal pump datasheet.pdf", "DS-88-14", "Disposal pump SWD-P, datasheet", "0")
s.text((60, 540), "DISPOSAL PUMP DATASHEET", 14, bold=True)
s.text((60, 515), "Pump SWD-P takes water from tank SWD.", 10)
s.table(
    (60, 480),
    [150, 90, 90, 80],
    [
        ["ITEM", "NORMAL", "LARGEST", "UNIT"],
        ["Flow", "7800", "9600", "bbl/d"],
        ["Discharge pressure", "1180", "1450", "psi"],
        ["Suction head needed", "11", "14", "ft"],
        ["Motor power", "250", "300", "hp"],
    ],
)
s.notes(
    (60, 330),
    "1. Never run the pump below 3100 bbl/d for more than ten minutes: it heats the water in it.",
    "2. Seal: single, carbon on silicon carbide. Spare seal kit is part 88-14-S.",
)
s.save()
scan(old)
