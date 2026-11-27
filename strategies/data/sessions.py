"""Which hourly candles a strategy sees: one rule for the backtest, live trading and the evening shadow replay.

FORTS trading day: candles from 19:00 belong to the next trading date. Weekend sessions (Saturday/Sunday daytime,
regular since late 2025) are counted by the exchange inside Monday's trading date (ISS daily candle of Monday =
Friday evening + Saturday + Sunday + Monday). Rule used everywhere:
    keep a candle iff its trading date is Monday..Friday AND it is not a weekend daytime candle
    (Saturday/Sunday calendar day, start before 19:00)
So weekend sessions are never traded or seen, Friday's evening session stays part of Monday's trading date (as in
the whole backtest history), and Saturday/Sunday working days of the production calendar (trading date on a
weekend) are dropped, as the history pipeline always did. Exchange holidays are not modelled (backlog in
strategies/STATUS.md).
"""
import inspect

import numpy as np
import pandas as pd

EVENING_HOUR = 19


def trading_date(begin, calendar=None):
    """Trading date of each candle start (MSK): 19:00 rule, then the first date of `calendar` (exchange trading
    dates) on or after it, or the next weekday when no calendar is given (live)."""
    b = pd.DatetimeIndex(begin)
    key = b.normalize() + pd.to_timedelta((b.hour >= EVENING_HOUR).astype(int), unit="D")
    if calendar is None:
        return pd.DatetimeIndex(np.busday_offset(key.values.astype("datetime64[D]"), 0, roll="forward"))
    cal = pd.DatetimeIndex(calendar).sort_values()
    pos = cal.searchsorted(key, side="left")
    out = np.full(len(b), np.datetime64("NaT"), dtype="datetime64[ns]")
    ok = pos < len(cal)
    out[ok] = cal.values[pos[ok]]
    return pd.DatetimeIndex(out)


def keep_mask(begin, trading_dates=None, calendar=None):
    """Boolean mask of candles a strategy sees (rule in the module docstring). `trading_dates`: already assigned
    trading dates (history pipeline), else computed with trading_date(begin, calendar)."""
    b = pd.DatetimeIndex(begin)
    td = pd.DatetimeIndex(trading_dates) if trading_dates is not None else trading_date(b, calendar)
    weekend_day = (b.dayofweek >= 5) & (b.hour < EVENING_HOUR)
    return np.asarray((td.dayofweek < 5) & ~weekend_day)


CANDLE_RULE = "v1.1"          # v1.0 = every candle of the series (weekend sessions included in Monday's date)


def candle_rule_tag():
    """Text appended to a strategy's version (journal.version via version_extra) when it runs on the keep_mask
    candle set: a change of this rule is a new strategy version."""
    return f"\n# candle set {CANDLE_RULE}\n" + inspect.getsource(trading_date) + inspect.getsource(keep_mask)
