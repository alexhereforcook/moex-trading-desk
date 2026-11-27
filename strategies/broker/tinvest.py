"""T-Invest (T-Bank) SANDBOX adapter over the REST gateway, plain `requests`, no SDK.

Safety rules (tests in tests/test_tinvest.py):
  * Only the sandbox host is allowed. SANDBOX_URL is a constant; any URL whose host is not SANDBOX_HOST raises
    ProductionForbidden, and a production host (invest-public-api.*) is named as such in the error. Checked when
    the client is built and again on every request.
  * The token is read only from the repo's .env file (TINVEST_SANDBOX_TOKEN), never from the environment, never
    printed or logged. Every error message is passed through redact() and raised `from None` (no chained
    exception that could carry request details). repr() of the client hides it.
  * TLS verification is never disabled. T-Bank's certificates chain to the Russian Trusted Root CA (Ministry of
    Digital Development), which certifi does not contain. The adapter trusts certifi + that one root, pinned by
    its SHA-256 fingerprint (ROOT_CA_SHA256, checked every time the file is loaded), and only for *.tbank.ru:
    TbankTLSAdapter is mounted on the sandbox URL of the adapter's own session and refuses any other host. Nothing
    is added to the system store or keychain, SSL_CERT_FILE is not touched, no CA bundle file is written.
    Fingerprint verified on 2026-11-15 against three sources: the Gosuslugi download, the root the sandbox server
    itself sends (byte-identical) and Sber's published value (developers.sber.ru/docs/en/smarthome/c2c/ca).

API: POST {SANDBOX_URL}tinkoff.public.invest.api.contract.v1.<Service>/<Method> with a JSON body and
`Authorization: Bearer <token>`. Prices are Quotation {units, nano}; futures prices are in points; times are
RFC 3339 UTC. Hourly candles are requested in chunks of at most 7 days.
"""
import hashlib
import logging
import os
import re
import ssl
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import certifi
import numpy as np
import pandas as pd
import requests
from requests.adapters import HTTPAdapter

from .. import tls as _tls
from ..live import rules

SANDBOX_HOST = "sandbox-invest-public-api.tbank.ru"
SANDBOX_URL = f"https://{SANDBOX_HOST}/rest/"
API = "tinkoff.public.invest.api.contract.v1"
TOKEN_KEY = "TINVEST_SANDBOX_TOKEN"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ENV_PATH = os.path.join(ROOT, ".env")
MSK = timedelta(hours=3)                         # Moscow time, no DST since 2014
SI_TICKER = re.compile(r"^Si[FGHJKMNQUVXZ]\d$")
CANDLE_CHUNK = timedelta(days=7)
TBANK_SUFFIX = ".tbank.ru"
ROOT_CA_PATH, ROOT_CA_SHA256 = _tls.ROOT_CA_PATH, _tls.ROOT_CA_SHA256   # one pinned root (strategies/tls.py)

log = logging.getLogger("tinvest")


class ProductionForbidden(RuntimeError):
    pass


class TInvestError(RuntimeError):
    pass


class _Transient(Exception):
    """HTTP 429/5xx, timeout or connection error: worth one more try."""


class CertPinError(TInvestError):
    pass


def load_pinned_root(path=ROOT_CA_PATH, sha256=ROOT_CA_SHA256):
    """strategies.tls.load_pinned_root, raising the broker's CertPinError (a TInvestError) for clean CLI errors."""
    try:
        return _tls.load_pinned_root(path, sha256)
    except _tls.CertPinError as e:
        raise CertPinError(str(e)) from None


def tbank_context(path=ROOT_CA_PATH, sha256=ROOT_CA_SHA256):
    """SSL context trusting certifi's bundle plus the pinned root; hostname check and verification on."""
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(cadata=load_pinned_root(path, sha256))
    ctx.check_hostname, ctx.verify_mode = True, ssl.CERT_REQUIRED
    return ctx


def is_tbank_host(host):
    host = (host or "").lower()
    return host == TBANK_SUFFIX[1:] or host.endswith(TBANK_SUFFIX)


class TbankTLSAdapter(HTTPAdapter):
    """requests adapter that verifies with tbank_context(); refuses non-tbank hosts and verify != True."""

    def __init__(self, ctx=None, **kw):
        self.ctx = ctx or tbank_context()
        super().__init__(**kw)

    def build_connection_pool_key_attributes(self, request, verify, cert=None):
        host = urlparse(request.url).hostname
        if not is_tbank_host(host):
            raise TInvestError(f"tbank CA bundle refused for host {host}")
        if verify is not True:
            raise TInvestError("TLS verification must stay on (verify=True) for tbank hosts")
        host_params, pool_kwargs = super().build_connection_pool_key_attributes(request, verify, cert)
        pool_kwargs.pop("ca_certs", None)
        pool_kwargs.pop("ca_cert_dir", None)
        pool_kwargs["ssl_context"], pool_kwargs["cert_reqs"] = self.ctx, "CERT_REQUIRED"
        return host_params, pool_kwargs


def assert_sandbox(url):
    """Raise ProductionForbidden unless `url` is https on the sandbox host."""
    u = urlparse(str(url))
    host = (u.hostname or "").lower()
    if host == SANDBOX_HOST and u.scheme == "https":
        return url
    if "invest-public-api" in str(url).lower() and not host.startswith("sandbox-"):
        raise ProductionForbidden(f"production T-Invest host refused: {host}. Only {SANDBOX_HOST} is allowed")
    raise ProductionForbidden(f"host refused: {host or url!r} ({u.scheme or 'no scheme'}). Only https://{SANDBOX_HOST}")


def read_token(path=ENV_PATH):
    """TINVEST_SANDBOX_TOKEN from the .env file only (the environment is deliberately ignored)."""
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].strip()
            if line.startswith(TOKEN_KEY) and "=" in line and line.split("=", 1)[0].strip() == TOKEN_KEY:
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                if v:
                    return v
    raise TInvestError(f"{TOKEN_KEY} not found in {os.path.basename(path)}")


def q(x):
    """Quotation / MoneyValue -> float."""
    if not x:
        return float("nan")
    return int(x.get("units", 0) or 0) + int(x.get("nano", 0) or 0) / 1e9


def money(rub):
    units = int(rub)
    return {"currency": "rub", "units": str(units), "nano": int(round((rub - units) * 1e9))}


CLOCK_MARGIN = timedelta(seconds=5)     # keep `to` a little behind our clock (server clock may lag)


def utc_now():
    return pd.Timestamp(datetime.now(timezone.utc))


def ts(t):
    """RFC 3339 UTC. Only timezone-aware times are accepted: a naive time (e.g. Moscow time) would be read as UTC
    and land 3 hours in the future."""
    t = pd.Timestamp(t)
    if t.tzinfo is None:
        raise TypeError(f"naive time {t} passed to the T-Invest API: use a timezone-aware (UTC) time")
    return t.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def window(start, end, now=None):
    """(from, to) for the API, both aware UTC and never in the future: to <= now - margin, from < to."""
    now = pd.Timestamp(now) if now is not None else utc_now()
    a, b = pd.Timestamp(ts(start)), pd.Timestamp(ts(end))
    b = min(b, now - CLOCK_MARGIN)
    a = min(a, b - timedelta(seconds=1))
    return a, b


class _Redactor(logging.Filter):
    def __init__(self, secret):
        super().__init__()
        self.secret = secret

    def filter(self, record):
        msg = record.getMessage()
        if self.secret and self.secret in msg:
            record.msg, record.args = msg.replace(self.secret, "***"), ()
        return True


class Sandbox:
    def __init__(self, token=None, base_url=SANDBOX_URL, session=None, timeout=20, env_path=ENV_PATH):
        self.base_url = assert_sandbox(base_url)
        self.__token = token or read_token(env_path)
        if session is None:
            session = requests.Session()
            session.mount(f"https://{SANDBOX_HOST}/", TbankTLSAdapter())     # pinned root, this host only
        self.session = session
        self.timeout = timeout
        self._filter = _Redactor(self.__token)
        for name in ("tinvest", "urllib3", "requests"):
            logging.getLogger(name).addFilter(self._filter)

    def __repr__(self):
        return f"Sandbox({self.base_url}, token=***)"

    def redact(self, text):
        return str(text).replace(self.__token, "***") if self.__token else str(text)

    # transport ---------------------------------------------------------------------------------------------
    RETRY_STATUS = (429, 500, 502, 503, 504)
    RETRY_WAITS = (2, 6)                      # seconds before the 2nd and 3rd attempt
    NO_RETRY = ("PostSandboxOrder",)          # orders are never resent by the transport; the job owns idempotency

    def call(self, service, method, body=None):
        """POST one method. Transient failures (HTTP 429/5xx, timeouts, connection errors) are retried twice for
        every method except order placement (the sandbox's 504 'upstream request timeout' on 2026-11-26 07:01 failed
        a live run). TLS errors are never retried."""
        waits = () if method in self.NO_RETRY else self.RETRY_WAITS
        for attempt in range(len(waits) + 1):
            try:
                return self._call_once(service, method, body)
            except _Transient as e:
                if attempt == len(waits):
                    raise TInvestError(str(e)) from None
                log.warning("%s (retry in %ss)", e, waits[attempt])
                self.sleep(waits[attempt])

    sleep = staticmethod(time.sleep)

    def _call_once(self, service, method, body):
        url = f"{self.base_url}{API}.{service}/{method}"
        assert_sandbox(url)
        try:
            r = self.session.post(url, json=body or {}, timeout=self.timeout,
                                  headers={"Authorization": f"Bearer {self.__token}", "Content-Type": "application/json"})
        except requests.exceptions.SSLError as e:
            hint = (" TLS certificate not trusted even with the pinned Russian Trusted Root CA: verification stays "
                    "ON. Possible interception or a changed chain; stop and tell the owner."
                    if "CERTIFICATE_VERIFY_FAILED" in str(e) else "")
            raise TInvestError(self.redact(f"{service}/{method}: SSL error: {e}.{hint}")) from None
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            raise _Transient(self.redact(f"{service}/{method}: {type(e).__name__}: {e}")) from None
        except requests.exceptions.RequestException as e:
            raise TInvestError(self.redact(f"{service}/{method}: {type(e).__name__}: {e}")) from None
        if r.status_code in self.RETRY_STATUS:
            raise _Transient(self.redact(f"{service}/{method}: HTTP {r.status_code}: {r.text[:300]}"))
        if r.status_code != 200:
            raise TInvestError(self.redact(f"{service}/{method}: HTTP {r.status_code}: {r.text[:300]}"))
        log.info("%s/%s ok", service, method)
        return r.json()

    # accounts ----------------------------------------------------------------------------------------------
    def accounts(self):
        return self.call("SandboxService", "GetSandboxAccounts").get("accounts", [])

    def open_account(self, name="trading-desk-sandbox"):
        return self.call("SandboxService", "OpenSandboxAccount", {"name": name})["accountId"]

    def pay_in(self, account_id, rub):
        return q(self.call("SandboxService", "SandboxPayIn", {"accountId": account_id, "amount": money(rub)})
                 .get("balance"))

    def positions(self, account_id):
        return self.call("SandboxService", "GetSandboxPositions", {"accountId": account_id})

    def rub_balance(self, account_id):
        return sum(q(m) for m in self.positions(account_id).get("money", []) if m.get("currency") == "rub")

    def ensure_account(self, rub=1_000_000):
        """(account id, rub balance): the first open sandbox account, created and funded with `rub` if needed;
        an existing account is topped up only if its balance is below `rub`."""
        acc = [a for a in self.accounts() if a.get("status") in (None, "ACCOUNT_STATUS_OPEN")]
        aid = acc[0]["id"] if acc else self.open_account()
        bal = self.rub_balance(aid)
        if bal < rub:
            bal = self.pay_in(aid, rub - bal)
        return aid, bal

    # instruments and candles -------------------------------------------------------------------------------
    def futures(self):
        return self.call("InstrumentsService", "Futures", {"instrumentStatus": "INSTRUMENT_STATUS_BASE"}).get("instruments", [])

    def candles(self, instrument_id, start, end, interval="CANDLE_INTERVAL_HOUR"):
        """Candles in [start, end) as a frame: begin (MSK, naive, like ISS), open/high/low/close (points),
        volume (lots = contracts for futures), complete."""
        a, end = window(start, end)
        rows = []
        while a < end:
            b = min(a + CANDLE_CHUNK, end)
            d = self.call("MarketDataService", "GetCandles", {"instrumentId": instrument_id, "from": ts(a), "to": ts(b),
                                                               "interval": interval})
            rows += d.get("candles", [])
            a = b
        return candles_frame(rows)

    def last_trades(self, instrument_id, start, end):
        """Anonymous trades in [start, end) from the broker's real-time feed (MarketDataService/GetLastTrades,
        no 15-minute delay unlike ISS; the API keeps only the last hour)."""
        a, b = window(start, end)
        return self.call("MarketDataService", "GetLastTrades",
                         {"instrumentId": instrument_id, "from": ts(a), "to": ts(b)}).get("trades", [])

    # orders --------------------------------------------------------------------------------------------------
    def market_order(self, account_id, instrument_id, quantity, direction, order_id=None):
        """direction 'buy' or 'sell'. order_id: idempotency key (the same id is never executed twice by the
        broker); a random one if omitted. Returns the PostSandboxOrder response (fills, commission)."""
        dirs = {"buy": "ORDER_DIRECTION_BUY", "sell": "ORDER_DIRECTION_SELL"}
        return self.call("SandboxService", "PostSandboxOrder", {
            "accountId": account_id, "instrumentId": instrument_id, "quantity": str(int(quantity)),
            "direction": dirs[direction], "orderType": "ORDER_TYPE_MARKET", "orderId": order_id or str(uuid.uuid4())})

    def futures_positions(self, account_id):
        """{broker ticker: signed lots} of futures held in the sandbox account."""
        ins = self.futures()
        uid = {i.get("uid"): i["ticker"] for i in ins}
        uid.update({i.get("figi"): i["ticker"] for i in ins})
        out = {}
        for p in self.positions(account_id).get("futures", []):
            tk = uid.get(p.get("instrumentUid")) or uid.get(p.get("figi")) or p.get("instrumentUid") or p.get("figi")
            n = int(p.get("balance", 0) or 0)
            if n:
                out[tk] = out.get(tk, 0) + n
        return out

    def portfolio_value(self, account_id):
        """Total portfolio value in RUB (cash + positions, the sandbox's valuation)."""
        d = self.call("SandboxService", "GetSandboxPortfolio", {"accountId": account_id, "currency": "RUB"})
        return q(d.get("totalAmountPortfolio"))

    def order_state(self, account_id, order_id):
        return self.call("SandboxService", "GetSandboxOrderState", {"accountId": account_id, "orderId": order_id})

    def operations(self, account_id, start, end):
        a, b = window(start, end)
        return self.call("SandboxService", "GetSandboxOperations", {
            "accountId": account_id, "from": ts(a), "to": ts(b),
            "state": "OPERATION_STATE_EXECUTED"}).get("operations", [])

    def open_orders(self, account_id):
        return self.call("SandboxService", "GetSandboxOrders", {"accountId": account_id}).get("orders", [])


def candles_frame(rows):
    if not rows:
        return pd.DataFrame(columns=["begin", "open", "high", "low", "close", "volume", "complete"])
    df = pd.DataFrame({
        "begin": [pd.Timestamp(r["time"]).tz_convert("UTC").tz_localize(None) + MSK for r in rows],
        "open": [q(r.get("open")) for r in rows], "high": [q(r.get("high")) for r in rows],
        "low": [q(r.get("low")) for r in rows], "close": [q(r.get("close")) for r in rows],
        "volume": [int(r.get("volume", 0)) for r in rows], "complete": [bool(r.get("isComplete", True)) for r in rows]})
    return df.drop_duplicates("begin").sort_values("begin").reset_index(drop=True)


def front_si(instruments, now=None, min_days=0):
    """Nearest Si futures by T-Invest's expirationDate (display only: that field is the settlement date, e.g.
    2026-12-18T00:00Z for SiZ6 whose last trading day is 2026-12-17). Never use it for rolls: live_front_si."""
    now = pd.Timestamp(now or datetime.now(timezone.utc))
    now = now.tz_localize("UTC") if now.tzinfo is None else now
    si = [i for i in instruments if SI_TICKER.match(i.get("ticker", "")) and i.get("classCode", "SPBFUT") == "SPBFUT"]
    live = [i for i in si if pd.Timestamp(i["expirationDate"]) > now + timedelta(days=min_days)]
    if not live:
        raise TInvestError("no live Si futures in the instrument list")
    return min(live, key=lambda i: pd.Timestamp(i["expirationDate"]))


def live_front_si(instruments, last_trade, today=None, n_live=3):
    """(instrument, last trading day, roll date) of the Si contract to hold on `today` (MSK date). `last_trade`:
    ticker -> last trading day from ISS (LASTTRADEDATE, broker.expiry.iss_last_trade_date); T-Invest's
    expirationDate is not used. Raises if ISS has no date for a candidate (fail closed)."""
    today = pd.Timestamp(today or (datetime.now(timezone.utc) + MSK).date()).normalize()
    si = [i for i in instruments if SI_TICKER.match(i.get("ticker", "")) and i.get("classCode", "SPBFUT") == "SPBFUT"]
    rows = []
    for i in si:
        lt = last_trade(i["ticker"])
        if lt is None or pd.isna(lt):
            raise TInvestError(f"no ISS last trading date for {i['ticker']}: refusing to pick a contract")
        lt = pd.Timestamp(lt).normalize()
        rows.append((lt, rules.roll_date(lt, n_live), i))
    live = [r for r in rows if today < r[1]]
    if not live:
        raise TInvestError("no Si contract before its roll date")
    lt, rd, inst = min(live, key=lambda r: r[0])
    return inst, lt, rd
