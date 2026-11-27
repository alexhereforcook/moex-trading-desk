"""I-004 futoi_extreme: FUTOI lag rule, contrarian fixed-horizon positions, look-ahead check, pooled evaluation."""
import numpy as np
import pandas as pd
import pytest

from strategies import ideas
from strategies.positioning import evaluate as E
from strategies.positioning import futoi_extreme as X
from tests.test_backtest import make_bars


def _futoi(dates, x, oi=100_000):
    """FUTOI daily frame with FIZ net / OI = x."""
    x = np.asarray(x, float)
    fiz = np.round(x * oi)
    return pd.DataFrame({"FIZ_pos": fiz, "FIZ_pos_long": oi / 2 + np.maximum(fiz, 0), "FIZ_pos_short": -np.maximum(-fiz, 0),
                         "FIZ_pos_long_num": 1000, "FIZ_pos_short_num": 500, "YUR_pos": -fiz,
                         "YUR_pos_long": oi / 2 - np.maximum(fiz, 0) + np.maximum(-fiz, 0), "YUR_pos_short": -oi / 2,
                         "YUR_pos_long_num": 50, "YUR_pos_short_num": 50},
                        index=pd.DatetimeIndex(dates, name="date"))


def test_registered_in_positioning_family():
    assert ideas.family_of(X.NAME) == "positioning"
    assert X.FutoiExtreme().params == {"window": 252, "z": 2.0, "hold": 20, "lag_days": 14}


def test_fiz_share_drops_weekends():
    d = pd.date_range("2024-01-01", periods=14, freq="D")
    f = _futoi(d, np.linspace(0, 0.3, 14))
    s = X.fiz_share(f)
    assert len(s) == 10 and (s.index.dayofweek < 5).all()
    assert s.iloc[0] == pytest.approx(0.0)


def test_signal_uses_futoi_only_up_to_t_minus_14_days():
    rng = np.random.default_rng(1)
    fd = pd.bdate_range("2020-01-01", "2023-12-29")
    f = _futoi(fd, rng.normal(0.2, 0.05, len(fd)))
    s = X.FutoiExtreme()
    day = pd.Timestamp("2023-06-15")
    base = s.zl([day], f).iloc[0]
    g = f.copy()
    g.loc[g.index > day - pd.Timedelta(days=14), "FIZ_pos"] *= 5          # fresher than t - 14: invisible
    assert s.zl([day], g).iloc[0] == base
    h = f.copy()
    h.loc[day - pd.Timedelta(days=14), "FIZ_pos"] *= 5                      # exactly t - 14: visible
    assert s.zl([day], h).iloc[0] != base


def test_positions_contrarian_fixed_hold_fresh_crossings():
    z = np.array([0, 0.5, 2.1, 2.5, 3.0, 2.2, 0.1, -2.3, -2.4, 0, 0, 2.0, 0])
    p = X.positions(z, 2.0, 3)
    assert list(p[:6]) == [0, 0, -1, -1, -1, 0]          # entry on crossing, held 3, no re-entry while still > 2
    assert list(p[7:10]) == [1, 1, 1]                    # negative extreme -> long (against individuals)
    assert p[11] == -1
    assert X.positions(np.r_[np.nan, 2.5, 2.5], 2.0, 2).sum() == 0     # first valid value is not a crossing
    assert list(X.entries(p)) == [2, 7, 11]


def _data(seed=5, n=1300):
    rng = np.random.default_rng(seed)
    bars, fut = {}, {}
    for t, p0 in (("Si", 70_000.0), ("BR", 70.0)):
        b = make_bars(p0 * np.exp(np.cumsum(rng.normal(0, 0.01, n))), start="2019-01-01")
        bars[t] = b
        x = 0.2 + np.cumsum(rng.normal(0, 0.01, n)) * 0.5
        fut[t] = _futoi(b.date, x)
    return bars, fut


class Leaky(X.FutoiExtreme):
    """Claims the 14-day lag but reads FUTOI of the same day."""
    def zl(self, dates, futoi_daily):
        return X.lagged(X.zscore(X.fiz_share(futoi_daily), self.params["window"]), dates, 0)


def test_lookahead_check_passes_and_catches_a_lag_leak():
    bars, fut = _data()
    ok, d = E.check_lookahead(bars, fut, X.FutoiExtreme(), cuts=4)
    assert ok, d
    ok, _ = E.check_lookahead(bars, fut, Leaky(), cuts=4)
    assert not ok


def test_episodes_and_clusters():
    bars, fut = _data()
    s = X.FutoiExtreme(hold=20)
    sig = E.all_signals(s, bars, fut)
    ep = E.episodes(s, bars, sig, 20)
    assert len(ep) == sum(len(X.entries(sig[t])) for t in bars) > 0
    assert ep.cluster.is_monotonic_increasing and ep.cluster.nunique() <= len(ep)
    assert ep.z.notna().all()


def test_power_formula():
    pw = E.power(36, 4.0)
    assert pw["mde_episode_sd"] == pytest.approx(2.4865 / 6, rel=1e-3)
    assert pw["mde_sharpe"] == pytest.approx(2.4865 / 2, rel=1e-3)


def test_pins_and_end_to_end(tmp_path):
    bars, fut = _data()
    s = X.FutoiExtreme()
    h = E.data_hash(bars, fut)
    assert E.data_hash(bars, {**fut, "Si": fut["Si"] * 1.01}) != h
    pre = {"version": "x", "params": s.params, "data_sha256": h}
    assert len(E.check_pins(pre, s, h)) == 1
    o = E.evaluate(n_random=20, n_noise=10, n_boot=50, journal_path=str(tmp_path / "j.csv"), prereg=None,
                   data=(bars, fut))
    assert o["ep"]["entries"] == sum(lg["entries"] for lg in o["legs"])
    assert o["lookahead"]["pass"]
    # main + 2 legs + 4 other holds = 7 distinct trials in the family
    assert o["n_trials"] == 7
    assert [d["hold"] for d in o["diag"]] == [10, 15, 20, 25, 30]
    assert o["diag"][2]["sharpe"] == pytest.approx(o["M"]["m"]["sharpe"])
