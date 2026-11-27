"""Downloads the current MOEX option board for an underlying (ISS API, free, no key).

Run:  python fetch_moex.py GAZP    -> data/GAZP/options.csv, data/GAZP/daily.csv

Flow: option series for the underlying -> strikes of each series -> for every option
the settlement price of the latest clearing (SETTLEPRICE_CLR), the previous one (PREVSETTLEPRICE),
bid/offer and open interest. Requests run in parallel (ISS is slow on large queries).
"""
import json
import os

import sys as _sys
_REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
if _REPO not in _sys.path:
    _sys.path.insert(0, _REPO)
from strategies.tls import urlopen as tls_urlopen  # noqa: E402  pinned root for iss.moex.com
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

ISS = "https://iss.moex.com/iss"
from common import ASSET_CODE, DATA as OUT, FUT, TICKER

UNDERLYING = TICKER           # for stock options — the stock ticker
FUT_MAX_DAYS = 200            # futures options: series up to ~6 months
FUT_STRIKES = 26              # and this many strikes nearest to the central one, per series


def get(path, tries=4):
    for i in range(tries):
        try:
            with tls_urlopen(f"{ISS}/{path}", timeout=30) as r:
                return json.loads(r.read().decode("utf-8-sig"))
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(1 + i)


def table(block):
    return pd.DataFrame(block["data"], columns=block["columns"])


CACHE_ROOT = os.path.join(OUT, "cache")
CACHE = os.path.join(CACHE_ROOT, pd.Timestamp.today().strftime("%Y-%m-%d"))   # quotes are valid for one day only
MARKET_CLOSED = 3          # exit code: no two-sided quotes on the board, the last snapshot is kept untouched


def two_sided_count(df):
    """Options with a usable quote: bid > 0 and offer > 0 (an empty side is no quote)."""
    if df.empty or "BID" not in df or "OFFER" not in df:
        return 0
    b = pd.to_numeric(df.BID, errors="coerce")
    a = pd.to_numeric(df.OFFER, errors="coerce")
    return int(((b > 0) & (a > 0)).sum())


def snapshot_date():
    """Date of the snapshot already on disk (options.csv file time), for the warning."""
    path = os.path.join(OUT, "options.csv")
    return pd.Timestamp(os.path.getmtime(path), unit="s").strftime("%Y-%m-%d %H:%M") if os.path.exists(path) else "none"


def clear_old_cache():
    """Drop cache folders of other days (and loose files of the old flat layout)."""
    import shutil
    if not os.path.isdir(CACHE_ROOT):
        return
    for name in os.listdir(CACHE_ROOT):
        p = os.path.join(CACHE_ROOT, name)
        if p != CACHE:
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)


def one_option(secid):
    f = os.path.join(CACHE, f"{secid}.json")
    if os.path.exists(f):
        return json.load(open(f))
    try:
        d = get(f"engines/futures/markets/options/securities/{secid}.json?iss.meta=off"
            "&iss.only=securities,marketdata", tries=2)
    except Exception:
        return None                       # no answer -> retry on the next pass
    s, m = table(d["securities"]), table(d["marketdata"])
    if s.empty:
        return None
    row = s.iloc[0].to_dict()
    if not m.empty:
        row.update({k: m.iloc[0][k] for k in ("BID", "OFFER", "LAST", "VOLTODAY", "OPENPOSITION")})
    row = json.loads(pd.Series(row).to_json())
    json.dump(row, open(f, "w"))
    return row


def main():
    os.makedirs(OUT, exist_ok=True)
    series = table(get("statistics/engines/futures/markets/options/series.json"
                       f"?asset_code={ASSET_CODE}&iss.meta=off")["series"])
    if FUT:
        days = (pd.to_datetime(series.expiration_date) - pd.Timestamp.today().normalize()).dt.days
        series = series[(series.option_on_spot == 0) & (series.is_traded == 1) & (days >= 0) & (days <= FUT_MAX_DAYS)]
    else:
        series = series[(series.underlying_asset == UNDERLYING) & (series.is_traded == 1)]
    print(f"series: {len(series)}")

    clear_old_cache()
    os.makedirs(CACHE, exist_ok=True)
    spot = series.central_strike.median()          # central strike ~ underlying price
    secids = []
    for name, center in zip(series.name, series.central_strike):
        s = table(get(f"statistics/engines/futures/markets/options/series/{name}/securities.json"
                      "?iss.meta=off")["securities"])
        if FUT:          # futures options have hundreds of strikes — keep the ones near the centre
            s = s[s.is_traded == 1]
            near = sorted(s.strike.unique(), key=lambda k: abs(k - center))[:FUT_STRIKES]
            s = s[s.strike.isin(near)]
        else:
            s = s[(s.is_traded == 1) & s.strike.between(0.5 * spot, 1.5 * spot)]
        secids += list(s.secid)
    print(f"options: {len(secids)}")

    rows = {}
    for attempt in range(5):                       # several passes, pick up failed requests
        todo = [x for x in secids if x not in rows]
        if not todo:
            break
        with ThreadPoolExecutor(max_workers=8) as ex:
            for sid, r in zip(todo, ex.map(one_option, todo)):
                if r:
                    rows[sid] = r
        print(f"pass {attempt + 1}: got {len(rows)}/{len(secids)}")
    rows = list(rows.values())

    df = pd.DataFrame(rows)
    keep = ["SECID", "SHORTNAME", "OPTIONTYPE", "STRIKE", "LASTTRADEDATE", "SETTLEPRICE_CLR",
            "PREVSETTLEPRICE", "UNDERLYINGSETTLEPRICE", "BID", "OFFER", "LAST", "VOLTODAY",
            "OPENPOSITION", "PREVOPENPOSITION", "IMTIME"]
    df = df[[c for c in keep if c in df.columns]]
    n2 = two_sided_count(df)
    if n2 == 0:
        print(f"WARNING: market closed - none of {len(df)} options has a two-sided quote (weekend, night or "
              f"clearing). Nothing overwritten: the last snapshot ({snapshot_date()}) is kept. BUILD again during a "
              "trading session.")
        sys.exit(MARKET_CLOSED)
    print(f"two-sided quotes: {n2} of {len(df)} options")
    path = os.path.join(OUT, "options.csv")
    df.to_csv(path, index=False)
    print(f"saved {len(df)} rows, {df.LASTTRADEDATE.nunique()} expiries -> {path}")

    # daily candles of the underlying for ~1.5 years — for realized volatility
    start_date = (pd.Timestamp.today() - pd.Timedelta(days=550)).strftime("%Y-%m-%d")
    if FUT:      # front-month future (no contract stitching — no rolls inside)
        fut = series.sort_values("expiration_date").underlying_asset.iloc[0]
        path_c, label = f"engines/futures/markets/forts/securities/{fut}/candles.json", fut
    else:
        path_c, label = f"engines/stock/markets/shares/boards/TQBR/securities/{UNDERLYING}/candles.json", UNDERLYING
    rows, start, cols = [], 0, None
    while True:
        c = get(f"{path_c}?interval=24&from={start_date}&iss.meta=off&start={start}")["candles"]
        if not c["data"]:
            break
        rows += c["data"]
        cols = c["columns"]
        start += len(c["data"])
    candles = pd.DataFrame(rows, columns=cols)[["begin", "close"]]
    candles.to_csv(os.path.join(OUT, "daily.csv"), index=False)
    print(f"candles {label}: {len(candles)}")


if __name__ == "__main__":
    main()
