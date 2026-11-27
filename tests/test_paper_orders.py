"""Paper limit order on a leg: fills only on a real ISS bid >= limit before expiry, at the bid, entry fees."""
import copy
import importlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

ENGINE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engines", "volatility", "paper_trade")
sys.path.insert(0, ENGINE)
track = importlib.import_module("track")
sys.path.remove(ENGINE)
MSK = timezone(timedelta(hours=3))
T0 = json.load(open(os.path.join(ENGINE, "trade.json")))
PUT = "GD3950BX6"
FEE = T0["exchange_fee_taker_rub"] + T0["broker_fee_rub"]


def setup():
    t = copy.deepcopy(T0)
    for l in t["legs"]:
        l.pop("closed", None)
    orders = [{"id": "P1", "secid": PUT, "side": "sell", "qty": 1, "limit": 312.0,
               "valid_until": "2026-11-23T18:50:00+03:00", "status": "open"}]
    return t, orders


AT = datetime(2026, 11, 23, 14, 0, tzinfo=MSK)


def test_no_fill_without_a_real_bid_or_below_limit():
    t, o = setup()
    for bid in (None, 0, 311.9):
        ev = track.process_orders(o, t, {PUT: (bid, 0)}, AT, 82.19)
        assert o[0]["status"] == "open" and "closed" not in t["legs"][1] and "open" in ev[0]


def test_fills_at_the_bid_with_entry_fees_once():
    t, o = setup()
    ev = track.process_orders(o, t, {PUT: (315.0, None)}, AT, 82.19)     # a bid alone is real buying interest
    leg = t["legs"][1]
    assert o[0]["status"] == "filled" and o[0]["fill_price"] == 315.0 and "FILLED" in ev[0]
    assert leg["closed"]["price"] == 315.0 and leg["closed"]["fee_rub"] == pytest.approx(FEE)
    track.process_orders(o, t, {PUT: (330.0, None)}, AT + timedelta(minutes=5), 82.19)
    assert leg["closed"]["price"] == 315.0                               # never filled twice


def test_expires_after_the_main_session_and_leg_stays_open():
    t, o = setup()
    ev = track.process_orders(o, t, {PUT: (320.0, 0)}, datetime(2026, 11, 23, 18, 51, tzinfo=MSK), 82.19)
    assert o[0]["status"] == "expired" and "EXPIRED" in ev[0] and "closed" not in t["legs"][1]


def test_mark_after_the_put_is_sold():
    t, o = setup()
    track.process_orders(o, t, {PUT: (315.0, None)}, AT, 82.19)
    legs = [(t["legs"][0], 17.2, 24.0, 15.3), (t["legs"][1], 0, 0, 378.9)]  # put has no quote anymore: irrelevant
    m = track.mark(t, 3654.7, 82.19, AT, legs)
    entry = m["entry_rub"]
    done = 315.0 * 82.19 - FEE
    assert m["quotes"] is True and m["closed_legs"] == ["put 3950"]
    assert m["pnl_close"] == pytest.approx(17.2 * 82.19 - FEE + done - entry)
    assert m["pnl_mid"] == pytest.approx(20.6 * 82.19 + done - entry)
    assert m["pnl_settle"] == pytest.approx(15.3 * 82.19 + done - entry)
    assert m["delta"] > 0                                                 # only the call is left: long delta
    no_call_quote = track.mark(t, 3654.7, 82.19, AT, [(t["legs"][0], 0, 0, 15.3), (t["legs"][1], 0, 0, 378.9)])
    assert no_call_quote["pnl_close"] is None and no_call_quote["pnl_settle"] == pytest.approx(15.3 * 82.19 + done - entry)


def test_unfilled_order_leaves_the_mark_unchanged():
    t, o = setup()
    legs = [(t["legs"][0], 17.2, 24.0, 15.3), (t["legs"][1], 0, 0, 378.9)]
    before = track.mark(t, 3654.7, 82.19, AT, legs)
    track.process_orders(o, t, {PUT: (0, 0)}, AT, 82.19)
    after = track.mark(t, 3654.7, 82.19, AT, legs)
    assert before["pnl_settle"] == after["pnl_settle"] and after["pnl_close"] is None


def test_ladder_step_two_waits_activates_and_cancels():
    t, o = setup()
    o.append({"id": "P2", "secid": PUT, "side": "sell", "qty": 1, "limit": 295.0,
              "valid_from": "2026-11-24T10:00:00+03:00", "valid_until": "2026-11-24T18:50:00+03:00",
              "status": "pending", "if_unfilled": "P1"})
    o[0]["id"] = "P1"
    track.process_orders(o, t, {PUT: (300.0, None)}, AT, 82.19)          # P1 limit 312: no fill; P2 waits
    assert [x["status"] for x in o] == ["open", "pending"]
    track.process_orders(o, t, {PUT: (300.0, None)}, datetime(2026, 11, 23, 18, 55, tzinfo=MSK), 82.19)
    assert [x["status"] for x in o] == ["expired", "pending"]           # P1 expired, P2 not yet valid
    track.process_orders(o, t, {PUT: (296.0, None)}, datetime(2026, 11, 24, 10, 5, tzinfo=MSK), 82.19)
    assert o[1]["status"] == "filled" and o[1]["fill_price"] == 296.0   # activated and filled at the bid
    t2, o2 = setup()
    o2[0]["id"] = "P1"
    o2.append(dict(o[1], status="pending", fill_price=None))
    track.process_orders(o2, t2, {PUT: (315.0, None)}, AT, 82.19)
    track.process_orders(o2, t2, {PUT: (315.0, None)}, datetime(2026, 11, 24, 10, 5, tzinfo=MSK), 82.19)
    assert [x["status"] for x in o2] == ["filled", "cancelled"]


def test_entry_valued_at_the_entry_point_value():
    t, _ = setup()
    legs = [(t["legs"][0], 0, 0, 15.3), (t["legs"][1], 0, 0, 378.9)]
    m = track.mark(t, 3654.7, 82.1911, AT, legs)
    assert m["entry_rub"] == pytest.approx(225.9 * 82.9803 + 2 * FEE)
    assert m["pnl_settle"] == pytest.approx(394.2 * 82.1911 - m["entry_rub"])


def test_futures_lock_buys_not_sells_and_floor():
    sys.path.insert(0, ENGINE)
    hedge = importlib.import_module("hedge")
    sys.path.remove(ENGINE)
    t, _ = setup()
    a = hedge.analyse(t, 3654.5, 3654.6, 82.1911, (17.2, 24.0), 378.9, 24 / 365)
    assert a["delta_put"] < -0.5 and a["n_futures"] == 1                 # long put = short delta -> BUY futures
    assert a["floor_pts"] == pytest.approx(3950 - 3654.6)
    entry = 225.9 * 82.9803 + 2 * FEE
    assert a["pnl_floor_rub"] == pytest.approx((3950 - 3654.6) * 82.1911 - entry - 2 * hedge.FUT_FEE_RUB)
    e = a["early_exercise"]
    assert e["realized_put_rub"] == pytest.approx((3950 - 3654.6) * 82.1911 - hedge.FUT_FEE_RUB - hedge.EXERCISE_FEE_RUB)
    assert e["pnl_call_mid_rub"] == pytest.approx(e["realized_put_rub"] + 20.6 * 82.1911 - entry)
    assert e["time_value_given_up_rub"] == pytest.approx(20.6 * 82.1911)
    assert a["sell_put_at"][305.0] == pytest.approx((305 - 295.4) * 82.1911)



def test_futures_lock_action_after_p1_expires():
    t, o = setup()
    o[0]["id"] = "P1"
    o.append({"id": "L3", "type": "futures_lock", "secid": PUT, "futures": "GDZ6", "qty": 1, "exercise": True,
              "valid_from": "2026-11-24T10:05:00+03:00", "valid_until": "2026-11-24T18:50:00+03:00",
              "status": "pending", "if_unfilled": "P1", "fut_fee_rub": 39.36, "exercise_fee_rub": 14.73})
    track.process_orders(o, t, {PUT: (0, 0), "GDZ6": (3650.0, 3650.1)}, datetime(2026, 11, 23, 18, 55, tzinfo=MSK), 82.19)
    assert [x["status"] for x in o] == ["expired", "pending"]
    track.process_orders(o, t, {PUT: (0, 0), "GDZ6": (3650.0, 3650.1)}, datetime(2026, 11, 24, 10, 6, tzinfo=MSK), 82.19)
    leg = t["legs"][1]
    assert o[1]["status"] == "filled" and o[1]["fill_price"] == 3650.1
    assert leg["closed"]["price"] == pytest.approx(299.9) and leg["closed"]["fee_rub"] == pytest.approx(39.36 + 14.73)
    m = track.mark(t, 3650.0, 82.19, datetime(2026, 11, 24, 10, 6, tzinfo=MSK),
                   [(t["legs"][0], 17.0, 23.0, 15.3), (t["legs"][1], 0, 0, 378.9)])
    assert m["pnl_mid"] == pytest.approx(20.0 * 82.19 + 299.9 * 82.19 - 54.09 - m["entry_rub"])
    t2, o2 = setup()                                                      # P1 fills -> L3 cancelled
    o2[0]["id"] = "P1"
    o2.append(dict(o[1], status="pending"))
    track.process_orders(o2, t2, {PUT: (315.0, None), "GDZ6": (3650.0, 3650.1)}, AT, 82.19)
    track.process_orders(o2, t2, {PUT: (315.0, None), "GDZ6": (3650.0, 3650.1)}, datetime(2026, 11, 24, 10, 6, tzinfo=MSK), 82.19)
    assert [x["status"] for x in o2] == ["filled", "cancelled"]
