"""Dashboard market panels: no network, no fake numbers (missing data -> explicit no data)."""
import json

import numpy as np
import pandas as pd
import pytest

from app import market_api as M


def daily_candles(closes, start="2026-10-01"):
    d = pd.bdate_range(start, periods=len(closes))
    return pd.DataFrame({"begin": d, "end": d + pd.Timedelta(hours=23), "close": closes})


def test_weekday_closes_and_horizon_returns():
    c = daily_candles(list(range(100, 130)))
    sat = pd.DataFrame({"begin": [pd.Timestamp("2026-10-03")], "end": [pd.Timestamp("2026-10-03 19:00")], "close": [999]})
    closes = M._weekday_daily(pd.concat([c, sat]).sort_values("begin"))
    assert 999 not in closes.values and len(closes) == 30                     # weekend session dropped
    assert M._ret_since(closes, 1) == pytest.approx(129 / 128 - 1)
    last = closes.index[-1]
    base = closes[closes.index <= last - pd.Timedelta(days=7)].iloc[-1]
    assert M._ret_since(closes, 7) == pytest.approx(129 / base - 1)
    assert M._ret_since(closes[:3], 30) is None                              # not enough history: no number


def test_dist_uses_adjusted_series_and_si_regime(tmp_path, monkeypatch):
    rng = np.random.default_rng(1)
    days = pd.bdate_range("2023-01-02", "2025-12-31")      # 2y back = 2023-12: clipped at the Si break
    px = 80000 * np.exp(np.cumsum(rng.normal(0, 0.01, len(days))))
    (tmp_path / "Si").mkdir()
    pd.DataFrame({"date": days.strftime("%Y-%m-%d"), "close_ratio": px}).to_csv(tmp_path / "Si" / "continuous_D.csv",
                                                                               index=False)
    monkeypatch.setattr(M, "HISTORY", str(tmp_path))
    monkeypatch.setattr(M, "_today_move", lambda *a: (_ for _ in ()).throw(RuntimeError("ISS down")))
    d = M.dist("si", "D")
    assert d["ticker"] == "Si" and d["start"] == "2024-06-12" and "regime break" in d["note"]
    assert d["std"] == pytest.approx(1.0, rel=0.15) and d["n"] == len(d["returns"])
    assert d["today"] is None and d["today_error"] == "ISS down"             # no today number, said so
    with pytest.raises(KeyError):
        M.dist("SBER")
    with pytest.raises(FileNotFoundError):
        M.dist("RTS")


def test_heat_one_failing_asset_does_not_hide_the_rest(monkeypatch):
    M._cache.clear()

    def fake(key, interval, days):
        if key == "NG":
            raise LookupError("no traded NG futures on ISS")
        return daily_candles([100.0, 101.0, 102.0] * 10), key
    monkeypatch.setattr(M, "iss_candles", fake)
    h = M.heat()
    ng = next(r for r in h["rows"] if r["key"] == "NG")
    si = next(r for r in h["rows"] if r["key"] == "Si")
    assert "error" in ng and "1d" not in ng and si["1d"] is not None and len(h["rows"]) == 21
    M._cache.clear()
