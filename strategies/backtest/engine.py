"""Execution and P&L. Vectorised: a target-position series in, per-bar P&L out.

Timing: target[i] is decided after bar i closes; it is executed at the open of the next *tradable* bar
(bars without trades are skipped, the order waits). Position sizes are in contracts (normally -1, 0, +1).

Per bar i, with p0 = position held into the bar and p1 = position after the open:
    overnight  p0 * (open_i - mark_{i-1})      on a roll bar open_i is the previous contract's open
    intraday   p1 * (mark_i - open_i)
On bars without trades the position cannot change and P&L is p0 * (mark_i - mark_{i-1}).
Contracts traded: |p1 - p0|, or |p0| + |p1| on a roll bar (old leg closed, new leg opened).
Cost per contract and side: broker + exchange fee + slippage ticks x tick value, all x cost_mult.
P&L is in RUB on the real contract prices (point value converted with USD/RUB for USD-tick instruments).
Capital: either per contract (CAPITAL_MULT x margin_ratio x contract value at the previous mark; returns are
compounded, one contract per signal unit) or a fixed account in RUB (vol-targeted sizing; returns are
P&L / account and are not compounded).
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import BROKER_FEE, CAPITAL_MULT, SLIPPAGE_TICKS


@dataclass
class Result:
    bars: pd.DataFrame        # per bar: pos, traded, gross, cost, net, capital
    daily: pd.DataFrame       # per trading date: gross, cost, net, capital, ret, ret_margin, pos_abs
    trades: pd.DataFrame      # per round trip: entry, exit, direction, bars, pnl, entry_date
    compound: bool = True     # False for a fixed account: equity = 1 + cumulative returns


class Prepared:
    """Arrays of a bar frame that do not depend on the position (reused by grids and benchmarks)."""

    def __init__(self, bars, inst, account=None, slip_points=None):
        self.index = bars.index
        self.date = bars.date.to_numpy()
        mark = bars.mark.to_numpy(float)
        opn = bars.open.to_numpy(float)
        self.tradable = bars.tradable.to_numpy(bool)
        roll = bars.roll.to_numpy(bool)
        prev_mark = np.r_[mark[0], mark[:-1]]
        # price the held position meets at this bar's open
        open_ref = np.where(roll, bars.roll_open.to_numpy(float), opn)
        open_ref = np.where(np.isnan(open_ref), prev_mark, open_ref)         # roll fallback: no move
        trad = self.tradable
        self.overnight = np.where(trad, open_ref - prev_mark, np.where(roll, 0.0, mark - prev_mark))
        self.intraday = np.where(trad, mark - opn, np.where(roll, mark - mark, 0.0))
        self.roll = roll
        pv = inst.point_value(bars.usdrub.to_numpy(float))
        self.pv = np.broadcast_to(pv, mark.shape).astype(float)
        slip = SLIPPAGE_TICKS * inst.tick if slip_points is None else np.asarray(slip_points, float)
        self.cost_per_contract = BROKER_FEE + inst.exchange_fee + slip * self.pv
        self.margin_per_contract = inst.margin_ratio * prev_mark * self.pv
        self.account = account
        self.capital = (np.full(len(mark), float(account)) if account
                        else CAPITAL_MULT * self.margin_per_contract)
        self.n = len(mark)


def positions(target, tradable):
    """Executed position per bar: target of the previous bar, applied on tradable bars only."""
    t = pd.Series(np.asarray(target, float)).shift(1)
    t[~np.asarray(tradable)] = np.nan
    return t.ffill().fillna(0.0).to_numpy()


def simulate(prep, target, cost_mult=1.0, with_trades=True):
    p1 = positions(target, prep.tradable)
    p0 = np.r_[0.0, p1[:-1]]
    gross = (p0 * prep.overnight + p1 * prep.intraday) * prep.pv
    traded = np.where(prep.roll, np.abs(p0) + np.abs(p1), np.abs(p1 - p0))
    cost = traded * prep.cost_per_contract * cost_mult
    net = gross - cost
    margin = np.abs(p1) * prep.margin_per_contract
    bars = pd.DataFrame({"date": prep.date, "pos": p1, "traded": traded, "gross": gross, "cost": cost,
                         "net": net, "capital": prep.capital, "margin": margin}, index=prep.index)
    g = bars.groupby("date")
    daily = pd.DataFrame({"gross": g.gross.sum(), "cost": g.cost.sum(), "net": g.net.sum(),
                          "capital": g.capital.first(), "pos_abs": g.pos.apply(lambda s: np.abs(s).max()),
                          "traded": g.traded.sum(), "margin": g.margin.max()})
    daily["ret"] = daily.net / daily.capital
    if prep.account:
        daily["ret_margin"] = np.nan                        # not meaningful for a fixed account
        daily["margin_used"] = daily.margin / prep.account
    else:
        daily["ret_margin"] = daily.ret * CAPITAL_MULT
        daily["margin_used"] = daily.margin / daily.capital
    trades = round_trips(bars, prep) if with_trades else None
    return Result(bars, daily, trades, compound=not prep.account)


def daily_returns(prep, target, cost_mult=1.0):
    """Fast path for grids and benchmarks: daily returns only."""
    p1 = positions(target, prep.tradable)
    p0 = np.r_[0.0, p1[:-1]]
    gross = (p0 * prep.overnight + p1 * prep.intraday) * prep.pv
    traded = np.where(prep.roll, np.abs(p0) + np.abs(p1), np.abs(p1 - p0))
    net = gross - traded * prep.cost_per_contract * cost_mult
    s = pd.DataFrame({"d": prep.date, "net": net, "cap": prep.capital}).groupby("d")
    return s.net.sum() / s.cap.first()


def round_trips(bars, prep):
    """Round trips: maximal runs of positions with the same sign (resizing and rolls stay in the trade).
    The overnight leg belongs to the position held into the bar, the intraday leg to the new one; on a
    direction change the closing costs go to the old trade and the opening costs to the new one."""
    p1 = bars.pos.to_numpy()
    p0 = np.r_[0.0, p1[:-1]]
    flip = (np.sign(p1) != np.sign(p0))
    new = flip & (p1 != 0)
    tid = np.cumsum(new)
    tid = np.where(p1 != 0, tid, 0)
    tid0 = np.r_[0, tid[:-1]]
    bars["tid"] = tid
    over = p0 * prep.overnight * prep.pv
    intra = p1 * prep.intraday * prep.pv
    cost = bars.cost.to_numpy() if "cost" in bars else np.zeros(len(p1))
    traded = bars.traded.to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        per = np.where(traded > 0, cost / traded, 0.0)
    close_c = np.where(flip, np.abs(p0) * per, 0.0)
    open_c = np.where(flip, np.abs(p1) * per, cost)             # same direction: whole cost to the trade
    acc = np.zeros(tid.max() + 1)                                 # numpy accumulator (pandas >= 3 Series are read-only)
    np.add.at(acc, tid0, over - close_c)
    np.add.at(acc, tid, intra - open_c)
    pnl = pd.Series(acc, index=range(tid.max() + 1))
    pnl = pnl.drop(0, errors="ignore")
    if pnl.empty:
        return pd.DataFrame(columns=["entry", "exit", "direction", "bars", "pnl", "entry_date"])
    df = pd.DataFrame({"tid": tid, "t": bars.index, "date": bars.date.to_numpy(), "pos": p1})
    df = df[df.tid > 0]
    g = df.groupby("tid")
    out = pd.DataFrame({"entry": g.t.first(), "exit": g.t.last(), "entry_date": g.date.first(),
                        "direction": np.sign(g.pos.first()), "bars": g.size(), "pnl": pnl})
    return out.reset_index(drop=True)
