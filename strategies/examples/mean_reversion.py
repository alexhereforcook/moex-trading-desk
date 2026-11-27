"""Mean reversion on a z-score of the close against its rolling mean, long and short.

z = (close - SMA(window)) / SD(window). Long when z < -k until z >= 0, short when z > k until z <= 0.
Rolling windows end at the current bar: the signal at bar i uses rows 0..i only. z is scale-invariant.
"""
from ..backtest.strategy import Strategy
from .donchian import _state


class MeanReversion(Strategy):
    name = "mean_reversion"
    params = {"window": 20, "k": 2.0}
    grid = {"window": [10, 20, 30, 50, 80], "k": [1.0, 1.5, 2.0, 2.5, 3.0]}

    def signals(self, v):
        w, k = self.params["window"], self.params["k"]
        c = v.close
        z = (c - c.rolling(w).mean()) / c.rolling(w).std()
        long_ = _state(z < -k, z >= 0)
        short = _state(z > k, z <= 0)
        return (long_ - short).to_numpy()

