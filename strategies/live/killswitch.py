"""Kill switches of the live job (docs/paper_trading_donchian_si_h.md, preregistration donchian_Si_H_paper.md).
Each check returns None when fine or a reason string. `halting` reasons stop the job until a person clears
state.halted; `skip` reasons only skip this run (no orders)."""
import os

import pandas as pd

from ..data.sessions import keep_mask

HALTING = {"cap", "orders", "positions", "pnl_floor", "version", "signal_mismatch"}


def stop_file(path):
    return f"STOP file present: {path}" if os.path.exists(path) else None


def in_session(now, first_hour=6, last_hour=23):
    """Weekday trading time (MSK): live candle set and between first_hour:00 and last_hour:59."""
    now = pd.Timestamp(now)
    return bool(keep_mask([now])[0]) and first_hour <= now.hour <= last_hour


def stale(now, last_bar_begin, max_hours=2):
    """In a session, the newest complete candle may not be older than max_hours (candle end vs now)."""
    if not in_session(now):
        return None
    age = (pd.Timestamp(now) - (pd.Timestamp(last_bar_begin) + pd.Timedelta(hours=1))).total_seconds() / 3600
    return f"stale data: newest complete candle ended {age:.1f} h ago (> {max_hours} h)" if age > max_hours else None


def cap(target, size, max_contracts=30, mult=2.0):
    if abs(target) > max_contracts:
        return f"target {target} contracts above the absolute cap {max_contracts}"
    if size > 0 and abs(target) > mult * size:
        return f"target {target} above {mult}x the vol-target size {size:g}"
    return None


def positions(state_pos, broker_pos, pending=None):
    """Our positions must equal the broker's, instrument by instrument (zero entries ignored). With orders pending
    from a failed attempt (sent, no response recorded), the broker may also show any of them executed: the retry
    resends the same order ids and the broker returns those fills instead of executing again."""
    from itertools import combinations
    b = {k: int(v) for k, v in broker_pos.items() if int(v)}
    pend = list((pending or {}).values())
    for n in range(len(pend) + 1):
        for subset in combinations(pend, n):
            a = {k: int(v) for k, v in state_pos.items()}
            for o in subset:
                a[o["contract"]] = a.get(o["contract"], 0) + int(o["qty"])
            if {k: v for k, v in a.items() if v} == b:
                return None
    a = {k: int(v) for k, v in state_pos.items() if int(v)}
    return f"position mismatch: ours {a}, broker {b}" + (f", pending {pend}" if pend else "")


def pnl_floor(equity, start_equity, account, floor):
    if not start_equity:
        return None
    pnl = (equity - start_equity) / account
    return f"cumulative P&L {pnl:+.2%} below the preregistered floor {floor:+.2%}" if pnl < floor else None


def orders(n, limit):
    return f"{n} orders for one bar (limit {limit})" if n > limit else None
