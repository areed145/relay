"""A garden's water: what sun, wind and heat take out of the soil, and what rain and sprinklers put back."""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any, Literal, Self

from pydantic import Field, model_validator
from seer.methods import Example, Inputs, Method, NotEnough, Series
from seer.methods.base import Number
from seer.methods.comparing import mean

from .days import Zone, by_day, counted, whole

INCH = 25.4
HOLDS = {"sand": 0.07, "loam": 0.16, "clay": 0.17}  # water that plants can use, as a share of the soil's depth (FAO-56, table 19)


class WateringIn(Inputs):
    temperature: Series = Field(description="Outdoor temperature, °F")
    humidity: Series = Field(description="Outdoor relative humidity, percent")
    wind: Series = Field(description="Mean wind speed, mph")
    sun: Series = Field(description="Sunlight on level ground, W/m2")
    rain: Series = Field(description="Rain so far today, inches: a counter that starts again at midnight")
    sprinkled: Series | None = Field(None, description="Minutes this zone has run so far today. Leave out if it never ran")
    sprinkler_in_per_hour: Number | None = Field(
        None, gt=0, le=5, description="What the zone puts down in an hour, measured with cups"
    )
    zone: Zone
    latitude: Number = Field(ge=-66, le=66, description="Of the garden, in degrees")
    elevation_ft: Number = Field(0, ge=-300, le=12_000)
    wind_height_ft: Number = Field(6.6, ge=3, le=50, description="How high the wind is measured")
    soil: Literal["sand", "loam", "clay"]
    root_depth_in: Number = Field(6, ge=2, le=60, description="How deep the roots go: about 6 for a lawn, 18 for shrubs")
    plant_factor: Number = Field(
        0.6, gt=0, le=1.3, description="Water used against cool grass: 0.6 a warm lawn, 0.8 a cool one, 0.5 shrubs"
    )
    dry_pct: Number = Field(50, ge=20, le=80, description="How much of the soil's water may go before it is time to water")

    @model_validator(mode="after")
    def _rate(self) -> Self:
        if self.sprinkled and self.sprinkler_in_per_hour is None:
            raise ValueError("sprinkled needs sprinkler_in_per_hour: set out cups, run the zone, and measure what they catch")
        return self


def vapor(c: float) -> float:
    """The pressure of saturated water vapor, kPa."""
    return 0.6108 * math.exp(17.27 * c / (c + 237.3))


def reference_et(
    tmin: float, tmax: float, vapor_kpa: float, wind2: float, sun_mj: float, latitude: float, elevation: float, day: int
) -> float:
    """Millimeters a day that well-watered cool grass uses (FAO-56, equation 6). Degrees Celsius, m/s at 2 m, MJ/m2 and meters."""
    t = (tmin + tmax) / 2
    slope = 4098 * vapor(t) / (t + 237.3) ** 2
    pressure = 101.3 * ((293 - 0.0065 * elevation) / 293) ** 5.26
    dry = 0.000665 * pressure
    full = (vapor(tmax) + vapor(tmin)) / 2
    phi = math.radians(latitude)
    tilt = 0.409 * math.sin(2 * math.pi / 365 * day - 1.39)
    sunset = math.acos(max(min(-math.tan(phi) * math.tan(tilt), 1), -1))
    above = sunset * math.sin(phi) * math.sin(tilt) + math.cos(phi) * math.cos(tilt) * math.sin(sunset)
    top = 24 * 60 / math.pi * 0.082 * (1 + 0.033 * math.cos(2 * math.pi / 365 * day)) * above
    clear = (0.75 + 2e-5 * elevation) * top
    share = min(max(sun_mj / clear, 0.3), 1.0)
    black = 4.903e-9 * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2
    out = black * (0.34 - 0.14 * math.sqrt(vapor_kpa)) * (1.35 * share - 0.35)
    net = 0.77 * sun_mj - out
    top_line = 0.408 * slope * net + dry * 900 / (t + 273) * wind2 * (full - vapor_kpa)
    return max(top_line / (slope + dry * (1 + 0.34 * wind2)), 0.0)


def watering_need(x: WateringIn) -> dict[str, Any]:
    sky = {k: by_day(getattr(x, k), x.zone) for k in ("temperature", "humidity", "wind", "sun", "rain")}
    ran = by_day(x.sprinkled, x.zone) if x.sprinkled else {}
    meters = x.wind_height_ft * 0.3048
    to_two = 4.87 / math.log(67.8 * meters - 5.42)
    every = sorted(set().union(*sky.values()))
    used: dict[str, tuple[float, float, float]] = {}  # each whole day's use, rain and sprinkling, in inches
    for d in every:
        if not all(whole(sky[k].get(d, [])) for k in ("temperature", "humidity", "wind", "sun")) or d not in sky["rain"]:
            continue
        temps = [(v - 32) / 1.8 for _, v in sky["temperature"][d]]
        air = vapor(mean(temps)) * min(mean([v for _, v in sky["humidity"][d]]), 100) / 100
        by_hour: dict[int, list[float]] = {}
        for t, v in sky["sun"][d]:
            by_hour.setdefault(t.hour, []).append(max(v, 0.0))
        sun = mean([mean(v) for v in by_hour.values()]) * 0.0864
        wind = mean([v for _, v in sky["wind"][d]]) * 0.44704 * to_two
        et = reference_et(
            min(temps), max(temps), air, wind, sun, x.latitude, x.elevation_ft * 0.3048, date.fromisoformat(d).timetuple().tm_yday
        )
        fell = counted(sky["rain"][d])
        put = counted(ran[d]) / 60 * (x.sprinkler_in_per_hour or 0) if d in ran else 0.0
        used[d] = (et / INCH, fell, put)
    if len(used) < 5:
        raise NotEnough(f"There are {len(used)} whole days with temperature, humidity, wind, sun and rain, and it takes five.")
    names = sorted(used)
    today = every[-1] if every[-1] not in used else None  # so far
    until = max(names[-1], every[-2] if today else every[-1])
    span = (date.fromisoformat(until) - date.fromisoformat(names[0])).days + 1
    if span - len(names) > max(span // 5, 1):
        raise NotEnough(f"{span - len(names)} of the {span} days miss some of the weather, so what the soil lost isn't known.")
    typical = mean([u for u, _, _ in used.values()])
    holds = HOLDS[x.soil] * x.root_depth_in
    dry = holds * x.dry_pct / 100

    def gone(start: float) -> float:
        """How much water is missing from the soil at the end, from how much was at the start."""
        missing = start
        for i in range(span):
            d = (date.fromisoformat(names[0]) + timedelta(days=i)).isoformat()
            et, fell, put = used.get(d, (typical, 0.0, 0.0))
            thirsty = min((holds - missing) / (holds - dry), 1.0)  # plants use less once it is dry (FAO-56, equation 84)
            missing = min(max(missing - fell - put, 0.0) + et * x.plant_factor * max(thirsty, 0.0), holds)
        if today:  # what fell or was put this morning counts
            rained = counted(sky["rain"][today]) if today in sky["rain"] else 0.0
            missing = max(
                missing - rained - (counted(ran[today]) / 60 * (x.sprinkler_in_per_hour or 0) if today in ran else 0.0), 0.0
            )
        return missing

    low, high = gone(0.0), gone(holds)
    now = (low + high) / 2
    a_day = mean([used[d][0] for d in names[-7:]]) * x.plant_factor
    fell, put = sum(r for _, r, _ in used.values()), sum(p for _, _, p in used.values())
    detail: dict[str, Any] = {
        "soil_holds_in": holds,
        "water_at_in": dry,
        "uses_in_a_day": a_day,
        "rain_in": fell,
        "sprinkled_in": put,
        "days": len(names),
    }
    basis = "the soil's water, day by day: what the plants used by the sun, wind, heat and humidity, less rain and "
    basis += "sprinkling. The range is "
    basis += "from starting with full or with dry soil. Shade, slope and runoff aren't in it"
    if low < dry <= high and high - low > dry / 4:
        raise NotEnough(
            f"After {span} days it still depends on how wet the soil was at the start: between {low:.2f} and {high:.2f} "
            "in are missing, "
            f"and {dry:.2f} is when to water. Give more days, or push a screwdriver into the soil."
        )
    said = {"value": now, "unit": "in missing", "low": low, "high": high, "expected": dry, "basis": basis}
    if now >= dry:
        says = f"Yes, water: {now:.2f} in of the {holds:.2f} the soil holds is gone, and {dry:.2f} is the time to."
        if x.sprinkler_in_per_hour:
            detail["minutes"] = now / x.sprinkler_in_per_hour * 60
            says += f" Refilling it takes {detail['minutes']:.0f} minutes on this zone."
        return said | {"flag": "water_now", "says": says, "detail": detail}
    days = (dry - now) / a_day if a_day > 0 else math.inf
    detail["days_left"] = days if math.isfinite(days) else None
    says = f"No: {now:.2f} in is missing and it is time at {dry:.2f}. "
    says += f"Without rain that is in about {days:.0f} days." if days < 60 else "It hardly dries in this weather."
    return said | {"flag": None, "says": says, "detail": detail}


def _hourly(days: int, value: float, other: float | None = None) -> dict[str, Any]:
    """Steady, or swinging between two values with the hour."""
    start = datetime.fromisoformat("2026-07-01T00:00+00:00")
    out = []
    for i in range(days * 24):
        v = value if other is None else (value + other) / 2 + (value - other) / 2 * math.cos(2 * math.pi * (i % 24 - 12) / 24)
        out.append({"at": (start + timedelta(hours=i)).isoformat(), "value": v})
    return {"readings": out}


WATERING_NEED = Method(
    name="watering_need",
    title="Whether a garden zone needs water, or the rain did it",
    takes=WateringIn,
    run=watering_need,
    standard="FAO Irrigation and Drainage Paper 56 (Penman-Monteith, and a daily water balance)",
    holds="For a lawn or a bed in the open, from local weather, over a week to a month.",
    needs="Five whole days of temperature, humidity, wind, sun and rain, the soil, and for the minutes to water the zone's rate.",
    examples=(
        Example(
            "A sandy lawn's 6 in hold 0.42 in. Rain of 1 in every day fills it, so only the last day's use is missing.",
            {
                "temperature": _hourly(10, 90, 70),
                "humidity": _hourly(10, 60),
                "wind": _hourly(10, 5),
                "sun": _hourly(10, 250),
                "rain": _hourly(10, 1.0),
                "zone": "UTC",
                "latitude": 30,
                "soil": "sand",
            },
            {"flag": None, "expected": 0.21, "detail": {"soil_holds_in": 0.42, "rain_in": 10}},
        ),
    ),
)
