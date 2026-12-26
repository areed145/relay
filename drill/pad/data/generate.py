"""Write ``historian.csv.gz``: 2 h 30 min of readings at pad 7, every minute.

    python drill/pad/data/generate.py

- 00:10 the transfer pump trips (60 psi to 0) until 01:30.
- The oil tank rises 1.2 %/min without the pump, past 80 % at about 00:44, and falls 3 %/min once it runs again.
- The generator burns 0.3 % of its fuel a minute, below 15 % at about 00:57, and is filled up at 01:20.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
TRIP, RESET, FUELED = 10, 90, 80  # minutes


def history(seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2026-12-12 01:00", periods=151, freq="1min")
    m = np.arange(len(idx), dtype=float)
    off = (m >= TRIP) & (m < RESET)
    level = np.empty_like(m)
    x = 40.0
    for i in range(len(m)):
        x = min(98.0, x + 1.2) if off[i] else max(40.0, x - 3.0)
        level[i] = x
    return pd.DataFrame(
        {
            "PUMP.pressure": np.where(off, 0.0, 60 + rng.normal(0, 0.5, len(m))),
            "TANK.level": level + rng.normal(0, 0.1, len(m)),
            "GEN.fuel": np.where(m < FUELED, 32 - 0.3 * m, 95 - 0.3 * (m - FUELED)),
        },
        index=idx,
    ).round(2)


if __name__ == "__main__":
    d = history()
    long = d.rename_axis("time").reset_index().melt(id_vars="time", var_name="tag", value_name="value")
    long.sort_values(["time", "tag"]).to_csv(HERE / "historian.csv.gz", index=False)
    for tag, low, high in (("PUMP.pressure", 20, None), ("TANK.level", None, 80), ("GEN.fuel", 15, None)):
        hit = d[tag] < low if low else d[tag] > high
        print(tag, "crosses at minute", int(np.argmax(hit.to_numpy())))
