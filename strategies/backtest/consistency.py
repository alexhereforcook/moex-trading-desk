"""Backtest vs live consistency check for Donchian Si H (diagnostic, pre-holdout only, logged as kind "diagnostic").

Two differences between the backtest and live trading are measured, the strategy and its parameters unchanged:
  1. candle set: live sees only candles kept by strategies/data/sessions.keep_mask (no weekend sessions);
     load_bars applies the same rule, so the backtest already uses it; the check counts what it removes.
  2. roll: the backtest series rolls N = 1 weekday trading day before the front's last trading day (N calibrated
     from OI crossovers, data/history_meta/Si/roll_config.json); live rolls n_live = 3 days before the ISS last
     trading day. The series is rebuilt in memory from the cache with N = n_live (nothing on disk changes) and
     the same Donchian 40/20 + vol sizing + costs runs on it.
Not an optimisation: no parameter is chosen from this; the rows go to the journal as diagnostics (not trials).
"""
import os
import shutil
import tempfile

import numpy as np
import pandas as pd

from ..data.sessions import keep_mask
from ..live import rules
from ..live.shadow import build_series
from ..examples.donchian import Donchian
from . import data as D
from . import journal
from .config import SLIP_ATR_K, instrument
from .engine import Prepared, simulate
from .metrics import summary
from .report import REPORTS
from .sizing import stress_slippage, vol_target_contracts

PARAMS = {"entry": 40, "exit": 20}
TICKER = "Si"


def load_from(root, ticker, tf="H"):
    old = D.HISTORY
    D.HISTORY = root
    try:
        return D.load_bars(ticker, tf)
    finally:
        D.HISTORY = old


def run(bars, inst, label):
    s = Donchian(**PARAMS)
    tg = np.asarray(s.signals(D.strategy_view(bars)), float) * vol_target_contracts(bars, inst)
    prep = Prepared(bars, inst, account=1_000_000)
    res = simulate(prep, tg)
    m = summary(res)
    st = summary(simulate(Prepared(bars, inst, account=1_000_000,
                                   slip_points=stress_slippage(bars, inst, SLIP_ATR_K["base"])), tg), trades=res.trades)
    return {"label": label, "sharpe": m["sharpe"], "sharpe_stress": st["sharpe"], "cagr": m["cagr"],
            "max_dd": m["max_dd"], "trades": m["trades"], "cost_rub": m["cost_rub"], "start": m["start"],
            "end": m["end"], "bars": len(bars), "rolls": int(bars.roll.sum()), "roll_fallback": int(bars.roll_fallback.sum())}


def evaluate(journal_path=None):
    inst = instrument(TICKER)
    raw_h = pd.read_csv(os.path.join(D.HISTORY, TICKER, "continuous_H.csv"), parse_dates=["begin", "trading_date"],
                        usecols=["begin", "trading_date"])
    pre = raw_h[raw_h.trading_date < D.HOLDOUT_START]
    post = raw_h[raw_h.trading_date >= D.HOLDOUT_START]
    out = {"session_dropped_pre": int((~keep_mask(pre.begin, pre.trading_date)).sum()), "rows_pre": len(pre),
           "session_dropped_holdout": int((~keep_mask(post.begin, post.trading_date)).sum()),
           "holdout_weekend_first": str(post.begin[~keep_mask(post.begin, post.trading_date)].min())}
    base = D.load_bars(TICKER, "H")
    rows = [run(base, inst, "backtest series (roll N = data)")]
    tmp = tempfile.mkdtemp(prefix="consistency_")
    try:
        info1 = build_series(TICKER, os.path.join(tmp, "n_data"), roll=None)
        b1 = load_from(os.path.join(tmp, "n_data"), TICKER)
        out["rebuild_identical"] = bool(len(b1) == len(base) and np.allclose(b1.close.to_numpy(), base.close.to_numpy(),
                                                                             equal_nan=True))
        nl = rules.n_live(TICKER)
        info3 = build_series(TICKER, os.path.join(tmp, "n3"), roll=nl)
        rows.append(run(load_from(os.path.join(tmp, "n3"), TICKER), inst, f"roll {nl} trading days before the last day"))
        infl = build_series(TICKER, os.path.join(tmp, "live"), roll="live")
        rows.append(run(load_from(os.path.join(tmp, "live"), TICKER), inst,
                        f"LIVE rule: roll {nl} weekdays before the ISS last trading day"))
        r1, r3, rl = info1["rolls"], info3["rolls"], infl["rolls"]
        out["roll_dates"] = pd.DataFrame({"front": r1.front.to_numpy(), "last_day": r1.front_expiry.to_numpy(),
                                          "roll_N1": r1.roll_date.to_numpy(),
                                          "roll_live": rl.set_index("front").roll_date.reindex(r1.front).to_numpy()})
        out["n_data"], out["n_live"] = info1["n_data"], nl
        pre = out["roll_dates"][pd.to_datetime(out["roll_dates"].last_day) < D.HOLDOUT_START]
        t3 = r3.set_index("front").roll_date.reindex(pre.front).to_numpy()
        out["holiday_rolls"] = pre[pre.roll_live.to_numpy() != t3].assign(roll_trading_days=t3[pre.roll_live.to_numpy() != t3])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out["rows"] = pd.DataFrame(rows)
    s = Donchian(**PARAMS)
    journal.log_trials(s, TICKER, "H", "diagnostic",
                       [({**PARAMS, "sizing": "vol", "check": "live_consistency", "roll_n": n}, r["start"], r["end"],
                         r["sharpe"], r["trades"], 1.0)
                        for n, r in zip((out["n_data"], f"{out['n_live']}td", f"live{out['n_live']}wd"), rows)],
                       path=journal_path)
    return out


def write(out):
    rows = out["rows"]
    L = ["# Donchian Si H: backtest vs live consistency (diagnostic, pre-holdout)\n",
         "Same strategy (Donchian 40/20, 12% vol target, 1M RUB, costs), only the candle set and the roll rule differ. "
         "Pre-holdout data only (holdout not loaded). Logged in strategies/journal.csv as kind `diagnostic`, not as "
         "trials: nothing is selected from it.\n",
         "## Candle set (weekend sessions)\n",
         f"- Rule (`strategies/data/sessions.py`, used by `load_bars`, live and the shadow replay): trading date Mon..Fri "
         f"and no Saturday/Sunday daytime candles.",
         f"- Pre-holdout hourly rows: {out['rows_pre']:,}; removed by the rule: **{out['session_dropped_pre']}**. The "
         "history before 2025-11-13 has no weekend-session candles in the backtest series (the pipeline already dropped "
         "weekend trading dates), so the protocol metrics of Si H do not change.",
         f"- After 2025-11-13 (timestamps only, no prices read): **{out['session_dropped_holdout']}** weekend-session "
         f"candles, from {out['holdout_weekend_first'][:10]}. Weekend sessions are counted by the exchange inside "
         "Monday's trading date, so the series assigned them to Monday and **the 2026-11-14 holdout run of Si H included "
         "them**; live trading will not see them. Not re-run (holdout spent); a `final --replay` now drops them and "
         "would not reproduce the logged numbers.\n",
         "## Roll rule\n",
         f"- Backtest series: roll **N = {out['n_data']}** weekday trading day(s) before the front's last trading day "
         "(N calibrated from OI crossovers). Live: **n_live = "
         f"{out['n_live']}** days before the ISS last trading day.",
         f"- Rebuilding the series from the cache with N = {out['n_data']} reproduces the committed series: "
         f"{'yes' if out['rebuild_identical'] else '**NO**'}.\n",
         "| series | Sharpe | Sharpe (ATR stress) | annual return | max DD | trades | costs RUB | rolls | roll fallbacks |",
         "|---|---|---|---|---|---|---|---|---|"]
    for r in rows.itertuples():
        L.append(f"| {r.label} | {r.sharpe:.2f} | {r.sharpe_stress:.2f} | {r.cagr:+.1%} | {r.max_dd:.1%} | {r.trades} | "
                 f"{r.cost_rub:,.0f} | {r.rolls} | {r.roll_fallback} |")
    a, b = rows.iloc[0], rows.iloc[-1]
    L += ["", f"Difference live - backtest: Sharpe {b.sharpe - a.sharpe:+.2f}, max DD {(b.max_dd - a.max_dd) * 100:+.1f} pp, "
          f"trades {b.trades - a.trades:+d}.\n",
          "Roll dates (first day on the next contract), last 8:\n", "| front | last trading day | backtest | live |",
          "|---|---|---|---|"]
    for r in out["roll_dates"].tail(8).itertuples():
        L.append(f"| {r.front} | {pd.Timestamp(r.last_day).date()} | {pd.Timestamp(r.roll_N1).date()} | "
                 f"{pd.Timestamp(r.roll_live).date()} |")
    h = out["holiday_rolls"]
    L += ["", f"Exchange holidays (backlog): the live weekday count differs from a trading-day count on {len(h)} of "
          f"{len(out['roll_dates'][pd.to_datetime(out['roll_dates'].last_day) < D.HOLDOUT_START])} pre-holdout rolls, "
          "mostly June contracts (12 June holiday): live rolls 1-2 days later. "
          + ", ".join(f"{r.front} {pd.Timestamp(r.roll_live).date()} vs {pd.Timestamp(r.roll_trading_days).date()}"
                      for r in h.itertuples())]
    path = os.path.join(REPORTS, "donchian_Si_H_live_consistency.md")
    with open(path, "w") as f:
        f.write("\n".join(L) + "\n")
    return path
