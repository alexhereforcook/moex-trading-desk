"""The single definition of what live trading sees and when it rolls. Live code, the evening shadow replay and
the backtest consistency check import from here, so they cannot drift apart.

Candle set: strategies/data/sessions.keep_mask (no weekend sessions; Friday evening belongs to Monday).
Roll: the next contract from `n_live` weekdays before the front's last trading day; the last trading day comes
from ISS (LASTTRADEDATE / LSTTRADE), never from the broker's expirationDate. Exchange holidays are not counted
(backlog, strategies/STATUS.md): around a holiday the live roll is 1-2 days later than a trading-day count.
"""
import json
import os

import numpy as np
import pandas as pd

from ..data.sessions import keep_mask, trading_date  # noqa: F401  (re-exported: the live candle rule)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def n_live(ticker="Si"):
    with open(os.path.join(ROOT, "data", "history_meta", ticker, "roll_config.json")) as f:
        return int(json.load(f)["n_live"])


def roll_date(last_trade, n):
    """First date on the next contract: `n` weekdays before the front's last trading day."""
    return pd.Timestamp(np.busday_offset(pd.Timestamp(last_trade).date(), -int(n), roll="backward"))


def live_roll_dates(expiries, n):
    """{front: roll date} for every contract of a chain, from its last trading day."""
    return {c: roll_date(e, n) for c, e in expiries.items()}
