"""Write ``historian.csv.gz``: 4 h 40 min of readings at hewie, every minute, through a 3 h 30 min power outage.

    python drill/outage/data/generate.py

- 00:10 the power goes out (mains 240 V to 0) until 03:40. Times are from the start of the history.
- The UPS runs the router and the house's computer: its battery falls 0.4 %/min, below 25 % at about 03:17, and
  recharges at 1 %/min once the power is back.
- The sump fills at 0.8 %/min until the backup pump starts at 00:40, then at 0.3 %/min; it passes 75 % at about
  01:49 and tops out at 100 % (the basement floor), and the main pump drains it at 3 %/min once the power is back.
- The freezer warms 0.06 °C/min, past -10 °C at about 02:21, and cools 0.25 °C/min with the power back.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
OUT, BACK = 10, 220  # minutes


def history(seed: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2026-12-12 01:00", periods=281, freq="1min")
    m = np.arange(len(idx), dtype=float)
    off = (m >= OUT) & (m < BACK)
    mains = np.where(off, 0.0, 240 + rng.normal(0, 1.0, len(m)))
    batt, sump, fz = np.empty_like(m), np.empty_like(m), np.empty_like(m)
    b, s, f = 100.0, 30.0, -18.0
    for i in range(len(m)):
        if off[i]:
            b -= 0.4
            s += 0.8 if m[i] < 40 else 0.3
            f += 0.06
        elif m[i] >= BACK:
            b = min(100.0, b + 1.0)
            s = max(30.0, s - 3.0)
            f = max(-18.0, f - 0.25)
        s = min(s, 100.0)
        batt[i], sump[i], fz[i] = b, s, f
    return pd.DataFrame(
        {
            "PANEL.mains_v": mains,
            "UPS.battery": batt,
            "SUMP.level": sump + rng.normal(0, 0.2, len(m)),
            "FREEZER.temperature": fz + rng.normal(0, 0.1, len(m)),
        },
        index=idx,
    ).round(2)


if __name__ == "__main__":
    d = history()
    long = d.rename_axis("time").reset_index().melt(id_vars="time", var_name="tag", value_name="value")
    long.sort_values(["time", "tag"]).to_csv(HERE / "historian.csv.gz", index=False)
    for tag, lim, op in (("UPS.battery", 25, "<"), ("SUMP.level", 75, ">"), ("FREEZER.temperature", -10, ">")):
        hit = d[tag] < lim if op == "<" else d[tag] > lim
        print(tag, "crosses at minute", int(np.argmax(hit.to_numpy())))
    print(f"{len(long)} readings, {d.index[0]} to {d.index[-1]}")
