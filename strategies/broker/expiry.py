"""Last trading days of futures from ISS (the source for rolls; T-Invest's expirationDate is the settlement date)."""
import pandas as pd

from ..data import iss


def iss_last_trade_date(secid, get=None):
    """LASTTRADEDATE of a FORTS contract (e.g. SiZ6 -> 2026-12-17), or None if ISS does not list it."""
    get = get or iss.get
    d = get(f"engines/futures/markets/forts/securities/{secid}.json",
            {"iss.only": "securities", "securities.columns": "SECID,LASTTRADEDATE"})
    rows = d.get("securities", {}).get("data", [])
    for secid_, date in rows:
        if secid_ == secid and date:
            return pd.Timestamp(date)
    return None


def roll_n_live(ticker="Si"):
    """n_live from data/history_meta/<ticker>/roll_config.json (live roll lead, >= 3)."""
    from ..live.rules import n_live
    return n_live(ticker)
