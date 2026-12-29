"""Readings by the house's own day. A house lives by local time, and a counter such as "rain today" starts again at its "
"midnight."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, Field
from seer.methods import Series
from seer.methods.comparing import mean


def _known(name: str) -> str:
    try:
        ZoneInfo(name)
    except (KeyError, ValueError, OSError) as e:
        raise ValueError(f"there is no time zone {name!r}") from e
    return name


Zone = Annotated[str, AfterValidator(_known), Field(description="The house's time zone, such as America/Chicago")]


HELD = timedelta(hours=18)  # longer than a winter night, when sunlight stays at 0 and says nothing


def by_day(s: Series, zone: str) -> dict[str, list[tuple[datetime, float]]]:
    out: dict[str, list[tuple[datetime, float]]] = defaultdict(list)
    for t, v in s.points():
        here = t.astimezone(ZoneInfo(zone))
        out[here.date().isoformat()].append((here, v))
    return out


def hours(s: Series, zone: str, until: datetime | None = None) -> dict[str, list[list[float]]]:
    """Each day's readings, hour by hour, up to ``until`` or the last one. Home Assistant sends a reading only when it changes,
    so an hour without any still has the last one, for up to 18 hours."""
    said: dict[datetime, list[float]] = defaultdict(list)
    for t, v in s.points():
        said[t.replace(minute=0, second=0, microsecond=0)].append(v)
    out: dict[str, list[list[float]]] = defaultdict(list)
    if not said:
        return out
    t, last, held = min(said), min(said), 0.0
    while t <= max([*said, *([until] if until else [])]):
        if t in said:
            last, held = t, said[t][-1]
        if t - last <= HELD:
            out[t.astimezone(ZoneInfo(zone)).date().isoformat()].append(said.get(t) or [held])
        t += timedelta(hours=1)
    return out


def whole(day: list[list[float]]) -> bool:
    """Whether a day's hours are all known. The day when clocks go forward has 23."""
    return len(day) >= 22


def average(day: list[list[float]]) -> float:
    """Each hour counts the same, however often it said something."""
    return mean([mean(h) for h in day])


def counted(day: list[tuple[datetime, float]]) -> float:
    """What a counter that starts again at midnight got to: nothing on a day without a reading, since it says only changes. The
    day's first reading can still be yesterday's."""
    vs = [v for _, v in day]
    if len(vs) > 1 and vs[0] > vs[1]:
        vs = vs[1:]
    return max(vs, default=0.0)
