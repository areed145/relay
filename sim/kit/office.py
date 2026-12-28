"""Writes a synthetic site's Word and Excel files, for its ``documents/make.py``.

Whoever changes one needs ``pip install python-docx openpyxl``. The same script gives the same bytes.
"""

from __future__ import annotations

import io
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import docx
import openpyxl
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from openpyxl.styles import Font

MADE_UP = "Made up for an exercise: not a real place."
THEN = datetime(2026, 12, 1)
Steps = list[str | list[str]]  # a step, or the steps below the one before it


def workbook(path: Path, title: str, sheets: dict[str, list[list[Any]]]) -> None:
    """Each sheet has a title above its table, as people make them."""
    book = openpyxl.Workbook()
    book.remove(book.active)
    book.properties.created = THEN
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        sheet["A1"], sheet["A2"] = title, MADE_UP
        for n, row in enumerate(rows, 4):
            for c, said in enumerate(row, 1):
                cell = sheet.cell(n, c, said)
                if n == 4:
                    cell.font = Font(bold=True)
        for column in "ABCDEFG":
            sheet.column_dimensions[column].width = 22
    _save(book, path)


def instruction(path: Path, title: str, revision: str, sections: list[tuple[str, list[Any]]]) -> None:
    """A Word document in which a string is a paragraph, a list has numbered steps, and a tuple of rows is a table."""
    word = docx.Document()
    word.core_properties.title, word.core_properties.author = title, ""
    word.core_properties.created = word.core_properties.modified = THEN
    word.add_heading(title, 0)
    word.add_paragraph(f"Revision {revision}. {MADE_UP}")
    lists = word.part.numbering_part.element
    level = '<w:lvl w:ilvl="{}"><w:start w:val="1"/><w:numFmt w:val="{}"/><w:lvlText w:val="{}"/>'
    level += '<w:pPr><w:ind w:left="{}" w:hanging="360"/></w:pPr></w:lvl>'
    levels = level.format(0, "decimal", "%1.", 720) + level.format(1, "lowerLetter", "%2)", 1080)
    lists.insert(0, parse_xml(f'<w:abstractNum {nsdecls("w")} w:abstractNumId="90">{levels}</w:abstractNum>'))
    number = 90
    for heading, parts in sections:
        word.add_heading(heading, 1)
        for part in parts:
            if isinstance(part, str):
                word.add_paragraph(part)
            elif isinstance(part, tuple):
                table = word.add_table(len(part), len(part[0]), style="Table Grid")
                for r, row in enumerate(part):
                    for c, said in enumerate(row):
                        table.cell(r, c).text = said
            else:
                number += 1  # every list begins at 1
                again = '<w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride>'
                lists.append(parse_xml(f'<w:num {nsdecls("w")} w:numId="{number}"><w:abstractNumId w:val="90"/>{again}</w:num>'))
                _steps(word, part, number)
    _save(word, path)


def _steps(word: Any, steps: Steps, number: int, depth: int = 0) -> None:
    for step in steps:
        if isinstance(step, list):
            _steps(word, step, number, depth + 1)
            continue
        about = word.add_paragraph(step)._p.get_or_add_pPr()
        about.append(parse_xml(f'<w:numPr {nsdecls("w")}><w:ilvl w:val="{depth}"/><w:numId w:val="{number}"/></w:numPr>'))


def _save(file: Any, path: Path) -> None:
    """Without the time it was saved, which would make a new version of the same words."""
    path.parent.mkdir(parents=True, exist_ok=True)
    out = io.BytesIO()
    file.save(out)
    with zipfile.ZipFile(out) as old, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as new:
        for name in old.namelist():
            content = old.read(name)
            if name == "docProps/core.xml" and hasattr(file, "properties"):  # openpyxl writes the time it saves
                saved = file.properties.modified.strftime("%Y-%m-%dT%H:%M:%SZ")
                content = content.replace(saved.encode(), b"2026-12-01T00:00:00Z")
            new.writestr(zipfile.ZipInfo(name, THEN.timetuple()[:6]), content, zipfile.ZIP_DEFLATED)
