"""Bars for the backtester, with the holdout lock.

load_bars(ticker, tf) returns the continuous series (daily "D" or hourly "H") from data/history, cut to
[min_start, HOLDOUT_START). The holdout [HOLDOUT_START, RESERVE_AFTER] is only returned with final=True, and only
protocol.final_run passes that (it logs the run and refuses a second one for the same strategy version).
Data after RESERVE_AFTER is the reserve for the next holdout and is never returned.

Columns of the returned frame (index: bar time; daily bars at midnight, hourly bars at candle start):
    date            trading date (hourly candles from 19:00 belong to the next date)
    contract        contract held by the continuous series on this bar
    open, high, low, close, settle, volume     raw prices of that contract
    mark            close, or settlement on days without trades (P&L marking)
    roll            True on the first bar of a new contract
    roll_open       price of the previous contract at this bar's open (only on roll bars)
    roll_fallback   True if roll_open could not be found and the previous mark was used instead
    tradable        the bar has trades and an open price: orders execute only on tradable bars
    usdrub          USD/RUB from the Si continuous close / 1000, for USD tick values
    adj_open, adj_high, adj_low, adj_close     ratio back-adjusted prices: what strategies see
"""
import os

import numpy as np
import pandas as pd

from ..data.contracts import spec
from ..data.history import HISTORY, fetch_daily, no_zero_prices
from ..data.sessions import keep_mask
from .config import instrument

# Fixed lock (not "last date - 12 months", which would slide forward with every data update and release
# windows that have already been looked at). 2025-11-13 = 12 months before the last date when it was fixed
# (2026-11-13). Data after RESERVE_AFTER is the reserve for the next holdout: never loaded, not even with
# final=True. Moving either date is a decision for the owner, recorded in docs/protocol.md.
HOLDOUT_START = pd.Timestamp("2025-11-13")
RESERVE_AFTER = pd.Timestamp("2026-11-15")
PRICES = ("open", "high", "low", "close")


class HoldoutLocked(RuntimeError):
    pass


def _daily(ticker):
    path = os.path.join(HISTORY, ticker, "continuous_D.csv")
    if not os.path.exists(path):
        raise SystemExit(f"{path} not found: run `python3 -m strategies.data update {ticker}` first")
    return pd.read_csv(path, index_col="date", parse_dates=["date"])


def holdout_start(ticker=None):
    """First date of the locked holdout (fixed, the same for every ticker)."""
    return HOLDOUT_START


def usdrub():
    si = _daily("Si")
    return (si.close.fillna(si.settle) / 1000.0).rename("usdrub")


def _roll_opens_daily(ticker, bars):
    """Open of the previous contract on each roll date, from the per-contract daily history."""
    contracts = fetch_daily(spec(ticker), offline=True, log=lambda *a: None)
    out = pd.Series(np.nan, index=bars.index)
    prev = bars.contract.shift()
    for t in bars.index[bars.roll]:
        df = contracts.get(prev[t])
        if df is None or t not in df.index:
            continue
        row = df.loc[t]
        for col in ("open", "close", "settle"):
            if pd.notna(row.get(col)):
                out[t] = row[col]
                break
    return out


def _roll_opens_hourly(ticker, bars):
    """Open of the previous contract at the roll candle, from its raw hourly cache."""
    raw = os.path.join(HISTORY, ticker, "raw")
    out = pd.Series(np.nan, index=bars.index)
    prev = bars.contract.shift()
    cache = {}
    for t in bars.index[bars.roll]:
        cid = prev[t]
        if cid not in cache:
            path = os.path.join(raw, f"{cid}_H.csv")
            h = pd.read_csv(path, parse_dates=["begin"]) if os.path.exists(path) else pd.DataFrame()
            cache[cid] = (no_zero_prices(h, PRICES).set_index("begin").open if not h.empty else pd.Series(dtype=float))
        s = cache[cid]
        if t in s.index and pd.notna(s[t]):
            out[t] = s[t]
    return out


def load_bars(ticker, tf="D", final=False, candles="live"):
    """Bars from the instrument's min_start up to the holdout start (all bars with final=True).
    candles="live": hourly candles filtered by sessions.keep_mask (the live set, default); "all": every candle of
    the series (the v1.0 definition, used only to reconstruct the Donchian Si H v1.0 holdout run)."""
    if candles not in ("live", "all"):
        raise ValueError("candles must be 'live' or 'all'")
    if tf not in ("D", "H"):
        raise ValueError("tf must be 'D' or 'H'")
    inst = instrument(ticker)
    if tf == "D":
        df = _daily(ticker)
        df["date"] = df.index
    else:
        path = os.path.join(HISTORY, ticker, "continuous_H.csv")
        df = pd.read_csv(path, parse_dates=["begin", "trading_date"]).set_index("begin")
        df = df.rename(columns={"trading_date": "date"})
        df["settle"] = np.nan
    df = no_zero_prices(df, PRICES)
    if tf == "H" and candles == "live":
        df = df[keep_mask(df.index, df.date)]             # same candle set as live (strategies/data/sessions.py)
    df = df[df.date >= pd.Timestamp(inst.min_start)]
    hs = holdout_start(ticker)
    df = df[df.date <= RESERVE_AFTER]                     # reserve for the next holdout: never loaded
    if not final:
        df = df[df.date < hs]
    df = df.copy()
    df["mark"] = df.close.fillna(df.settle)
    df["roll"] = df.contract.ne(df.contract.shift()) & df.contract.shift().notna()
    df["tradable"] = df.open.notna() & (df.volume.fillna(0) > 0)
    ro = _roll_opens_daily(ticker, df) if tf == "D" else _roll_opens_hourly(ticker, df)
    df["roll_fallback"] = df.roll & ro.isna()
    df["roll_open"] = ro.where(df.roll)
    fx = usdrub()
    df["usdrub"] = fx.reindex(df.date.unique()).ffill().reindex(df.date).to_numpy()
    df["usdrub"] = df.usdrub.ffill().bfill()
    for c in PRICES:
        df[f"adj_{c}"] = df[c] * df.adj_ratio
    df.index.name = "ts"
    df.attrs.update(ticker=ticker, tf=tf, holdout_start=hs, final=final, candles=candles)
    return df[df.mark.notna()]


def strategy_view(bars):
    """What a strategy may see: back-adjusted OHLC and volume (the adjustment factor scales all bars of
    a segment equally, so scale-invariant indicators are free of look-ahead; see the protocol check)."""
    v = bars[["adj_open", "adj_high", "adj_low", "adj_close", "volume"]].copy()
    v.columns = ["open", "high", "low", "close", "volume"]
    v["close"] = bars.mark * bars.adj_ratio          # settlement on days without trades
    for c in ("open", "high", "low"):
        v[c] = v[c].fillna(v.close)
    v["volume"] = v.volume.fillna(0)
    return v
