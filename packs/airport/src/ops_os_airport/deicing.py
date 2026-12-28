"""Deicing fluid: whether the tank lasts, and when to order more."""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Any

from pydantic import Field
from seer.methods import Example, Inputs, Method, NotEnough, Series
from seer.methods.base import Number, Time
from seer.methods.stats import LEVEL, median, student_t

HOUR = timedelta(hours=1)


class FluidIn(Inputs):
    level: Series = Field(description="What is in the tank, gallons")
    icing_since: Time = Field(description="When this icing weather began. How fast fluid goes is taken from then on")
    icing_until: Time = Field(description="When the forecast says it ends, at the latest")
    keep: Number = Field(0, ge=0, description="The lowest level to let it get to, gallons")
    delivery_hours: Number = Field(gt=0, description="From an order until the truck has filled the tank")
    on_its_way: Time | None = Field(None, description="When a truck that is ordered already will have filled the tank")
    truck_gal: Number | None = Field(None, gt=0, description="What a truck brings, gallons")


def fluid_lasts(x: FluidIn) -> dict[str, Any]:
    pts = [(t, v) for t, v in x.level.points() if t >= x.icing_since]
    if len(pts) < 2 or pts[-1][0] - pts[0][0] < HOUR:
        raise NotEnough("The level is known for less than an hour of this weather, and it takes one to say how fast fluid goes.")
    now, last = pts[-1]
    # By the quarter hour: the gauge's noise is as big as what goes in a minute. A rise is a truck, which says nothing of the use.
    quarter = timedelta(minutes=15)
    held: dict[int, list[tuple[float, float]]] = {}
    for t, v in pts:
        held.setdefault(int((t - pts[0][0]) / quarter), []).append(((t - pts[0][0]) / HOUR, v))
    mids = [(sum(h for h, _ in vs) / len(vs), median([v for _, v in vs])) for _, vs in sorted(held.items())]
    drops = [(v0 - v1) / (h1 - h0) for (h0, v0), (h1, v1) in pairwise(mids) if 0.15 <= h1 - h0 <= 1]
    usual = median(drops) if drops else 0.0
    around = median([abs(d - usual) for d in drops]) if drops else 0.0
    used = [d for d in drops if d > usual - max(8 * around, abs(usual), 100)]  # gallons an hour, without deliveries
    if len(used) < 3:
        raise NotEnough(
            "The level isn't known often enough to say how fast fluid goes: it takes a reading each quarter of an hour."
        )
    rate = sum(used) / len(used)
    spread = math.sqrt(sum((d - rate) ** 2 for d in used) / (len(used) - 1))
    give = student_t(len(used) - 1) * spread / math.sqrt(len(used))
    left = max((x.icing_until - now) / HOUR, 0.0)
    if rate <= 0:
        return {
            "value": None,
            "unit": "hours",
            "flag": None,
            "says": f"No fluid is being used. There are {last:,.0f} gallons.",
            "basis": "the level's fall since the icing began",
            "detail": {"level": last, "per_hour": max(rate, 0.0)},
        }
    room = max(last - x.keep, 0.0)
    hours, soon, late = (room / r if r > 0 else math.inf for r in (rate, rate + give, rate - give))
    short = rate * left - room
    order_by: datetime | None = None
    flag = None
    says = f"{last:,.0f} gallons are left and {rate:,.0f} go each hour, so it is at {x.keep:,.0f} in about {hours:.1f} hours"
    says += f" ({soon:.1f} to {late:.1f}). " if math.isfinite(late) else f" ({soon:.1f} at the soonest). "
    if soon >= left:
        says += "That is after the icing is forecast to end, so it lasts."
    elif x.on_its_way and x.on_its_way <= now + soon * HOUR:
        says += "The truck that is on its way comes in time."
        if x.truck_gal and x.truck_gal < short:
            flag = "order_now"
            says += f" But it brings {x.truck_gal:,.0f}, and {short:,.0f} are missing until the end, so order another."
    else:
        order_by = now + (soon - x.delivery_hours) * HOUR
        flag = "too_late" if hours < x.delivery_hours else "order_now" if order_by <= now + HOUR else "order_soon"
        says += {
            "too_late": f"A truck takes {x.delivery_hours:g} hours, so it will run out before one ordered now is here. "
            "Use less until then.",
            "order_now": f"A truck takes {x.delivery_hours:g} hours, so order now.",
            "order_soon": f"A truck takes {x.delivery_hours:g} hours, so order within {(order_by - now) / HOUR:.1f} hours.",
        }[flag]
    return {
        "value": hours,
        "unit": "hours",
        "low": soon,
        "high": late if math.isfinite(late) else None,
        "level": LEVEL,
        "flag": flag,
        "says": says,
        "basis": "the level's fall since the icing began, leaving out deliveries, going on as it did. More flights or "
        "heavier snow use more",
        "detail": {
            "level": last,
            "per_hour": rate,
            "order_by": order_by,
            "icing_hours_left": left,
            "missing_until_the_end": max(short, 0.0),
        },
    }


def _tank(hours: float, start: float, per_hour: float) -> dict[str, Any]:
    first = datetime.fromisoformat("2026-01-05T06:00+00:00")
    n = int(hours * 12)
    return {
        "readings": [
            {"at": (first + timedelta(minutes=5 * i)).isoformat(), "value": start - per_hour * i / 12} for i in range(n + 1)
        ]
    }


FLUID_LASTS = Method(
    name="fluid_lasts",
    title="Whether the deicing fluid lasts, and when to order more",
    takes=FluidIn,
    run=fluid_lasts,
    standard="Comparison of what is left with what is used",
    holds="While it is icing, and as long as about as many aircraft are treated.",
    needs="An hour of the tank's level in this weather, when the weather is forecast to end, and how long a delivery takes.",
    examples=(
        Example(
            "10,000 gallons lose 2,400 an hour for 2 hours. The 5,200 left are at 1,000 after 1.75 hours. A truck takes "
            "3, so that is too late.",
            {
                "level": _tank(2, 10_000, 2_400),
                "icing_since": "2026-01-05T06:00:00Z",
                "icing_until": "2026-01-05T14:00:00Z",
                "keep": 1000,
                "delivery_hours": 3,
            },
            {"value": 1.75, "flag": "too_late", "detail": {"per_hour": 2400}},
        ),
    ),
)
