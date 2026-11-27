"""Monte Carlo robustness: trade bootstrap, execution noise, synthetic markets.

1 Trade bootstrap (N_BOOT): resample round trips with replacement, each with its P&L and the calendar time
  until the next entry; distribution of total return, max drawdown and the longest underwater stretch.
  Intra-trade drawdowns are invisible here, so drawdowns are a lower bound of the path's.
2 Execution noise (N_NOISE): every position change is delayed by one bar with probability 1/2, costs x U(1,3),
  slippage max(1 tick, k x ATR) (base k). Share of profitable runs, median Sharpe, 5th percentile of return.
3 Synthetic markets (N_SYNTH): bars rebuilt from resampled bar shapes (open/high/low/close relative to the
  previous close), in blocks of ~20 trading days and i.i.d. (block = 1 bar). The strategy runs with a simple
  close-to-close P&L model (position of bar t earns the return of bar t+1, scaled by 1/trailing vol), the same
  model as the reference on real data. Block bootstrap keeps autocorrelation inside 20-day blocks; i.i.d.
  destroys it, so a trend strategy must lose its edge there.
"""
import numpy as np
import pandas as pd

from .config import ACCOUNT_RUB, SLIP_ATR_K, TRADING_DAYS
from .engine import Prepared, daily_returns
from .metrics import sharpe
from .sizing import stress_slippage

N_BOOT, N_NOISE, N_SYNTH = 5000, 1000, 200
BLOCK_DAYS = 20
MAX_DD_ACCEPTABLE = 0.30      # 95th percentile drawdown limit, fraction of the account, at the 12% vol target
SEED = 11


def trade_bootstrap(trades, start, end, account=ACCOUNT_RUB, n=N_BOOT, seed=SEED):
    rng = np.random.default_rng(seed)
    t = trades.sort_values("entry_date")
    if len(t) < 2:
        return None
    entry = pd.to_datetime(t.entry_date)
    dur = np.diff(np.r_[entry.to_numpy().astype("datetime64[D]").astype(float),
                        pd.Timestamp(end).to_datetime64().astype("datetime64[D]").astype(float)])
    pnl = t.pnl.to_numpy() / account
    years = max((pd.Timestamp(end) - pd.Timestamp(start)).days / 365.25, 1e-9)
    k = len(t)
    pick = rng.integers(0, k, size=(n, k))
    p, d = pnl[pick], dur[pick]
    eq = np.cumsum(p, axis=1)
    peak = np.maximum.accumulate(np.maximum(eq, 0), axis=1)
    dd = (eq - peak).min(axis=1)
    tcum = np.cumsum(d, axis=1)
    under = eq < peak - 1e-12
    uw = np.zeros(n)
    for i in range(n):                                   # longest stretch between equity highs, in years
        last_high, best = 0.0, 0.0
        for j in range(k):
            if not under[i, j]:
                last_high = tcum[i, j]
            else:
                best = max(best, tcum[i, j] - last_high)
        uw[i] = best / 365.25
    total = eq[:, -1]
    q = lambda a: dict(zip(("p5", "p50", "p95"), np.percentile(a, [5, 50, 95]).round(4)))   # noqa: E731
    return {"n": n, "trades": k, "annual_return": q(total / years), "total_return": q(total),
            "max_dd": q(dd), "underwater_years": q(uw), "prob_loss": float((total <= 0).mean())}


def execution_noise(bars, inst, target, account, n=N_NOISE, seed=SEED):
    rng = np.random.default_rng(seed)
    prep = Prepared(bars, inst, account=account, slip_points=stress_slippage(bars, inst, SLIP_ATR_K["base"]))
    t = np.asarray(target, float)
    change = np.r_[False, t[1:] != t[:-1]]
    sh, ann = np.empty(n), np.empty(n)
    for i in range(n):
        delay = change & (rng.random(len(t)) < 0.5)
        tt = t.copy()
        tt[delay] = t[np.maximum(np.flatnonzero(delay) - 1, 0)]
        r = daily_returns(prep, tt, cost_mult=rng.uniform(1, 3))
        sh[i], ann[i] = sharpe(r), r.mean() * TRADING_DAYS
    return {"n": n, "share_profitable": float((ann > 0).mean()), "median_sharpe": float(np.median(sh)),
            "annual_return_p5": float(np.percentile(ann, 5)), "annual_return_p50": float(np.median(ann)),
            "sharpe_p5": float(np.percentile(sh, 5))}


def _shapes(view):
    pc = view.close.shift(1)
    s = pd.DataFrame({"o": view.open / pc, "h": view.high / pc, "l": view.low / pc, "c": view.close / pc,
                      "v": view.volume}).iloc[1:]
    return s.replace([np.inf, -np.inf], np.nan).dropna()


def synthetic_view(shapes, n_bars, block, rng, start_price=100.0):
    """Price path from resampled bar shapes, in contiguous blocks of `block` bars."""
    m = len(shapes)
    reps = int(np.ceil(n_bars / block))
    starts = rng.integers(0, max(m - block, 1), size=reps)
    idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n_bars] % m
    s = shapes.to_numpy()[idx]
    close = start_price * np.cumprod(s[:, 3])
    pc = np.r_[start_price, close[:-1]]
    v = pd.DataFrame({"open": s[:, 0] * pc, "high": s[:, 1] * pc, "low": s[:, 2] * pc, "close": close,
                      "volume": s[:, 4]})
    v["high"] = v[["open", "high", "close"]].max(axis=1)
    v["low"] = v[["open", "low", "close"]].min(axis=1)
    return v


def simple_sharpe(strategy, view, vol_bars, bars_per_day=1.0):
    """Close-to-close model: position decided at bar t earns bar t+1's return, scaled by 1/trailing vol."""
    r = np.log(view.close).diff()
    pos = np.sign(np.asarray(strategy.signals(view), float))
    vol = r.rolling(vol_bars, min_periods=vol_bars // 2).std().shift(1)
    pnl = pd.Series(pos, index=view.index).shift(1) * r / vol
    return sharpe(pnl.dropna()) * np.sqrt(bars_per_day)        # annualised per bar


def synthetic(strategy, view, bars_per_day, n=N_SYNTH, seed=SEED):
    rng = np.random.default_rng(seed)
    view = view.reset_index(drop=True)
    vol_bars = max(int(60 * bars_per_day), 10)
    real = simple_sharpe(strategy, view, vol_bars, bars_per_day)
    shapes = _shapes(view)
    out = {"real": real}
    for label, block in (("block20", max(int(BLOCK_DAYS * bars_per_day), 1)), ("iid", 1)):
        sh = np.array([simple_sharpe(strategy, synthetic_view(shapes, len(view), block, rng), vol_bars, bars_per_day)
                       for _ in range(n)])
        out[label] = {"median": float(np.median(sh)), "p5": float(np.percentile(sh, 5)),
                      "p95": float(np.percentile(sh, 95)), "share_above_real": float((sh >= real).mean())}
    out["n"] = n
    out["weakens_block"] = out["block20"]["median"] < 0.8 * real if real > 0 else True
    out["dies_iid"] = abs(out["iid"]["median"]) < max(0.25 * abs(real), 0.15)
    return out
