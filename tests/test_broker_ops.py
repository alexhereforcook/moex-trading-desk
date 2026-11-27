"""Sandbox operations: read-only overview, close plan, idempotent test order."""
import pandas as pd
import pytest

from strategies.broker import ops as O
from strategies.broker.tinvest import TInvestError

INS = [{"ticker": "SiZ6", "uid": "uz", "classCode": "SPBFUT", "expirationDate": "2026-12-18T00:00:00Z"},
       {"ticker": "SiH7", "uid": "uh", "classCode": "SPBFUT", "expirationDate": "2027-03-19T00:00:00Z"}]


class FakeSB:
    def __init__(self, pos=None, fail_ops=False, execute=True):
        self.pos, self.fail_ops, self.execute = dict(pos or {}), fail_ops, execute
        self.calls, self.sent, self.ids = [], [], {}

    def accounts(self):
        self.calls.append("accounts")
        return [{"id": "acc-secret", "status": "ACCOUNT_STATUS_OPEN"}]

    def futures(self):
        return INS

    def futures_positions(self, aid):
        self.calls.append("positions")
        return {k: v for k, v in self.pos.items() if v}

    def open_orders(self, aid):
        self.calls.append("orders")
        return []

    def rub_balance(self, aid):
        return 1_000_000.0

    def operations(self, aid, a, b):
        self.calls.append("operations")
        if self.fail_ops:
            raise TInvestError("operations failed")
        return [{"operationType": "OPERATION_TYPE_BUY", "payment": {"units": "-1"}, "price": {"units": "80000"},
                 "quantity": "1", "instrumentUid": "uz", "date": "2026-11-16T09:29:00Z"}]

    def market_order(self, aid, uid, qty, direction, order_id=None):
        self.calls.append("ORDER")
        if order_id in self.ids:                                   # broker idempotency: same id, no new execution
            return {**self.ids[order_id], "lotsExecuted": self.ids[order_id]["lotsExecuted"]}
        tk = next(i["ticker"] for i in INS if i["uid"] == uid)
        r = {"executionReportStatus": "EXECUTION_REPORT_STATUS_FILL", "lotsExecuted": qty if self.execute else 0,
             "executedOrderPrice": {"units": "80000"}}
        if self.execute:
            self.pos[tk] = self.pos.get(tk, 0) + (qty if direction == "buy" else -qty)
        self.sent.append((tk, qty, direction, order_id))
        self.ids[order_id] = r
        return r


def test_overview_is_read_only_and_hides_ids():
    sb = FakeSB(pos={"SiZ6": 1})
    text = "\n".join(O.overview(sb))
    assert "ORDER" not in sb.calls and sb.sent == []
    assert "acc-secret" not in text and "SiZ6" in text and "account #1" in text


def test_close_without_yes_sends_nothing():
    sb = FakeSB(pos={"SiZ6": 1})
    plan = O.close_all(sb)
    assert plan == ["account #1: SiZ6 sell 1"] and sb.sent == []
    O.close_all(sb, yes=True, day="2026-11-16")
    assert sb.sent and sb.pos["SiZ6"] == 0


def test_test_order_refuses_when_a_position_exists():
    sb = FakeSB(pos={"SiZ6": 1})
    with pytest.raises(TInvestError, match="already holds 1 SiZ6"):
        O.test_order(sb, day="2026-11-16", pause=0)
    assert sb.sent == []


def test_test_order_buys_and_sells_once_and_survives_operations_failure():
    sb = FakeSB(fail_ops=True)
    r = O.test_order(sb, day="2026-11-16", pause=0)
    assert [x[2] for x in sb.sent] == ["buy", "sell"] and sb.pos["SiZ6"] == 0
    assert r["operations_error"] and r["operations"] == []          # report still written, position flat
    # rerun the same day: fixed ids -> broker does not execute again -> buy not confirmed, nothing sold
    with pytest.raises(TInvestError, match="buy not confirmed"):
        O.test_order(sb, day="2026-11-16", pause=0)
    assert len(sb.sent) == 2 and sb.pos["SiZ6"] == 0


def test_test_order_does_not_sell_when_buy_did_not_fill():
    sb = FakeSB(execute=False)
    with pytest.raises(TInvestError, match="buy not confirmed"):
        O.test_order(sb, day="2026-11-17", pause=0)
    assert [x[2] for x in sb.sent] == ["buy"]


def test_op_ids_fixed_per_day_and_purpose():
    assert O.op_id("test-order", "2026-11-16", "SiZ6", "buy") == O.op_id("test-order", "2026-11-16", "SiZ6", "buy")
    assert O.op_id("test-order", "2026-11-16", "SiZ6", "buy") != O.op_id("test-order", "2026-11-17", "SiZ6", "buy")
