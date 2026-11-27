"""Data quality report for a stitched ticker: ranges, gaps, roll jumps, weekend sessions.

Gaps: there is no MOEX holiday calendar in our dependencies, so a missing weekday is classified
against the other tickers. Missing for everyone -> exchange closure (holiday, 2022 shutdown);
missing only here -> a real hole in the data; no other ticker covers the date -> unknown.
"""
import numpy as np
import pandas as pd

from .regimes import BREAKS, regime_stats

JUMP_Z = 4.0           # adjusted roll-day return beyond this many rolling sigmas is suspicious
VOL_WINDOW = 20


def classify_gaps(mine, others):
    """Missing weekdays inside the range of `mine`, each marked closure / gap / unknown."""
    mine = pd.DatetimeIndex(mine).sort_values()
    others = pd.DatetimeIndex(others).sort_values()
    if mine.empty:
        return pd.DataFrame(columns=["date", "kind"])
    missing = pd.bdate_range(mine[0], mine[-1]).difference(mine)
    kind = []
    for d in missing:
        if others.empty or d < others[0] or d > others[-1]:
            kind.append("unknown")
        else:
            kind.append("gap" if d in others else "closure")
    return pd.DataFrame({"date": missing, "kind": kind})


def gap_runs(gaps):
    """Collapse consecutive missing weekdays of the same kind into runs."""
    if gaps.empty:
        return gaps.assign(end=pd.Series(dtype="datetime64[ns]"), days=pd.Series(dtype=int))
    g = gaps.sort_values("date").reset_index(drop=True)
    bd = pd.offsets.BDay(1)
    new = (g.date - bd != g.date.shift()) | (g.kind != g.kind.shift())
    run = new.cumsum()
    return g.groupby(run).agg(date=("date", "first"), end=("date", "last"), kind=("kind", "first"),
                              days=("date", "size")).reset_index(drop=True)


def roll_jumps(cont, schedule):
    """Roll-day returns of the raw splice and of the ratio-adjusted series, with a z-score
    against the rolling volatility of the preceding days."""
    r = np.log(cont.close_ratio).diff()
    raw = np.log(cont.close).diff()
    sigma = r.rolling(VOL_WINDOW, min_periods=10).std().shift(1)
    out = []
    for s in schedule.itertuples():
        d = s.roll_date
        if d not in cont.index:
            out.append({"roll_date": d, "front": s.front, "next": s.next, "raw_ret": np.nan,
                        "adj_ret": np.nan, "z": np.nan, "gap_source": s.gap_source, "flag": "roll date not in series"})
            continue
        z = r[d] / sigma[d] if sigma[d] and pd.notna(sigma[d]) else np.nan
        flag = ""
        if s.gap_source == "none":
            flag = "no common price: unadjusted"
        elif pd.notna(z) and abs(z) > JUMP_Z:
            flag = f"|z|>{JUMP_Z:g}"
        elif pd.notna(s.gap_ref_date) and (d - s.gap_ref_date).days > 4:
            flag = "stale gap reference"
        out.append({"roll_date": d, "front": s.front, "next": s.next, "raw_ret": raw[d], "adj_ret": r[d],
                    "z": z, "gap_source": s.gap_source, "flag": flag})
    return pd.DataFrame(out)


def report(ticker, cont, wk, hourly, hourly_wk, schedule, config, other_dates):
    """Plain-text report, also written to data/history_meta/<TICKER>/check.txt."""
    L = []
    p = L.append
    p(f"# {ticker} data check")
    p("")
    if cont.empty:
        p("No data.")
        return "\n".join(L)
    p(f"daily   weekday bars: {len(cont):5d}  {cont.index[0].date()} .. {cont.index[-1].date()}")
    if not wk.empty:
        p(f"daily   weekend bars: {len(wk):5d}  {wk.index[0].date()} .. {wk.index[-1].date()}  (kept separately)")
    else:
        p("daily   weekend bars:     0")
    if not hourly.empty:
        per_day = hourly.groupby("trading_date").size()
        p(f"hourly  weekday bars: {len(hourly):5d}  {hourly.trading_date.iloc[0].date()} .. "
          f"{hourly.trading_date.iloc[-1].date()}  bars/day median {per_day.median():.0f}, "
          f"min {per_day.min()}, max {per_day.max()}")
        covered = cont.index[cont.index >= hourly.trading_date.iloc[0]]
        no_h = covered.difference(pd.DatetimeIndex(per_day.index))
        p(f"        daily dates without hourly bars (since hourly start): {len(no_h)}"
          + (f"  e.g. {', '.join(str(d.date()) for d in no_h[:5])}" if len(no_h) else ""))
    else:
        p("hourly  weekday bars:     0")
    p(f"hourly  weekend bars: {len(hourly_wk):5d}")
    p(f"contracts in chain: {cont.contract.nunique()}, rolls: {len(schedule)}")
    if config.get("truncated_contracts"):
        p(f"truncated contracts dropped: {config['truncated_contracts']} (ISS lost their rows after the code "
          f"was reused); series starts {config.get('series_start')} after {config.get('chain_break')}")
    held = held_before_expiry(cont, schedule)
    if len(held):
        p(f"held contract: longest time before its expiry {held.max()} calendar days ({held.idxmax()})")
    p("")
    p("## Roll rule")
    p(f"N = {config['n']} trading days before expiry (data {config.get('n_data', config['n'])}, "
      f"floor {config.get('min_n') or '-'}, cap {config.get('n_max', '-')}), calibrated on "
      f"{config['calibration_pairs']} pairs expiring before the holdout start {config['holdout_start']}")
    if "n_live" in config:
        p(f"live trading: N = {config['n_live']} (at least {config['n_live_min']} for execution)")
    lead = schedule.oi_days_before.dropna()
    if len(lead):
        src = schedule.cross_source.value_counts().to_dict() if "cross_source" in schedule else {}
        p(f"sustained crossover lead, all history: median {lead.median():.0f}, "
          f"p10 {lead.quantile(.1):.0f}, p90 {lead.quantile(.9):.0f} trading days before expiry; "
          f"no crossover in {schedule.oi_days_before.isna().sum()} rolls"
          + (f"; source {', '.join(f'{k} {v}' for k, v in src.items())}" if src else ""))
    p("")
    p("## Gaps (missing weekdays)")
    runs = gap_runs(classify_gaps(cont.index, other_dates))
    for k in ("gap", "closure", "unknown"):
        sub = runs[runs.kind == k]
        p(f"{k:8s}: {int(sub.days.sum()) if len(sub) else 0} days in {len(sub)} runs")
    holes = runs[runs.kind != "closure"].sort_values("days", ascending=False).head(10)
    for r in holes.itertuples():
        p(f"  {r.kind:7s} {r.date.date()} .. {r.end.date()}  ({r.days} weekdays)")
    p("")
    p("## Roll jumps")
    j = roll_jumps(cont, schedule)
    if j.empty:
        p("no rolls")
    else:
        p(f"|raw splice return| median {j.raw_ret.abs().median():.2%}, max {j.raw_ret.abs().max():.2%}")
        p(f"|adjusted return|   median {j.adj_ret.abs().median():.2%}, max {j.adj_ret.abs().max():.2%}")
        flagged = j[j.flag != ""]
        p(f"flagged rolls: {len(flagged)} of {len(j)}")
        for r in flagged.itertuples():
            p(f"  {r.roll_date.date()} {r.front} -> {r.next}: raw {r.raw_ret:+.2%}, adj {r.adj_ret:+.2%}, "
              f"z {r.z:+.1f}  [{r.flag}]")
    p("")
    p("## Structural breaks (validate strategies on these periods separately)")
    pct = lambda v: "n/a" if pd.isna(v) else f"{v:.0%}"
    for b, st in zip(BREAKS, regime_stats(cont, ticker)):
        if st["window_days"] == 0:
            p(f"{b.key}: no data in the stress window {st['window']} (series starts later)")
            continue
        line = (f"{b.key}: stress {st['window']}, {st['window_days']} bars, vol {st['window_vol']:.0%} ann., "
                f"worst day {st['window_worst_day']:.1%}")
        if st["regime_change"]:
            line += (f"; REGIME CHANGE from {b.regime_change}: vol year before {pct(st['vol_year_before'])}, "
                     f"year after {pct(st['vol_year_after'])}")
        p(line)
        p(f"  {b.note}")
    p("")
    p("## Other checks")
    bad_hl = (cont.high < cont.low).sum()
    nonpos = (cont[["open", "high", "low", "close"]] <= 0).any(axis=1).sum()
    p(f"bars with high < low: {bad_hl}; non-positive prices: {nonpos}")
    p(f"bars with no close (settlement only): {cont.close.isna().sum()}")
    p(f"weekday bars with zero volume: {(cont.volume.fillna(0) == 0).sum()}; "
      f"longest run without trades: {longest_run(cont.volume.fillna(0) == 0)} bars")
    neg = (cont.close_add <= 0).sum()
    if neg:
        p(f"WARNING: additive-adjusted close <= 0 on {neg} bars (use ratio adjustment for returns)")
    return "\n".join(L)


def longest_run(mask):
    """Length of the longest run of True values."""
    m = pd.Series(mask).astype(bool).to_numpy()
    best = cur = 0
    for v in m:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return best


def held_before_expiry(cont, schedule):
    """Per front contract of the schedule: calendar days between the first bar the series holds it
    and its expiry. A front-month series should stay within one contract cycle."""
    if schedule.empty or cont.empty:
        return pd.Series(dtype=int)
    first = cont.reset_index().groupby("contract").date.min()
    exp = schedule.set_index("front").front_expiry
    common = first.index.intersection(exp.index)
    return (exp[common] - first[common]).dt.days


def around_roll(cont, contracts, roll, days=5):
    """Table around one roll: front and next raw closes, continuous raw and adjusted closes."""
    i = cont.index.get_loc(roll.roll_date)
    win = cont.iloc[max(0, i - days): i + days + 1]
    f, x = contracts[roll.front], contracts[roll.next]
    t = pd.DataFrame({"front": f.close.reindex(win.index), "next": x.close.reindex(win.index),
                      "held": win.contract, "cont_raw": win.close, "cont_add": win.close_add,
                      "cont_ratio": win.close_ratio}, index=win.index)
    t["mark"] = np.where(t.index == roll.roll_date, "<- roll", np.where(t.index == roll.gap_ref_date, "<- gap ref", ""))
    return t
