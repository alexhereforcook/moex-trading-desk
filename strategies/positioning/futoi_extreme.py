"""I-004: retail positioning extremes, contrarian (strategies/IDEAS.md; preregistration
strategies/preregistration/futoi_extreme_pooled.md).

Signal per instrument, daily bars:
    x_d   = FIZ net position / total open interest (FIZ_pos / (FIZ_pos_long + YUR_pos_long)), end-of-day FUTOI,
            weekday FUTOI dates only (weekend sessions dropped, as for realized vol)
    z_d   = (x_d - mean) / std over the trailing `window` FUTOI dates (full window required)
    zl_t  = z of the last FUTOI date <= t - lag_days calendar days (free ISS delay: available_until)
    entry on trading date t when flat and |zl_t| >= z while |zl_{t-1}| < z (a fresh crossing):
          position -sign(zl_t) (against the individuals) for `hold` trading days, then flat;
          crossings while a position is open are ignored
The engine executes the position decided after the close of t at the next open. Sizing is the shared book of
strategies/backtest/portfolio.py: equal risk per instrument, ex-ante covariance scaling to 12% vol.
"""
import inspect

import numpy as np
import pandas as pd

from ..backtest.strategy import Strategy
from ..data import futoi as F

TICKERS = ("Si", "RTS", "BR", "GOLD", "CNY")
NAME = "futoi_extreme"
KEY = "FUTOI5"


def fiz_share(daily):
    """FIZ net / total open interest on weekday FUTOI dates."""
    d = daily[pd.DatetimeIndex(daily.index).dayofweek < 5]
    oi = d.FIZ_pos_long + d.YUR_pos_long
    return (d.FIZ_pos / oi.where(oi > 0)).dropna()


def zscore(x, window):
    m = x.rolling(window, min_periods=window).mean()
    s = x.rolling(window, min_periods=window).std()
    return (x - m) / s.where(s > 0)


def lagged(z, dates, lag_days):
    """Value of z at the last FUTOI date <= date - lag_days, for every trading date (NaN before)."""
    z = z.dropna()
    cut = pd.DatetimeIndex(dates) - pd.Timedelta(days=lag_days)
    pos = z.index.searchsorted(cut, side="right") - 1
    out = np.where(pos >= 0, z.to_numpy()[np.clip(pos, 0, None)] if len(z) else np.nan, np.nan)
    return pd.Series(out, index=pd.DatetimeIndex(dates))


def positions(zl, thr, hold):
    """Contrarian fixed-horizon positions from the lagged z (array per trading date)."""
    z = np.asarray(zl, float)
    out = np.zeros(len(z))
    i, n = 1, len(z)
    while i < n:
        prev, cur = z[i - 1], z[i]
        if np.isfinite(cur) and np.isfinite(prev) and abs(cur) >= thr and abs(prev) < thr:
            out[i:i + hold] = -np.sign(cur)
            i += hold
        else:
            i += 1
    return out


def entries(sig):
    s = np.sign(np.asarray(sig, float))
    return np.flatnonzero((s != 0) & (s != np.r_[0, s[:-1]]))


class FutoiExtreme(Strategy):
    name = NAME
    params = {"window": 252, "z": 2.0, "hold": 20, "lag_days": 14}
    grid = {"hold": [10, 15, 20, 25, 30]}          # diagnostics only; 20 is preregistered

    def __init__(self, **params):
        super().__init__(**params)
        self.version_extra = inspect.getsource(inspect.getmodule(FutoiExtreme))

    def zl(self, dates, futoi_daily):
        p = self.params
        return lagged(zscore(fiz_share(futoi_daily), p["window"]), dates, p["lag_days"])

    def signals_for(self, bars, futoi_daily):
        """Target signal per bar of `bars` (daily) from FUTOI known at each date."""
        zl = self.zl(bars.date.to_numpy(), futoi_daily)
        return positions(zl.to_numpy(), self.params["z"], self.params["hold"])

    def signals(self, view):
        raise TypeError("futoi_extreme needs FUTOI: use signals_for(bars, futoi_daily)")


def load_futoi(ticker, until=None):
    """FUTOI daily, cut before `until` (the holdout start) so nothing after it is ever read."""
    d = F.load_daily(ticker)
    return d[d.index < pd.Timestamp(until)] if until is not None else d
