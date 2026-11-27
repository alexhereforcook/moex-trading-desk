"""The hourly live job of the paper test (Donchian Si H v1.1, T-Invest sandbox). One call = one run:

    1. STOP file or a halted state -> nothing is done
    2. strategy version checked against the preregistration
    3. contract to hold from the ISS last trading day (live/rules), history + broker candles joined (live/feed)
    4. stale data in a session -> skip; no new complete bar -> nothing to do
    5. target = signal x vol-target contracts on the newest complete bar (same code as the backtest)
    6. kill switches: contract cap, broker vs our positions, P&L floor, orders per bar
    7. market orders with idempotent ids (same bar + target never sent twice), positions updated from fills
    8. decision, orders and alerts appended to strategies/paper/*.csv; state saved atomically

Times are Moscow time, naive (like the history). The broker is passed in (strategies.broker.tinvest.Sandbox or a
fake in tests); nothing here can reach the production host.
"""
import os
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..backtest.config import ACCOUNT_RUB, instrument
from ..backtest.data import strategy_view
from ..backtest.sizing import vol_target_contracts
from ..data.sessions import trading_date
from . import killswitch as K
from . import rules
from .feed import contract_id, extend
from .state import ALERT_COLS, DECISION_COLS, ORDER_COLS, State, append, now_utc, order_id
from .strategy import PAPER_PREREG, VersionMismatch, frozen

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MSK = pd.Timedelta(hours=3)


@dataclass
class Config:
    ticker: str = "Si"
    paper_dir: str = os.path.join(ROOT, "strategies", "paper")
    prereg: str = PAPER_PREREG
    account_rub: float = ACCOUNT_RUB
    max_contracts: int = 30
    size_mult_cap: float = 2.0
    stale_hours: float = 2.0
    max_orders_per_bar: int = 3            # 2 for a normal bar + 1 roll leg
    dry_run: bool = False                  # compute and check everything, send nothing, write nothing
    n_live: int = field(default_factory=lambda: rules.n_live("Si"))

    def path(self, name):
        return os.path.join(self.paper_dir, name)


@dataclass
class Deps:
    broker: object                         # futures(), candles(), futures_positions(), portfolio_value(), market_order()
    account_id: str
    history: object                        # () -> live/replay history frame (feed.load_series)
    last_trade: object                     # broker ticker -> ISS last trading day
    roll_ratio: object                     # (old contract id, new contract id, roll date) -> new/old ratio
    trades_in: object = None               # (instrument id, start UTC, end UTC) -> trade count; None = unknown


def _alert(cfg, level, check, msg):
    if cfg.dry_run:
        return
    append(cfg.path("alerts.csv"), ALERT_COLS, {"time": now_utc(), "level": level, "check": check, "message": msg})


def _halt(cfg, st, check, msg):
    if cfg.dry_run:
        return {"status": "would_halt", "check": check, "reason": msg, "dry_run": True}
    st.halted, st.halt_reason = True, f"{check}: {msg}"
    st.save(cfg.path("state.json"))
    _alert(cfg, "HALT", check, msg)
    return {"status": "halted", "check": check, "reason": msg}


def expected_bar(now):
    """Start of the candle that closed at the last full hour (the one a run at hh:01 must decide on), or None when
    that hour is not a traded weekday candle (live candle set)."""
    from ..data.sessions import keep_mask
    b = pd.Timestamp(now).floor("h") - pd.Timedelta(hours=1)
    return b if keep_mask([b])[0] and 6 <= b.hour <= 23 else None


def hour_trades(deps, instrument_id, bar, now):
    """Trades in the candle hour [bar, bar+1h) from the broker's real-time feed, or None when unknown. ISS cannot
    answer this at hh:01-hh:04: its data is 15 minutes late, and the 06:00 candle is only 06:50-07:00. The feed keeps
    one hour, so the window starts no earlier than now-59 min (a trade in the hour's first minute could be missed;
    the nightly replay against ISS would then report the bar as not processed)."""
    if deps.trades_in is None:
        return None
    a = max(bar, pd.Timestamp(now) - pd.Timedelta(minutes=59))
    b = bar + pd.Timedelta(hours=1)
    try:
        return int(deps.trades_in(instrument_id, (a - MSK).tz_localize("UTC"), (b - MSK).tz_localize("UTC")))
    except Exception:                                                  # unknown: fall back to waiting / late candle
        return None


def run_once(now, deps, cfg=None, wait_latest=True):
    cfg = cfg or Config()
    now = pd.Timestamp(now)
    st = State.load(cfg.path("state.json"))
    r = K.stop_file(cfg.path("STOP"))
    if r:
        _alert(cfg, "STOP", "stop_file", r)
        return {"status": "stopped", "reason": r}
    if st.halted:
        return {"status": "halted", "reason": st.halt_reason}
    try:
        strategy, pre = frozen(cfg.prereg)
    except VersionMismatch as e:
        return _halt(cfg, st, "version", str(e))
    floor = pre["criteria"]["pnl_floor"]

    # contract and bars
    td = trading_date([now])[0]
    ins = deps.broker.futures()
    by_ticker = {i["ticker"]: i for i in ins}
    from ..broker.tinvest import live_front_si
    inst, last_day, roll_day = live_front_si(ins, deps.last_trade, today=td, n_live=cfg.n_live)
    ticker = inst["ticker"]
    cid = contract_id(ticker, last_day)
    hist = deps.history()
    ratio = None
    if cid != hist.contract.iloc[-1]:
        ratio = deps.roll_ratio(hist.contract.iloc[-1], cid, roll_day)
    start = (hist.index.max() - pd.Timedelta(days=2) - MSK).tz_localize("UTC")
    candles = deps.broker.candles(inst.get("uid") or inst.get("figi"), start, (now - MSK).tz_localize("UTC"))
    view = extend(hist, candles, cid, roll_ratio=ratio, now=now)
    bar = view.index[-1]
    exp = expected_bar(now)
    if exp is not None and bar < exp:                                 # the candle that just closed is missing
        n = hour_trades(deps, inst.get("uid") or inst.get("figi"), exp, now)
        if n == 0:                                                    # no trades that hour: not a bar at all
            return {"status": "no_bar", "bar": str(bar), "expected": str(exp),
                    "reason": f"no trades in the {exp:%H}:00 hour (broker trade feed): no candle, no decision, "
                              "like the ISS history"}
        if wait_latest:                                               # broker has not closed it yet
            return {"status": "waiting", "bar": str(bar), "expected": str(exp)}
    r = K.stale(now, bar, cfg.stale_hours)
    if r:
        _alert(cfg, "WARN", "stale", r)
        return {"status": "skipped", "reason": r}
    if str(bar) == st.last_bar:
        return {"status": "no_new_bar", "bar": str(bar)}

    # target, same code as the backtest
    sig = np.sign(np.nan_to_num(np.asarray(strategy.signals(strategy_view(view)), float)))
    size = vol_target_contracts(view, instrument(cfg.ticker), account=cfg.account_rub)
    target = int(sig[-1] * size[-1])
    pos_before = dict(st.positions)

    equity = None

    def decision(orders, note):
        if cfg.dry_run:
            return
        append(cfg.path("decisions.csv"), DECISION_COLS, {
            "time": now_utc(), "bar": str(bar), "trading_date": str(pd.Timestamp(view.date.iloc[-1]).date()),
            "contract": ticker, "signal": int(sig[-1]), "size": int(size[-1]), "target": target,
            "position_before": pos_before.get(ticker, 0), "orders": orders, "note": note,
            "equity": "" if equity is None else float(equity)})

    # kill switches
    r = K.cap(target, size[-1], cfg.max_contracts, cfg.size_mult_cap)
    if r:
        decision(0, "halt: cap")
        return _halt(cfg, st, "cap", r)
    broker_pos = deps.broker.futures_positions(deps.account_id)
    r = K.positions(st.positions, broker_pos, st.pending)
    if r:
        decision(0, "halt: positions")
        return _halt(cfg, st, "positions", r)
    equity = deps.broker.portfolio_value(deps.account_id)
    if not st.start_equity:
        st.start_equity = float(equity)
    tariff = pre.get("real_tariff_per_contract")
    equity_basis = equity + st.comm_sandbox - st.comm_real if tariff is not None else equity   # prereg pnl_basis
    r = K.pnl_floor(equity_basis, st.start_equity, cfg.account_rub, floor)
    if r:
        decision(0, "halt: pnl_floor")
        return _halt(cfg, st, "pnl_floor", r)

    legs = [(tk, -q, "roll_close") for tk, q in st.positions.items() if tk != ticker and int(q)]
    delta = target - int(st.positions.get(ticker, 0))
    if delta:
        legs.append((ticker, delta, "target"))
    r = K.orders(len(legs), cfg.max_orders_per_bar)
    if r:
        decision(0, "halt: orders")
        return _halt(cfg, st, "orders", r)

    if cfg.dry_run:
        return {"status": "dry_run", "bar": str(bar), "contract": ticker, "signal": int(sig[-1]), "size": int(size[-1]),
                "target": target, "positions": dict(st.positions), "broker_positions": broker_pos,
                "equity": float(equity), "would_send": [{"contract": tk, "lots": qty, "leg": leg,
                                                         "order_id": order_id(bar, tk, target, leg)} for tk, qty, leg in legs]}
    sent, sent_orders = 0, []
    for tk, qty, leg in legs:
        oid = order_id(bar, tk, target, leg)
        if oid in st.sent and oid not in st.pending:
            _alert(cfg, "WARN", "duplicate", f"order {leg} {tk} for bar {bar} already sent: not resent")
            continue
        uid = (by_ticker.get(tk) or {}).get("uid") or (by_ticker.get(tk) or {}).get("figi")
        if oid in st.pending:                              # a failed attempt sent it without a recorded response:
            _alert(cfg, "WARN", "resend",                   # same id again, the broker executes an id at most once
                   f"order {leg} {tk} for bar {bar}: no response recorded, resent with the same order id")
        else:
            st.sent.append(oid)
            st.pending[oid] = {"contract": tk, "qty": int(qty)}
        st.save(cfg.path("state.json"))                    # id recorded before sending
        resp = deps.broker.market_order(deps.account_id, uid, abs(qty), "buy" if qty > 0 else "sell", order_id=oid)
        st.pending.pop(oid, None)
        done = int(resp.get("lotsExecuted", 0) or 0)
        from ..broker.tinvest import q as _q
        st.comm_sandbox += abs(_q(resp.get("executedCommission")) or 0.0) if resp.get("executedCommission") else 0.0
        st.comm_real += done * float(tariff or 0.0)
        st.positions[tk] = int(st.positions.get(tk, 0)) + int(np.sign(qty)) * done
        if not st.positions[tk]:
            st.positions.pop(tk)
        sent += 1
        from ..broker.tinvest import q as quot
        append(cfg.path("orders.csv"), ORDER_COLS, {
            "time": now_utc(), "bar": str(bar), "contract": tk, "instrument": uid, "leg": leg,
            "direction": "buy" if qty > 0 else "sell", "lots": abs(qty), "order_id": oid,
            "status": resp.get("executionReportStatus", ""), "lots_executed": done,
            "price": quot(resp.get("executedOrderPrice")), "commission": quot(resp.get("executedCommission")),
            "message": resp.get("message", "")})
        sent_orders.append({"contract": tk, "direction": "buy" if qty > 0 else "sell", "lots": abs(qty), "leg": leg,
                            "executed": done, "price": quot(resp.get("executedOrderPrice"))})
        if done != abs(qty):
            _alert(cfg, "WARN", "fill", f"{leg} {tk}: {done} of {abs(qty)} lots executed ({resp.get('executionReportStatus')})")
        st.save(cfg.path("state.json"))                    # each fill saved at once: a later failure keeps it
    decision(sent, "")
    st.last_bar = str(bar)
    st.save(cfg.path("state.json"))
    return {"status": "ok", "bar": str(bar), "trading_date": str(pd.Timestamp(view.date.iloc[-1]).date()),
            "contract": ticker, "target": target, "orders": sent,
            "positions": dict(st.positions), "sent_orders": sent_orders}
