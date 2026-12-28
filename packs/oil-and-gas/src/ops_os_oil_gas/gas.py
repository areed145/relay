"""Natural gas: absolute units, and how far it is from an ideal one."""

from __future__ import annotations

import math

from seer.methods import Refusal

ATM = 14.696  # psi


def rankine(f: float) -> float:
    return f + 459.67


def z_factor(psia: float, temp_f: float, gravity: float, co2_pct: float = 0, h2s_pct: float = 0) -> float:
    """Dranchuk and Abou-Kassem's fit of the Standing-Katz chart (1975), at Sutton's pseudocritical point (1985).

    Wichert and Aziz's correction (1972) is for CO2 and H2S.
    """
    tc = 169.2 + 349.5 * gravity - 74.0 * gravity**2
    pc = 756.8 - 131.0 * gravity - 3.6 * gravity**2
    a, b = (co2_pct + h2s_pct) / 100, h2s_pct / 100
    off = 120 * (a**0.9 - a**1.6) + 15 * (math.sqrt(b) - b**4)
    pc, tc = pc * (tc - off) / (tc + b * (1 - b) * off), tc - off
    t, p = rankine(temp_f) / tc, psia / pc
    if not (1.05 <= t <= 3 and p <= 15):
        raise Refusal("not_applicable", f"At {psia:.0f} psia and {temp_f:g} °F this gas is outside the chart its volume is from.")
    c1 = 0.3265 - 1.07 / t - 0.5339 / t**3 + 0.01569 / t**4 - 0.05165 / t**5
    c2 = 0.5475 - 0.7361 / t + 0.1844 / t**2
    c3 = 0.1056 * (-0.7361 / t + 0.1844 / t**2)

    def off_by(z: float) -> float:
        r = 0.27 * p / (z * t)
        last = 0.6134 * (1 + 0.721 * r**2) * r**2 / t**3 * math.exp(-0.721 * r**2)
        return float(z - (1 + c1 * r + c2 * r**2 - c3 * r**5 + last))

    low, high = 0.2, 3.0
    for _ in range(60):
        mid = (low + high) / 2
        low, high = (mid, high) if off_by(mid) < 0 else (low, mid)
    return (low + high) / 2


def density(psia: float, temp_f: float, gravity: float, z: float) -> float:
    """lb/ft3"""
    return 28.964 * gravity * psia / (z * 10.7316 * rankine(temp_f))
