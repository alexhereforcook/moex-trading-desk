"""Weekend / closed market: no fake P&L from empty quotes (track.py), BUILD keeps the last snapshot (fetch_moex)."""
import importlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

ENGINE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engines", "volatility")
MSK = timezone(timedelta(hours=3))


def _import(name, path):
    argv = sys.argv
    sys.argv = [argv[0], "GOLD"]
    sys.path.insert(0, path)
    try:
        return importlib.import_module(name)
    finally:
        sys.argv = argv
        sys.path.remove(path)


track = _import("track", os.path.join(ENGINE, "paper_trade"))
TRADE = json.load(open(os.path.join(ENGINE, "paper_trade", "trade.json")))
for _leg in TRADE["legs"]:                       # tests use the trade as opened, not its live (closed) state
    _leg.pop("closed", None)
for _k in ("status", "closed", "final"):
    TRADE.pop(_k, None)
NOW = datetime(2026, 11, 22, 19, 15, tzinfo=MSK)          # Sunday


def legs(call_q, put_q, settles=(220.0, 174.2)):
    (cb, ca), (pb, pa) = call_q, put_q
    return [(TRADE["legs"][0], cb, ca, settles[0]), (TRADE["legs"][1], pb, pa, settles[1])]


def test_empty_quotes_give_no_quotes_not_a_fake_loss():
    m = track.mark(TRADE, 3596.2, 82.1911, NOW, legs((None, None), (0, 0)))
    assert m["quotes"] is False and m["iv_source"] == "settle"
    assert m["pnl_close"] is None and m["pnl_mid"] is None and m["bid_pts"] is None
    assert m["pnl_settle"] == pytest.approx((220.0 + 174.2) * 82.1911 - m["entry_rub"])
    assert m["delta"] != 0 and m["vega_rub"] > 0 and m["theta_rub"] < 0      # greeks from settlement IV
    one_sided = track.mark(TRADE, 3596.2, 82.1911, NOW, legs((300.0, 310.0), (95.0, None)))
    assert one_sided["quotes"] is False and one_sided["pnl_close"] is None


def test_two_sided_quotes_mark_as_before():
    m = track.mark(TRADE, 3941.2, 82.9803, NOW - timedelta(days=9), legs((94.0, 110.0), (91.1, 117.0), (105.4, 105.5)))
    fee = TRADE["exchange_fee_taker_rub"] + TRADE["broker_fee_rub"]
    assert m["quotes"] is True and m["iv_source"] == "mid"
    assert m["pnl_close"] == pytest.approx((94.0 + 91.1) * 82.9803 - 2 * fee - m["entry_rub"])
    assert m["pnl_mid"] == pytest.approx((102.0 + 104.05) * 82.9803 - m["entry_rub"])
    assert track.two_sided(1, 2) and not track.two_sided(0, 2) and not track.two_sided(None, 2) and not track.two_sided(3, 2)


def test_history_migrates_header_and_writes_blanks(tmp_path):
    p = tmp_path / "history.csv"
    p.write_text("time_msk,underlying,rub_per_pt,days_left,bid_pts,mid_pts,settle_pts,iv_mid,pnl_close_rub,pnl_mid_rub,"
                 "pnl_settle_rub,delta,vega_rub,theta_rub\n2026-11-13 16:04,3934.4,82.9803,34.11,191.9,206.3,210.9,0.2142,"
                 "-2892,-1662,-1280,-0.022,796,-250\n")
    m = track.mark(TRADE, 3596.2, 82.1911, NOW, legs((None, None), (None, None)))
    track.append_history(str(p), NOW, 3596.2, 82.1911, m)
    h = pd.read_csv(p)
    assert list(h.columns) == track.COLS and len(h) == 2
    assert h.quotes.tolist() == [1, 0] and h.iv_source.tolist() == ["mid", "settle"]
    assert pd.isna(h.pnl_close_rub.iloc[1]) and pd.isna(h.pnl_mid_rub.iloc[1]) and h.pnl_settle_rub.iloc[1] > 0


def test_paper_api_returns_none_and_quotes_flag(tmp_path, monkeypatch):
    from app import vol_api
    d = tmp_path / "paper"
    d.mkdir()
    (d / "trade.json").write_text(json.dumps(TRADE))
    m = track.mark(TRADE, 3596.2, 82.1911, NOW, legs((None, None), (None, None)))
    track.append_history(str(d / "history.csv"), NOW, 3596.2, 82.1911, m)
    monkeypatch.setattr(vol_api, "PAPER", str(d))
    last = vol_api.paper()["last"]
    assert last["pnl_close"] is None and last["pnl_mid"] is None and last["quotes"] == 0 and last["pnl_settle"] > 0


# BUILD on a closed market ------------------------------------------------------------------------------

fetch = _import("fetch_moex", ENGINE)


def _fake_iss(quoted):
    exp = (pd.Timestamp.today() + pd.Timedelta(days=25)).strftime("%Y-%m-%d")

    def get(path, tries=4):
        if "series.json" in path and "/series/" not in path:
            return {"series": {"columns": ["name", "expiration_date", "option_on_spot", "is_traded", "central_strike",
                                           "underlying_asset"],
                               "data": [["GD-12.26M171226XA", exp, 0, 1, 3600, "GDZ6"]]}}
        if "/securities.json" in path:
            return {"securities": {"columns": ["secid", "strike", "is_traded"],
                                   "data": [["GD3600BL6", 3600, 1], ["GD3600BX6", 3600, 1]]}}
        raise AssertionError(f"unexpected ISS call {path}")

    def one(secid):
        q = {"BID": 100.0, "OFFER": 104.0} if quoted else {"BID": None, "OFFER": 0}
        return {"SECID": secid, "SHORTNAME": secid, "OPTIONTYPE": "C", "STRIKE": 3600, "LASTTRADEDATE": exp,
                "SETTLEPRICE_CLR": 101.0, "PREVSETTLEPRICE": 100.0, "LAST": None, "VOLTODAY": 0, "OPENPOSITION": 10, **q}
    return get, one


def _setup_fetch(monkeypatch, tmp_path, quoted):
    out = tmp_path / "GOLD"
    out.mkdir()
    (out / "options.csv").write_text("SECID,BID,OFFER\nFRIDAY,1,2\n")
    (out / "daily.csv").write_text("begin,close\n2026-11-20,3600\n")
    get, one = _fake_iss(quoted)
    for k, v in {"OUT": str(out), "CACHE_ROOT": str(out / "cache"), "CACHE": str(out / "cache" / "today"),
                 "FUT": True, "ASSET_CODE": "GOLD", "get": get, "one_option": one}.items():
        monkeypatch.setattr(fetch, k, v)
    return out


def test_build_on_closed_market_keeps_the_snapshot(monkeypatch, tmp_path):
    out = _setup_fetch(monkeypatch, tmp_path, quoted=False)
    (out / "cache").mkdir()
    (out / "cache" / "2026-11-20").mkdir()                              # a stale day folder is removed
    with pytest.raises(SystemExit) as e:
        fetch.main()
    assert e.value.code == fetch.MARKET_CLOSED == 3
    assert (out / "options.csv").read_text() == "SECID,BID,OFFER\nFRIDAY,1,2\n"          # untouched
    assert (out / "daily.csv").read_text() == "begin,close\n2026-11-20,3600\n"
    assert not (out / "cache" / "2026-11-20").exists()


def test_build_with_quotes_writes_the_board(monkeypatch, tmp_path):
    out = _setup_fetch(monkeypatch, tmp_path, quoted=True)
    monkeypatch.setattr(fetch, "main", fetch.main)
    with pytest.raises(AssertionError, match="unexpected ISS call"):    # stops at the candles call, after writing
        fetch.main()
    df = pd.read_csv(out / "options.csv")
    assert len(df) == 2 and fetch.two_sided_count(df) == 2


def test_job_stops_without_error_on_market_closed(tmp_path, monkeypatch):
    from app import jobs
    s1, s2 = tmp_path / "s1.py", tmp_path / "s2.py"
    s1.write_text("print('market closed'); raise SystemExit(3)\n")
    s2.write_text("open('ran.txt', 'w').write('x')\n")
    job = dict(id="t", kind="rebuild", title="Rebuild GOLD", status="queued", step=0, steps=2, step_title="", log=[],
               started=0, finished=None)
    jobs._run(job, [("fetch", [str(s1)], str(tmp_path)), ("model", [str(s2)], str(tmp_path))])
    assert job["status"] == "done" and "market closed" in job["warning"]
    assert not (tmp_path / "ran.txt").exists()                          # model step skipped
    job2 = dict(job, status="queued", log=[], warning=None)
    s1.write_text("raise SystemExit(1)\n")
    jobs._run(job2, [("fetch", [str(s1)], str(tmp_path))])
    assert job2["status"] == "error"



def test_fake_rows_from_before_the_fix_are_blanked(tmp_path):
    """The Sunday 19:15 row (bid 0, mid 0 read from empty quotes) must not stay as a quoted mark."""
    p = tmp_path / "history.csv"
    p.write_text("time_msk,underlying,rub_per_pt,days_left,bid_pts,mid_pts,settle_pts,iv_mid,pnl_close_rub,pnl_mid_rub,"
                 "pnl_settle_rub,delta,vega_rub,theta_rub\n2026-11-13 16:04,3934.4,82.9803,34.11,191.9,206.3,210.9,0.2142,"
                 "-2892,-1662,-1280,-0.022,796,-250\n2026-11-22 19:15,3596.2,82.1911,24.98,0.0,0.0,394.2,nan,-18637,"
                 "-18602,13798,0,0,0\n")
    m = track.mark(TRADE, 3596.2, 82.1911, NOW, legs((None, None), (None, None)))
    track.append_history(str(p), NOW, 3596.2, 82.1911, m)
    h = pd.read_csv(p)
    fake = h[h.time_msk == "2026-11-22 19:15"].iloc[0]
    assert fake.quotes == 0 and pd.isna(fake.pnl_close_rub) and pd.isna(fake.delta) and fake.pnl_settle_rub == 13798
    assert h.iloc[0].quotes == 1 and h.iloc[0].pnl_close_rub == -2892            # real quoted rows untouched


def test_svi_fit_with_large_total_variance():
    """YDEX 2026-11-23: a long high-IV series has total variance > 2.2, the initial guess exceeded the old bound."""
    import numpy as np
    model = _import("model", ENGINE)
    k = np.linspace(-0.4, 0.4, 9)
    w = 0.8 ** 2 * 4.1 + 0.3 * k ** 2                                   # IV ~80% over 4.1 years
    p = model.fit_svi(k, w)
    assert np.sqrt(model.svi(0.0, *p) / 4.1) == pytest.approx(0.8, abs=0.02)
