"""Realized volatility of the underlying and comparison with IV.

Notes:
 * MOEX has weekend sessions. Only weekday closes are used, otherwise
   weekend moves understate volatility (we annualise with 252 trading days).
 * A dividend gap is not a market move: the return across the ex-date is dropped.
   The ex-date is detected as a daily drop > 8% in the full data (weekends included).

Run:  python realized.py GAZP   (after fetch_moex.py and model.py)
Output: data/<ticker>/rv_daily.csv, iv_vs_rv.csv
"""
import os

import numpy as np
import pandas as pd

from common import DATA
WINDOWS = (10, 20, 60, 250)
GAP = -0.08


def realized_series():
    c = pd.read_csv(os.path.join(DATA, "daily.csv"), parse_dates=["begin"]).set_index("begin").close
    full = np.log(c).diff()
    gaps = full[full < GAP].index                       # dividend ex-dates
    wd = c[c.index.dayofweek < 5]
    r = np.log(wd).diff().dropna()
    for g in gaps:                                      # weekday whose return spans the ex-date
        after = r.index[r.index >= g]
        if len(after):
            r = r.drop(after[0])
    rv = pd.DataFrame({f"rv{w}": r.rolling(w).std() * np.sqrt(252) for w in (20, 60)})
    rv["close"] = wd.reindex(rv.index)
    return r, rv.dropna(subset=["rv20"]), list(gaps)


def main():
    r, rv, gaps = realized_series()
    rv.to_csv(os.path.join(DATA, "rv_daily.csv"))
    now = {w: r.tail(w).std() * np.sqrt(252) for w in WINDOWS}

    par = pd.read_csv(os.path.join(DATA, "svi_params.csv"))
    out = par[["expiry", "days", "T", "atm_iv", "F"]].copy()
    out["rv20"], out["rv60"] = now[20], now[60]
    out["iv_rv20"] = out.atm_iv / out.rv20
    out["move_iv"] = out.atm_iv * np.sqrt(out["T"]) * out.F      # 1 sigma, in price units
    out["move_rv"] = out.rv20 * np.sqrt(out["T"]) * out.F
    out.to_csv(os.path.join(DATA, "iv_vs_rv.csv"), index=False)

    print("ex-dates:", [g.date() for g in gaps])
    print("RV:", {w: f"{v * 100:.1f}%" for w, v in now.items()})
    print(out.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
