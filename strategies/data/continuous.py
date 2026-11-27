"""Continuous futures series: roll schedule, back-adjustment, weekend split. Pure functions, no I/O.

Roll rule: switch to the next contract N weekday trading days before the front's last trading day.
The dates are known in advance, so the rule cannot leak future information and runs the same way live.
N is calibrated per ticker as the median lead of the *sustained* crossover: the day from which the next
contract's open interest stays above the front's until expiry, searched only in the last CROSS_WINDOW
trading days (far from expiry both OIs are near zero and cross at random). Without an OI crossover the
same test runs on 3-day volume. Only contracts that expired before the holdout period are used (the last
12 months stay untouched), and N is capped at MAX_N.

Chain: the series uses contracts in expiry order and starts after the last break (a truncated contract or
a missing one in the cycle), so it never holds a far contract because the near one has no data.

Conventions:
 * Weekday bars only. MOEX weekend sessions are thin and understate volatility; they are kept in a
   separate frame and never enter the continuous series or the roll calendar.
 * On the roll date the continuous bar is already the next contract's bar.
 * The roll gap is measured on the last weekday before the roll date where both contracts have a price
   (close if both traded that day, settlement otherwise).
 * Two adjustments are stored as columns so any raw price p of a row can be adjusted:
       additive  p + adj_add     keeps point P&L (what a futures position actually earns)
       ratio     p * adj_ratio   keeps percentage returns (for volatility and signals)
   The latest contract is unadjusted; raw prices and the contract id stay in every row.
"""
import numpy as np
import pandas as pd

from .contracts import MONTH_CODES, next_in_cycle, nominal_expiry, parse_cid
from .frames import concat

PRICE_COLS = ("open", "high", "low", "close")
DEFAULT_N = 5
LIVE_MIN_N = 3         # live trading rolls at least this many days early (execution margin), backtest uses data N
MAX_N = 15             # a roll earlier than three weeks before expiry is not a front-month series any more
CROSS_WINDOW = 30      # trading days before expiry searched for the crossover
VOLUME_SMOOTH = 3      # days summed for the volume fallback


def weekday(df):
    return df[df.index.dayofweek < 5]


def weekend(df):
    return df[df.index.dayofweek >= 5]


def calendar(contracts):
    """Market calendar: union of weekday dates of all contracts."""
    idx = pd.DatetimeIndex([])
    for df in contracts.values():
        idx = idx.union(weekday(df).index)
    return idx


def ordered(expiries):
    return sorted(expiries, key=lambda c: expiries[c])


def _price(df, d):
    """Price used for the roll gap on date d: close if traded, settlement otherwise."""
    row = df.loc[d]
    if pd.notna(row.close) and (row.get("volume", 1) or 0) > 0:
        return row.close, "close"
    return (row.settle, "settle") if pd.notna(row.get("settle", np.nan)) else (np.nan, "none")


def _sustained_cross(a, b):
    """First date from which b > a on every remaining row, or None (b not ahead on the last row)."""
    ahead = (b > a).to_numpy()
    if not len(ahead) or not ahead[-1]:
        return None
    behind = np.flatnonzero(~ahead)
    return a.index[behind[-1] + 1] if len(behind) else a.index[0]


def oi_crossover(front, nxt, cal, expiry, window=CROSS_WINDOW):
    """Sustained crossover inside the last `window` trading days before the front's expiry:
    (date, trading days before expiry, source 'oi' | 'volume'). (NaT, NaN, 'none') if neither
    open interest nor 3-day volume of the next contract overtakes the front for good."""
    last = _last_on_or_before(cal, expiry)
    lo = cal[max(0, cal.get_loc(last) - window)]
    f, x = weekday(front), weekday(nxt)
    for col, src in (("oi", "oi"), ("volume", "volume")):
        if col not in f or col not in x:
            continue
        both = f[[col]].join(x[[col]], rsuffix="_next", how="inner")
        both = both[(both.index <= expiry)].dropna()
        if src == "volume":
            both = both.rolling(VOLUME_SMOOTH, min_periods=1).sum()
        both = both[both.index >= lo]
        both = both[(both[col] > 0) | (both[col + "_next"] > 0)]
        hit = _sustained_cross(both[col], both[col + "_next"]) if len(both) else None
        if hit is not None:
            return hit, int(cal.get_loc(last) - cal.get_loc(hit)), src
    return pd.NaT, np.nan, "none"


def _last_on_or_before(cal, d):
    return cal[cal.searchsorted(d, side="right") - 1]


def calibrate_n(crossovers, holdout_start, default=DEFAULT_N, max_n=MAX_N):
    """Median crossover lead (trading days before expiry) over pairs whose front expired
    before the holdout, capped to [1, max_n]. `crossovers` has columns front_expiry, oi_days_before."""
    ok = crossovers[(crossovers.front_expiry < holdout_start) & crossovers.oi_days_before.notna()]
    if ok.empty:
        return default, 0
    return int(np.clip(round(ok.oi_days_before.median()), 1, max_n)), len(ok)


def effective_n(n, min_n=None):
    """N actually used: the calibrated N, floored at min_n when given."""
    return max(n, min_n) if min_n else n


def prev_in_cycle(months, month, year):
    """(month, year) of the contract before (month, year) in a cycle given as month numbers."""
    earlier = [m for m in months if m < month]
    return (earlier[-1], year) if earlier else (months[-1], year - 1)


def chain(table, sp):
    """Contracts the continuous series may use and the date it may start from.

    `table` is history.contract_table (index contract, columns expiry, status). The chain is the tail of
    the expiry-ordered contracts after the last break: a truncated contract, or a pair that is not
    consecutive in the ticker's cycle (a contract is missing entirely). Returns
    (contracts in order, start_after, breaks). start_after is the expiry of the contract before the
    first chain contract (from the data if we have it, else the nominal rule): the series holds the first
    contract only from then, never during the months it was a far contract."""
    t = table.sort_values("expiry")
    ids = list(t.index)
    breaks, k = [], 0
    for i, cid in enumerate(ids):
        if t.status.iloc[i] == "truncated":
            breaks.append((cid, "truncated"))
            k = i + 1
        elif i + 1 < len(ids):
            m, y = parse_cid(cid, sp.prefix)
            if parse_cid(ids[i + 1], sp.prefix) != next_in_cycle(sp, m, y):
                breaks.append((cid, f"next contract missing before {ids[i + 1]}"))
                k = i + 1
    if k >= len(ids):
        return [], None, breaks
    months = [MONTH_CODES.index(m) + 1 for m in sp.months]
    m, y = prev_in_cycle(months, *parse_cid(ids[k], sp.prefix))
    prev_known = k > 0 and parse_cid(ids[k - 1], sp.prefix) == (m, y)
    start_after = t.expiry.iloc[k - 1] if prev_known else nominal_expiry(sp.expiry_rule, y, m)
    return ids[k:], start_after, breaks


def chain_start(contracts, start_after, n):
    """First date of the series when it starts after a break: the day the first chain contract would
    have become front under the same rule (N trading days before the previous expiry)."""
    if start_after is None:
        return pd.Timestamp.min
    cal = calendar(contracts)
    if start_after < cal[0]:
        return pd.Timestamp.min
    return cal[max(0, cal.get_loc(_last_on_or_before(cal, start_after)) - n)]


SCHEDULE_COLS = ["front", "next", "front_expiry", "roll_date", "roll_days_before", "gap_ref_date", "gap_source",
                 "gap_add", "gap_ratio", "oi_cross_date", "oi_days_before", "cross_source", "roll_minus_oi_days"]


def roll_gap(front, nxt, roll):
    """(reference date, additive gap, ratio, source) of a roll on `roll`: the nearest weekday before it where both
    contracts have a price (close if traded, else settlement). The ratio scales every earlier segment of the
    back-adjusted series; live trading uses the same function to join a new contract to the history."""
    common = weekday(front).index.intersection(weekday(nxt).index)
    common = common[common < pd.Timestamp(roll)]
    for d in common[::-1][:10]:
        pf, sf = _price(front, d)
        px, sx = _price(nxt, d)
        if pd.notna(pf) and pd.notna(px) and pf > 0 and px > 0:
            return d, px - pf, px / pf, (sf if sf == sx else "mixed")
    return pd.NaT, np.nan, np.nan, "none"


def roll_schedule(contracts, expiries, n, roll_dates=None):
    """One row per roll: front -> next, roll date (first bar of next), gap reference date and gaps,
    plus the OI crossover for comparison. `roll_dates` ({front: date}) overrides the n-trading-day rule with
    given dates (first calendar date on or after it), e.g. the live rule; default behaviour unchanged."""
    cal = calendar(contracts)
    seq = ordered(expiries)
    rows = []
    for front, nxt in zip(seq, seq[1:]):
        f, x, exp = contracts[front], contracts[nxt], expiries[front]
        last = _last_on_or_before(cal, exp)
        ahead = len(pd.bdate_range(cal[-1], exp)) - 1 if exp > cal[-1] else 0   # front still trading
        pos = cal.get_loc(last) + ahead - n
        if roll_dates is not None and front in roll_dates:
            pos = int(cal.searchsorted(pd.Timestamp(roll_dates[front])))
        if pos >= len(cal):
            break                                    # roll date not reached yet
        if pos <= 0:
            continue
        roll = cal[pos]
        ref, gap, ratio, src = roll_gap(f, x, roll)
        cross, lead, csrc = oi_crossover(f, x, cal, exp)
        rows.append({"front": front, "next": nxt, "front_expiry": exp, "roll_date": roll,
                     "roll_days_before": n, "gap_ref_date": ref, "gap_source": src,
                     "gap_add": gap, "gap_ratio": ratio,
                     "oi_cross_date": cross, "oi_days_before": lead, "cross_source": csrc,
                     "roll_minus_oi_days": n - lead if pd.notna(lead) else np.nan})
    return pd.DataFrame(rows, columns=SCHEDULE_COLS)


def segments(schedule, expiries, start=pd.Timestamp.min):
    """[(contract, start, end_exclusive)] — which contract the continuous series holds when.
    Only contracts that are part of the roll chain appear; `start` is the first date of the series."""
    if schedule.empty:
        return [(ordered(expiries)[0], start, pd.Timestamp.max)]
    out = []
    for r in schedule.itertuples():
        out.append((r.front, start, r.roll_date))
        start = r.roll_date
    out.append((schedule.next.iloc[-1], start, pd.Timestamp.max))
    return out


def adjustments(schedule):
    """Per segment: cumulative additive offset and multiplicative factor of all later rolls.
    A roll with no usable gap contributes 0 / 1 and is flagged by the quality check."""
    g = schedule.gap_add.fillna(0.0).to_numpy()
    r = schedule.gap_ratio.fillna(1.0).to_numpy()
    add = np.append(np.cumsum(g[::-1])[::-1], 0.0)
    ratio = np.append(np.cumprod(r[::-1])[::-1], 1.0)
    return add, ratio


def stitch_daily(contracts, expiries, schedule, start=pd.Timestamp.min):
    """(weekday continuous frame, weekend frame). Both carry contract, raw prices, adj_add, adj_ratio."""
    add, ratio = adjustments(schedule)
    parts = []
    for i, (cid, a, b) in enumerate(segments(schedule, expiries, start)):
        df = contracts[cid]
        part = df[(df.index >= a) & (df.index < b)].copy()
        part.insert(0, "contract", cid)
        part["adj_add"], part["adj_ratio"] = add[i], ratio[i]
        parts.append(part)
    full = concat(parts).sort_index()
    full.index.name = "date"
    full["close_add"] = full.close + full.adj_add
    full["close_ratio"] = full.close * full.adj_ratio
    return weekday(full), weekend(full)


def trading_dates(begin, daily_dates):
    """FORTS trading day runs from the evening session (19:00) of the previous day: candles from
    19:00 belong to the next trading date. Maps each candle start to a date in daily_dates."""
    begin = pd.DatetimeIndex(begin)
    key = begin.normalize() + pd.to_timedelta((begin.hour >= 19).astype(int), unit="D")
    daily_dates = pd.DatetimeIndex(daily_dates).sort_values()
    pos = daily_dates.searchsorted(key, side="left")
    out = pd.Series(pd.NaT, index=range(len(begin)), dtype="datetime64[ns]")
    ok = pos < len(daily_dates)
    out[ok] = daily_dates[pos[ok]]
    return pd.DatetimeIndex(out)


def stitch_hourly(hourly, daily_cont, daily_weekend):
    """Hourly continuous series using the daily roll schedule and adjustments.
    `hourly` is {contract: frame with begin, OHLC, volume}. Candles are assigned to a trading date;
    a candle enters the series only if its contract is the one the daily series holds on that date."""
    days = concat([daily_cont, daily_weekend]).sort_index()
    held = days[["contract", "adj_add", "adj_ratio"]]
    parts = []
    for cid, h in hourly.items():
        if h.empty:
            continue
        h = h.copy()
        h["trading_date"] = trading_dates(h.begin, held.index)
        h = h[h.trading_date.notna()]
        h = h.join(held, on="trading_date")
        parts.append(h[h.contract == cid])
    if not parts:
        empty = pd.DataFrame(columns=["begin", "trading_date", "contract", *PRICE_COLS, "volume",
                                      "adj_add", "adj_ratio", "close_add", "close_ratio"])
        return empty, empty
    full = concat(parts).sort_values("begin").reset_index(drop=True)
    full = full[["begin", "trading_date", "contract", *PRICE_COLS, "volume", "adj_add", "adj_ratio"]]
    full["close_add"] = full.close + full.adj_add
    full["close_ratio"] = full.close * full.adj_ratio
    wk = full.trading_date.dt.dayofweek < 5
    return full[wk].reset_index(drop=True), full[~wk].reset_index(drop=True)
