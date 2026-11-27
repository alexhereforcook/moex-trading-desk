"""Performance metrics on daily returns (hourly runs are aggregated to trading dates first)."""
import numpy as np
import pandas as pd
from scipy import stats

from .config import TRADING_DAYS


def sharpe(r):
    r = pd.Series(r).dropna()
    sd = r.std()
    return float(r.mean() / sd * np.sqrt(TRADING_DAYS)) if len(r) > 2 and sd > 0 else 0.0


def sortino(r):
    r = pd.Series(r).dropna()
    down = np.sqrt((np.minimum(r, 0) ** 2).mean())
    return float(r.mean() / down * np.sqrt(TRADING_DAYS)) if len(r) > 2 and down > 0 else 0.0


def equity(r, compound=True):
    r = pd.Series(r).fillna(0)
    return (1 + r).cumprod() if compound else 1 + r.cumsum()


def max_drawdown(r, compound=True):
    """Largest fall from a peak, as a fraction of the starting capital for a fixed account (additive
    equity) or of the peak for compounded equity."""
    e = equity(r, compound)
    if not len(e):
        return 0.0
    peak = e.cummax()
    return float(((e - peak) / (peak if compound else 1.0)).min())


def longest_underwater(r, compound=True):
    """(years, start, end) of the longest stretch without a new equity high."""
    e = equity(r, compound)
    if len(e) < 2:
        return 0.0, None, None
    peak = e.cummax()
    under = e < peak - 1e-12
    best, cur_start, best_span = 0, None, (None, None)
    idx = e.index
    for i, u in enumerate(under.to_numpy()):
        if u and cur_start is None:
            cur_start = i - 1 if i else 0
        if (not u or i == len(e) - 1) and cur_start is not None:
            end = i
            span = (pd.Timestamp(idx[end]) - pd.Timestamp(idx[cur_start])).days
            if span > best:
                best, best_span = span, (idx[cur_start], idx[end])
            cur_start = None
    return best / 365.25, best_span[0], best_span[1]


def cagr(r, compound=True):
    r = pd.Series(r).dropna()
    if len(r) < 2:
        return 0.0
    if not compound:
        return float(r.mean() * TRADING_DAYS)              # annual return on the fixed account
    e = float(equity(r).iloc[-1])
    return e ** (TRADING_DAYS / len(r)) - 1 if e > 0 else -1.0


def summary(result, trades=None):
    """Metrics of an engine.Result (or of its daily frame and trades)."""
    d = result.daily
    t = result.trades if trades is None else trades
    cp = getattr(result, "compound", True)
    years = max(len(d) / TRADING_DAYS, 1e-9)
    uw = longest_underwater(d.ret, cp)
    return {
        "compound": cp, "underwater_years": uw[0],
        "underwater_from": str(pd.Timestamp(uw[1]).date()) if uw[1] is not None else "-",
        "underwater_to": str(pd.Timestamp(uw[2]).date()) if uw[2] is not None else "-",
        "vol": float(d.ret.std() * np.sqrt(TRADING_DAYS)) if len(d) > 2 else 0.0,
        "margin_used_avg": float(d.margin_used[d.pos_abs > 0].mean()) if "margin_used" in d and (d.pos_abs > 0).any() else 0.0,
        "margin_used_max": float(d.margin_used.max()) if "margin_used" in d and len(d) else 0.0,
        "days": len(d),
        "start": str(pd.Timestamp(d.index.min()).date()) if len(d) else "-",
        "end": str(pd.Timestamp(d.index.max()).date()) if len(d) else "-",
        "cagr": cagr(d.ret, cp), "sharpe": sharpe(d.ret), "sortino": sortino(d.ret),
        "max_dd": max_drawdown(d.ret, cp),
        "cagr_margin": cagr(d.ret_margin) if d.ret_margin.notna().any() else float("nan"),
        "max_dd_margin": max_drawdown(d.ret_margin) if d.ret_margin.notna().any() else float("nan"),
        "trades": int(len(t)), "hit_rate": float((t.pnl > 0).mean()) if len(t) else float("nan"),
        "avg_bars": float(t.bars.mean()) if len(t) else float("nan"),
        "turnover_contracts": float(d.traded.sum()), "turnover_per_year": float(d.traded.sum() / years),
        "gross_rub": float(d.gross.sum()), "cost_rub": float(d.cost.sum()), "net_rub": float(d.net.sum()),
        "skew": float(stats.skew(d.ret.dropna())) if len(d) > 3 else 0.0,
        "kurtosis": float(stats.kurtosis(d.ret.dropna(), fisher=False)) if len(d) > 3 else 3.0,
    }


def deflated_sharpe(sr_annual, n_obs, n_trials, trial_sharpes_annual, skew=0.0, kurt=3.0):
    """Deflated Sharpe Ratio (Bailey & Lopez de Prado, 2014): probability that the true Sharpe is above the
    best Sharpe expected from n_trials unskilled trials with the observed dispersion of trial Sharpes.
    Inputs are annualised; the test runs on per-period (daily) Sharpe."""
    if n_obs < 3:
        return 0.0
    sr = sr_annual / np.sqrt(TRADING_DAYS)
    v = np.var(np.asarray(trial_sharpes_annual, float) / np.sqrt(TRADING_DAYS)) if len(trial_sharpes_annual) > 1 else 0.0
    n = max(int(n_trials), 1)
    if n > 1 and v > 0:
        g = 0.5772156649
        sr0 = np.sqrt(v) * ((1 - g) * stats.norm.ppf(1 - 1 / n) + g * stats.norm.ppf(1 - 1 / (n * np.e)))
    else:
        sr0 = 0.0
    denom = np.sqrt(max(1 - skew * sr + (kurt - 1) / 4 * sr ** 2, 1e-12))
    return float(stats.norm.cdf((sr - sr0) * np.sqrt(n_obs - 1) / denom))
