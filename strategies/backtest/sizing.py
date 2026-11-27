"""Position sizing and stress slippage. Both use only data up to the previous trading date."""
import numpy as np
import pandas as pd

from .config import ACCOUNT_RUB, ATR_DAYS, MAX_LEVERAGE, TARGET_VOL, TRADING_DAYS, VOL_LOOKBACK_DAYS


def _daily_last(bars):
    """Last bar of every trading date (daily bars: the bar itself)."""
    return bars.groupby("date").last()


def contract_rub_changes(bars, inst):
    """Daily RUB change of one contract per trading date (known at that date's end), from back-adjusted
    daily changes converted to the held contract's points (no jump at rolls)."""
    d = _daily_last(bars)
    adj_mark = d.mark * d.adj_ratio
    return adj_mark.diff() / d.adj_ratio * inst.point_value(d.usdrub.to_numpy())


def contract_vol_rub(bars, inst, lookback=VOL_LOOKBACK_DAYS):
    """Annualised RUB volatility of one contract per trading date, known at the end of the previous date."""
    rub = contract_rub_changes(bars, inst)
    vol = rub.rolling(lookback, min_periods=lookback // 2).std() * np.sqrt(TRADING_DAYS)
    return vol.shift(1)


def vol_target_contracts(bars, inst, target_vol=TARGET_VOL, account=ACCOUNT_RUB, lookback=VOL_LOOKBACK_DAYS,
                         max_leverage=MAX_LEVERAGE):
    """Whole contracts per bar for the target volatility, capped by notional leverage."""
    vol = contract_vol_rub(bars, inst, lookback).reindex(bars.date).to_numpy()
    value = (bars.mark * inst.point_value(bars.usdrub.to_numpy())).shift(1).bfill().to_numpy()
    n = np.where(vol > 0, account * target_vol / vol, 0.0)
    n = np.minimum(n, max_leverage * account / value)
    return np.nan_to_num(np.floor(n + 0.5))


def atr_points(bars, days=ATR_DAYS):
    """ATR in the held contract's points per trading date, from the previous dates only."""
    d = bars.groupby("date").agg(h=("adj_high", "max"), l=("adj_low", "min"), c=("mark", "last"), r=("adj_ratio", "last"))
    c_adj = d.c * d.r
    h = d.h.fillna(c_adj)
    lo = d.l.fillna(c_adj)
    tr = pd.concat([h - lo, (h - c_adj.shift()).abs(), (lo - c_adj.shift()).abs()], axis=1).max(axis=1)
    return (tr.rolling(days, min_periods=days // 2).mean() / d.r).shift(1)


def stress_slippage(bars, inst, k):
    """Slippage in points per contract and side for every bar: max(1 tick, k x ATR)."""
    atr = atr_points(bars).reindex(bars.date).to_numpy()
    return np.maximum(inst.tick, np.nan_to_num(k * atr, nan=inst.tick))
