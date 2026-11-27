"""Idea registry, family trial count, fixed holdout + reserve, trend portfolio sizing, FUTOI loader/check."""
import numpy as np
import pandas as pd
import pytest

from strategies import ideas
from strategies.backtest import data as D
from strategies.backtest import journal as J
from strategies.backtest import portfolio as PF
from strategies.backtest import portfolio_eval as PE
from strategies.backtest import protocol as P
from strategies.backtest.config import Instrument
from strategies.backtest.sizing import vol_target_contracts
from strategies.backtest.strategy import Strategy
from strategies.data import futoi as F
from strategies.examples import Donchian, MeanReversion
from tests.test_backtest import make_bars

FREE = Instrument("X", 1.0, 1.0, False, 0.0, 0.1, "2000-01-01")
FREE2 = Instrument("Y", 1.0, 1.0, False, 0.0, 0.1, "2000-01-01")


# idea registry ---------------------------------------------------------------------------------------

def test_real_registry_is_consistent():
    es = ideas.load()
    assert ideas.family_of("donchian") == "trend" == ideas.family_of("donchian_portfolio")
    assert ideas.family_of("mean_reversion") == "mean_reversion"
    futoi = [e for e in es if e["family"] == "positioning"]
    assert len(futoi) >= 2 and all(e.get("data_lag_days") == 14 for e in futoi)        # t - 14 days rule


def test_registry_parsing_and_require(tmp_path):
    p = tmp_path / "IDEAS.md"
    p.write_text('# x\n```json\n{"id": "I-1", "family": "f", "strategies": ["a", "b"], "registered": "2026-01-01", '
                 '"status": "registered"}\n```\n```json\n{"id": "I-2", "family": "f", "strategies": ["c"], '
                 '"registered": "2026-01-02", "status": "tested"}\n```\n')
    assert ideas.family_strategies("f", str(p)) == ["a", "b", "c"]
    with pytest.raises(ideas.NotRegistered):
        ideas.require("zzz", str(p))
    p.write_text('```json\n{"id": "I-1", "family": "f"}\n```\n')
    with pytest.raises(ValueError):
        ideas.load(str(p))


class Unregistered(Strategy):
    name = "not_in_ideas_md"

    def signals(self, v):
        return np.zeros(len(v))


def test_protocol_refuses_unregistered_strategy(monkeypatch, tmp_path):
    monkeypatch.setattr(P, "load_bars", lambda *a, **k: pytest.fail("bars loaded before the registry check"))
    with pytest.raises(ideas.NotRegistered):
        P.run_protocol(Unregistered(), "Si", "D", journal_path=str(tmp_path / "j.csv"))
    with pytest.raises(ideas.NotRegistered):
        P.final_run(Unregistered(), "Si", "D", holdout_path=str(tmp_path / "h.csv"))


def test_trials_count_the_whole_family(tmp_path):
    path = str(tmp_path / "j.csv")
    J.log_trials(Donchian(), "Si", "H", "grid", [({"entry": 40, "exit": 20}, "a", "b", 1.2, 1, 1.0)], path=path)
    J.log_trials(PF.portfolio_strategy(Donchian()), "PORT6", "H", "grid",
                 [({"entry": 40, "exit": 20}, "a", "b", 0.8, 1, 1.0)], path=path)        # same params, other strategy
    J.log_trials(MeanReversion(), "Si", "H", "grid", [({"window": 20}, "a", "b", -0.3, 1, 1.0)], path=path)
    assert J.trials("donchian", path=path)[0] == 2
    assert J.trials("donchian_portfolio", path=path)[0] == 2
    assert J.trials("mean_reversion", path=path)[0] == 1


def test_portfolio_version_differs_from_rule():
    assert J.version(PF.portfolio_strategy(Donchian())) != J.version(Donchian())


# fixed holdout and reserve ---------------------------------------------------------------------------

def test_holdout_is_fixed_and_reserve_never_loaded(monkeypatch):
    idx = pd.bdate_range("2015-01-01", "2027-06-30")                  # data beyond the reserve date
    df = pd.DataFrame({"contract": "SiZ6_2026", "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "settle": 1.0,
                       "volume": 1.0, "oi": 1, "adj_add": 0.0, "adj_ratio": 1.0}, index=pd.DatetimeIndex(idx, name="date"))
    monkeypatch.setattr(D, "_daily", lambda t: df.copy())
    monkeypatch.setattr(D, "_roll_opens_daily", lambda t, b: pd.Series(np.nan, index=b.index))
    assert D.holdout_start("Si") == pd.Timestamp("2025-11-13") == D.holdout_start("BR")   # does not slide
    b = D.load_bars("Si", "D")
    assert b.date.max() < pd.Timestamp("2025-11-13")
    f = D.load_bars("Si", "D", final=True)
    assert f.date.max() <= pd.Timestamp("2026-11-15")


# portfolio sizing ------------------------------------------------------------------------------------

def _two_books(n=900, seed=3):
    rng = np.random.default_rng(seed)
    a = make_bars(1000 * np.exp(np.cumsum(rng.normal(0, 0.01, n))), start="2015-01-01")
    b = make_bars(500 * np.exp(np.cumsum(rng.normal(0, 0.02, n))), start="2015-01-01")
    return a, b


def test_single_instrument_equals_vol_target_sizing():
    a, _ = _two_books()
    bk = PF.Book({"A": a}, instruments={"A": FREE})
    sig = Donchian(entry=40, exit=20).signals(D.strategy_view(a))
    got = bk.contracts({"A": sig})["A"]
    ref = sig * vol_target_contracts(a, FREE)
    assert np.array_equal(got, ref)


def _injected(sig_a, sig_b, rho, sigma=(1000.0, 1000.0), value=(1.0, 1.0), account=1e6, lev=1e9):
    a, b = _two_books(60)
    bk = PF.Book({"A": a, "B": b}, account=account, max_leverage=lev, instruments={"A": FREE, "B": FREE2})
    T = len(bk.index)
    bk.sigma = np.tile(sigma, (T, 1))
    bk.value = np.tile(value, (T, 1))
    bk.corr = np.tile(np.array([[1.0, rho], [rho, 1.0]]), (T, 1, 1))
    return bk, bk.contracts({"A": np.full(T, sig_a), "B": np.full(T, sig_b)}, fractional=True)


def test_equal_risk_and_exante_scaling():
    # uncorrelated, both long: each at target / sqrt(2)
    _, n = _injected(1, 1, 0.0)
    assert n["A"][0] == pytest.approx(120_000 / 1000 / np.sqrt(2))
    assert n["B"][0] == pytest.approx(n["A"][0])
    # unequal vols -> equal risk: contracts inversely proportional to vol
    _, n = _injected(1, -1, 0.0, sigma=(1000.0, 4000.0))
    assert n["A"][0] == pytest.approx(-4 * n["B"][0])
    # one instrument alone: its stand-alone size, never more
    _, n = _injected(1, 0, 0.5)
    assert n["A"][0] == pytest.approx(120.0) and n["B"][0] == 0
    # perfectly correlated, opposite signals: ex-ante vol 0 -> not levered beyond stand-alone sizes
    _, n = _injected(1, -1, 1.0)
    assert abs(n["A"][0]) == pytest.approx(120.0) and abs(n["B"][0]) == pytest.approx(120.0)
    # notional cap
    _, n = _injected(1, 1, 0.0, value=(10_000.0, 10_000.0), lev=1.0)
    assert (abs(n["A"][0]) + abs(n["B"][0])) * 10_000 == pytest.approx(1e6)


def test_whole_contracts_and_combined_pnl_adds_up():
    a, b = _two_books()
    bk = PF.Book({"A": a, "B": b}, instruments={"A": FREE, "B": FREE2})
    s = Donchian(entry=40, exit=20)
    n = bk.contracts(PF.signals(s, bk))
    assert all(np.array_equal(x, np.round(x)) for x in n.values())
    port, per = bk.simulate(n)
    assert port.daily.net.sum() == pytest.approx(sum(r.daily.net.sum() for r in per.values()))
    fast, _ = bk.daily_returns(n)
    assert np.allclose(fast.reindex(port.daily.index).to_numpy(), port.daily.ret.to_numpy())


def test_portfolio_has_no_lookahead():
    a, b = _two_books()
    import strategies.backtest.portfolio_eval as pe
    orig = pe.Book
    pe.Book = lambda bars: orig(bars, instruments={"A": FREE, "B": FREE2})
    try:
        ok, d = PE.check_lookahead({"A": a, "B": b}, Donchian(entry=40, exit=20), cuts=4)
    finally:
        pe.Book = orig
    assert ok, d


class Peek(Strategy):
    name = "peek"

    def signals(self, v):
        return np.sign(v.close.shift(-1) - v.close).fillna(0).to_numpy()


def test_portfolio_lookahead_check_catches_a_leak():
    a, b = _two_books()
    import strategies.backtest.portfolio_eval as pe
    orig = pe.Book
    pe.Book = lambda bars: orig(bars, instruments={"A": FREE, "B": FREE2})
    try:
        ok, _ = PE.check_lookahead({"A": a, "B": b}, Peek(), cuts=4)
    finally:
        pe.Book = orig
    assert not ok


# FUTOI -----------------------------------------------------------------------------------------------

def _snapshots(dates, per_day=300):
    rows = []
    for d in dates:
        for i in range(per_day // 2):
            t = f"{10 + i // 12:02d}:{(i % 12) * 5:02d}:00"
            for g, sgn in (("FIZ", 1), ("YUR", -1)):
                pos = sgn * (1000 + i)
                rows.append([1, i, str(d.date()), t, "Si", g, pos, 5000 + max(pos, 0), -5000 + min(pos, 0),
                             100, 90, f"{d.date()} {t}", str(d.date())])
    return pd.DataFrame(rows, columns=F.COLS)


def _fake_get(df):
    """ISS-like: rows in [from, till], newest first, at most 1000."""
    def get(path, params):
        a, b = pd.Timestamp(params["from"]), pd.Timestamp(params["till"])
        td = pd.to_datetime(df.tradedate)
        part = df[(td >= a) & (td <= b)].iloc[::-1].head(F.MAX_ROWS)
        return {"futoi": {"columns": F.COLS, "data": part.values.tolist()}}
    return get


def test_fetch_range_pages_backwards_without_gaps_or_duplicates():
    dates = pd.bdate_range("2024-03-01", "2024-03-29")
    df = _snapshots(dates, per_day=420)
    got = F.fetch_range("Si", "2024-03-01", "2024-03-29", get=_fake_get(df), log=lambda *a: None)
    assert len(got) == len(df)
    assert not got.duplicated(["tradedate", "tradetime", "clgroup"]).any()
    assert got.groupby("tradedate").size().eq(420).all()


def test_free_delay_error_row_is_raised():
    with pytest.raises(F.FreeDelay):
        F._parse({"futoi": {"columns": ["ERROR_MESSAGE"], "data": [["Invalid date. Free users can't ..."]]}})


def test_build_daily_takes_last_snapshot_and_check_flags_problems():
    dates = pd.bdate_range("2024-03-01", "2024-04-30")
    raw = _snapshots(dates.delete(10), per_day=200)                      # one weekday missing
    raw["tradedate"] = pd.to_datetime(raw.tradedate)
    d = F.build_daily(raw)
    assert d.FIZ_pos.iloc[0] == 1000 + 99 and d.YUR_pos.iloc[0] == -(1000 + 99)
    d.loc[d.index[30], "FIZ_pos"] += 50_000                               # a jump + net imbalance
    out = F.check("Si", d, futures_dates=dates, expiries=[], raw=raw)
    assert out["missing_days"] == [str(dates[10].date())]
    assert out["net_imbalance_days"] == 1
    assert any(j["date"] == str(d.index[30].date()) and not j["near_expiry"] for j in out["jumps"])
    near = F.check("Si", d, futures_dates=dates, expiries=[d.index[31]], raw=raw)
    assert all(j["near_expiry"] for j in near["jumps"] if j["date"] == str(d.index[30].date()))


def test_availability_rule():
    assert F.available_until("2026-03-20") == pd.Timestamp("2026-03-06")
    assert F.free_horizon("2026-11-15") == pd.Timestamp("2026-10-31")
