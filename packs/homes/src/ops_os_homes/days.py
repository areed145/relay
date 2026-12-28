"""Readings by the house's own day. A house lives by local time, and a counter such as "rain today" starts again at its "
"midnight."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, Field
from seer.methods import Series


def _known(name: str) -> str:
    try:
        ZoneInfo(name)
    except (KeyError, ValueError, OSError) as e:
        raise ValueError(f"there is no time zone {name!r}") from e
    return name


Zone = Annotated[str, AfterValidator(_known), Field(description="The house's time zone, such as America/Chicago")]


def by_day(s: Series, zone: str) -> dict[str, list[tuple[datetime, float]]]:
    out: dict[str, list[tuple[datetime, float]]] = defaultdict(list)
    for t, v in s.points():
        here = t.astimezone(ZoneInfo(zone))
        out[here.date().isoformat()].append((here, v))
    return out


def whole(day: list[tuple[datetime, float]]) -> bool:
    """Whether a day's readings are spread over it: some in each quarter."""
    return len({t.hour // 6 for t, _ in day}) == 4


def counted(day: list[tuple[datetime, float]]) -> float:
    """What a counter that starts again at midnight got to. The day's first reading can still be yesterday's."""
    vs = [v for _, v in day]
    if len(vs) > 2 and vs[0] > vs[1]:
        vs = vs[1:]
    return max(vs)
