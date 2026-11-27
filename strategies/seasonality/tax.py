"""I-006 (WORK IN PROGRESS, never run): tax-period effect on the ruble. Not yet registered in strategies/IDEAS.md and
not preregistered; the evaluation refuses to run until both exist (ideas.require). See strategies/STATUS.md.

Notes for the preregistration (strategies/IDEAS.md; preregistration strategies/preregistration/tax_window_si.md).

Exporters sell FX revenue to pay their main monthly taxes; the ruble should strengthen (Si falls) in the days
before the tax date. Tax date per month (statutory rule, known years in advance, no data dependency):
    until 2022-12: the 25th  (mineral extraction tax NDPI, Tax Code art. 344 old version; VAT also the 25th
                              since 2015, 382-FZ of 29.11.2014; VAT was due the 20th before 2015)
    from 2023-01:  the 28th  (single tax payment ENP, 263-FZ of 14.07.2022: every tax due the 28th)
    a Saturday/Sunday due date moves to the next Monday (art. 6.1 p.7: next working day; holiday transfers of
    the production calendar are not modelled, see the preregistration)
Window: the last `k` trading dates strictly before the tax date. Position `side` (-1 = short Si) held from the
open of the first window date to the open of the first trading date on/after the tax date. The trading calendar
of the exchange is published in advance, so knowing which date is the next trading date is not look-ahead.
`after` = True instead holds the first `k` trading dates on/after the tax date (the recovery leg, diagnostic).
"""
import inspect

import numpy as np
import pandas as pd

from ..backtest.strategy import Strategy

NAME = "tax_window"
ENP_FROM = pd.Timestamp("2023-01-01")


def tax_date(year, month):
    day = 28 if pd.Timestamp(year, month, 1) >= ENP_FROM else 25
    d = pd.Timestamp(year, month, day)
    return d + pd.Timedelta(days=(7 - d.dayofweek) % 7 if d.dayofweek >= 5 else 0)


def tax_dates(start, end):
    months = pd.period_range(pd.Timestamp(start).to_period("M"), pd.Timestamp(end).to_period("M"), freq="M")
    return pd.DatetimeIndex([tax_date(p.year, p.month) for p in months])


def window_mask(dates, k, after=False):
    """(in-window bool per trading date, episode id per date or -1). Only complete windows count."""
    d = pd.DatetimeIndex(dates)
    inw = np.zeros(len(d), bool)
    eid = np.full(len(d), -1)
    for j, t in enumerate(tax_dates(d.min(), d.max())):
        pos = d.searchsorted(t)                      # first trading date >= t
        idx = np.arange(pos, pos + k) if after else np.arange(pos - k, pos)
        if idx[0] < 0 or idx[-1] >= len(d) or pos >= len(d):
            continue                                 # incomplete window at the edges (also needs the exit date)
        inw[idx] = True
        eid[idx] = j
    return inw, eid


class TaxWindow(Strategy):
    name = NAME
    params = {"k": 5, "side": -1, "after": False}
    grid = {"k": [3, 5, 8]}                          # diagnostics only; k = 5 is preregistered

    def __init__(self, **params):
        super().__init__(**params)
        self.version_extra = inspect.getsource(inspect.getmodule(TaxWindow))

    def signals(self, view):
        """sig[i] = position from the open of bar i+1: in-window flag of the next bar times side."""
        inw, _ = window_mask(view.index, self.params["k"], self.params["after"])
        return np.r_[inw[1:], False].astype(float) * self.params["side"]
