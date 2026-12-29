"""Flights after something stopped them: when they are back on time, and how many are lost."""

from __future__ import annotations

import heapq
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any, Self
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator
from seer.methods import Example, Inputs, Method, NotEnough, Refusal, Series
from seer.methods.base import Number, Time

LATE = 15  # minutes, from which the US DOT counts a flight as late


class RecoveryIn(Inputs):
    timetable: dict[str, list[str]] = Field(
        min_length=1, max_length=500, description="Each gate's departures every day, as local times such as 06:40"
    )
    behind: dict[str, Series] = Field(
        description="By gate: how many minutes late its next flight will leave if all goes well from now, as the flight feed says"
    )
    now: Time = Field(
        description="The time to answer for. A gate that is on time may have said nothing for hours, so its reading can't say it"
    )
    time_zone: str = Field(description="The airport's, such as America/Chicago")
    stopped: bool = Field(description="Whether flights can't leave now, as in a storm or with the runways closed")
    ramp_closed: bool = Field(False, description="Whether nobody may work at the gates until then either, as in lightning")
    opens: Time | None = Field(None, description="When they can again, at the best guess. Needed when stopped")
    opens_latest: Time | None = Field(None, description="And at the latest, which gives the range")
    per_hour: Number = Field(
        gt=0, description="How many of these flights can leave in an hour once open, on the runways that are open"
    )
    turn_min: Number = Field(ge=0, description="Minutes from a flight's leaving until the gate's next can be ready, at the least")
    cancel_after_min: Number = Field(180, gt=0, description="How late a flight may be before it is canceled")

    @field_validator("time_zone")
    @classmethod
    def _known(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (KeyError, ValueError, OSError) as e:
            raise ValueError(f"there is no time zone {v!r}") from e
        return v

    @field_validator("timetable")
    @classmethod
    def _times(cls, v: dict[str, list[str]]) -> dict[str, list[str]]:
        for gate, times in v.items():
            if bad := [t for t in times if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t)]:
                raise ValueError(f"{gate}: {bad[0]!r} is not a time such as 06:40")
        return v

    @model_validator(mode="after")
    def _open(self) -> Self:
        if self.stopped and self.opens is None:
            raise ValueError("stopped needs opens: when flights can leave again, at the best guess")
        if self.opens and self.opens_latest and self.opens_latest < self.opens:
            raise ValueError("opens_latest is before opens")
        return self


Flight = tuple[str, datetime]


def ahead(x: RecoveryIn, now: datetime) -> dict[str, list[datetime]]:
    """Each gate's departures, from yesterday's to the day after tomorrow's."""
    here = ZoneInfo(x.time_zone)
    today = now.astimezone(here).date()

    def at(d: date, t: str) -> datetime:
        return datetime.fromisoformat(f"{d.isoformat()}T{t}").replace(tzinfo=here).astimezone(UTC)

    return {g: sorted(at(today + timedelta(days=i), t) for i in range(-1, 3) for t in ts) for g, ts in x.timetable.items()}


def play(x: RecoveryIn, now: datetime, late: dict[str, float], opens: datetime) -> dict[str, Any]:
    """First come, first served by the time each was due, a gate holding one flight at a time."""
    minute, gap = timedelta(minutes=1), timedelta(hours=1) / x.per_hour
    turn, most = x.turn_min * minute, x.cancel_after_min * minute
    todo: dict[str, list[datetime]] = {}
    ready: dict[str, datetime] = {}
    for g, dues in ahead(x, now).items():
        b = late.get(g, 0.0)
        # The next flight is the first that hasn't left: one that is late leaves at its time and that much more, not before now.
        todo[g] = [d for d in dues if d + b * minute >= now - 2 * minute]
        if todo[g]:
            first = max(todo[g][0] + b * minute, now)
            if x.ramp_closed and opens > now:  # what work is left on it waits as well
                first = max(first, opens + (first - now if b > 0 else min(turn, first - now)))
            ready[g] = first
    left: list[tuple[datetime, datetime, str]] = []  # when it was due, when it left, its gate
    lost: list[Flight] = []
    slot = opens
    line = [(todo[g][0], g) for g in todo if todo[g]]
    heapq.heapify(line)
    clear = 0
    while line:
        # Of those at their gates, the one that can leave first; among those that wait by then, the one due first.
        soon = max(slot, min(ready[g] for _, g in line))
        due, g = min((d, g) for d, g in line if ready[g] <= soon)
        line.remove((due, g))
        if soon - due >= most:
            lost.append((g, due))
            gone = due + most  # and its gate is free for the next
        else:
            left.append((due, soon, g))
            slot, gone = soon + gap, soon
            clear = clear + 1 if soon - due < LATE * minute else 0
        todo[g].pop(0)
        if todo[g]:
            ready[g] = max(todo[g][0], (max(gone, opens) if x.ramp_closed else gone) + turn)
            line.append((todo[g][0], g))
        if clear >= 3 * len(x.timetable) and soon > opens:  # three rounds of the gates on time: it is over
            break
        if soon > now + timedelta(days=1):
            if clear:
                break
            raise Refusal(
                "not_applicable",
                f"More flights are due than the {x.per_hour:g} an hour that can leave, so it isn't over within a day.",
            )
    delayed = [(due, at) for due, at, _ in left if at - due >= LATE * minute]
    over = max((at for _, at in delayed), default=opens)
    if lost:
        over = max(over, max(d for _, d in lost) + most)
    waits = [(at - due) / minute for due, at in delayed]
    return {"over": over, "lost": lost, "late": len(delayed), "worst": max(waits, default=0.0), "minutes": sum(waits)}


def flight_recovery(x: RecoveryIn) -> dict[str, Any]:
    if none := sorted(set(x.timetable) - set(x.behind)):
        raise NotEnough(f"How late it is isn't given for {', '.join(none[:5])}.")
    said = {g: s.points() for g, s in x.behind.items() if g in x.timetable}
    if empty := sorted(g for g, pts in said.items() if not pts):
        raise NotEnough(f"There are no readings of how late {', '.join(empty[:5])} is.")
    now = x.now
    if old := sorted(g for g, pts in said.items() if pts[-1][1] > 0 and now - pts[-1][0] > timedelta(minutes=30)):
        raise NotEnough(
            f"{', '.join(old[:5])} was late when last heard of, more than half an hour ago. The flight feed may have stopped."
        )
    late = {g: max(pts[-1][1], 0.0) for g, pts in said.items()}
    if x.stopped and x.opens and x.opens < now:
        raise Refusal("missing_input", f"It is still stopped at {now.isoformat()}, after opens. Give a new best guess.")
    opens = max(x.opens or now, now) if x.stopped else now
    best = play(x, now, late, opens)
    worst = play(x, now, late, max(x.opens_latest, now)) if x.opens_latest and x.stopped else best
    here = ZoneInfo(x.time_zone)

    def clock(t: datetime) -> str:
        at = t.astimezone(here)
        return at.strftime("%H:%M") + ("" if at.date() == now.astimezone(here).date() else " the next day")

    hours = (best["over"] - now) / timedelta(hours=1)
    lost, more = len(best["lost"]), len(worst["lost"])
    if not best["late"] and not lost:
        says = "No flight will be 15 minutes late or more."
    else:
        says = f"Flights are back on time around {clock(best['over'])}"
        says += f", or {clock(worst['over'])} at the latest" if worst["over"] > best["over"] else ""
        says += f". Until then {best['late']} leave late, the worst by {best['worst']:.0f} minutes, and "
        says += f"{lost if lost == more else f'{min(lost, more)} to {max(lost, more)}'} are canceled."
    return {
        "value": hours,
        "unit": "hours",
        "low": min(hours, (worst["over"] - now) / timedelta(hours=1)),
        "high": max(hours, (worst["over"] - now) / timedelta(hours=1)),
        "flag": "cancellations" if lost else None,
        "says": says,
        "basis": f"each flight in its turn, by when it was due, at {x.per_hour:g} an hour, with {x.turn_min:g} minutes "
        "at least between two at "
        f"a gate, and canceled when {x.cancel_after_min:g} minutes late. Crews, connections and swapped aircraft aren't in it",
        "detail": {
            "on_time_again": best["over"],
            "on_time_again_latest": worst["over"],
            "canceled": lost,
            "canceled_latest": more,
            "late": best["late"],
            "worst_min": best["worst"],
            "late_minutes": best["minutes"],
            "canceled_flights": [f"{g} {clock(d)}" for g, d in best["lost"][:20]],
        },
    }


def _said(minutes: float) -> dict[str, Any]:
    return {"readings": [{"at": "2026-01-05T12:00:00+00:00", "value": minutes}]}


FLIGHT_RECOVERY = Method(
    name="flight_recovery",
    title="When flights are back on time after a storm or a closed runway, and how many are canceled",
    takes=RecoveryIn,
    run=flight_recovery,
    standard="Deterministic queue, first come first served; late from 15 minutes, as the US DOT counts",
    holds="For an airport where each gate has its flights in turn and the runways are what limits them.",
    needs="Each gate's timetable and how late it is, when flights can leave again, and how many can leave in an hour.",
    examples=(
        Example(
            "Flights are due at 12:00 and 12:10, and nothing leaves until 13:00, then 4 an hour. They leave at 13:00 "
            "and 13:15, 60 and 65 minutes "
            "late. The next of each gate, at 15:00 and 15:20, are on time.",
            {
                "timetable": {"A1": ["12:00", "15:00"], "A2": ["12:10", "15:20"]},
                "behind": {"A1": _said(0), "A2": _said(0)},
                "now": "2026-01-05T12:00:00Z",
                "time_zone": "UTC",
                "stopped": True,
                "opens": "2026-01-05T13:00:00Z",
                "per_hour": 4,
                "turn_min": 45,
            },
            {"value": 1.25, "flag": None, "detail": {"canceled": 0, "late": 2, "worst_min": 65}},
        ),
    ),
)
