"""Donchian breakout (trend following), long and short.

Long when the close breaks above the highest high of the previous `entry` bars, exit the long when it falls
below the lowest low of the previous `exit` bars; short symmetrically. Channels use bars before the current
one (shift(1)), so the signal at bar i uses rows 0..i only.
"""
import numpy as np
import pandas as pd

from ..backtest.strategy import Strategy


def _state(on, off):
    """1 from an `on` event until the next `off` event (on wins if both happen on the same bar)."""
    s = pd.Series(np.where(on, 1.0, np.where(off, 0.0, np.nan)), index=on.index)
    return s.ffill().fillna(0.0)


class Donchian(Strategy):
    name = "donchian"
    params = {"entry": 20, "exit": 10}
    grid = {"entry": [10, 20, 30, 40, 55, 80], "exit": [5, 10, 15, 20, 30]}

    def valid(self, p):
        return p["exit"] < p["entry"]

    def signals(self, v):
        n, m = self.params["entry"], self.params["exit"]
        hi_n = v.high.rolling(n).max().shift(1)
        lo_n = v.low.rolling(n).min().shift(1)
        hi_m = v.high.rolling(m).max().shift(1)
        lo_m = v.low.rolling(m).min().shift(1)
        c = v.close
        long_ = _state(c > hi_n, c < lo_m)
        short = _state(c < lo_n, c > hi_m)
        return (long_ - short).to_numpy()
