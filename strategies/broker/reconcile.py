"""Reconcile T-Invest sandbox hourly candles with ISS hourly candles of the same contract.

Both are keyed by the candle start in Moscow time (T-Invest returns UTC, ISS returns MSK). Incomplete candles
(the current hour; ISS is also 15 minutes delayed) are dropped on both sides. Reported: candles present on one
side only (by hour of day), and for matched candles the share of exact matches and the size of differences in
open/high/low/close (points and ticks) and volume. Nothing is written to the backtest history cache: the
reconciliation window lies inside the locked holdout and only market-data plumbing is compared, never a
strategy.
"""
import numpy as np
import pandas as pd

from ..data import iss

PRICES = ("open", "high", "low", "close")


def iss_hourly(secid, start, end):
    df = iss.paged(f"engines/futures/markets/forts/securities/{secid}/candles.json", "candles",
                   {"interval": 60, "from": pd.Timestamp(start).strftime("%Y-%m-%d"),
                    "till": pd.Timestamp(end).strftime("%Y-%m-%d")})
    if df.empty:
        return pd.DataFrame(columns=["begin", *PRICES, "volume"])
    df = df[["begin", *PRICES, "volume"]].copy()
    df["begin"] = pd.to_datetime(df.begin)
    return df.drop_duplicates("begin").sort_values("begin").reset_index(drop=True)


def compare(ti, ix, tick=1.0, cutoff=None, start=None):
    """ti: T-Invest frame (begin MSK, prices, volume, complete); ix: ISS frame. Both are cut to the same window
    [start, cutoff): start = first hour requested from T-Invest (ISS is fetched by whole days), cutoff = the
    incomplete hour. Returns (summary dict, merged frame)."""
    ti = ti[ti.complete] if "complete" in ti else ti
    if cutoff is not None:
        ti, ix = ti[ti.begin < cutoff], ix[ix.begin < cutoff]
    if start is not None:
        ti, ix = ti[ti.begin >= start], ix[ix.begin >= start]
    m = ti.merge(ix, on="begin", how="outer", suffixes=("_ti", "_iss"), indicator=True)
    both = m[m._merge == "both"].copy()
    out = {"tinvest": int(len(ti)), "iss": int(len(ix)), "matched": int(len(both)),
           "only_tinvest": int((m._merge == "left_only").sum()), "only_iss": int((m._merge == "right_only").sum()),
           "first": str(m.begin.min()) if len(m) else "-", "last": str(m.begin.max()) if len(m) else "-"}
    for c in PRICES:
        d = (both[f"{c}_ti"] - both[f"{c}_iss"]).abs()
        both[f"d_{c}"] = d / tick
        out[c] = {"exact": float((d < tick / 2).mean()) if len(d) else np.nan,
                  "max_ticks": float(d.max() / tick) if len(d) else np.nan,
                  "p99_ticks": float(d.quantile(0.99) / tick) if len(d) else np.nan}
    vr = both.volume_ti / both.volume_iss.replace(0, np.nan)
    out["volume"] = {"exact": float((both.volume_ti == both.volume_iss).mean()) if len(both) else np.nan,
                     "ratio_median": float(vr.median()) if len(vr.dropna()) else np.nan,
                     "ratio_p5": float(vr.quantile(0.05)) if len(vr.dropna()) else np.nan,
                     "ratio_p95": float(vr.quantile(0.95)) if len(vr.dropna()) else np.nan}
    hours = lambda s: m[m._merge == s].begin.dt.hour.value_counts().sort_index().to_dict()   # noqa: E731
    out["only_tinvest_by_hour"], out["only_iss_by_hour"] = hours("left_only"), hours("right_only")
    lst = lambda s: [f"{t:%Y-%m-%d %H:%M} {t:%a}" for t in m[m._merge == s].begin.head(50)]   # noqa: E731
    out["only_tinvest_list"], out["only_iss_list"] = lst("left_only"), lst("right_only")
    both["worst"] = both[[f"d_{c}" for c in PRICES]].max(axis=1)
    return out, m.assign(**{k: both[k] for k in [f"d_{c}" for c in PRICES] + ["worst"]})


def report_md(out, merged, contract, tick):
    L = [f"# T-Invest sandbox vs ISS: hourly candles of {contract}\n",
         f"Window {out['first']} .. {out['last']} (candle start, Moscow time), incomplete candles dropped. "
         f"Tick {tick:g} point.\n",
         "| | candles |\n|---|---|",
         f"| T-Invest | {out['tinvest']} |", f"| ISS | {out['iss']} |", f"| matched | {out['matched']} |",
         f"| only T-Invest | {out['only_tinvest']} |", f"| only ISS | {out['only_iss']} |\n",
         "| field | exact match | p99 diff, ticks | max diff, ticks |\n|---|---|---|---|"]
    for c in PRICES:
        x = out[c]
        L.append(f"| {c} | {x['exact']:.1%} | {x['p99_ticks']:.0f} | {x['max_ticks']:.0f} |")
    v = out["volume"]
    L.append(f"| volume | {v['exact']:.1%} | ratio T-Invest/ISS median {v['ratio_median']:.3f} "
             f"(p5 {v['ratio_p5']:.3f}, p95 {v['ratio_p95']:.3f}) | |\n")
    if out["only_tinvest"] or out["only_iss"]:
        L.append(f"One side only, by hour of day (MSK): T-Invest {out['only_tinvest_by_hour']}, "
                 f"ISS {out['only_iss_by_hour']}.\n")
        for side, key in (("T-Invest", "only_tinvest_list"), ("ISS", "only_iss_list")):
            if out.get(key):
                L.append(f"Only in {side} (candle start MSK): " + ", ".join(out[key]) + "\n")
    w = merged[merged._merge == "both"].sort_values("worst", ascending=False).head(10)
    if len(w) and w.worst.iloc[0] > 0:
        L.append("Largest differences:\n\n| begin | T-Invest O/H/L/C | ISS O/H/L/C | max diff, ticks |\n|---|---|---|---|")
        for r in w.itertuples():
            if r.worst <= 0:
                break
            L.append(f"| {r.begin} | {r.open_ti:g}/{r.high_ti:g}/{r.low_ti:g}/{r.close_ti:g} | "
                     f"{r.open_iss:g}/{r.high_iss:g}/{r.low_iss:g}/{r.close_iss:g} | {r.worst:.0f} |")
    return "\n".join(L) + "\n"
