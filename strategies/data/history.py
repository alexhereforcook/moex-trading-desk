"""Download and cache FORTS futures history from ISS.

ISS renames expired contracts to <CODE>_<YEAR> once the short code is reused, but YEAR follows the
decade of the trade date, not the contract: SiH6_2016 holds the 2016 contract, while the 2009 rows of the
2010 contract SiH0 sit under SiH0_2000 (and its 2010 rows under SiH0_2010). The plain code returns the
newest contract plus, for codes reused since 2018, the old contract's rows before 2018-01-01 (SiH8 holds
the 2018 contract's 2016-2017 rows). So every source of a code is read (plain + all renamed names) and
the rows are assigned to contracts by the life window, never by the name.

Cache layout (data/history/ is gitignored):
    data/history/<TICKER>/raw/<CODE>_D.csv        daily history of a short code, all decades
    data/history/<TICKER>/raw/<CODE>_<YEAR>_D.csv daily history of a renamed expired contract (fetched once)
    data/history/<TICKER>/raw/<CONTRACT>_H.csv    hourly candles of one contract around its front period

Daily history is refreshed incrementally: only rows after the last cached date are requested.
Hourly candles of expired contracts are downloaded once.
"""
import json
import os

import numpy as np
import pandas as pd

from . import iss
from .frames import concat
from .contracts import (EXPIRY_TOLERANCE_DAYS, GRACE_DAYS, MAX_LIFE_DAYS, assign_years, codes, contract_id,
                        nominal_expiry, parse_cid, parse_code)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HISTORY = os.path.join(ROOT, "data", "history")
META = os.path.join(ROOT, "data", "history_meta")

DAILY_COLS = {"TRADEDATE": "date", "OPEN": "open", "HIGH": "high", "LOW": "low", "CLOSE": "close",
              "SETTLEPRICE": "settle", "VOLUME": "volume", "OPENPOSITION": "oi"}
OVERLAP_DAYS = 5                 # re-request the tail: ISS can revise the latest day after clearing
PRICES = ("open", "high", "low", "close", "settle")
FIRST_YEAR = 2005               # earliest contract year probed under <CODE>_<YEAR> (Si history starts 2008)
LIVE_DAYS = 7                    # last row within this many days of the market's last date -> still trading


def ticker_dir(ticker, *parts, root=None):
    path = os.path.join(root or HISTORY, ticker, *parts)
    os.makedirs(path, exist_ok=True)
    return path


def no_zero_prices(df, cols=PRICES):
    """ISS reports 0 for open/high/low/close on days without trades: that is 'no price', not a price."""
    df = df.copy()
    for c in cols:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce")
            df.loc[df[c] <= 0, c] = np.nan
    return df


def _clean_daily(df):
    df = df.rename(columns=DAILY_COLS)[list(DAILY_COLS.values())].copy()
    df["date"] = pd.to_datetime(df["date"])
    for c in ("volume", "oi"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = no_zero_prices(df)
    # several boards per day are possible on old data: keep the busiest row
    df = df.sort_values(["date", "volume"]).drop_duplicates("date", keep="last")
    return df.sort_values("date").reset_index(drop=True)


def read_code_cache(path):
    """Cached daily history of a code, cleaned again (older caches may hold zero prices)."""
    if not os.path.exists(path):
        return pd.DataFrame(columns=list(DAILY_COLS.values()))
    df = pd.read_csv(path, parse_dates=["date"])
    return no_zero_prices(df) if not df.empty else df


def fetch_code_daily(code, raw_dir, force=False, log=print):
    path = os.path.join(raw_dir, f"{code}_D.csv")
    old = read_code_cache(path) if os.path.exists(path) and not force else None
    params = {}
    if old is not None and not old.empty:
        params["from"] = (old.date.max() - pd.Timedelta(days=OVERLAP_DAYS)).strftime("%Y-%m-%d")
    new = iss.paged(f"history/engines/futures/markets/forts/securities/{code}.json", "history", params)
    new = _clean_daily(new) if not new.empty else None
    df = concat([old, new], columns=list(DAILY_COLS.values()))
    if df.empty:
        df.to_csv(path, index=False)
        return df
    df = df.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
    df.to_csv(path, index=False)
    if new is not None:
        log(f"  {code}: +{len(new)} rows, {df.date.min().date()} .. {df.date.max().date()}")
    return df


def split_contracts(code_df, code, sp, log=None):
    """Split one code's history (possibly several decades) into {contract_id: daily frame}.
    Each row goes to the contract whose life window contains it; rows outside every window are dropped."""
    if code_df.empty:
        return {}
    month, digit = parse_code(code, sp.prefix)
    years = assign_years(code_df.date, sp, month, digit)
    orphan = int(years.isna().sum())
    if orphan and log:
        log(f"  {code}: {orphan} rows outside any contract's life window dropped")
    df = code_df.assign(cy=years.to_numpy()).dropna(subset=["cy"])
    return {contract_id(code, int(y)): g.drop(columns="cy").set_index("date") for y, g in df.groupby("cy")}


def renamed_years(code, sp, today=None):
    """Suffix years ISS may use for renamed rows of this code: every year ending in the code's digit from
    a decade before FIRST_YEAR (rows of the previous decade carry the older suffix) up to the last
    expired contract."""
    today = pd.Timestamp(today or pd.Timestamp.today().normalize())
    month, digit = parse_code(code, sp.prefix)
    return [y for y in range(FIRST_YEAR - 10, today.year + 1)
            if y % 10 == digit and nominal_expiry(sp.expiry_rule, y, month) < today - pd.Timedelta(days=LIVE_DAYS)]


def fetch_renamed_daily(secid, raw_dir, force=False, offline=False, log=print):
    """Daily history of an expired, renamed contract. Expired contracts never change: one request,
    cached forever (an empty file records that ISS has nothing under this name)."""
    path = os.path.join(raw_dir, f"{secid}_D.csv")
    if offline or (os.path.exists(path) and not force):
        return read_code_cache(path)
    new = iss.paged(f"history/engines/futures/markets/forts/securities/{secid}.json", "history")
    df = _clean_daily(new) if not new.empty else pd.DataFrame(columns=list(DAILY_COLS.values()))
    df.to_csv(path, index=False)
    if not df.empty:
        log(f"  {secid}: {len(df)} rows, {df.date.min().date()} .. {df.date.max().date()}")
    return df


def fetch_daily(sp, force=False, offline=False, today=None, log=print):
    """{contract_id: daily frame indexed by date} for every contract of the ticker found on ISS.
    offline=True reads only the cache. Renamed sources win over the plain code on duplicate dates."""
    raw = ticker_dir(sp.ticker, "raw")
    out = {}
    for code in codes(sp):
        path = os.path.join(raw, f"{code}_D.csv")
        sources = [read_code_cache(path) if offline else fetch_code_daily(code, raw, force, log)]
        sources += [fetch_renamed_daily(contract_id(code, y), raw, force, offline, log)
                    for y in renamed_years(code, sp, today)]
        rows = concat(sources, columns=list(DAILY_COLS.values()), ignore_index=True)
        if rows.empty:
            continue
        rows = rows.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
        out.update(split_contracts(rows, code, sp, log))
    return {k: v for k, v in out.items() if v.close.notna().any() or v.settle.notna().any()}


def candle_secids(cid, raw_dir):
    """SECIDs to read candles of a contract from: the renamed names ISS has daily rows for (the
    contract's year and the decade before, see the module doc), plus the plain code."""
    code, year = cid.split("_")
    life_start = pd.Timestamp(int(year), 1, 1) - pd.Timedelta(days=MAX_LIFE_DAYS)
    out = []
    for secid in (cid, f"{code}_{int(year) - 10}"):
        df = read_code_cache(os.path.join(raw_dir, f"{secid}_D.csv"))
        if not df.empty and (df.date >= life_start).any():
            out.append(secid)
    return out + [code]


def contract_table(daily, sp, listed=None):
    """One row per contract: first/last row, nominal and used expiry, status.

    status  live       still trading: expiry from ISS (`listed`), else the nominal rule
            complete   last row within EXPIRY_TOLERANCE_DAYS of the nominal expiry: expiry = last day with
                       trades (ISS often adds a settlement-only row the day after expiry)
            truncated  data stops well before expiry (ISS lost it after the code was reused):
                       expiry = nominal; the continuous series must not use this contract
    """
    listed = listed or {}
    last_market = max(df.index.max() for df in daily.values())
    rows = []
    for cid, df in daily.items():
        month, year = parse_cid(cid, sp.prefix)
        nominal = nominal_expiry(sp.expiry_rule, year, month)
        first, last = df.index.min(), df.index.max()
        traded = df.index[df.volume.fillna(0) > 0] if "volume" in df else df.index[:0]
        last_trade = traded.max() if len(traded) else last
        if last >= last_market - pd.Timedelta(days=LIVE_DAYS) and nominal >= last_market - pd.Timedelta(days=LIVE_DAYS):
            status, exp = "live", listed.get(cid) or nominal
        elif abs((last - nominal).days) <= EXPIRY_TOLERANCE_DAYS:
            status, exp = "complete", last_trade
        else:
            status, exp = "truncated", nominal
        rows.append({"contract": cid, "first": first, "last": last, "nominal_expiry": nominal,
                     "expiry": pd.Timestamp(exp), "status": status})
    return pd.DataFrame(rows).sort_values("expiry").set_index("contract")


def listed_expiries(table, cache_path, offline=False, log=print):
    """Last trading dates of live contracts from the ISS description, cached in a JSON file so offline
    rebuilds use the same dates. Offline and not cached -> the nominal rule."""
    cache = {}
    if os.path.exists(cache_path):
        with open(cache_path) as f:
            cache = json.load(f)
    for cid in table.index[table.status == "live"]:
        if cid in cache or offline:
            continue
        v = _listed_expiry(cid.split("_")[0])
        if v is not None:
            cache[cid] = str(v.date())
    with open(cache_path, "w") as f:
        json.dump(cache, f, indent=2, sort_keys=True)
    return {k: pd.Timestamp(v) for k, v in cache.items()}


def _listed_expiry(code):
    d = iss.get(f"securities/{code}.json", {"iss.only": "description"})
    desc = dict((r[0], r[2]) for r in d["description"]["data"])
    v = desc.get("LSTTRADE") or desc.get("LASTTRADEDATE") or desc.get("LSTDELDATE")
    return pd.Timestamp(v) if v else None


def _hourly_window(df, start, end):
    """Candles of the contract's own life only (the candles endpoint is by code, codes are reused)."""
    if df.empty:
        return df
    df = no_zero_prices(df, ("open", "high", "low", "close"))
    df["begin"] = pd.to_datetime(df["begin"])
    return df[(df.begin >= start) & (df.begin < end + pd.Timedelta(days=1))].reset_index(drop=True)


def fetch_hourly(cid, start, end, raw_dir, secids=None, today=None, offline=False, log=print):
    """Hourly candles of one contract between start and end (inclusive), cached.
    The requested range is stored next to the cache (<cid>_H.json): an expired contract is downloaded
    again only if a wider range is needed than the one already requested."""
    today = pd.Timestamp(today or pd.Timestamp.today().normalize())
    cols = ["begin", "open", "high", "low", "close", "volume"]
    path, meta = os.path.join(raw_dir, f"{cid}_H.csv"), os.path.join(raw_dir, f"{cid}_H.json")
    old = pd.read_csv(path, parse_dates=["begin"]) if os.path.exists(path) else None
    if offline:
        return _hourly_window(old, start, end) if old is not None else pd.DataFrame(columns=cols)
    secids = secids or [cid.split("_")[0]]
    have = None
    if old is not None and os.path.exists(meta):
        with open(meta) as f:
            m = json.load(f)
        if m.get("secids", [cid.split("_")[0]]) == secids:
            have = {"from": pd.Timestamp(m["from"]), "till": pd.Timestamp(m["till"])}
    expired = end < today - pd.Timedelta(days=3)
    if have and have["from"] <= start:
        if expired and have["till"] >= end:
            return _hourly_window(old, start, end)          # candles of an expired contract never change
        frm = max(start, old.begin.max().normalize()) if not old.empty else start
    else:
        old, frm = None, start                             # no record of what was requested: start over
    news = []
    for secid in secids:
        new = iss.paged(f"engines/futures/markets/forts/securities/{secid}/candles.json", "candles",
                        {"interval": 60, "from": frm.strftime("%Y-%m-%d"), "till": end.strftime("%Y-%m-%d")})
        if not new.empty:
            new = new[cols].copy()
            new["begin"] = pd.to_datetime(new["begin"])
            news.append(new)
    df = concat([old, *news[::-1]], columns=cols)                 # first secid wins on duplicates
    if not df.empty:
        df = df.drop_duplicates("begin", keep="last").sort_values("begin").reset_index(drop=True)
    df.to_csv(path, index=False)
    with open(meta, "w") as f:
        json.dump({"from": str(start.date()), "till": str(min(end, today).date()), "secids": secids}, f)
    log(f"  {cid} hourly: {len(df)} bars")
    return _hourly_window(df, start, end)
