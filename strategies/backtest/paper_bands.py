"""Reference bands for the paper-trading preregistration of Donchian Si H v1.1 (strategies/preregistration/
donchian_Si_H_paper.md): distribution of 3-month (63 trading days) P&L, of the worst cumulative P&L inside
3 months (the daily-checked floor) and trade counts from the PRE-HOLDOUT
backtest (live candle set, 12% vol target, 1M RUB fixed account, normal costs). Not a trial: no parameter is
chosen; the numbers are pinned in the preregistration.

    python3 -m strategies.backtest.paper_bands
"""
import numpy as np
import pandas as pd

from ..examples.donchian import Donchian
from .config import ACCOUNT_RUB, SLIPPAGE_TICKS, instrument
from .data import load_bars, strategy_view
from .engine import Prepared, simulate
from .sizing import vol_target_contracts

WINDOW = 63            # trading days ~ 3 months
BLOCK = 20
N_PATHS = 10000
SEED = 11


def backtest(ticker="Si", fee_per_contract=None):
    """fee_per_contract: broker + exchange fee in RUB per contract and side replacing the model's (slippage 1 tick
    stays); None = the model (strategies/backtest/config.py)."""
    b = load_bars(ticker, "H")
    inst = instrument(ticker)
    sig = Donchian(entry=40, exit=20).signals(strategy_view(b)) * vol_target_contracts(b, inst)
    prep = Prepared(b, inst, account=ACCOUNT_RUB)
    if fee_per_contract is not None:
        prep.cost_per_contract = fee_per_contract + SLIPPAGE_TICKS * inst.tick * prep.pv
    return simulate(prep, sig)


def bands(res, window=WINDOW, block=BLOCK, n=N_PATHS, seed=SEED):
    r = res.daily.ret.fillna(0).to_numpy()
    rng = np.random.default_rng(seed)
    reps = int(np.ceil(window / block))
    st = rng.integers(0, len(r) - block, size=(n, reps))
    paths = r[(st[:, :, None] + np.arange(block)[None, None, :]).reshape(n, -1)[:, :window]]
    boot = paths.sum(axis=1)                                     # fixed account: additive returns
    cum = paths.cumsum(axis=1)
    run_min = cum.min(axis=1)                                    # worst cumulative P&L inside the window (daily check)
    roll = pd.Series(r).rolling(window).sum().dropna().to_numpy()
    rc = np.lib.stride_tricks.sliding_window_view(np.cumsum(np.r_[0.0, r]), window + 1)
    roll_min = (rc[:, 1:] - rc[:, :1]).min(axis=1)              # same on every historical 63-day window
    t = res.trades
    per_day = len(t) / len(r)
    k = int(round(per_day * window))
    tb = rng.choice(t.pnl.to_numpy() / ACCOUNT_RUB, size=(n, k), replace=True).sum(axis=1)
    q = lambda a: {p: float(np.percentile(a, p)) for p in (1, 5, 10, 50, 95)}   # noqa: E731
    starts = pd.to_datetime(t.entry_date)
    cnt = pd.Series(1, index=starts).resample("QE").sum()
    return {"window_days": window, "block_days": block, "paths": n, "start": str(res.daily.index.min().date()),
            "end": str(res.daily.index.max().date()), "block_bootstrap": q(boot), "rolling_windows": q(roll),
            "trade_bootstrap": q(tb), "running_min_block": q(run_min), "running_min_rolling": q(roll_min),
            "trades_per_window_mean": per_day * window,
            "trades_per_quarter": {p: float(np.percentile(cnt, p)) for p in (5, 50, 95)},
            "prob_loss_block": float((boot < 0).mean()),
            "running_floor_p5": float(np.percentile(run_min, 5)),
            "prob_breach_running_floor": float((run_min < np.percentile(run_min, 5)).mean()),
            "prob_end_below_running_floor": float((boot < np.percentile(run_min, 5)).mean()),
            "prob_breach_terminal_p5": float((run_min < np.percentile(boot, 5)).mean())}


REAL_TARIFF = 4.30      # RUB per contract and side: Finam 0.45 + MOEX taker fee 3.85 (owner's decision 2026-11-16)

if __name__ == "__main__":
    import json
    import sys
    fee = float(sys.argv[1]) if len(sys.argv) > 1 else REAL_TARIFF
    print(json.dumps({"fee_per_contract": fee, **bands(backtest(fee_per_contract=fee))}, indent=1))
