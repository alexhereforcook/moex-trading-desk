"""One candle rule and one roll rule for backtest, live and the evening shadow replay."""
import os

import pandas as pd
import pytest

from strategies.backtest import data as D
from strategies.broker import tinvest as T
from strategies.data import sessions as S
from strategies.live import rules as R


def test_candle_rule_is_the_same_function_everywhere():
    assert D.keep_mask is S.keep_mask is R.keep_mask


def test_keep_mask_weekend_sessions_and_friday_evening():
    t = pd.DatetimeIndex(["2026-11-06 18:00", "2026-11-06 19:00", "2026-11-06 23:00",    # Fri day, Fri evening
                          "2026-11-07 09:00", "2026-11-08 18:00",                         # weekend sessions
                          "2026-11-08 19:00", "2026-11-09 10:00"])                        # Sun evening (rare), Mon
    td = S.trading_date(t)
    assert list(td[:3].strftime("%a")) == ["Fri", "Mon", "Mon"]                           # Friday evening = Monday
    assert list(S.keep_mask(t)) == [True, True, True, False, False, True, True]
    # history pipeline: a working Saturday is its own trading date and is dropped, with its Friday evening
    hist_td = pd.DatetimeIndex(["2024-12-28", "2024-12-28", "2024-12-30"])
    assert list(S.keep_mask(pd.DatetimeIndex(["2024-12-27 19:00", "2024-12-28 10:00", "2024-12-30 10:00"]), hist_td)) \
        == [False, False, True]


def test_trading_date_with_calendar():
    cal = pd.DatetimeIndex(["2026-11-06", "2026-11-09"])
    assert S.trading_date(pd.DatetimeIndex(["2026-11-06 20:00"]), cal)[0] == pd.Timestamp("2026-11-09")


@pytest.mark.skipif(not os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "history_meta", "Si", "roll_config.json")), reason="roll calibration not built (python3 -m strategies.data)")
def test_live_roll_rule_is_shared(monkeypatch):
    assert R.roll_date("2026-12-17", 3) == pd.Timestamp("2026-12-14")
    assert R.roll_date("2023-06-15", 3) == pd.Timestamp("2023-06-12")   # 12 June holiday ignored (backlog)
    assert R.live_roll_dates({"SiZ6": pd.Timestamp("2026-12-17")}, 3) == {"SiZ6": pd.Timestamp("2026-12-14")}
    seen = []
    monkeypatch.setattr(R, "roll_date", lambda lt, n: seen.append((lt, n)) or pd.Timestamp("2099-01-01"))
    ins = [{"ticker": "SiZ6", "classCode": "SPBFUT", "expirationDate": "2026-12-18T00:00:00Z"}]
    T.live_front_si(ins, {"SiZ6": pd.Timestamp("2026-12-17")}.get, today="2026-12-15", n_live=3)
    assert seen == [(pd.Timestamp("2026-12-17"), 3)]                      # the broker adapter uses rules.roll_date
    assert R.n_live("Si") >= 3


def test_candle_rule_is_part_of_the_strategy_version():
    from strategies.backtest import journal
    from strategies.examples import Donchian
    v10 = Donchian(entry=40, exit=20)
    v11 = Donchian(entry=40, exit=20)
    v11.version_extra = S.candle_rule_tag()
    assert journal.version(v10) == "87e11f4a28"                      # v1.0 unchanged
    assert journal.version(v11) != journal.version(v10)
    assert journal.version(v11.with_params(entry=40)) == journal.version(v11)


def test_load_bars_candles_argument_is_validated():
    import pytest
    with pytest.raises(ValueError):
        D.load_bars("Si", "H", candles="weekend")


def test_roll_calibration_uses_the_fixed_holdout(monkeypatch):
    """data/__main__.build must not slide the calibration window with new data (server found 2025-11-20)."""
    import os
    from strategies.data import __main__ as DM
    from strategies.data.contracts import spec
    from strategies.data.history import HISTORY, fetch_daily
    if not os.path.isdir(os.path.join(HISTORY, "Si", "raw")):
        import pytest
        pytest.skip("Si history cache not present")
    daily = fetch_daily(spec("Si"), offline=True, log=lambda *a: None)
    later = {k: v.copy() for k, v in daily.items()}
    k = max(later, key=lambda c: later[c].index.max())
    extra = later[k].iloc[[-1]].copy()
    extra.index = extra.index + pd.Timedelta(days=30)                      # pretend a month more data arrived
    later[k] = pd.concat([later[k], extra])
    hs = DM.build(spec("Si"), later, offline=True)[-1]
    assert hs == pd.Timestamp("2025-11-13")
