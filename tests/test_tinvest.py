import os
"""T-Invest sandbox adapter: production refused, token never leaks, TLS verification never disabled, parsing."""
import logging

import pandas as pd
import pytest
import requests

from strategies.broker import reconcile as R
from strategies.broker import tinvest as T

TOKEN = "t.SECRET-test-token-0123456789abcdef"


class FakeResp:
    def __init__(self, status=200, data=None, text=""):
        self.status_code, self._data, self.text = status, data or {}, text

    def json(self):
        return self._data


class FakeSession:
    def __init__(self, handler):
        self.handler, self.calls = handler, []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        return self.handler(url, kw)


def client(handler):
    return T.Sandbox(token=TOKEN, session=FakeSession(handler))


# production is refused ---------------------------------------------------------------------------------

@pytest.mark.parametrize("url", ["https://invest-public-api.tbank.ru/rest/", "https://INVEST-PUBLIC-API.tbank.ru/rest/",
                                 "https://invest-public-api.tinkoff.ru/rest/", "invest-public-api.tbank.ru:443",
                                 "https://invest-public-api.tbank.ru/rest/?x=sandbox-invest-public-api.tbank.ru"])
def test_production_urls_are_refused(url):
    with pytest.raises(T.ProductionForbidden, match="production"):
        T.assert_sandbox(url)
    with pytest.raises(T.ProductionForbidden):
        T.Sandbox(token=TOKEN, base_url=url, session=FakeSession(lambda u, k: FakeResp()))


@pytest.mark.parametrize("url", ["http://sandbox-invest-public-api.tbank.ru/rest/", "https://example.com/rest/",
                                 "https://sandbox-invest-public-api.tbank.ru.evil.com/rest/"])
def test_other_hosts_and_plain_http_are_refused(url):
    with pytest.raises(T.ProductionForbidden):
        T.assert_sandbox(url)


def test_sandbox_constant_and_every_request_checked(monkeypatch):
    assert T.SANDBOX_URL == "https://sandbox-invest-public-api.tbank.ru/rest/"
    T.assert_sandbox(T.SANDBOX_URL)
    c = client(lambda u, k: FakeResp(data={"accounts": []}))
    c.base_url = "https://invest-public-api.tbank.ru/rest/"          # tampered after construction
    with pytest.raises(T.ProductionForbidden):
        c.accounts()
    assert c.session.calls == []                                       # nothing was sent


# token handling ----------------------------------------------------------------------------------------

def test_token_read_from_env_file_only(tmp_path, monkeypatch):
    p = tmp_path / ".env"
    p.write_text(f'OTHER=1\nexport {T.TOKEN_KEY}="{TOKEN}"\n')
    monkeypatch.setenv(T.TOKEN_KEY, "from-environment")
    assert T.read_token(str(p)) == TOKEN
    p.write_text("OTHER=1\n")
    with pytest.raises(T.TInvestError) as e:
        T.read_token(str(p))
    assert "from-environment" not in str(e.value)


def test_token_never_in_logs_exceptions_or_repr(caplog):
    caplog.set_level(logging.DEBUG)
    echo = lambda u, k: FakeResp(401, text=f"unauthorized: {k['headers']['Authorization']}")   # noqa: E731
    c = client(echo)
    with pytest.raises(T.TInvestError) as e:
        c.accounts()
    assert TOKEN not in str(e.value) and "***" in str(e.value)
    assert e.value.__cause__ is None and e.value.__context__ is None or TOKEN not in repr(e.value.__context__)

    def boom(u, k):
        raise requests.exceptions.ConnectionError(f"failed with {k['headers']['Authorization']}")
    with pytest.raises(T.TInvestError) as e2:
        client(boom).accounts()
    assert TOKEN not in str(e2.value)
    ok = client(lambda u, k: FakeResp(data={"accounts": [{"id": "a1"}]}))
    ok.accounts()
    logging.getLogger("tinvest").info("leak attempt %s", TOKEN)       # even an explicit log is redacted
    assert TOKEN not in caplog.text and TOKEN not in repr(ok) and TOKEN not in str(vars(ok).get("session", ""))
    assert "tinvest" in caplog.text or "SandboxService/GetSandboxAccounts ok" in caplog.text


def test_tls_verification_is_never_disabled_and_cert_error_is_reported():
    c = client(lambda u, k: FakeResp(data={}))
    c.call("UsersService", "GetInfo")
    url, kw = c.session.calls[0]
    assert kw.get("verify", True) is True
    assert url == T.SANDBOX_URL + "tinkoff.public.invest.api.contract.v1.UsersService/GetInfo"

    def bad_cert(u, k):
        raise requests.exceptions.SSLError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")
    with pytest.raises(T.TInvestError, match="verification stays ON"):
        client(bad_cert).accounts()


# parsing -----------------------------------------------------------------------------------------------

def test_quotation_money_and_time():
    assert T.q({"units": "82975", "nano": 500000000}) == 82975.5
    assert T.q({"units": "-3", "nano": -250000000}) == -3.25
    assert T.money(1_000_000) == {"currency": "rub", "units": "1000000", "nano": 0}
    assert T.ts("2026-11-01 10:00Z") == "2026-11-01T10:00:00Z"
    assert T.ts(pd.Timestamp("2026-11-01 13:00", tz="Europe/Moscow")) == "2026-11-01T10:00:00Z"
    with pytest.raises(TypeError, match="naive"):
        T.ts("2026-11-01 10:00")                                      # Moscow-looking naive time is refused


def test_candles_chunked_and_converted_to_msk():
    seen = []

    def h(u, k):
        b = k["json"]
        seen.append((b["from"], b["to"]))
        t = pd.Timestamp(b["from"])
        return FakeResp(data={"candles": [{"time": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "open": {"units": "80000"},
                                           "high": {"units": "80100"}, "low": {"units": "79900"},
                                           "close": {"units": "80050"}, "volume": "1234", "isComplete": True}]})
    df = client(h).candles("uid-si", "2026-10-01T00:00Z", "2026-10-20T00:00Z")
    assert len(seen) == 3 and seen[0] == ("2026-10-01T00:00:00Z", "2026-10-08T00:00:00Z")
    assert df.begin.iloc[0] == pd.Timestamp("2026-10-01 03:00") and df.close.iloc[0] == 80050 and df.volume.iloc[0] == 1234


def test_front_si_selection():
    ins = [{"ticker": "SiZ6", "classCode": "SPBFUT", "expirationDate": "2026-12-17T00:00:00Z", "uid": "z"},
           {"ticker": "SiH7", "classCode": "SPBFUT", "expirationDate": "2027-03-18T00:00:00Z", "uid": "h"},
           {"ticker": "SiU6", "classCode": "SPBFUT", "expirationDate": "2026-09-17T00:00:00Z", "uid": "u"},
           {"ticker": "SVZ6", "classCode": "SPBFUT", "expirationDate": "2026-11-20T00:00:00Z", "uid": "s"}]
    assert T.front_si(ins, now="2026-11-15")["uid"] == "z"
    assert T.front_si(ins, now="2026-12-16", min_days=3)["uid"] == "h"


def test_ensure_account_creates_and_funds_once():
    state = {"accounts": [], "bal": 0.0}

    def h(u, k):
        m = u.rsplit("/", 1)[1]
        if m == "GetSandboxAccounts":
            return FakeResp(data={"accounts": state["accounts"]})
        if m == "OpenSandboxAccount":
            state["accounts"].append({"id": "acc1", "status": "ACCOUNT_STATUS_OPEN"})
            return FakeResp(data={"accountId": "acc1"})
        if m == "GetSandboxPositions":
            return FakeResp(data={"money": [{"currency": "rub", "units": str(int(state["bal"])), "nano": 0}]})
        if m == "SandboxPayIn":
            state["bal"] += T.q(k["json"]["amount"])
            return FakeResp(data={"balance": {"currency": "rub", "units": str(int(state["bal"])), "nano": 0}})
        raise AssertionError(m)
    c = client(h)
    assert c.ensure_account(1_000_000) == ("acc1", 1_000_000)
    assert c.ensure_account(1_000_000) == ("acc1", 1_000_000)          # second call: no new account, no top-up
    assert sum(u.endswith("SandboxPayIn") for u, _ in c.session.calls) == 1


# reconciliation ----------------------------------------------------------------------------------------

def test_compare_counts_and_differences():
    idx = pd.date_range("2026-10-01 10:00", periods=6, freq="h")
    ix = pd.DataFrame({"begin": idx, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 10})
    ti = ix.iloc[1:].copy()
    ti["complete"] = True
    ti.loc[ti.index[0], "close"] = 103.0                                 # 3 ticks off
    ti = pd.concat([ti, pd.DataFrame({"begin": [pd.Timestamp("2026-10-01 20:00")], "open": [1.0], "high": [1.0],
                                      "low": [1.0], "close": [1.0], "volume": [1], "complete": [True]})])
    out, m = R.compare(ti, ix, tick=1.0)
    assert (out["matched"], out["only_iss"], out["only_tinvest"]) == (5, 1, 1)
    assert out["close"]["max_ticks"] == 3 and out["open"]["exact"] == 1.0
    assert out["only_iss_by_hour"] == {10: 1}
    md = R.report_md(out, m, "SiZ6", 1.0)
    assert "only ISS | 1" in md


# rolls use the ISS last trading day, not T-Invest's expirationDate --------------------------------------

from strategies.broker import expiry as X  # noqa: E402

SI_INS = [{"ticker": "SiZ6", "classCode": "SPBFUT", "expirationDate": "2026-12-18T00:00:00Z", "uid": "z"},
          {"ticker": "SiH7", "classCode": "SPBFUT", "expirationDate": "2027-03-19T00:00:00Z", "uid": "h"}]
ISS_LAST = {"SiZ6": pd.Timestamp("2026-12-17"), "SiH7": pd.Timestamp("2027-03-18")}   # 3rd Thursdays


def test_roll_uses_iss_last_trade_date_not_tinvest_expiration():
    from strategies.live.rules import roll_date
    assert roll_date("2026-12-17", 3) == pd.Timestamp("2026-12-14")          # Thu - 3 weekdays = Mon
    inst, lt, rd = T.live_front_si(SI_INS, ISS_LAST.get, today="2026-12-11", n_live=3)
    assert (inst["ticker"], lt, rd) == ("SiZ6", pd.Timestamp("2026-12-17"), pd.Timestamp("2026-12-14"))
    inst, _, _ = T.live_front_si(SI_INS, ISS_LAST.get, today="2026-12-14", n_live=3)
    assert inst["ticker"] == "SiH7"                                              # rolled on the ISS-based date
    # T-Invest's field (12-18) would have given roll date 12-15 and kept SiZ6 one day too long
    tinvest_date = lambda t: pd.Timestamp(next(i["expirationDate"] for i in SI_INS if i["ticker"] == t)[:10])  # noqa: E731
    assert T.live_front_si(SI_INS, tinvest_date, today="2026-12-14", n_live=3)[0]["ticker"] == "SiZ6"


def test_roll_refuses_without_an_iss_date():
    with pytest.raises(T.TInvestError, match="no ISS last trading date for SiZ6"):
        T.live_front_si(SI_INS, {"SiH7": ISS_LAST["SiH7"]}.get, today="2026-12-01")


@pytest.mark.skipif(not os.path.exists(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "history_meta", "Si", "roll_config.json")), reason="roll calibration not built (python3 -m strategies.data)")
def test_iss_last_trade_date_parsing_and_n_live():
    calls = []

    def get(path, params):
        calls.append((path, params))
        return {"securities": {"columns": ["SECID", "LASTTRADEDATE"], "data": [["SiZ6", "2026-12-17"]]}}
    assert X.iss_last_trade_date("SiZ6", get=get) == pd.Timestamp("2026-12-17")
    assert calls[0][0] == "engines/futures/markets/forts/securities/SiZ6.json"
    assert X.iss_last_trade_date("SiH7", get=lambda p, q: {"securities": {"data": []}}) is None
    assert X.roll_n_live("Si") >= 3


def test_compare_cuts_both_sides_to_the_requested_window():
    idx = pd.date_range("2026-10-18 09:00", periods=8, freq="h")
    ix = pd.DataFrame({"begin": idx, "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1})
    ti = ix.iloc[4:].assign(complete=True)                                       # T-Invest asked from 13:00
    out, _ = R.compare(ti, ix, start=pd.Timestamp("2026-10-18 13:00"))
    assert (out["only_iss"], out["matched"]) == (0, 4)
    out, _ = R.compare(ti, ix)                                                   # without the cut: edge artefact
    assert out["only_iss"] == 4 and out["only_iss_list"][0] == "2026-10-18 09:00 Sun"



def test_from_and_to_never_in_the_future(monkeypatch):
    now = pd.Timestamp("2026-11-16 09:29:00Z")
    monkeypatch.setattr(T, "utc_now", lambda: now)
    a, b = T.window(now - pd.Timedelta(minutes=1), now + pd.Timedelta(minutes=1))
    assert b <= now - T.CLOCK_MARGIN and a < b
    a, b = T.window(now + pd.Timedelta(hours=3), now + pd.Timedelta(hours=4))     # e.g. MSK mistaken for UTC
    assert a < b <= now
    seen = []

    def h(u, k):
        seen.append(k["json"])
        return FakeResp(data={"operations": [], "candles": []})
    c = client(h)
    c.operations("acc", now - pd.Timedelta(minutes=1), now + pd.Timedelta(minutes=1))
    c.candles("uid", now - pd.Timedelta(days=10), now + pd.Timedelta(hours=2))
    for body in seen:
        assert pd.Timestamp(body["from"]) < pd.Timestamp(body["to"]) <= now, body
    with pytest.raises(TypeError):
        c.operations("acc", "2026-11-16 12:28", "2026-11-16 12:30")        # naive -> refused before sending


# transient errors ----------------------------------------------------------------------------------------

def test_transient_errors_are_retried_except_orders(monkeypatch):
    seq = [FakeResp(504, text="upstream request timeout"), FakeResp(200, {"instruments": [{"ticker": "SiZ6"}]})]
    c = client(lambda u, k: seq.pop(0))
    waits = []
    c.sleep = waits.append
    assert c.call("InstrumentsService", "Futures")["instruments"][0]["ticker"] == "SiZ6" and waits == [2]
    c = client(lambda u, k: FakeResp(504, text="upstream request timeout"))
    c.sleep = waits.append
    with pytest.raises(T.TInvestError, match="HTTP 504"):
        c.call("InstrumentsService", "Futures")
    assert len(c.session.calls) == 3                                      # 1 + 2 retries, then a clean error

    def timeout(u, k):
        raise requests.exceptions.ReadTimeout("read timed out")
    c = client(timeout)
    c.sleep = lambda s: None
    with pytest.raises(T.TInvestError, match="ReadTimeout"):
        c.market_order("acc", "uz", 1, "buy", order_id="fixed")
    assert len(c.session.calls) == 1                                      # orders are never resent by the transport
    c = client(lambda u, k: FakeResp(400, text="bad request " + TOKEN))
    c.sleep = lambda s: pytest.fail("400 is not retried")
    with pytest.raises(T.TInvestError) as e:
        c.call("InstrumentsService", "Futures")
    assert TOKEN not in str(e.value)


def test_last_trades_window_and_parse():
    seen = []

    def h(u, k):
        seen.append((u, k["json"]))
        return FakeResp(200, {"trades": [{"time": "2026-11-26T03:55:00Z"}] * 3})
    c = client(h)
    now = pd.Timestamp.now(tz="UTC")
    t = c.last_trades("uz", now - pd.Timedelta(minutes=30), now - pd.Timedelta(minutes=1))
    assert len(t) == 3 and seen[0][0].endswith("MarketDataService/GetLastTrades") and seen[0][1]["instrumentId"] == "uz"
