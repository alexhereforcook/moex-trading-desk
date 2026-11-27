"""Structural breaks in MOEX futures history. Every strategy is validated on these periods separately
(and must not quietly profit only from them), see CLAUDE.md.

A break is a stress window (abnormal prices, halts, limit-locked days) and, if the market changed for
good, the date from which the series is a different regime (statistics before and after are not
comparable).
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Break:
    key: str
    start: str                  # stress window, inclusive
    end: str
    regime_change: str | None   # first date of the new regime, if any
    tickers: tuple              # tickers whose regime changed; the stress window applies to all
    note: str


BREAKS = (
    Break("2022-02", "2022-02-21", "2022-03-31", "2022-02-24", ("Si", "RTS", "MIX", "BR", "GOLD", "CNY"),
          "Invasion shock: exchange halt (no trades 2022-03-01, no session 03-07..08), price limits "
          "(Si limit-locked at 106000 on 03-02..04), capital controls, non-residents barred from selling."),
    Break("2024-06-12", "2024-06-10", "2024-06-21", "2024-06-12", ("Si",),
          "US sanctions on MOEX: exchange USD trading stopped on 2024-06-12; Si now settles on the CBR "
          "rate built from OTC trades. Si before/after are different regimes; CNY becomes the main FX "
          "pair; RTS (USD index) uses the CBR rate."),
)


def breaks_for(ticker):
    """Breaks whose regime change applies to the ticker (stress windows apply to all)."""
    return [b for b in BREAKS if ticker in b.tickers]


def regime_stats(cont, ticker):
    """Per break: daily log-return volatility (annualised) in the stress window and, for a regime change
    of this ticker, the year before vs the year after. Uses the ratio-adjusted close."""
    r = np.log(cont.close_ratio).diff().dropna()
    ann = np.sqrt(252)
    rows = []
    for b in BREAKS:
        w = r[b.start:b.end]
        row = {"break": b.key, "window": f"{b.start}..{b.end}", "window_days": len(w),
               "window_vol": w.std() * ann if len(w) > 2 else np.nan,
               "window_worst_day": w.abs().max() if len(w) else np.nan,
               "regime_change": ticker in b.tickers and b.regime_change is not None}
        if row["regime_change"]:
            d = pd.Timestamp(b.regime_change)
            before = r[d - pd.DateOffset(years=1): d - pd.Timedelta(days=1)]
            after = r[pd.Timestamp(b.end) + pd.Timedelta(days=1): d + pd.DateOffset(years=1)]
            row["vol_year_before"] = before.std() * ann if len(before) > 20 else np.nan
            row["vol_year_after"] = after.std() * ann if len(after) > 20 else np.nan
        rows.append(row)
    return rows


# Market regimes for per-regime reporting. A strategy that is positive in only one of them is a red flag.
REGIMES = (
    ("R1 pre-float", None, "2014-10-31",
     "Managed ruble corridor, before the free float of 2014-11-10"),
    ("R2 float", "2014-11-01", "2022-02-28",
     "Free-floating ruble, open market, non-residents active"),
    ("R3 sanctions", "2022-03-01", "2024-06-30",
     "After the 2022 shock: capital controls, non-residents locked out, USD still on exchange"),
    ("R4 no USD", "2024-07-01", None,
     "After exchange USD trading stopped: Si settles on the CBR OTC-based rate"),
)


def regime_of(dates):
    """Regime label for each date."""
    dates = pd.DatetimeIndex(dates)
    out = pd.Series("", index=dates, dtype=object)
    for name, a, b, _ in REGIMES:
        m = pd.Series(True, index=dates)
        if a:
            m &= dates >= pd.Timestamp(a)
        if b:
            m &= dates <= pd.Timestamp(b)
        out[m.to_numpy()] = name
    return out


# Crisis windows for P&L attribution ("strategy or a bet on devaluation?").
CRISES = (
    ("2008 crisis", "2008-08-01", "2009-02-28"),
    ("2014 ruble crisis", "2014-11-01", "2015-02-28"),
    ("2020 COVID", "2020-03-01", "2020-04-30"),
    ("2022 shock", "2022-02-21", "2022-05-31"),
)


def in_crisis(dates):
    dates = pd.DatetimeIndex(dates)
    m = np.zeros(len(dates), bool)
    for _, a, b in CRISES:
        m |= (dates >= pd.Timestamp(a)) & (dates <= pd.Timestamp(b))
    return m
