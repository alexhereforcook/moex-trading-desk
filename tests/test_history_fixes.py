"""Regression tests for the history pipeline bugs found on real ISS data (Nov 2026):
roll rule, far contracts in the chain, zero prices, reused codes, options probe crash, concat warnings."""
import json
import warnings

import numpy as np
import pandas as pd
import pytest

from strategies.data import continuous as C
from strategies.data import history as H
from strategies.data import options_probe as O
from strategies.data.contracts import SPECS, assign_years, nominal_expiry
from strategies.data.frames import concat
from strategies.data.quality import held_before_expiry, longest_run

SI, BR = SPECS["Si"], SPECS["BR"]


def frame(dates, price=100.0, oi=1000, volume=100):
    dates = pd.DatetimeIndex(dates)
    df = pd.DataFrame({"open": price, "high": price, "low": price, "close": price, "settle": price,
                       "volume": volume, "oi": oi}, index=dates)
    df.index.name = "date"
    return df


# 1. roll rule -------------------------------------------------------------------------------------------

def test_crossover_ignores_early_crossing_of_near_zero_oi():
    """Months before expiry both OIs are ~0 and cross at random; the roll lead must come from the
    last sustained crossover near expiry, not the first one."""
    days = pd.bdate_range("2024-01-02", "2024-03-21")
    front, nxt = frame(days), frame(days)
    front["oi"], nxt["oi"] = 1000, 10
    front.loc[days[:5], "oi"], nxt.loc[days[:5], "oi"] = 0, 3      # early noise: next "ahead" in January
    front.loc[days[-3:], "oi"] = 5                                   # real crossover 2 days before expiry
    cal = C.calendar({"a": front, "b": nxt})
    date, lead, src = C.oi_crossover(front, nxt, cal, days[-1])
    assert (date, lead, src) == (days[-3], 2, "oi")


def test_crossover_must_hold_until_expiry():
    days = pd.bdate_range("2024-01-02", "2024-03-21")
    front, nxt = frame(days, oi=1000), frame(days, oi=10)
    front.loc[days[-10:-7], "oi"] = 1                                # brief dip, front back on top
    nxt["volume"] = 1                                                # volume never crosses either
    cal = C.calendar({"a": front, "b": nxt})
    assert np.isnan(C.oi_crossover(front, nxt, cal, days[-1])[1])


def test_crossover_falls_back_to_volume():
    days = pd.bdate_range("2024-01-02", "2024-03-21")
    front, nxt = frame(days, oi=np.nan, volume=100), frame(days, oi=np.nan, volume=10)
    nxt.loc[days[-4:], "volume"] = 1000
    cal = C.calendar({"a": front, "b": nxt})
    _, lead, src = C.oi_crossover(front, nxt, cal, days[-1])
    assert src == "volume" and lead == 3                             # 3-day sums cross on the first big day


def test_calibrated_n_is_capped():
    x = pd.DataFrame({"front_expiry": pd.to_datetime(["2023-03-16", "2023-06-15", "2023-09-21"]),
                      "oi_days_before": [300, 305, 310]})
    assert C.calibrate_n(x, pd.Timestamp("2024-01-01"))[0] == C.MAX_N


# 2. chain: never hold a far contract ---------------------------------------------------------------------

def table(rows):
    t = pd.DataFrame(rows, columns=["contract", "expiry", "status"])
    t["expiry"] = pd.to_datetime(t.expiry)
    return t.set_index("contract")


def test_chain_starts_after_truncated_contract():
    t = table([("SiH8_2018", "2018-03-15", "truncated"), ("SiM8_2018", "2018-06-21", "truncated"),
               ("SiU8_2018", "2018-09-20", "truncated"), ("SiZ8_2018", "2018-12-20", "truncated"),
               ("SiH9_2019", "2019-03-21", "complete"), ("SiM9_2019", "2019-06-20", "complete")])
    ids, start_after, breaks = C.chain(t, SI)
    assert ids == ["SiH9_2019", "SiM9_2019"]
    assert start_after == pd.Timestamp("2018-12-20")
    assert breaks[-1] == ("SiZ8_2018", "truncated")


def test_chain_breaks_on_missing_contract():
    t = table([("SiH9_2019", "2019-03-21", "complete"), ("SiU9_2019", "2019-09-19", "complete"),
               ("SiZ9_2019", "2019-12-19", "complete")])                  # SiM9 missing
    ids, start_after, _ = C.chain(t, SI)
    assert ids == ["SiU9_2019", "SiZ9_2019"]
    assert start_after == nominal_expiry(SI.expiry_rule, 2019, 6)


def test_first_contract_is_held_only_after_previous_expiry():
    """MIX/GOLD: no break, but ISS has the first contract's rows from when it was a year out.
    The series must start when it became front, not at its first row."""
    days_h = pd.bdate_range("2018-03-01", "2019-03-21")
    days_m = pd.bdate_range("2018-06-01", "2019-06-20")
    contracts = {"SiH9_2019": frame(days_h), "SiM9_2019": frame(days_m, 110)}
    exp = {"SiH9_2019": days_h[-1], "SiM9_2019": days_m[-1]}
    t = table([(c, e, "complete") for c, e in exp.items()])
    ids, start_after, breaks = C.chain(t, SI)
    assert not breaks and start_after == nominal_expiry(SI.expiry_rule, 2018, 12)
    start = C.chain_start(contracts, start_after, n=2)
    s = C.roll_schedule(contracts, exp, 2)
    cont, _ = C.stitch_daily(contracts, exp, s, start)
    assert cont.index[0] == pd.Timestamp("2018-12-18")                 # 2 trading days before 2018-12-20
    assert held_before_expiry(cont, s).max() < 100


def test_expiry_is_last_traded_day_not_settlement_row():
    days = pd.bdate_range("2018-03-01", "2019-03-22")
    df = frame(days)
    df.loc[days[-1], ["open", "high", "low", "close", "volume"]] = [np.nan, np.nan, np.nan, np.nan, 0]
    live = frame(pd.bdate_range("2025-01-01", "2026-11-13"))
    t = H.contract_table({"RIH9_2019": df, "RIZ6_2026": live}, SPECS["RTS"])
    assert t.expiry["RIH9_2019"] == pd.Timestamp("2019-03-21")


def test_contract_table_marks_truncated_and_uses_nominal_expiry():
    daily = {"SiH8_2018": frame(pd.bdate_range("2016-06-20", "2017-12-29")),     # ISS cut it in 2018
             "SiH9_2019": frame(pd.bdate_range("2017-03-10", "2019-03-21")),
             "SiZ6_2026": frame(pd.bdate_range("2024-12-13", "2026-11-13"))}
    t = H.contract_table(daily, SI, listed={"SiZ6_2026": pd.Timestamp("2026-12-17")})
    assert t.status.to_dict() == {"SiH8_2018": "truncated", "SiH9_2019": "complete", "SiZ6_2026": "live"}
    assert t.expiry["SiH8_2018"] == pd.Timestamp("2018-03-15")            # nominal, not 2017-12-29
    assert t.expiry["SiH9_2019"] == pd.Timestamp("2019-03-21")
    assert t.expiry["SiZ6_2026"] == pd.Timestamp("2026-12-17")


# 3. zero prices ----------------------------------------------------------------------------------------

def test_zero_prices_become_nan(tmp_path):
    raw = pd.DataFrame({"TRADEDATE": ["2026-10-19", "2026-10-20"], "OPEN": [92000, 0], "HIGH": [92100, 0],
                        "LOW": [91900, 0], "CLOSE": [92050, 0], "SETTLEPRICE": [92050, 92010],
                        "VOLUME": [10, 0], "OPENPOSITION": [100, 100]})
    df = H._clean_daily(raw)
    assert df.close.isna().tolist() == [False, True] and df.settle.notna().all()
    assert df.volume.tolist() == [10, 0]                              # zero volume is a real value
    # caches written before the fix still hold zeros
    path = tmp_path / "SiH8_D.csv"
    raw.rename(columns=H.DAILY_COLS).to_csv(path, index=False)
    assert H.read_code_cache(str(path)).close.isna().tolist() == [False, True]


def test_zero_close_does_not_enter_continuous():
    days = pd.bdate_range("2024-01-02", "2024-03-21")
    a = frame(days)
    a.loc[days[10], ["open", "high", "low", "close"]] = 0
    a = H.no_zero_prices(a)
    cont, _ = C.stitch_daily({"a": a}, {"a": days[-1]}, C.roll_schedule({"a": a}, {"a": days[-1]}, 2))
    assert (cont[["open", "high", "low", "close"]] > 0).sum().sum() == 4 * (len(days) - 1)
    assert cont.close.isna().sum() == 1


# 4. reused codes ---------------------------------------------------------------------------------------

def test_reused_code_split_by_expiry_and_life_window():
    """SiH8 history from ISS: the 2018 contract (2016-2017 rows) and the 2028 contract (2026 rows)."""
    dates = pd.to_datetime(["2016-06-20", "2017-12-29", "2018-03-15", "2018-03-28", "2026-09-11"])
    years = assign_years(dates, SI, 3, 8)
    assert years.tolist() == [2018, 2018, 2018, 2018, 2028]          # 03-28 is inside the 15-day grace
    # a row too far from any expiry belongs to no contract
    assert assign_years(pd.to_datetime(["2021-05-05"]), SI, 3, 8).isna().all()


def test_split_contracts_drops_rows_outside_life():
    rows = pd.DataFrame({"date": pd.to_datetime(["2016-06-20", "2017-12-29", "2021-05-05", "2026-09-11"]),
                         "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "settle": 1.0, "volume": 1, "oi": 1})
    out = H.split_contracts(rows, "SiH8", SI)
    assert sorted(out) == ["SiH8_2018", "SiH8_2028"]
    assert list(out["SiH8_2018"].index.year) == [2016, 2017]
    assert list(out["SiH8_2028"].index.year) == [2026]


def test_nominal_expiry_rules():
    assert nominal_expiry(SI.expiry_rule, 2026, 3) == pd.Timestamp("2026-03-19")   # third Thursday
    assert nominal_expiry(SI.expiry_rule, 2024, 12) == pd.Timestamp("2024-12-19")
    assert nominal_expiry(BR.expiry_rule, 2025, 6) == pd.Timestamp("2025-06-02")   # first business day


def test_hourly_cache_is_cut_to_contract_life(tmp_path, monkeypatch):
    """Candles are fetched by code: the cache must not leak another decade's candles, and an expired
    contract is not downloaded again when the cached request already covers the window."""
    raw = tmp_path
    begin = pd.to_datetime(["2016-07-01 10:00", "2018-03-01 10:00", "2026-09-11 10:00"])
    pd.DataFrame({"begin": begin, "open": [1, 1, 1], "high": 1, "low": 1, "close": [1, 0, 1], "volume": 1}) \
        .to_csv(raw / "SiH8_2018_H.csv", index=False)
    (raw / "SiH8_2018_H.json").write_text(json.dumps({"from": "2016-06-01", "till": "2018-03-15"}))
    monkeypatch.setattr(H.iss, "paged", lambda *a, **k: pytest.fail("should use the cache"))
    h = H.fetch_hourly("SiH8_2018", pd.Timestamp("2016-06-10"), pd.Timestamp("2018-03-15"), str(raw),
                       today=pd.Timestamp("2026-11-14"), log=lambda *a: None)
    assert list(h.begin.dt.year) == [2016, 2018]
    assert h.close.isna().tolist() == [False, True]


# 5. options probe --------------------------------------------------------------------------------------

def test_parse_survives_filtered_index():
    """In memory the probe parses a filtered frame whose index has gaps; parts must stay aligned."""
    df = pd.DataFrame({"SECID": ["RI100000BB8", "Si72500BC4", "RI120000BN8D"], "SETTLEPRICE": [1, 2, 3]},
                      index=[7, 19, 42])
    p = O.parse(df, pd.Timestamp("2016-07-15"))
    assert p.month.notna().all() and len(p) == 3
    assert p.is_call.tolist() == [True, True, False]
    assert p.series.tolist() == ["RI2018-02", "Si2024-03", "RI2018-02wD"]


def test_parse_renamed_option_secids():
    df = pd.DataFrame({"SECID": ["Si65000BI5_2015", "RI100000BC6_2016", "Si65000BU5"], "SETTLEPRICE": [1, 2, 3]})
    p = O.parse(df, pd.Timestamp("2015-07-15"))
    assert p.series.tolist() == ["Si2015-09", "RI2016-03", "Si2015-09"]
    assert p.is_call.tolist() == [True, True, False]


def test_option_suffix_is_not_the_contract_year():
    df = pd.DataFrame({"SECID": ["RI140000BF0_2000"], "SETTLEPRICE": [1]})
    assert O.parse(df, pd.Timestamp("2009-07-15")).series.tolist() == ["RI2010-06"]


def test_parse_drops_unknown_codes():
    df = pd.DataFrame({"SECID": ["RI100000BB8", "RTS-3.16M170316CA120000"], "SETTLEPRICE": [1, 2]})
    p = O.parse(df, pd.Timestamp("2016-01-15"))
    assert p.SECID.tolist() == ["RI100000BB8"]


def test_parse_old_option_codes_without_settlement_letter():
    df = pd.DataFrame({"SECID": ["Si22300I8_2008", "RI150000T8_2008", "Si100000BC5"], "SETTLEPRICE": [1, 2, 3]})
    p = O.parse(df, pd.Timestamp("2008-07-15"))
    assert p.strike.tolist() == [22300.0, 150000.0, 100000.0]
    assert p.series.tolist() == ["Si2008-09", "RI2008-08", "Si2015-03"]
    assert p.is_call.tolist() == [True, False, True]


def test_option_pages_searched_case_insensitively(monkeypatch):
    """ISS order: ... RN.., SG.., Si.., SN.. (case-insensitive). Every page is sorted under plain
    ordering too; the search must still find the Si block."""
    ids = ["RI1BC5", "RI2BC5", "RN1BC5", "SG1CG4", "Si100000BC5", "Si90000BC5", "SN1BC5", "SN2BC5"]
    pages = [pd.DataFrame({"SECID": ids[i:i + 2]}) for i in range(0, len(ids), 2)]
    day = O.Day.__new__(O.Day)
    day.pages, day.n, day.date = dict(enumerate(pages)), len(pages), "2024-07-15"
    rows = day.rows_for(("Si", "RI"))
    assert sorted(rows.SECID) == ["RI1BC5", "RI2BC5", "Si100000BC5", "Si90000BC5"]


def test_secid_shape():
    assert O.secid_shape("RI120000BC6") == "RI999999BC9"


# 6. concat warnings ------------------------------------------------------------------------------------

def test_concat_skips_empty_frames_without_warning():
    a = pd.DataFrame({"x": [1.0]})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        out = concat([pd.DataFrame(columns=["x"]), None, a, pd.DataFrame()])
    assert out.x.tolist() == [1.0]
    assert list(concat([None], columns=["x"]).columns) == ["x"]
    # a column that is all-NA in one frame (ISS pages do this) must not warn either
    b = pd.DataFrame({"x": [2.0], "y": [None]})
    c = pd.DataFrame({"x": [3.0], "y": ["v"]})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        out = concat([b, c], ignore_index=True)
    assert list(out.columns) == ["x", "y"] and out.y.tolist()[1] == "v" and pd.isna(out.y[0])


def test_longest_run():
    assert longest_run([False, True, True, False, True]) == 2


# roll floor and structural breaks ------------------------------------------------------------------------

def test_min_n_floor():
    assert C.effective_n(1) == 1 and C.effective_n(1, 3) == 3 and C.effective_n(5, 3) == 5
    assert C.LIVE_MIN_N == 3


def test_min_n_moves_roll_earlier():
    days_a, days_b = pd.bdate_range("2024-01-02", "2024-03-21"), pd.bdate_range("2024-01-02", "2024-06-20")
    contracts = {"a": frame(days_a), "b": frame(days_b, 110)}
    exp = {"a": days_a[-1], "b": days_b[-1]}
    r1 = C.roll_schedule(contracts, exp, C.effective_n(1)).roll_date[0]
    r3 = C.roll_schedule(contracts, exp, C.effective_n(1, 3)).roll_date[0]
    assert (r1, r3) == (days_a[-2], days_a[-4])


def test_regime_stats_cover_both_breaks():
    from strategies.data.regimes import regime_stats
    days = pd.bdate_range("2021-01-01", "2025-12-31")
    rng = np.random.default_rng(0)
    cont = pd.DataFrame({"close_ratio": 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(days))))}, index=days)
    rows = {r["break"]: r for r in regime_stats(cont, "Si")}
    assert set(rows) == {"2022-02", "2024-06-12"}
    assert rows["2024-06-12"]["regime_change"] and rows["2024-06-12"]["vol_year_after"] > 0
    assert not {r["break"]: r for r in regime_stats(cont, "BR")}["2024-06-12"]["regime_change"]


# renamed expired contracts (<CODE>_<YEAR> on ISS) ----------------------------------------------------

def _rows(dates, price):
    return pd.DataFrame({"date": pd.to_datetime(dates), "open": price, "high": price, "low": price,
                         "close": price, "settle": price, "volume": 10, "oi": 5})


def test_fetch_daily_merges_plain_and_renamed_sources(tmp_path, monkeypatch):
    """SiH8 (plain) holds the 2018 contract's 2017 rows and the 2028 contract; SiH8_2018 holds its 2018
    rows; SiH6_2016 is a contract that only exists under the renamed SECID."""
    monkeypatch.setattr(H, "HISTORY", str(tmp_path))
    raw = tmp_path / "Si" / "raw"
    raw.mkdir(parents=True)
    _rows(["2017-12-28", "2017-12-29", "2026-10-01"], 60000).to_csv(raw / "SiH8_D.csv", index=False)
    _rows(["2017-12-29", "2018-01-03", "2018-03-15"], 57000).to_csv(raw / "SiH8_2018_D.csv", index=False)
    _rows(["2016-01-11", "2016-03-15"], 75000).to_csv(raw / "SiH6_2016_D.csv", index=False)
    pd.DataFrame(columns=list(H.DAILY_COLS.values())).to_csv(raw / "SiH8_2008_D.csv", index=False)
    d = H.fetch_daily(SI, offline=True, today=pd.Timestamp("2026-11-14"), log=lambda *a: None)
    assert set(d) == {"SiH8_2018", "SiH8_2028", "SiH6_2016"}
    h8 = d["SiH8_2018"]
    assert list(h8.index.strftime("%Y-%m-%d")) == ["2017-12-28", "2017-12-29", "2018-01-03", "2018-03-15"]
    assert h8.close["2017-12-29"] == 57000                      # renamed source wins on overlap
    assert H.candle_secids("SiH8_2018", str(raw)) == ["SiH8_2018", "SiH8"]
    assert H.candle_secids("SiH8_2028", str(raw)) == ["SiH8"]


def test_renamed_years_only_expired():
    years = H.renamed_years("SiH6", SI, today=pd.Timestamp("2026-11-14"))
    assert years == [1996, 2006, 2016, 2026]
    assert H.renamed_years("SiZ6", SI, today=pd.Timestamp("2026-11-14")) == [1996, 2006, 2016]


def test_renamed_suffix_follows_trade_decade(tmp_path, monkeypatch):
    """ISS keeps the 2009 rows of the 2010 contract SiH0 under SiH0_2000 and its 2010 rows under
    SiH0_2010: both must end up in SiH0_2010 (assignment by life window, not by name)."""
    monkeypatch.setattr(H, "HISTORY", str(tmp_path))
    raw = tmp_path / "Si" / "raw"
    raw.mkdir(parents=True)
    _rows(["2009-12-14", "2009-12-15"], 30600).to_csv(raw / "SiH0_2000_D.csv", index=False)
    _rows(["2010-01-11", "2010-03-15"], 30000).to_csv(raw / "SiH0_2010_D.csv", index=False)
    d = H.fetch_daily(SI, offline=True, today=pd.Timestamp("2026-11-14"), log=lambda *a: None)
    assert list(d) == ["SiH0_2010"]
    assert list(d["SiH0_2010"].index.strftime("%Y-%m-%d")) == ["2009-12-14", "2009-12-15", "2010-01-11",
                                                               "2010-03-15"]
    assert H.candle_secids("SiH0_2010", str(raw)) == ["SiH0_2010", "SiH0_2000", "SiH0"]
