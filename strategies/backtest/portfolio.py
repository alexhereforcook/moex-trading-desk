"""Trend portfolio (idea I-003 in strategies/IDEAS.md): one Donchian rule on several futures, equal risk per
instrument, the whole portfolio scaled to the target volatility with an ex-ante covariance estimate.

Sizing per bar t (every input known at t: signals at bar close, vols and correlations up to the previous date):
    s_i      signal of instrument i (-1, 0, +1); 0 while its vol is unknown
    sigma_i  annualised RUB vol of one contract (trailing VOL_LOOKBACK_DAYS daily changes, sizing.contract_vol_rub)
    unit     1 / sigma_i contracts: every instrument carries the same risk (1 RUB of annual vol)
    V        ex-ante vol of the unit portfolio = sqrt(s' R s), R = trailing correlation of daily contract changes
    k        account x TARGET_VOL / max(V, 1)
    n_i      s_i x k / sigma_i, scaled down if total notional > MAX_LEVERAGE x account, rounded to whole contracts
max(V, 1) means no instrument ever exceeds its stand-alone vol-target size (V = 1 with a single position), and
offsetting positions (V < 1) are not levered up. With one instrument this is exactly sizing.vol_target_contracts.

Execution and costs are the single-instrument engine (engine.simulate) per instrument on a shared fixed
account; portfolio daily P&L = sum over instruments; returns = P&L / account (not compounded).
"""
import inspect

import numpy as np
import pandas as pd

from .config import ACCOUNT_RUB, MAX_LEVERAGE, TARGET_VOL, TRADING_DAYS, VOL_LOOKBACK_DAYS, instrument
from .data import load_bars, strategy_view
from .engine import Prepared, Result, daily_returns, simulate
from .sizing import contract_rub_changes, contract_vol_rub

TICKERS = ("Si", "CNY", "BR", "GOLD", "RTS", "MIX")
NAME = "donchian_portfolio"
KEY = "PORT6"
CORR_MIN_DAYS = VOL_LOOKBACK_DAYS // 2


class Book:
    """Everything that does not depend on the signals: bars, engine arrays, vols, correlations, the shared
    timeline. `slip` ({ticker: points per bar}) builds the engine arrays with custom slippage."""

    def __init__(self, bars_by, account=ACCOUNT_RUB, target_vol=TARGET_VOL, max_leverage=MAX_LEVERAGE, slip=None,
                 instruments=None):
        self.tickers = list(bars_by)
        self.bars = bars_by
        self.inst = {t: (instruments or {}).get(t) or instrument(t) for t in self.tickers}
        self.account, self.target_vol, self.max_leverage = float(account), target_vol, max_leverage
        self.prep = {t: Prepared(b, self.inst[t], account=account, slip_points=(slip or {}).get(t))
                     for t, b in bars_by.items()}
        self.views = {t: strategy_view(b) for t, b in bars_by.items()}
        # shared timeline: union of bar times, with the trading date of each
        pairs = pd.concat([pd.Series(b.date.to_numpy(), index=b.index) for b in bars_by.values()])
        pairs = pairs[~pairs.index.duplicated()].sort_index()
        self.index, self.date = pairs.index, pairs.to_numpy()
        n = len(self.tickers)
        self.sigma = np.empty((len(self.index), n))
        self.value = np.empty((len(self.index), n))
        rub = {}
        for j, t in enumerate(self.tickers):
            b, inst = bars_by[t], self.inst[t]
            vol = contract_vol_rub(b, inst).reindex(b.date).to_numpy()
            val = (b.mark * inst.point_value(b.usdrub.to_numpy())).shift(1).bfill().to_numpy()
            self.sigma[:, j] = pd.Series(vol, index=b.index).reindex(self.index).ffill().to_numpy()
            self.value[:, j] = pd.Series(val, index=b.index).reindex(self.index).ffill().to_numpy()
            rub[t] = contract_rub_changes(b, inst)
        # trailing correlation per date, known at the end of the previous date
        x = pd.DataFrame(rub).sort_index()
        dates = x.index
        rc = x.rolling(VOL_LOOKBACK_DAYS, min_periods=CORR_MIN_DAYS).corr().to_numpy().reshape(len(dates), n, n)
        rc = np.where(np.isfinite(rc), rc, 0.0)
        rc[:, np.arange(n), np.arange(n)] = 1.0
        rc = np.concatenate([np.eye(n)[None], rc[:-1]])                 # shift by one date
        pos = dates.searchsorted(pd.DatetimeIndex(self.date))
        pos = np.clip(pos, 0, len(dates) - 1)
        self.corr = rc[pos]                                              # (bars, n, n)
        self.corr_dates = dates
        self.corr_daily = rc

    def on_timeline(self, sig_by):
        """Signals per instrument on the shared timeline (last value at or before each time; 0 before start)."""
        S = np.zeros((len(self.index), len(self.tickers)))
        for j, t in enumerate(self.tickers):
            s = pd.Series(np.asarray(sig_by[t], float), index=self.bars[t].index)
            S[:, j] = s.reindex(self.index).ffill().fillna(0.0).to_numpy()
        return S

    def contracts(self, sig_by, fractional=False):
        """Target contracts per instrument, aligned to each instrument's own bars: {ticker: array}."""
        S = np.sign(self.on_timeline(sig_by))
        ok = np.isfinite(self.sigma) & (self.sigma > 0)
        S = np.where(ok, S, 0.0)
        V = np.sqrt(np.maximum(np.einsum("ti,tij,tj->t", S, self.corr, S), 0.0))
        k = self.account * self.target_vol / np.maximum(V, 1.0)
        with np.errstate(invalid="ignore", divide="ignore"):
            n = np.where(ok, S * k[:, None] / self.sigma, 0.0)
        notional = np.nansum(np.abs(n) * self.value, axis=1)
        with np.errstate(divide="ignore"):
            cap = np.where(notional > 0, np.minimum(1.0, self.max_leverage * self.account / notional), 1.0)
        n = n * cap[:, None]
        if not fractional:
            n = np.sign(n) * np.floor(np.abs(n) + 0.5)
        n = np.nan_to_num(n)
        out = {}
        for j, t in enumerate(self.tickers):
            out[t] = pd.Series(n[:, j], index=self.index).reindex(self.bars[t].index).to_numpy()
        return out

    def daily_returns(self, contracts_by, cost_mult=1.0, preps=None):
        """Portfolio daily return (fast path) and per-instrument daily returns (DataFrame)."""
        preps = preps or self.prep
        per = pd.DataFrame({t: daily_returns(preps[t], contracts_by[t], cost_mult=cost_mult)
                            for t in self.tickers}).fillna(0.0).sort_index()
        return per.sum(axis=1), per

    def simulate(self, contracts_by, cost_mult=1.0, preps=None):
        """(portfolio Result, {ticker: Result})."""
        preps = preps or self.prep
        res = {t: simulate(preps[t], contracts_by[t], cost_mult=cost_mult) for t in self.tickers}
        return combine(res, self.account), res


def combine(results, account):
    """Portfolio Result from per-instrument Results on one fixed account."""
    cols = ["gross", "cost", "net", "traded", "margin", "pos_abs"]
    d = pd.concat([r.daily[cols].astype(float) for r in results.values()]).groupby(level=0).sum().sort_index()
    d["capital"] = float(account)
    d["ret"] = d.net / account
    d["ret_margin"] = np.nan
    d["margin_used"] = d.margin / account
    trades = pd.concat([r.trades.assign(ticker=t) for t, r in results.items() if len(r.trades)],
                       ignore_index=True) if any(len(r.trades) for r in results.values()) else \
        pd.DataFrame(columns=["entry", "exit", "direction", "bars", "pnl", "entry_date", "ticker"])
    bars = pd.concat([r.bars.assign(ticker=t) for t, r in results.items()])
    return Result(bars, d, trades, compound=False)


def signals(strategy, book):
    return {t: strategy.signals(book.views[t]) for t in book.tickers}


def load_book(tickers=TICKERS, tf="H", account=ACCOUNT_RUB, **kw):
    return Book({t: load_bars(t, tf) for t in tickers}, account=account, **kw)


def portfolio_strategy(base):
    """Strategy object for the trial log: name donchian_portfolio, version = rule source + this module."""
    from ..examples.donchian import Donchian

    class DonchianPortfolio(Donchian):
        name = NAME

    s = DonchianPortfolio(**base.params)
    s.version_extra = inspect.getsource(type(base)) + inspect.getsource(inspect.getmodule(Book))
    return s


def random_positions(n_bars, trades, rng):
    """Random round trips with the instrument's own number of trades and holding lengths (as in the
    single-instrument benchmark), random direction and placement; returned as a target signal."""
    k = len(trades)
    pos = np.zeros(n_bars)
    if k == 0:
        return pos
    ln = rng.choice(trades.bars.to_numpy(int), size=k, replace=True)
    if ln.sum() >= n_bars:
        ln = np.maximum(1, (ln * (n_bars - 1) / ln.sum()).astype(int))
    free = n_bars - ln.sum()
    gaps = np.diff(np.r_[0, np.sort(rng.integers(0, free + 1, size=k)), free])
    i = gaps[0]
    for g, L in zip(gaps[1:], ln):
        pos[i:i + L] = rng.choice((-1.0, 1.0))
        i += L + g
    return np.r_[pos[1:], 0.0]                          # executed one bar later


def block_bootstrap_dd(ret, n=5000, block=20, seed=11):
    """Max drawdown (fixed account, additive) of daily returns resampled in contiguous blocks."""
    rng = np.random.default_rng(seed)
    r = pd.Series(ret).fillna(0).to_numpy()
    m = len(r)
    reps = int(np.ceil(m / block))
    out = np.empty(n)
    for i in range(n):
        st = rng.integers(0, m - block, size=reps)
        x = r[(st[:, None] + np.arange(block)[None, :]).ravel()[:m]]
        eq = np.cumsum(x)
        out[i] = (eq - np.maximum.accumulate(np.maximum(eq, 0))).min()
    return {"p5": float(np.percentile(out, 5)), "p50": float(np.median(out)), "n": n, "block_days": block}


def ann(r):
    return float(pd.Series(r).mean() * TRADING_DAYS)

