"""One story told by all seven consoles: a gas lift compressor starvation cascade at the wolfcamp site.

At 04:38 the makeup gas valve FCV-305 on the sales line drifts closed after a positioner fault. Gas lift compressor
GLC-301 at central tank battery 3 loses its makeup supply, so suction pressure falls. Less discharge means less lift
gas into header GLH-3, so the six wells on it (W-312 to W-317) lift less fluid and make less formation gas, which is
the compressor's other suction source. The loop feeds itself: a starvation cascade.

Sigint sees it first (04:47), Dispatch opens a case, Seer works the diagnosis step and proposes reopening the makeup
valve, Helm holds that command for a person's approval, Relay carries every message under one correlation, Lattice
knows what every one of those things is and how they connect, and Conn shows it all on one screen.
The scene is frozen at 05:02.
"""

from __future__ import annotations

SITE = "wolfcamp"
NS = "field"
NOW = "05:02"
DAY = "2026-12-21"
CORR = "01JFQ8M3K7A2ZB4C9D0E1F2G3H"
CORR_SHORT = "…F2G3H"

# Lattice ids, by tag
E = {
    "CTB-3": "lt-9d0c5e7a31",
    "GLC-301": "lt-4f9a2c7e10",
    "V-301": "lt-c03f5d8a72",
    "FCV-305": "lt-2e7c91ab06",
    "GLH-3": "lt-8b21d0e9c4",
    "LPS-3": "lt-61ae4b2f98",
    "W-312": "lt-a1b2c3d4e5",
    "W-313": "lt-b7f30c9e12",
    "W-314": "lt-0c8d71f4a6",
    "W-315": "lt-d5e6f7a809",
    "W-316": "lt-3f1e0d9c8b",
    "W-317": "lt-7a6b5c4d3e",
}
NAME = {
    "CTB-3": "Central tank battery 3",
    "GLC-301": "Gas lift compressor GLC-301",
    "V-301": "Suction scrubber V-301",
    "FCV-305": "Makeup gas valve FCV-305",
    "GLH-3": "Gas lift header GLH-3",
    "LPS-3": "LP separator LPS-3",
    "W-312": "Well W-312",
    "W-313": "Well W-313",
    "W-314": "Well W-314",
    "W-315": "Well W-315",
    "W-316": "Well W-316",
    "W-317": "Well W-317",
}
WELLS = ["W-312", "W-313", "W-314", "W-315", "W-316", "W-317"]

# GLC-301 suction pressure, psig, one sample a minute from 04:22 to 05:02 (the cascade starts 04:38)
SUCTION = [
    62,
    62,
    61,
    62,
    62,
    61,
    62,
    62,
    61,
    62,
    61,
    62,
    62,
    61,
    62,
    61,
    60,
    58,
    57,
    55,
    53,
    52,
    50,
    49,
    48,
    46,
    45,
    44,
    43,
    42,
    41,
    40,
    39,
    39,
    38,
    38,
    37,
    37,
    36,
    36,
    36,
]
DISCHARGE = [
    1182,
    1180,
    1181,
    1183,
    1180,
    1179,
    1182,
    1181,
    1180,
    1182,
    1181,
    1180,
    1179,
    1181,
    1180,
    1176,
    1168,
    1150,
    1131,
    1110,
    1088,
    1066,
    1041,
    1018,
    996,
    975,
    958,
    940,
    921,
    905,
    893,
    884,
    876,
    870,
    866,
    864,
    862,
    861,
    860,
    860,
    860,
]
INJECTION = [
    3.62,
    3.61,
    3.62,
    3.63,
    3.61,
    3.62,
    3.62,
    3.61,
    3.62,
    3.61,
    3.62,
    3.62,
    3.61,
    3.62,
    3.61,
    3.58,
    3.52,
    3.41,
    3.30,
    3.18,
    3.05,
    2.93,
    2.80,
    2.69,
    2.58,
    2.49,
    2.41,
    2.34,
    2.28,
    2.22,
    2.17,
    2.13,
    2.10,
    2.08,
    2.06,
    2.05,
    2.04,
    2.03,
    2.03,
    2.02,
    2.02,
]
FCV_POS = [42] * 16 + [38, 31, 22, 14, 8, 4, 2, 1, 0] + [0] * 16
CASCADE_AT = 16

PEOPLE = {"mreyes": "control room", "tnguyen": "production engineer", "dpatel": "field technician", "kowens": "shift lead"}
