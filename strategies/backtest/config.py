"""Instrument and cost configuration for the futures backtester. One place for every assumption.

Costs per contract and side: broker fee + exchange fee + slippage (ticks x tick value).
  * Broker: Finam, 0.45 RUB per contract (owner's tariff).
  * Exchange fees: ESTIMATES. TODO-verify against the current MOEX derivatives fee schedule (fees depend on
    contract value, maker/taker and change over time). The cost check also runs at 2x costs, which covers a
    sizeable error here.
  * Slippage: 1 tick per side by default.

Tick value in RUB: Si, MIX, CNY are quoted in RUB-denominated points. RTS, BR, GOLD have a USD tick value,
converted with USD/RUB taken from our own Si continuous series (front futures price / 1000).

Capital per contract (the denominator of returns) = CAPITAL_MULT x initial margin, and initial margin is
approximated as MARGIN_RATIO x contract value at the time. MARGIN_RATIO is today's ISS margin / value
(November 2026); historical margin rates differed (much higher in 2022), so "return on margin" is an
approximation and only reported as a secondary line.

min_start: first date the front is liquid enough to backtest. Rule: trailing 250 trading days with < 2% of
days without trades and median daily volume >= 1000 contracts (the 2022-02/03 exchange halt ignored).
"""
from dataclasses import dataclass

BROKER_FEE = 0.45          # RUB per contract per side, Finam
SLIPPAGE_TICKS = 1.0
CAPITAL_MULT = 3.0         # capital per contract = 3 x initial margin: no leverage illusion
TRADING_DAYS = 252


@dataclass(frozen=True)
class Instrument:
    ticker: str
    tick: float            # minimum price step, points
    tick_value: float      # value of one tick: RUB if usd_tick is False, else USD
    usd_tick: bool
    exchange_fee: float    # RUB per contract per side, ESTIMATE (TODO-verify)
    margin_ratio: float    # initial margin / contract value, ISS 2026-11-13
    min_start: str
    note: str = ""

    def point_value(self, usdrub=None):
        """RUB per 1.0 price point (array-friendly)."""
        v = self.tick_value / self.tick
        return v * usdrub if self.usd_tick else v


INSTRUMENTS = {i.ticker: i for i in (
    # ISS 2026-11-13: SiZ6 MINSTEP 1, STEPPRICE 1, IM 12985.83 at 82975 -> 15.6%
    Instrument("Si", 1.0, 1.0, False, 1.0, 0.157, "2006-09-01",
               "2002-2004 up to 90% of days without trades, 2005 median 520 contracts/day"),
    # RIZ6 MINSTEP 10, STEPPRICE 16.59606 RUB = 0.2 USD, IM 24639.55 at 95170 pts (158 kRUB) -> 15.6%
    Instrument("RTS", 10.0, 0.2, True, 2.0, 0.156, "2005-09-01", "liquid from the first month"),
    # MXZ6 MINSTEP 25, STEPPRICE 25 RUB, IM 27703.21 at 250200 -> 11.1%
    Instrument("MIX", 25.0, 25.0, False, 2.0, 0.111, "2011-10-01", "liquid from the first month"),
    # BRF7 MINSTEP 0.01, STEPPRICE 8.298 RUB = 0.1 USD (10 bbl), IM 18596.36 at 96.36 USD -> 23.3%
    Instrument("BR", 0.01, 0.1, True, 1.0, 0.233, "2009-10-01", "2008-09 median volume below 1000 most months"),
    # GDZ6 MINSTEP 0.1, STEPPRICE 8.298 RUB = 0.1 USD (1 oz), IM 24662.40 at 3917.8 USD -> 7.6%
    Instrument("GOLD", 0.1, 0.1, True, 1.0, 0.076, "2007-07-01", "2006-07 thin"),
    # CRZ6 MINSTEP 0.001, STEPPRICE 1 RUB (1000 CNY), IM 1120.16 at 12.433 -> 9.0%
    Instrument("CNY", 0.001, 1.0, False, 0.5, 0.090, "2022-05-01", "series starts 2022-04"),
)}


def instrument(ticker):
    return INSTRUMENTS[ticker]

# Volatility-targeted sizing (default for protocol runs): contracts = account x target vol / annualised RUB
# volatility of one contract (trailing VOL_LOOKBACK_DAYS daily changes, known before the bar), rounded to whole
# contracts and capped at MAX_LEVERAGE x account in notional. Capital is not compounded: returns are P&L / account.
ACCOUNT_RUB = 1_000_000
TARGET_VOL = 0.12
VOL_LOOKBACK_DAYS = 60
MAX_LEVERAGE = 3.0

# Stress slippage: points per contract and side = max(1 tick, k x ATR(ATR_DAYS) of the previous days).
# k = 1% is the base stress (e.g. Si ATR 400 -> 4 ticks, 4000 in 12.2014/03.2022 -> 40 ticks); 3% is severe.
ATR_DAYS = 20
SLIP_ATR_K = {"base": 0.01, "severe": 0.03}
