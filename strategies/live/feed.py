"""Bars for live trading and the evening shadow replay (NOT for research: no holdout lock, reads current data).

history = the continuous hourly series rebuilt nightly with the live roll rule (live/shadow.build_series), loaded
with the live candle set; live = broker candles of the contract held now, appended after the history. On the
trading date of a roll the history still ends with the old contract: the earlier segments are rescaled by the
roll ratio from continuous.roll_gap, the same function the history pipeline uses, so the joined series equals
what the nightly rebuild will produce (tested in tests/test_live_job.py).

The frame has the columns strategy_view() and vol_target_contracts() need, built the same way as load_bars:
date, contract, open/high/low/close, volume, mark, adj_ratio, adj_*, tradable, roll, usdrub.
"""
import os

import numpy as np
import pandas as pd

from ..data.history import no_zero_prices
from ..data.sessions import keep_mask, trading_date

PRICES = ("open", "high", "low", "close")


def finish(df, usdrub=None):
    """Derived columns as in backtest.data.load_bars (hourly, no settlement)."""
    df = df.copy()
    df["settle"] = np.nan
    df["mark"] = df.close
    df["roll"] = df.contract.ne(df.contract.shift()) & df.contract.shift().notna()
    df["tradable"] = df.open.notna() & (df.volume.fillna(0) > 0)
    df["roll_open"] = np.nan
    df["roll_fallback"] = False
    if usdrub is not None:
        df["usdrub"] = usdrub.reindex(pd.DatetimeIndex(df.date.unique())).ffill().reindex(df.date).to_numpy()
        df["usdrub"] = df.usdrub.ffill().bfill()
    else:
        df["usdrub"] = 1.0
    for c in PRICES:
        df[f"adj_{c}"] = df[c] * df.adj_ratio
    df.index.name = "ts"
    return df[df.mark.notna()]


def load_series(root, ticker="Si"):
    """History for live/replay from root/<ticker>/continuous_H.csv (live candle set applied)."""
    path = os.path.join(root, ticker, "continuous_H.csv")
    df = pd.read_csv(path, parse_dates=["begin", "trading_date"]).set_index("begin").rename(columns={"trading_date": "date"})
    df = no_zero_prices(df, PRICES)
    df = df[keep_mask(df.index, df.date)]
    usd = None
    dpath = os.path.join(root, "Si", "continuous_D.csv")
    if os.path.exists(dpath):
        si = pd.read_csv(dpath, index_col="date", parse_dates=["date"])
        usd = (si.close.fillna(si.settle) / 1000.0)
    return finish(df[["date", "contract", *PRICES, "volume", "adj_ratio"]], usd)


def extend(history, candles, contract, roll_ratio=None, now=None):
    """History + complete broker candles of `contract` after the history's last bar (live candle set).
    If `contract` is not the history's last contract (roll trading date), `roll_ratio` (new / old, from
    continuous.roll_gap) rescales the history; the new contract gets adj_ratio 1."""
    h = history[["date", "contract", *PRICES, "volume", "adj_ratio"]].copy()
    if contract != h.contract.iloc[-1]:
        if roll_ratio is None or not np.isfinite(roll_ratio) or roll_ratio <= 0:
            raise ValueError(f"roll to {contract} needs a valid roll ratio")
        h["adj_ratio"] = h.adj_ratio * roll_ratio
        ratio_new = 1.0
    else:
        ratio_new = float(h.adj_ratio.iloc[-1])
    c = candles.copy()
    c["begin"] = pd.to_datetime(c["begin"])                # an empty broker answer has no dtype
    if "complete" in c:
        c = c[c.complete.astype(bool)]
    if now is not None:                                   # a candle is complete only once its hour is over
        c = c[c.begin + pd.Timedelta(hours=1) <= pd.Timestamp(now)]
    c = c[c.begin > h.index.max()]
    c = c[keep_mask(c.begin)]
    new = pd.DataFrame({"date": trading_date(c.begin), "contract": contract,
                        **{k: c[k].to_numpy(float) for k in PRICES}, "volume": c.volume.to_numpy(float),
                        "adj_ratio": ratio_new}, index=pd.DatetimeIndex(c.begin.to_numpy(), name="ts"))
    usd = history.usdrub.groupby(history.date).last() if "usdrub" in history else None
    return finish(pd.concat([h, new]), usd)


def contract_id(ticker, last_trade):
    """Broker ticker + year of the last trading day = the history's contract id (SiZ6 -> SiZ6_2026)."""
    return f"{ticker}_{pd.Timestamp(last_trade).year}"
