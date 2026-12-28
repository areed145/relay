"""Draws a synthetic site's drawings and procedures as PDFs, the way a drafting program and a word processor save them.

A site's ``documents/make.py`` says what is on them. The PDFs are kept in the repo, so only whoever changes one needs
``pip install reportlab``. The same script gives the same bytes.
"""

from __future__ import annotations

import math
from pathlib import Path

from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen.canvas import Canvas

Point = tuple[float, float]


class Sheet:
    """One sheet of a schematic, from its bottom left corner in points."""

    def __init__(self, path: Path, number: str, title: str, revision: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.c = Canvas(str(path), pagesize=landscape(A4), invariant=1)
        self.c.setTitle(f"{number} {title}")
        self.w, self.h = landscape(A4)
        self.c.rect(18, 18, self.w - 36, self.h - 36)
        self.text((self.w - 330, 40), f"{number}  {title}", 11, bold=True)
        self.text((self.w - 330, 26), f"Revision {revision}. Made up for an exercise: not a real place.", 8)

    def text(self, at: Point, said: str, size: float = 8, bold: bool = False, middle: bool = False) -> None:
        self.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        (self.c.drawCentredString if middle else self.c.drawString)(*at, said)

    def box(self, middle: Point, tag: str, under: str = "", w: float = 84, h: float = 40) -> None:
        x, y = middle
        self.c.rect(x - w / 2, y - h / 2, w, h)
        self.text((x, y + (2 if under else -3)), tag, 9, bold=True, middle=True)
        if under:
            self.text((x, y - 10), under, 6, middle=True)

    def pump(self, middle: Point, tag: str) -> None:
        self.c.circle(*middle, 20)
        self.text((middle[0], middle[1] - 34), tag, 9, bold=True, middle=True)

    def valve(self, middle: Point, tag: str, upright: bool = False) -> None:
        """A bow tie 20 long, for a line that runs across, or ``upright`` for one that runs down."""
        x, y = middle
        p = self.c.beginPath()
        for n, (dx, dy) in enumerate(((-10, -7), (-10, 7), (10, -7), (10, 7))):
            (p.lineTo if n else p.moveTo)(*((x + dy, y + dx) if upright else (x + dx, y + dy)))
        p.close()
        self.c.drawPath(p)
        if upright:
            self.text((x + 11, y - 2), tag, 7)
        else:
            self.text((x, y + 11), tag, 7, middle=True)

    def bubble(self, middle: Point, top: str, bottom: str) -> None:
        """An instrument: its letters over its number."""
        self.c.circle(*middle, 13)
        self.text((middle[0], middle[1] + 2), top, 7, middle=True)
        self.text((middle[0], middle[1] - 7), bottom, 7, middle=True)

    def line(self, *points: Point, arrow: bool = False, dashed: bool = False, label: str = "") -> None:
        self.c.setDash(*((3, 2) if dashed else ()))
        end = points[-1]
        if arrow:
            before = points[-2]
            turn = math.atan2(end[1] - before[1], end[0] - before[0])
            end = (end[0] - 8 * math.cos(turn), end[1] - 8 * math.sin(turn))
        path = self.c.beginPath()
        path.moveTo(*points[0])
        for q in (*points[1:-1], end):
            path.lineTo(*q)
        self.c.drawPath(path)
        self.c.setDash()
        if arrow:
            tip = points[-1]
            head = self.c.beginPath()
            head.moveTo(*tip)
            for side in (4, -4):
                head.lineTo(end[0] - side * math.sin(turn), end[1] + side * math.cos(turn))
            head.close()
            self.c.drawPath(head, fill=1)
        if label:
            (x, y), (x2, y2) = points[0], points[1]
            self.text(((x + x2) / 2, (y + y2) / 2 + 4), label, 6, middle=True)

    def table(self, at: Point, widths: list[float], rows: list[list[str]], high: float = 14) -> None:
        """A grid from its top left corner, the headings first."""
        x, y = at
        wide = sum(widths)
        for n in range(len(rows) + 1):
            self.c.line(x, y - n * high, x + wide, y - n * high)
        left = x
        for w in [0, *widths]:
            left += w
            self.c.line(left, y, left, y - len(rows) * high)
        for n, row in enumerate(rows):
            left = x
            for w, cell in zip(widths, row, strict=True):
                self.text((left + 3, y - (n + 1) * high + 4), cell, 7, bold=n == 0)
                left += w

    def notes(self, at: Point, *lines: str) -> None:
        self.text(at, "NOTES", 8, bold=True)
        for n, said in enumerate(lines, 1):
            self.text((at[0], at[1] - 12 * n), said, 7)

    def save(self) -> None:
        self.c.save()


def procedure(path: Path, number: str, title: str, revision: str, sections: list[tuple[str, list[str]]]) -> None:
    """A procedure of numbered sections, each with its lines, with a header and a footer on every page."""
    path.parent.mkdir(parents=True, exist_ok=True)
    c = Canvas(str(path), pagesize=A4, invariant=1)
    c.setTitle(f"{number} {title}")
    w, h = A4
    page, y = 0, 0.0

    def turn() -> None:
        nonlocal page, y
        if page:
            c.showPage()
        page += 1
        c.setFont("Helvetica", 8)
        c.drawString(56, h - 36, f"{number} {title}, revision {revision}")
        c.drawString(56, 30, f"Made up for an exercise: not a real place. Page {page}")
        y = h - 72

    turn()
    c.setFont("Helvetica-Bold", 16)
    c.drawString(56, y, f"{number} {title}")
    y -= 30
    for n, (heading, lines) in enumerate(sections, 1):
        if y < 72 + 14 * (len(lines) + 2):
            turn()
        c.setFont("Helvetica-Bold", 12)
        c.drawString(56, y, f"{n} {heading}")
        y -= 18
        c.setFont("Helvetica", 10)
        for line in lines:
            c.drawString(56, y, line)
            y -= 14
        y -= 10
    c.save()
