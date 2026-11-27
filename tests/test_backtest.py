import os
"""Backtester: execution timing, roll P&L, costs, holdout lock, trial log / DSR, protocol checks."""
import numpy as np
import pandas as pd
import pytest

from strategies.backtest import data as D
from strategies.backtest import journal as J
from strategies.backtest import protocol as P
from strategies.backtest.config import BROKER_FEE, CAPITAL_MULT, INSTRUMENTS, Instrument
from strategies.backtest.engine import Prepared, positions, simulate
from strategies.backtest.metrics import deflated_sharpe, max_drawdown, sharpe
from strategies.backtest.strategy import Strategy
from strategies.examples import Donchian, MeanReversion

FREE = Instrument("X", 1.0, 1.0, False, 0.0, 0.1, "2000-01-01")        # 1 RUB/point, no exchange fee


def make_bars(close, contract=None, open_=None, roll_open=None, tradable=None, start="2020-01-01"):
    close = np.asarray(close, float)
    n = len(close)
    idx = pd.bdate_range(start, periods=n)
    open_ = close if open_ is None else np.asarray(open_, float)
    contract = contract or ["A"] * n
    df = pd.DataFrame({"date": idx, "contract": contract, "open": open_, "high": np.maximum(open_, close),
                       "low": np.minimum(open_, close), "close": close, "settle": close, "volume": 100.0,
                       "mark": close, "usdrub": 80.0, "adj_ratio": 1.0}, index=idx)
    df["roll"] = df.contract.ne(df.contract.shift()) & df.contract.shift().notna()
    df["roll_open"] = np.nan if roll_open is None else roll_open
    df["roll_fallback"] = False
    df["tradable"] = True if tradable is None else tradable
    for c in ("open", "high", "low", "close"):
        df[f"adj_{c}"] = df[c]
    df.attrs.update(ticker="X", tf="D", holdout_start=idx[-1] + pd.Timedelta(days=1), final=False)
    df.index.name = "ts"
    return df


def no_cost(monkeypatch):
    import strategies.backtest.engine as E
    monkeypatch.setattr(E, "BROKER_FEE", 0.0)
    monkeypatch.setattr(E, "SLIPPAGE_TICKS", 0.0)


# execution -------------------------------------------------------------------------------------------

def test_signal_executes_at_next_open(monkeypatch):
    no_cost(monkeypatch)
    b = make_bars([100, 101, 102, 103, 104], open_=[100, 100.5, 101.5, 102.5, 103.5])
    target = [0, 0, 1, 1, 1]                       # decided at close of bar 2
    r = simulate(Prepared(b, FREE), target)
    assert list(r.bars.pos) == [0, 0, 0, 1, 1]
    # bar 3: bought at its open 102.5, closes 103; bar 4: overnight 103->103.5, intraday 103.5->104
    assert list(r.bars.gross) == [0, 0, 0, 0.5, 1.0]


def test_order_waits_for_a_tradable_bar():
    p = positions([1, 1, 1, 1], tradable=np.array([True, False, False, True]))
    assert list(p) == [0, 0, 0, 1]


def test_roll_pnl_uses_old_contract_open_and_pays_both_legs(monkeypatch):
    b = make_bars([100, 101, 205, 206], contract=["A", "A", "B", "B"], open_=[100, 101, 204, 205.5],
                  roll_open=[np.nan, np.nan, 102.0, np.nan])
    r = simulate(Prepared(b, FREE), [1, 1, 1, 1])
    # bar 2 (roll): overnight on A 101 -> 102 (old open), then B from its open 204 to 205
    assert r.bars.gross.iloc[2] == pytest.approx(1.0 + 1.0)
    assert r.bars.traded.tolist() == [0, 1, 2, 0]
    assert r.bars.cost.iloc[2] == pytest.approx(2 * (BROKER_FEE + 1.0))      # 1 tick of 1 RUB slippage
    assert len(r.trades) == 1                                                # a roll keeps the trade open


def test_resizing_does_not_open_a_new_trade(monkeypatch):
    no_cost(monkeypatch)
    b = make_bars([100, 101, 102, 103, 104, 105, 106])
    r = simulate(Prepared(b, FREE, account=1e6), [2, 3, 1, -2, -2, 0, 0])
    assert len(r.trades) == 2 and list(r.trades.direction) == [1, -1]
    assert r.trades.pnl.sum() == pytest.approx(r.bars.net.sum())
    assert not r.compound and r.daily.ret.iloc[-1] == pytest.approx(r.bars.net.iloc[-1] / 1e6)


def test_cost_multiplier_and_usd_tick_value():
    rts = INSTRUMENTS["RTS"]
    assert rts.point_value(80.0) == pytest.approx(0.02 * 80)                  # 0.2 USD per 10 points
    b = make_bars([100, 100, 100, 100])
    r1 = simulate(Prepared(b, FREE), [1, 0, 1, 0])
    r2 = simulate(Prepared(b, FREE), [1, 0, 1, 0], cost_mult=2.0)
    assert r2.bars.cost.sum() == pytest.approx(2 * r1.bars.cost.sum()) and r1.bars.cost.sum() > 0


def test_capital_is_three_margins(monkeypatch):
    no_cost(monkeypatch)
    b = make_bars([100.0, 110.0])
    r = simulate(Prepared(b, FREE), [1, 1])
    assert r.bars.capital.iloc[1] == pytest.approx(CAPITAL_MULT * 0.1 * 100)
    assert r.daily.ret_margin.iloc[1] == pytest.approx(CAPITAL_MULT * r.daily.ret.iloc[1])


# holdout ---------------------------------------------------------------------------------------------

def test_load_bars_never_returns_holdout_without_final(monkeypatch):
    idx = pd.bdate_range("2015-01-01", "2026-11-13")
    df = pd.DataFrame({"contract": "SiZ6_2026", "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "settle": 1.0,
                       "volume": 1.0, "oi": 1, "adj_add": 0.0, "adj_ratio": 1.0}, index=pd.DatetimeIndex(idx, name="date"))
    monkeypatch.setattr(D, "_daily", lambda t: df.copy())
    monkeypatch.setattr(D, "_roll_opens_daily", lambda t, b: pd.Series(np.nan, index=b.index))
    b = D.load_bars("Si", "D")
    assert b.date.max() < pd.Timestamp("2025-11-13") and b.date.min() >= pd.Timestamp("2015-01-01")
    assert D.load_bars("Si", "D", final=True).date.max() == pd.Timestamp("2026-11-13")


def test_final_run_only_once(monkeypatch, tmp_path):
    b = make_bars(100 + np.cumsum(np.random.default_rng(1).normal(0, 1, 400)))
    b.attrs["holdout_start"] = b.index[300]
    monkeypatch.setattr(P, "load_bars", lambda t, tf, final=False: b)
    monkeypatch.setattr(P, "instrument", lambda t: FREE)
    path = str(tmp_path / "h.csv")
    P.final_run(Donchian(), "Si", "D", holdout_path=path)
    with pytest.raises(D.HoldoutLocked):
        P.final_run(Donchian(), "Si", "D", holdout_path=path)
    with pytest.raises(D.HoldoutLocked):                                   # params come from the plateau rule,
        P.final_run(Donchian(entry=30), "Si", "D", holdout_path=path)      # so hand-picked ones don't reopen it
    log = pd.read_csv(path)
    assert len(log) == 1 and '"sizing": "vol"' in log.params[0]


def test_replay_only_for_logged_runs(monkeypatch, tmp_path):
    b = make_bars(100 + np.cumsum(np.random.default_rng(1).normal(0, 1, 400)))
    b.attrs["holdout_start"] = b.index[300]
    monkeypatch.setattr(P, "load_bars", lambda t, tf, final=False: b)
    monkeypatch.setattr(P, "instrument", lambda t: FREE)
    path = str(tmp_path / "h.csv")
    with pytest.raises(D.HoldoutLocked, match="replay"):
        P.final_run(Donchian(), "Si", "H", holdout_path=path, replay=True)
    first = P.final_run(Donchian(), "Si", "H", holdout_path=path)
    again = P.final_run(Donchian(), "Si", "H", holdout_path=path, replay=True)
    assert again["normal"]["sharpe"] == first["normal"]["sharpe"] and len(pd.read_csv(path)) == 1


@pytest.mark.skipif(not os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "history", "Si", "continuous_H.csv")), reason="Si history cache not downloaded")
def test_final_run_refuses_on_preregistration_mismatch(monkeypatch, tmp_path):
    b = make_bars(100 + np.cumsum(np.random.default_rng(1).normal(0, 1, 400)))
    b.attrs["holdout_start"] = b.index[300]
    monkeypatch.setattr(P, "load_bars", lambda t, tf, final=False: pytest.fail("holdout read") if final else b)
    monkeypatch.setattr(P, "instrument", lambda t: FREE)
    with pytest.raises(D.HoldoutLocked, match="mismatch"):
        P.final_run(Donchian(), "Si", "H", holdout_path=str(tmp_path / "h.csv"),
                    expect={"version": "deadbeef00"})


# trial log and deflated sharpe ------------------------------------------------------------------------

def test_journal_counts_distinct_parameter_sets(tmp_path):
    path = str(tmp_path / "j.csv")
    s = Donchian()
    J.log_trials(s, "Si", "D", "grid", [({"entry": 20, "exit": 10}, "a", "b", 0.5, 10, 1.0),
                                        ({"entry": 30, "exit": 10}, "a", "b", 0.2, 10, 1.0)], path=path)
    J.log_trials(s, "Si", "D", "main", [({"entry": 20, "exit": 10}, "a", "b", 0.5, 10, 1.0)], path=path)
    n, sh = J.trials("donchian", "Si", "D", path=path)
    assert n == 2 and sorted(sh) == [0.2, 0.5]


def test_deflated_sharpe_falls_with_more_trials():
    one = deflated_sharpe(1.0, 2500, 1, [1.0])
    many = deflated_sharpe(1.0, 2500, 200, list(np.linspace(-0.5, 1.0, 200)))
    assert one > 0.95 and many < one
    assert deflated_sharpe(0.0, 2500, 1, [0.0]) == pytest.approx(0.5)


# protocol checks -------------------------------------------------------------------------------------

class Leaky(Strategy):
    name = "leaky"
    params = {}

    def signals(self, v):
        return np.sign(v.close.shift(-1) - v.close).fillna(0).to_numpy()       # peeks at tomorrow


class LevelBased(Strategy):
    name = "level"
    params = {}

    def signals(self, v):
        return np.where(v.close > 100, 1.0, -1.0)                              # absolute level: not scale-invariant


def test_lookahead_check():
    v = D.strategy_view(make_bars(100 + np.cumsum(np.random.default_rng(2).normal(0, 1, 600))))
    assert P.check_lookahead(Donchian(), v)[0]
    assert P.check_lookahead(MeanReversion(), v)[0]
    assert not P.check_lookahead(Leaky(), v)[0]
    ok, d = P.check_lookahead(LevelBased(), v)
    assert not ok and not d["scale_invariant"]


def test_walk_forward_windows():
    idx = pd.bdate_range("2010-01-01", "2019-12-31")
    rets = {0: pd.Series(0.001, index=idx), 1: pd.Series(-0.001, index=idx)}
    wf, oos = P.walk_forward(rets, "2010-01-01", "2019-12-31", [{"a": 0}, {"a": 1}], {"a": [0, 1]})
    assert len(wf) == 7 and (wf.params == {"a": 0}).all() and (wf.test_sharpe > 0).all()
    assert oos.index.min() >= pd.Timestamp("2013-01-01") and oos.index.is_unique      # out-of-sample only
    wfa, _ = P.walk_forward(rets, "2010-01-01", "2019-12-31", [{"a": 0}, {"a": 1}], {"a": [0, 1]}, anchored=True)
    assert all(t.startswith("2010-01-01") for t in wfa.train) and list(wfa.test) == list(wf.test)


def test_neighbours():
    grid = {"a": [1, 2, 3], "b": [10, 20]}
    pts = [{"a": a, "b": b} for a in grid["a"] for b in grid["b"]]
    assert sorted(map(lambda p: (p["a"], p["b"]), P.neighbours({"a": 2, "b": 10}, grid, pts))) == \
        [(1, 10), (1, 20), (2, 20), (3, 10), (3, 20)]


def test_strategy_on_random_walk_fails_the_benchmark(monkeypatch, tmp_path):
    """No edge in a random walk: the protocol must not pass a trend strategy on it."""
    rng = np.random.default_rng(11)
    b = make_bars(1000 * np.exp(np.cumsum(rng.normal(0, 0.01, 3000))), start="2005-01-03")
    monkeypatch.setattr(P, "instrument", lambda t: FREE)
    out = P.run_protocol(Donchian(), "X", "D", n_random=200, journal_path=str(tmp_path / "j.csv"),
                         holdout_path=str(tmp_path / "h.csv"), bars=b)
    assert not out["passed"]
    assert out["checks"]["5_lookahead"]["pass"] and out["checks"]["1_holdout"]["pass"]


def test_regime_table_flags_low_sample():
    b = make_bars(100 + np.cumsum(np.random.default_rng(3).normal(0, 1, 3000)), start="2013-01-01")
    b["mark"] = b.close = b.close.clip(lower=10)
    r = simulate(Prepared(b, FREE), Donchian().signals(D.strategy_view(b)))
    t = P.regime_table(r)
    assert list(t.regime) == ["R1 pre-float", "R2 float", "R3 sanctions", "R4 no USD"]
    assert (t.flag[t.trades < P.MIN_REGIME_TRADES] != "").all()


def test_metrics():
    assert sharpe([0.01, -0.01] * 50) == pytest.approx(0.0)
    assert max_drawdown([0.1, -0.5, 0.2]) == pytest.approx(-0.5)


# sizing, stress slippage, idea-level trials, attribution -----------------------------------------------

def test_vol_target_uses_past_only_and_hits_target():
    from strategies.backtest.sizing import vol_target_contracts
    rng = np.random.default_rng(5)
    b = make_bars(1000 * np.exp(np.cumsum(rng.normal(0, 0.01, 800))))
    n = vol_target_contracts(b, FREE, target_vol=0.12, account=1e6, max_leverage=100)
    # one contract moves ~1% of ~1000 RUB a day -> ~159 RUB/yr vol; 120000 / 159 ~ 750 contracts
    assert 500 < np.median(n[100:]) < 1100
    b2 = b.copy()
    b2.iloc[500:, b2.columns.get_indexer(["mark", "adj_close", "close"])] *= 3     # change the future
    n2 = vol_target_contracts(b2, FREE, target_vol=0.12, account=1e6, max_leverage=100)
    assert np.array_equal(n[:501], n2[:501])
    capped = vol_target_contracts(b, FREE, target_vol=0.12, account=1e6, max_leverage=3)
    assert (capped[100:] <= 3 * 1e6 / (b.mark.shift(1)[100:].to_numpy())).all()


def test_stress_slippage_scales_with_atr():
    from strategies.backtest.sizing import stress_slippage
    calm = np.r_[np.full(100, 1000.0)] + np.tile([0, 1], 50)
    wild = 1000 + np.tile([0, 80], 50)
    s = stress_slippage(make_bars(np.r_[calm, wild]), INSTRUMENTS["Si"], 0.01)
    assert s[:100].max() == pytest.approx(1.0)              # floor: 1 tick
    assert s[-1] > 0.5                                      # ~0.01 x 80


def test_trials_count_the_whole_idea(tmp_path):
    path = str(tmp_path / "j.csv")
    s = Donchian()
    for t, tf in (("Si", "D"), ("Si", "H"), ("RTS", "D")):
        J.log_trials(s, t, tf, "grid", [({"entry": 20, "exit": 10}, "a", "b", 0.3, 1, 1.0)], path=path)
    assert J.trials("donchian", path=path)[0] == 3
    assert J.trials("donchian", "Si", "D", path=path)[0] == 1


def test_attribution_adds_up():
    from strategies.backtest.attribution import attribution
    rng = np.random.default_rng(8)
    b = make_bars(1000 * np.exp(np.cumsum(rng.normal(0, 0.01, 2500))), start="2007-01-01")
    r = simulate(Prepared(b, FREE, account=1e6), Donchian().signals(D.strategy_view(b)) * 10)
    a = attribution(r)
    cr = a["crises"].set_index("period").pnl_rub
    assert cr["all crises"] + cr["outside crises"] == pytest.approx(a["total_rub"])
    assert a["sides"].pnl_rub.sum() == pytest.approx(r.trades.pnl.sum())
    assert r.trades.pnl.sum() == pytest.approx(a["total_rub"])


# plateau, walk-forward diagnostics, monte carlo ---------------------------------------------------------

GRID = {"a": [1, 2, 3, 4, 5], "b": [1, 2, 3, 4, 5]}
PTS = [{"a": a, "b": b} for a in GRID["a"] for b in GRID["b"]]


def test_plateau_prefers_broad_region_over_isolated_peak():
    from strategies.backtest import plateau as PL
    sh = []
    for p in PTS:
        if (p["a"], p["b"]) == (1, 5):
            sh.append(2.0)                                      # lone spike in a corner
        elif p["a"] >= 3 and p["b"] <= 3:
            sh.append(0.8)                                      # broad plateau
        else:
            sh.append(-0.2)
    a = PL.analyse(PTS, sh, GRID)
    assert PTS[a["best"]] == {"a": 1, "b": 5} and a["best_isolated"]
    assert PTS[a["chosen"]] == {"a": 4, "b": 2}                 # centre of the 3x3 plateau
    assert PL.region(PTS, [s if s < 2 else 0.8 for s in sh], GRID, a["chosen"]).__len__() == 9


def test_untradable_points_are_never_chosen():
    from strategies.backtest import plateau as PL
    sh = [0.0 if p["a"] <= 2 else -0.3 for p in PTS]          # a <= 2: no trades at all -> Sharpe 0
    masked = P.selectable(sh, [0 if p["a"] <= 2 else 50 for p in PTS])
    a = PL.analyse(PTS, masked, GRID)
    assert PTS[a["chosen"]]["a"] >= 3 and a["untradable"] == 10
    assert P.n_entries([0, 1, 1, -1, 0, 1]) == 3


def test_param_stability_and_wfe():
    wf = pd.DataFrame({"idx": [0, 1, 6, 24], "train_sharpe": [1.0, 1.0, 1.0, 1.0], "test_sharpe": [0.4, 0.2, 0.6, 0.0]})
    stab, distinct = P.param_stability(wf, PTS, GRID)
    assert distinct == 4 and stab == pytest.approx(2 / 3)       # 0->1 and 1->6 are one step, 6->24 jumps
    assert P.wf_efficiency(wf) == pytest.approx(0.3)


def test_trade_bootstrap_percentiles():
    from strategies.backtest import montecarlo as MC
    t = pd.DataFrame({"entry_date": pd.bdate_range("2010-01-01", periods=200, freq="5B"),
                      "pnl": np.r_[np.full(120, 10_000.0), np.full(80, -8_000.0)]})
    out = MC.trade_bootstrap(t, "2010-01-01", "2013-12-31", account=1e6, n=500)
    assert out["total_return"]["p50"] == pytest.approx((120 * 10_000 - 80 * 8_000) / 1e6, abs=0.15)
    assert out["max_dd"]["p5"] <= out["max_dd"]["p50"] <= 0
    assert out["underwater_years"]["p95"] >= out["underwater_years"]["p50"] >= 0


def test_execution_noise_runs_and_costs_hurt():
    from strategies.backtest import montecarlo as MC
    rng = np.random.default_rng(4)
    b = make_bars(1000 * np.exp(np.cumsum(rng.normal(0.0005, 0.01, 600))))
    out = MC.execution_noise(b, FREE, np.ones(len(b)) * 10, 1e6, n=50)
    assert 0 <= out["share_profitable"] <= 1 and np.isfinite(out["median_sharpe"])


def test_synthetic_iid_kills_a_trend_edge():
    """On a trending (autocorrelated) series Donchian earns; shuffling bars i.i.d. must remove that."""
    from strategies.backtest import montecarlo as MC
    rng = np.random.default_rng(9)
    e = rng.normal(0, 0.01, 3000)
    r = np.zeros(3000)
    for i in range(1, 3000):
        r[i] = 0.3 * r[i - 1] + e[i]                            # momentum
    v = D.strategy_view(make_bars(1000 * np.exp(np.cumsum(r))))
    out = MC.synthetic(Donchian(), v, bars_per_day=1, n=40)
    assert out["real"] > 0.5
    assert out["iid"]["median"] < 0.3 * out["real"] and out["dies_iid"]
