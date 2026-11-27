"""Live option quote recorder: series selection, schedule slots, zero quotes, no-session skip, append."""
import pandas as pd
import pytest

from strategies.data import record_options as R


def fake_board():
    rows = []
    for exp in ("2026-11-12", "2026-11-19", "2026-11-26", "2026-12-17"):
        for k in (80000, 85000):
            rows.append({"SECID": f"Si{k}{exp[-2:]}", "OPTIONTYPE": "C", "STRIKE": k, "LASTTRADEDATE": exp,
                         "UNDERLYINGASSET": "SiZ6", "BID": 0 if k == 85000 else 100, "OFFER": 120, "SPREAD": 20,
                         "LAST": 0, "OPEN": 0, "HIGH": 0, "LOW": 0, "VOLTODAY": 0, "OPENPOSITION": 5,
                         "SYSTIME": "2026-11-16 10:45:00", "TRADE_SESSION_DATE": "2026-11-16"})
    df = pd.DataFrame(rows)
    df["LASTTRADEDATE"] = pd.to_datetime(df.LASTTRADEDATE)
    return df


@pytest.fixture
def market(monkeypatch):
    state = {"session": "2026-11-16"}
    monkeypatch.setattr(R, "board", lambda asset: fake_board())
    monkeypatch.setattr(R, "futures_quotes", lambda secids: {f: {"fut_bid": 83000, "fut_ask": 83010,
        "fut_last": 83005, "fut_systime": "2026-11-16 10:45:00", "fut_session": state["session"]} for f in secids})
    return state


def test_two_nearest_unexpired_series(market):
    df, why = R.snapshot("Si", pd.Timestamp("2026-11-16 11:00:05"))
    assert why is None
    assert sorted(df.lasttradedate.dt.strftime("%Y-%m-%d").unique()) == ["2026-11-19", "2026-11-26"]
    assert (df.fut_last == 83005).all() and (df.slot == "11:00").all() and (df.late_min == 0).all()


def test_zero_quotes_are_missing_not_zero(market):
    df, _ = R.snapshot("Si", pd.Timestamp("2026-11-16 11:00:05"))
    k85 = df[df.strike == 85000]
    assert k85.bid.isna().all() and k85.spread.isna().all() and (k85.ask == 120).all()
    assert df["last"].isna().all() and df.high.isna().all()
    assert (df[df.strike == 80000].bid == 100).all()


def test_no_session_writes_nothing(market):
    market["session"] = "2026-11-13"                         # holiday: ISS still shows Friday
    df, why = R.snapshot("Si", pd.Timestamp("2026-11-16 11:00:05"))
    assert df is None and "no session" in why
    assert R.snapshot("Si", pd.Timestamp("2026-11-16 11:00:05"), force=True)[0] is not None


def test_slots_and_late_runs():
    assert R.slot_of(pd.Timestamp("2026-11-16 15:00:30")) == ("15:00", 0)
    assert R.slot_of(pd.Timestamp("2026-11-16 17:42:00")) == ("15:00", 162)   # woke from sleep late
    assert R.slot_of(pd.Timestamp("2026-11-16 09:00:00"))[0] == "pre-open"


def test_append_accumulates_snapshots(tmp_path, market):
    path = str(tmp_path / "Si" / "2026-11-16.csv.gz")
    for t in ("2026-11-16 11:00:05", "2026-11-16 15:00:04"):
        R.append(path, R.snapshot("Si", pd.Timestamp(t))[0])
    df = pd.read_csv(path)
    assert len(df) == 8 and list(df.slot.unique()) == ["11:00", "15:00"]


def test_weekend_run_is_a_noop(monkeypatch, tmp_path):
    monkeypatch.setattr(R, "now_msk", lambda: pd.Timestamp("2026-11-14 11:00:00"))
    monkeypatch.setattr(R, "board", lambda a: pytest.fail("no ISS request on weekends"))
    assert R.main(["--out", str(tmp_path)]) == 0
    assert not list(tmp_path.iterdir())
