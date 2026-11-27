"""Futures contract registry: which codes make up each continuous series.

FORTS short codes are <prefix><month letter><last digit of year>, e.g. SiH4. The same code is
reused every ten years (SiH4 is both March 2014 and March 2024), so ISS history fetched by code
can mix decades. Rows are assigned to a contract by its nominal expiry: a row belongs to the
contract with that code whose life window (MAX_LIFE before expiry .. a short grace after) contains
the row date. Rows outside every window are dropped.

ISS quirk (seen in the cache, Nov 2026): once a code is reused, ISS no longer returns the old
contract's rows from 2018 on (SiH8 of 2018 stops at 2017-12-29, the 2016/2017 contracts are gone).
Such contracts come out truncated; the continuous series starts after them (see continuous.chain).
"""
from dataclasses import dataclass

import pandas as pd

MONTH_CODES = "FGHJKMNQUVXZ"          # January .. December
QUARTERLY = "HMUZ"


THIRD_THURSDAY = "third_thursday"   # Si, RTS, MIX, GOLD, CNY: checked against the cached last trading days
FIRST_BUSINESS_DAY = "first_bday"   # BR: around the first business day of the contract month (-3..+5 days)

MAX_LIFE_DAYS = 4 * 365             # longest observed life is ~2.3 years; codes repeat every 10 years
GRACE_DAYS = 15                     # rows up to this many days after the nominal expiry still belong to it
EXPIRY_TOLERANCE_DAYS = 20          # last row this close to the nominal expiry -> the contract is complete


@dataclass(frozen=True)
class Spec:
    ticker: str
    prefix: str          # SECID prefix on FORTS
    name: str
    months: str          # month codes that form the continuous series
    expiry_rule: str = THIRD_THURSDAY


SPECS = {s.ticker: s for s in (
    Spec("Si", "Si", "USD/RUB", QUARTERLY),
    Spec("RTS", "RI", "RTS Index", QUARTERLY),
    Spec("MIX", "MX", "MOEX Index", QUARTERLY),
    Spec("BR", "BR", "Brent crude", MONTH_CODES, FIRST_BUSINESS_DAY),
    Spec("GOLD", "GD", "Gold", QUARTERLY),
    Spec("CNY", "CR", "CNY/RUB", QUARTERLY),
)}
_lookup = {k.upper(): k for k in SPECS}


def spec(ticker):
    key = _lookup.get(ticker.upper())
    if key is None:
        raise SystemExit(f"Unknown ticker {ticker}. Available: {', '.join(SPECS)}")
    return SPECS[key]


def codes(sp):
    """All short codes of a ticker: one per (month, year digit)."""
    return [f"{sp.prefix}{m}{y}" for m in sp.months for y in range(10)]


def parse_code(code, prefix):
    """'SiH4' -> (month 3, year digit 4)."""
    rest = code[len(prefix):]
    return MONTH_CODES.index(rest[0]) + 1, int(rest[1])


def parse_cid(cid, prefix):
    """'SiH4_2024' -> (month 3, year 2024)."""
    code, year = cid.split("_")
    return parse_code(code, prefix)[0], int(year)


def nominal_expiry(rule, year, month):
    """Approximate last trading day from the exchange rule (no holiday calendar: may be off by a day)."""
    first = pd.Timestamp(year, month, 1)
    if rule == FIRST_BUSINESS_DAY:
        return first + pd.offsets.BDay(0)
    return first + pd.Timedelta(days=(3 - first.dayofweek) % 7 + 14)


def assign_years(dates, sp, month, digit):
    """Contract year of each row by nominal expiry, or NaN for rows outside every contract's life
    window. The candidate is the first year ending in `digit` whose expiry (+ grace) is not before the row."""
    dates = pd.DatetimeIndex(dates)
    out = []
    for d in dates:
        y = d.year - d.year % 10 + digit - 10
        while nominal_expiry(sp.expiry_rule, y, month) + pd.Timedelta(days=GRACE_DAYS) < d:
            y += 10
        exp = nominal_expiry(sp.expiry_rule, y, month)
        out.append(y if d >= exp - pd.Timedelta(days=MAX_LIFE_DAYS) else None)
    return pd.Index(pd.array(out, dtype="Int64"))


def next_in_cycle(sp, month, year):
    """(month, year) of the contract that follows in the ticker's cycle."""
    nums = [MONTH_CODES.index(m) + 1 for m in sp.months]
    later = [m for m in nums if m > month]
    return (later[0], year) if later else (nums[0], year + 1)


def contract_year(dates, month, digit, grace_days=60):
    """Year of the contract each row belongs to: the first year ending in `digit` whose
    contract month (plus a grace period, BR expires before its month) is not before the row date."""
    dates = pd.DatetimeIndex(dates)
    years = dates.year - (dates.year % 10) + digit
    years = years.where(years >= dates.year - 1, years + 10)
    # candidate year might already be past for this row -> next decade
    month_end = pd.to_datetime({"year": years, "month": month, "day": 28}) + pd.Timedelta(days=grace_days)
    return pd.Index(years.where(dates <= month_end.values, years + 10))


def contract_id(code, year):
    return f"{code}_{year}"
