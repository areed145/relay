"""Write ``historian.csv.gz``: the tower drill's 22 minutes of facility monitor readings, every 10 seconds.

    python drill/tower/data/generate.py

- 00:05:00 GS-28R's DDM walks out of tolerance (past ±15 µA) and stays out until the standby transmitter takes over
  at 00:14:00.
- 00:09:00 CCR-28L's loop current drops from 6.6 A to 4.8 A (a section of edge lights out) until 00:20:00.
- Everything else stays in tolerance.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent


def history(seed: int = 11) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2026-11-14 21:40", periods=22 * 6 + 1, freq="10s")
    m = (idx - idx[0]).total_seconds().to_numpy() / 60  # minutes
    cols: dict[str, np.ndarray] = {}
    for nav in ("LOC-28R", "GS-28R", "LOC-28L", "GS-28L"):
        cols[f"{nav}.ddm"] = rng.normal(0, 2.0, len(idx))
        cols[f"{nav}.rf_power"] = 100 + rng.normal(0, 0.5, len(idx))
    drift = np.clip((m - 5) / 0.75, 0, 1) * 24  # out of tolerance within 45 s
    on = (m >= 5) & (m < 14)
    cols["GS-28R.ddm"] = cols["GS-28R.ddm"] + np.where(on, drift, 0)
    for ccr in ("CCR-28R", "CCR-28L"):
        cols[f"{ccr}.current"] = 6.6 + rng.normal(0, 0.03, len(idx))
    cols["CCR-28L.current"] = np.where((m >= 9) & (m < 20), 4.8 + rng.normal(0, 0.03, len(idx)), cols["CCR-28L.current"])
    return pd.DataFrame(cols, index=idx).round(3)


if __name__ == "__main__":
    d = history()
    long = d.rename_axis("time").reset_index().melt(id_vars="time", var_name="tag", value_name="value")
    long.sort_values(["time", "tag"]).to_csv(HERE / "historian.csv.gz", index=False)
    print(f"{len(long)} readings, {d.index[0]} to {d.index[-1]}")
