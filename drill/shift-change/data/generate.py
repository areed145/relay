"""Write ``historian.csv.gz``: 18 hours of an operations center's six gas wells, every 5 minutes.

    python drill/shift-change/data/generate.py

- MW-04 starts loading up at 21:00: its gas rate falls from about 520 to about 250 Mscf/d by 04:00, in surges as
  slugs of liquid come and go, while its casing pressure climbs and its tubing pressure falls. It first dips
  below 300 at about 02:00 and stays below from about 03:00.
- 08:00 to 09:00 it is shut in (no flow, casing pressure building); at 09:00 it is opened, unloads (a surge to
  about 700) and settles near 520 by 10:00.
- The other five wells and the sales line run steady.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent


def history(seed: int = 21) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2026-12-03 18:00", "2026-12-04 12:00", freq="5min")
    h = (idx - idx[0]).total_seconds().to_numpy() / 3600 + 18  # hour of the clock, past 24 after midnight
    cols: dict[str, np.ndarray] = {"SALES.line_p": 410 + rng.normal(0, 2, len(h))}
    for i in range(1, 7):
        base = 420 + 30 * i
        cols[f"MW-{i:02d}.gas_rate"] = base + rng.normal(0, 8, len(h))
        cols[f"MW-{i:02d}.casing_p"] = 620 + rng.normal(0, 3, len(h))
        cols[f"MW-{i:02d}.tubing_p"] = 450 + rng.normal(0, 3, len(h))
    load = np.clip((h - 21) / 7, 0, 1)  # 0 at 21:00, 1 by 04:00
    shut = (h >= 32) & (h < 33)  # 08:00 to 09:00
    after = h >= 33
    rate = 520 - 270 * load + rng.normal(0, 12, len(h)) * load
    rate = np.where(shut, 0.0, rate)
    unload = np.clip(1 - (h - 33), 0, 1)  # a surge that fades over the hour after 09:00
    rate = np.where(after, 520 + 180 * unload + rng.normal(0, 8, len(h)), rate)
    cp = 640 + 120 * load
    cp = np.where(shut, 760 + 60 * (h - 32), cp)
    cp = np.where(after, 640 + 180 * unload, cp)
    tp = np.where(after | ~shut, 450 - 60 * load * ~after, 700)
    cols["MW-04.gas_rate"], cols["MW-04.casing_p"], cols["MW-04.tubing_p"] = rate, cp, tp
    return pd.DataFrame(cols, index=idx).round(1)


if __name__ == "__main__":
    d = history()
    long = d.rename_axis("time").reset_index().melt(id_vars="time", var_name="tag", value_name="value")
    long.sort_values(["time", "tag"]).to_csv(HERE / "historian.csv.gz", index=False)
    low = d["MW-04.gas_rate"] < 300
    first = d.index[low.to_numpy()][0]
    print("MW-04 first below 300 at", first, "; back above at", d.index[(~low & (d.index > first)).to_numpy()][0])
    print(f"{len(long)} readings, {d.index[0]} to {d.index[-1]}")
