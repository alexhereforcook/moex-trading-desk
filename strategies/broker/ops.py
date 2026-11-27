"""Sandbox operations behind the CLI: read-only overview, a safe flatten, and an idempotent test order.

Ids of accounts and orders are never printed. Order ids are deterministic (uuid5 of the day and purpose), so a
rerun of the same step on the same day is recognised by the broker and never executed twice.
"""
import time
import uuid
from datetime import timedelta

import pandas as pd

from .tinvest import TInvestError, front_si, q, utc_now

NS = uuid.UUID("2b7e1516-28ae-4d2a-9f1e-3c4d5e6f7a8b")
READ_ONLY = {"GetSandboxAccounts", "GetSandboxPositions", "GetSandboxOrders", "GetSandboxOperations",
             "GetSandboxPortfolio", "Futures"}


def op_id(purpose, day, ticker, extra=""):
    return str(uuid.uuid5(NS, f"{purpose}|{day}|{ticker}|{extra}"))


def open_accounts(sb):
    return [a for a in sb.accounts() if a.get("status") in (None, "ACCOUNT_STATUS_OPEN")]


def overview(sb, days=3):
    """Lines describing every open sandbox account: RUB, futures positions, open orders, recent operations.
    Calls read-only methods only."""
    ins = sb.futures()
    name = {i.get("uid"): i["ticker"] for i in ins}
    name.update({i.get("figi"): i["ticker"] for i in ins})
    out = []
    accs = open_accounts(sb)
    if not accs:
        return ["no open sandbox account"]
    for n, a in enumerate(accs, 1):
        aid = a["id"]
        out.append(f"account #{n}: RUB {sb.rub_balance(aid):,.2f}, futures {sb.futures_positions(aid) or 'none'}")
        oo = sb.open_orders(aid)
        out.append(f"  open orders: {len(oo)}")
        for o in oo:
            out.append(f"    {name.get(o.get('instrumentUid'), name.get(o.get('figi'), '?'))} {o.get('direction')} "
                       f"requested {o.get('lotsRequested')} executed {o.get('lotsExecuted')} {o.get('executionReportStatus')}")
        now = utc_now()
        ops = sb.operations(aid, now - timedelta(days=days), now)
        out.append(f"  operations, last {days} days: {len(ops)}")
        for o in ops:
            out.append(f"    {o.get('date', '')[:19]} {o.get('operationType') or o.get('type')} "
                       f"{name.get(o.get('instrumentUid'), name.get(o.get('figi'), ''))} qty {o.get('quantity', '')} "
                       f"price {q(o.get('price')):g} RUB {q(o.get('payment')):+,.2f}")
    return out


def close_plan(sb):
    """[(account index, ticker, lots to trade)] that would flatten every futures position."""
    plan = []
    for n, a in enumerate(open_accounts(sb), 1):
        for tk, lots in sb.futures_positions(a["id"]).items():
            if lots:
                plan.append((n, a["id"], tk, -lots))
    return plan


def close_all(sb, yes=False, day=None):
    """Flatten futures positions at market. Without yes=True only the plan is returned (nothing sent)."""
    day = day or str(utc_now().date())
    uid = {i["ticker"]: i.get("uid") or i.get("figi") for i in sb.futures()}
    done = []
    for n, aid, tk, lots in close_plan(sb):
        line = f"account #{n}: {tk} {'buy' if lots > 0 else 'sell'} {abs(lots)}"
        if yes:
            r = sb.market_order(aid, uid[tk], abs(lots), "buy" if lots > 0 else "sell",
                                order_id=op_id("close", day, tk, lots))
            line += f" -> {r.get('executionReportStatus')}, executed {r.get('lotsExecuted')}"
        done.append(line)
    return done


def _wait_position(sb, aid, ticker, want, tries=10, pause=1.0):
    for _ in range(tries):
        if int(sb.futures_positions(aid).get(ticker, 0)) == want:
            return True
        time.sleep(pause)
    return False


def test_order(sb, day=None, pause=1.0):
    """Buy then sell 1 contract of the Si front, safely:
      * refuses if the account already holds that contract or has open orders (nothing is sent)
      * buy and sell ids are fixed for the day: a rerun after a crash cannot buy a second time
      * the sell is sent only after the position is confirmed at +1, and the result is confirmed at 0
      * operations are read last and only for the report: their failure cannot affect the position."""
    day = day or str(utc_now().date())
    accs = open_accounts(sb)
    if not accs:
        raise TInvestError("no open sandbox account: run `python3 -m strategies.broker setup` first")
    aid = accs[0]["id"]
    f = front_si(sb.futures())
    tk, iid = f["ticker"], f.get("uid") or f.get("figi")
    pos = int(sb.futures_positions(aid).get(tk, 0))
    if pos:
        raise TInvestError(f"account already holds {pos} {tk}: nothing sent. Check `positions`, flatten with "
                           "`close --yes`, then rerun")
    if sb.open_orders(aid):
        raise TInvestError("account has open orders: nothing sent. Check `positions` first")
    bal = sb.rub_balance(aid)
    t0 = utc_now()
    buy = sb.market_order(aid, iid, 1, "buy", order_id=op_id("test-order", day, tk, "buy"))
    if not _wait_position(sb, aid, tk, 1, pause=pause):
        raise TInvestError(f"buy not confirmed (status {buy.get('executionReportStatus')}, executed "
                           f"{buy.get('lotsExecuted')}); if today's test already ran, its fixed order id was not "
                           "executed again. Nothing sold. Check `positions`")
    sell = sb.market_order(aid, iid, 1, "sell", order_id=op_id("test-order", day, tk, "sell"))
    if not _wait_position(sb, aid, tk, 0, pause=pause):
        raise TInvestError(f"sell not confirmed (status {sell.get('executionReportStatus')}): 1 {tk} may still be "
                           "open. Check `positions`, flatten with `close --yes`")
    try:
        ops = sb.operations(aid, t0 - timedelta(minutes=5), utc_now())
        ops_err = None
    except TInvestError as e:
        ops, ops_err = [], str(e)
    return {"ticker": tk, "buy": buy, "sell": sell, "balance_before": bal, "balance_after": sb.rub_balance(aid),
            "operations": ops, "operations_error": ops_err, "time": str(t0)[:16]}
