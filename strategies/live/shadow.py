"""Series for the evening shadow replay: the continuous hourly series rebuilt with the LIVE roll rule
(rules.live_roll_dates) and loaded with the live candle set (load_bars applies rules.keep_mask). The replay
reruns the backtest engine on it and compares signals and target contracts with what the live job did; the
consistency check (strategies/backtest/consistency.py) uses the same builder.
"""
import os

import pandas as pd

from ..data import continuous as C
from ..data import history
from ..data.__main__ import HOURLY_LEAD_DAYS, build
from ..data.contracts import spec
from ..data.history import fetch_daily, fetch_hourly, ticker_dir
from . import rules


def build_series(ticker, out_dir, roll="live", offline=True):
    """Write out_dir/<ticker>/continuous_{D,H}.csv (raw candles linked). roll: "live" (rules.roll_date with
    n_live) or an int N (trading days, the history pipeline rule; None = calibrated N). Returns schedule info."""
    sp = spec(ticker)
    daily = fetch_daily(sp, offline=offline, log=lambda *a: None)
    min_n = None if roll == "live" else roll
    (table, ids, start_after, breaks, chained, exp, n_data, n_used, pairs, sched, start, last,
     holdout_start) = build(sp, daily, offline=offline, min_n=min_n)
    if roll == "live":
        n_used = rules.n_live(ticker)
        sched = C.roll_schedule(chained, exp, n_used, roll_dates=rules.live_roll_dates(exp, n_used))
    cont, wk = C.stitch_daily(chained, exp, sched, start)
    raw = ticker_dir(ticker, "raw")
    candles = {}
    for cid, a, b in C.segments(sched, exp, start):
        df = daily[cid]
        frm = max(a, df.index.min()) - pd.Timedelta(days=HOURLY_LEAD_DAYS)
        candles[cid] = fetch_hourly(cid, frm, exp[cid], raw, secids=history.candle_secids(cid, raw), offline=offline,
                                    log=lambda *a: None)
    h, _ = C.stitch_hourly(candles, cont, wk)
    d = os.path.join(out_dir, ticker)
    os.makedirs(d, exist_ok=True)
    cont.to_csv(os.path.join(d, "continuous_D.csv"))
    h.to_csv(os.path.join(d, "continuous_H.csv"), index=False)
    if not os.path.exists(os.path.join(d, "raw")):
        os.symlink(raw, os.path.join(d, "raw"))
    return {"n": n_used, "n_data": n_data, "rolls": sched, "expiries": exp}


# evening replay ------------------------------------------------------------------------------------------

MORNING_HOURS = (6, 7)       # decision bars of the early morning session: reported separately (paper prereg)

def targets(view, strategy, account, ticker="Si"):
    """Target contracts per bar: the live job's formula (signal x vol-target size) on a whole series."""
    import numpy as np

    from ..backtest.config import instrument
    from ..backtest.data import strategy_view
    from ..backtest.sizing import vol_target_contracts
    sig = np.sign(np.nan_to_num(np.asarray(strategy.signals(strategy_view(view)), float)))
    size = vol_target_contracts(view, instrument(ticker), account=account)
    return pd.Series((sig * size).astype(int), index=view.index), pd.Series(sig, index=view.index)


def replay(day, view, decisions, orders, strategy, account, tick=1.0, ticker="Si"):
    """Compare one trading date of the live job with the replay series `view` (ISS, live rules, live candle set).
    decisions / orders: the live journals (DataFrames). Returns a dict with mismatches, missed signals,
    duplicate orders and per-fill slippage (adverse ticks vs the open of the bar after the decision bar)."""
    import numpy as np
    day = pd.Timestamp(day)
    tgt, _ = targets(view, strategy, account, ticker)
    on_day = view.date == day
    rt = tgt[on_day]
    prev = tgt.shift(1)[on_day]
    d = decisions.copy()
    d["bar"] = pd.to_datetime(d.bar)
    d = d[pd.to_datetime(d.trading_date) == day].drop_duplicates("bar", keep="last").set_index("bar")
    mism = [{"bar": str(b), "live": int(d.target[b]), "replay": int(rt[b])} for b in rt.index
            if b in d.index and int(d.target[b]) != int(rt[b])]
    not_processed = [str(b) for b in rt.index if b not in d.index]
    o = orders.copy()
    if len(o):
        o["bar"] = pd.to_datetime(o.bar)
        o = o[o.bar.isin(rt.index)]
    changed = [b for b in rt.index if int(rt[b]) != int(prev[b]) if pd.notna(prev[b])]
    ordered_bars = set(o.bar) if len(o) else set()
    missed = [str(b) for b in changed if b not in ordered_bars
              and not (b in d.index and int(d.position_before[b]) == int(rt[b]))]
    dup = []
    if len(o):
        g = o.groupby(["bar", "contract", "leg"]).size()
        dup = [f"{b} {c} {lg}: {n}" for (b, c, lg), n in g.items() if n > 1]
        dup += [f"order id {i} x{n}" for i, n in o.order_id.value_counts().items() if n > 1]
    fills = []
    idx = list(view.index)
    for r in o.itertuples() if len(o) else []:
        if not r.lots_executed or pd.isna(r.price):
            continue
        k = idx.index(r.bar) + 1 if r.bar in view.index else None
        if k is None or k >= len(idx):
            continue
        ref = float(view.open.iloc[k])                         # raw open of the next bar = backtest fill price
        sgn = 1 if r.direction == "buy" else -1
        fills.append({"bar": str(r.bar), "contract": r.contract, "leg": r.leg, "lots": int(r.lots_executed),
                      "price": float(r.price), "reference_open": ref, "slippage_ticks": sgn * (float(r.price) - ref) / tick})
    early = [f for f in fills if pd.Timestamp(f["bar"]).hour in MORNING_HOURS]
    return {"day": str(day.date()), "bars": int(on_day.sum()), "mismatches": mism, "not_processed": not_processed,
            "missed_signals": missed, "duplicates": dup, "fills": fills,
            "mean_slippage_ticks": float(np.mean([f["slippage_ticks"] for f in fills])) if fills else None,
            "morning": {"fills": len(early), "mean_slippage_ticks":
                        float(np.mean([f["slippage_ticks"] for f in early])) if early else None},
            "ok": not mism and not missed and not dup}


def write_replay(res, paper_dir):
    """Report + STOP file on any signal mismatch, missed signal or duplicate (preregistered: stop and review)."""
    import json
    os.makedirs(os.path.join(paper_dir, "replay"), exist_ok=True)
    with open(os.path.join(paper_dir, "replay", f"{res['day']}.json"), "w") as f:
        json.dump(res, f, indent=1)
    if not res["ok"]:
        with open(os.path.join(paper_dir, "STOP"), "w") as f:
            f.write(f"shadow replay {res['day']}: mismatches {res['mismatches'][:3]}, missed {res['missed_signals'][:3]}, "
                    f"duplicates {res['duplicates'][:3]}\n")
    return os.path.join(paper_dir, "replay", f"{res['day']}.json")
