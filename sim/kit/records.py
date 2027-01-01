"""Make the database of a synthetic site's records, with their dates moved to the day the exercise begins.

    python sim/kit/records.py sim/ocant --to /srv/ocant/records.db                     # as of today
    python sim/kit/records.py sim/ocant --to /srv/ocant/records.db --day 2026-11-29

``documents/records.sql`` in the site's folder is written as of one day, which its first line says. The newest work order,
permit or log entry is of about that day, and a site that begins later would have a maintenance system that nobody had touched
for months. So every value that is a whole date or time moves by as many days. Words with a date in them, and numbers such as an
entry's own, stay as they were written. From then on time goes by, and the records don't move again.
"""

from __future__ import annotations

import argparse
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any

_DAY = re.compile(r"(\d{4}-\d\d-\d\d)([ T]\d\d:\d\d(?::\d\d)?)?")
_FROM_TODAY = re.compile(r"today(?:([+-]\d+)d)?([ T]\d\d:\d\d)?")
_AS_OF = re.compile(r"^-- .* as of (\d{4}-\d\d-\d\d)\b")


def move(value: Any, days: int, today: date | None = None) -> Any:
    """A whole date, later by so many days; anything else as it is. ``today-3d`` is a date when ``today`` is given."""
    if not isinstance(value, str):
        return value
    if m := _DAY.fullmatch(value):
        return f"{date.fromisoformat(m[1]) + timedelta(days=days)}{m[2] or ''}"
    if today and (m := _FROM_TODAY.fullmatch(value)):
        return f"{today + timedelta(days=int(m[1] or 0))}{m[2] or ''}"
    return value


def make(site: Path, to: Path, day: date) -> int:
    """Write the database anew; returns how many days its dates moved."""
    sql = (site / "documents" / "records.sql").read_text()
    if not (said := _AS_OF.match(sql)):
        raise ValueError(f"the first line of {site.name}'s records.sql has to say which day they are as of")
    days = (day - date.fromisoformat(said[1])).days
    fresh = to.with_name(to.name + ".new")
    fresh.unlink(missing_ok=True)
    db = sqlite3.connect(fresh)
    db.executescript(sql)
    for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        rows = db.execute(f'SELECT rowid, * FROM "{table}"')
        names = [c[0] for c in rows.description[1:]]
        sets = ", ".join(f'"{n}" = ?' for n in names)
        moved = [(*(move(v, days) for v in values), rowid) for rowid, *values in rows.fetchall()]
        db.executemany(f'UPDATE "{table}" SET {sets} WHERE rowid = ?', moved)
    db.commit()
    db.close()
    fresh.replace(to)  # a reader has the old one or the new one, never half of it
    return days


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("site", type=Path, help="the site's folder")
    p.add_argument("--to", type=Path, required=True, help="the SQLite file to write")
    p.add_argument("--day", type=date.fromisoformat, default=date.today(), help="the day the exercise begins; default today")
    a = p.parse_args()
    print(f"{a.to}: its dates moved by {make(a.site, a.to, a.day)} days")


if __name__ == "__main__":
    main()
