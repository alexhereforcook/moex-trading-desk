"""Roll and stitching logic on synthetic contracts."""
import numpy as np
import pandas as pd
import pytest

from strategies.data import continuous as C
from strategies.data.contracts import contract_year
from strategies.data.quality import classify_gaps


def make_contract(dates, start_price, step=1.0, oi=None, volume=100):
    dates = pd.DatetimeIndex(dates)
    close = start_price + step * np.arange(len(dates))
    df = pd.DataFrame({"open": close, "high": close + 0.5, "low": close - 0.5, "close": close,
                       "settle": close, "volume": volume,
                       "oi": oi if oi is not None else 1000}, index=dates)
    df.index.name = "date"
    return df


@pytest.fixture
def two_contracts():
    """A expires 2024-03-21, B expires 2024-06-20. B trades 10 points above A (contango)."""
    days_a = pd.bdate_range("2024-01-02", "2024-03-21")
    days_b = pd.bdate_range("2024-02-01", "2024-06-20")
    a = make_contract(days_a, 100.0)
    overlap = days_b <= days_a[-1]
    px = a.close.reindex(days_b).to_numpy() + 10
    px[~overlap] = px[overlap][-1] + np.arange(1, (~overlap).sum() + 1)
    b = make_contract(days_b, 0.0)
    b["open"] = b["close"] = b["settle"] = px
    b["high"], b["low"] = px + 0.5, px - 0.5
    # OI: B overtakes A seven trading days before A's expiry
    cross = days_a[-8]
    a["oi"] = np.where(a.index >= cross, 100, 1000)
    b["oi"] = 500
    contracts = {"SiH4_2024": a, "SiM4_2024": b}
    expiries = {"SiH4_2024": days_a[-1], "SiM4_2024": days_b[-1]}
    return contracts, expiries


def test_roll_date_is_n_trading_days_before_expiry(two_contracts):
    contracts, expiries = two_contracts
    s = C.roll_schedule(contracts, expiries, n=5)
    assert len(s) == 1
    cal = C.calendar(contracts)
    assert s.roll_date[0] == cal[cal.get_loc(expiries["SiH4_2024"]) - 5]
    assert s.gap_ref_date[0] == cal[cal.get_loc(s.roll_date[0]) - 1]
    assert s.gap_add[0] == pytest.approx(10.0)


def test_oi_crossover_reported(two_contracts):
    contracts, expiries = two_contracts
    s = C.roll_schedule(contracts, expiries, n=5)
    assert s.oi_days_before[0] == 7
    assert s.roll_minus_oi_days[0] == -2


def test_additive_adjustment_keeps_point_changes(two_contracts):
    contracts, expiries = two_contracts
    s = C.roll_schedule(contracts, expiries, n=5)
    cont, _ = C.stitch_daily(contracts, expiries, s)
    roll = s.roll_date[0]
    i = cont.index.get_loc(roll)
    # change across the roll equals the change inside the new contract
    expected = contracts["SiM4_2024"].close[roll] - contracts["SiM4_2024"].close[cont.index[i - 1]]
    assert cont.close_add.iloc[i] - cont.close_add.iloc[i - 1] == pytest.approx(expected)
    # latest contract is unadjusted, old one shifted by the gap
    assert (cont[cont.contract == "SiM4_2024"].adj_add == 0).all()
    assert np.allclose(cont[cont.contract == "SiH4_2024"].adj_add, 10.0)
    # every bar before the roll is the front, from the roll on it is the next
    assert (cont.loc[:roll - pd.Timedelta(days=1)].contract == "SiH4_2024").all()
    assert (cont.loc[roll:].contract == "SiM4_2024").all()


def test_ratio_adjustment_keeps_returns(two_contracts):
    contracts, expiries = two_contracts
    s = C.roll_schedule(contracts, expiries, n=5)
    cont, _ = C.stitch_daily(contracts, expiries, s)
    i = cont.index.get_loc(s.roll_date[0])
    nxt = contracts["SiM4_2024"].close
    expected = nxt.iloc[nxt.index.get_loc(cont.index[i])] / nxt[cont.index[i - 1]]
    assert cont.close_ratio.iloc[i] / cont.close_ratio.iloc[i - 1] == pytest.approx(expected)
    # inside a segment returns are untouched
    a = cont[cont.contract == "SiH4_2024"]
    assert np.allclose(a.close_ratio.pct_change().dropna(), a.close.pct_change().dropna())


def test_schedule_ignores_future_bars(two_contracts):
    """The roll date and gap must not change if data after the roll is corrupted."""
    contracts, expiries = two_contracts
    s1 = C.roll_schedule(contracts, expiries, n=5)
    roll = s1.roll_date[0]
    bad = {k: v.copy() for k, v in contracts.items()}
    for df in bad.values():
        df.loc[df.index >= roll, ["close", "settle"]] *= 3
    s2 = C.roll_schedule(bad, expiries, n=5)
    cols = ["roll_date", "gap_ref_date", "gap_add", "gap_ratio"]
    pd.testing.assert_frame_equal(s1[cols], s2[cols])


def test_gap_falls_back_to_settlement_when_next_did_not_trade(two_contracts):
    contracts, expiries = two_contracts
    s = C.roll_schedule(contracts, expiries, n=5)
    ref = s.gap_ref_date[0]
    contracts["SiM4_2024"].loc[ref, ["close", "volume"]] = [np.nan, 0]
    s2 = C.roll_schedule(contracts, expiries, n=5)
    assert s2.gap_ref_date[0] == ref and s2.gap_source[0] == "mixed"
    assert s2.gap_add[0] == pytest.approx(10.0)


def test_three_contracts_cumulative_adjustment():
    d1, d2, d3 = (pd.bdate_range("2024-01-01", "2024-03-21"), pd.bdate_range("2024-01-01", "2024-06-20"),
                  pd.bdate_range("2024-01-01", "2024-09-19"))
    contracts = {"a": make_contract(d1, 100, 0), "b": make_contract(d2, 105, 0), "c": make_contract(d3, 112, 0)}
    expiries = {"a": d1[-1], "b": d2[-1], "c": d3[-1]}
    s = C.roll_schedule(contracts, expiries, n=3)
    cont, _ = C.stitch_daily(contracts, expiries, s)
    assert list(s.gap_add) == [5, 7]
    assert set(cont[cont.contract == "a"].adj_add) == {12}
    assert set(cont[cont.contract == "b"].adj_add) == {7}
    assert cont.close_add.nunique() == 1          # flat prices -> perfectly flat adjusted series
    assert cont[cont.contract == "a"].adj_ratio.iloc[0] == pytest.approx(105 / 100 * 112 / 105)


def test_calibrate_n_uses_only_pre_holdout_pairs():
    x = pd.DataFrame({"front_expiry": pd.to_datetime(["2023-03-16", "2023-06-15", "2023-09-21", "2024-09-19"]),
                      "oi_days_before": [6, 8, 7, 1]})
    n, used = C.calibrate_n(x, holdout_start=pd.Timestamp("2024-01-01"))
    assert (n, used) == (7, 3)
    assert C.calibrate_n(x.iloc[3:], pd.Timestamp("2024-01-01")) == (C.DEFAULT_N, 0)


def test_weekend_bars_kept_separately():
    days = pd.date_range("2025-03-03", "2025-03-21")       # includes Saturdays and Sundays
    contracts = {"a": make_contract(days, 100)}
    s = C.roll_schedule(contracts, {"a": days[-1]}, n=3)
    cont, wk = C.stitch_daily(contracts, {"a": days[-1]}, s)
    assert (cont.index.dayofweek < 5).all() and len(cont) == 15
    assert (wk.index.dayofweek >= 5).all() and len(wk) == 4


def test_weekend_excluded_from_roll_calendar():
    days_a = pd.date_range("2025-03-01", "2025-03-20")      # with weekends
    days_b = pd.date_range("2025-03-01", "2025-06-19")
    contracts = {"a": make_contract(days_a, 100), "b": make_contract(days_b, 110)}
    expiries = {"a": days_a[-1], "b": days_b[-1]}
    s = C.roll_schedule(contracts, expiries, n=5)
    assert s.roll_date[0] == pd.Timestamp("2025-03-13")       # 5 weekdays before Thu 20 Mar
    assert s.gap_ref_date[0] == pd.Timestamp("2025-03-12")


def test_evening_session_belongs_to_next_trading_date():
    dates = pd.to_datetime(["2024-03-15", "2024-03-18"])        # Fri, Mon
    begin = pd.to_datetime(["2024-03-15 10:00", "2024-03-15 19:00", "2024-03-15 23:00", "2024-03-18 09:00"])
    td = C.trading_dates(begin, dates)
    assert list(td) == list(pd.to_datetime(["2024-03-15", "2024-03-18", "2024-03-18", "2024-03-18"]))


def test_hourly_uses_daily_roll(two_contracts):
    contracts, expiries = two_contracts
    s = C.roll_schedule(contracts, expiries, n=5)
    cont, wk = C.stitch_daily(contracts, expiries, s)
    roll = s.roll_date[0]
    hourly = {}
    for cid, df in contracts.items():
        days = df.index[(df.index >= roll - pd.Timedelta(days=7)) & (df.index <= roll + pd.Timedelta(days=7))]
        begin = [d + pd.Timedelta(hours=h) for d in days for h in (10, 15)]
        hourly[cid] = pd.DataFrame({"begin": begin, "open": 1.0, "high": 1.0, "low": 1.0,
                                    "close": [df.close[pd.Timestamp(b.date())] for b in begin], "volume": 1})
    h, hw = C.stitch_hourly(hourly, cont, wk)
    assert h.begin.is_unique
    assert (h[h.trading_date < roll].contract == "SiH4_2024").all()
    assert (h[h.trading_date >= roll].contract == "SiM4_2024").all()
    assert np.allclose(h.adj_add, cont.adj_add.reindex(h.trading_date).to_numpy())
    assert hw.empty


def test_contract_year_splits_decades():
    dates = pd.to_datetime(["2013-06-03", "2014-03-10", "2023-05-02", "2024-03-14"])
    assert list(contract_year(dates, 3, 4)) == [2014, 2014, 2024, 2024]
    # a row after the 2019 contract expired cannot be SiH9 of 2019
    assert list(contract_year(pd.to_datetime(["2019-12-02", "2018-12-03"]), 3, 9)) == [2029, 2019]


def test_classify_gaps():
    dates = pd.bdate_range("2024-01-08", "2024-01-19")
    mine = dates.drop([dates[2], dates[5]])
    others = dates.drop([dates[5]])
    g = classify_gaps(mine, others)
    assert list(g.kind) == ["gap", "closure"]


def test_no_roll_before_live_front_reaches_roll_date():
    """Front expires in the future: the series must stay on it until N days before its expiry."""
    days = pd.bdate_range("2024-01-02", "2024-03-01")
    contracts = {"a": make_contract(days, 100), "b": make_contract(days, 110)}
    s = C.roll_schedule(contracts, {"a": pd.Timestamp("2024-03-21"), "b": pd.Timestamp("2024-06-20")}, n=5)
    assert s.empty
    s = C.roll_schedule(contracts, {"a": pd.Timestamp("2024-03-05"), "b": pd.Timestamp("2024-06-20")}, n=5)
    assert s.roll_date[0] == pd.Timestamp("2024-02-27")      # 2 trading days ahead, 5 back from Mar 5
