"""Dashboard market panels: return distribution, FUTOI positioning, returns heatmap.

Read-only display. Sources:
- history cache data/history/<T>/continuous_{D,H}.csv (ratio-adjusted, no roll gaps) for distributions;
- MOEX ISS (15-minute delay) for today's move and the heatmap: the front contract = the most open interest;
- FUTOI cache data/history/futoi/<T>/daily.csv (free feed: 14-day delay);
Not a backtest input: nothing here goes through strategies.backtest.data or the holdout lock.
"""
import json
import os
import time

import numpy as np
import pandas as pd

from strategies.data import futoi as FUTOI
from strategies.data import iss
from strategies.data.history import HISTORY

from .vol_api import ASSETS, ROOT, clean

DIST_TICKERS = ["Si", "RTS", "CNY", "BR", "GOLD", "MIX"]
POS_TICKERS = ["Si", "RTS", "CNY"]
SI_BREAK = pd.Timestamp("2024-06-12")       # exchange USD trading stopped: Si before/after are different regimes
LOOKBACK_YEARS = 2
ISS_DELAY = pd.Timedelta(minutes=15)
_cache = {}


def _cached(key, ttl, fn):
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    val = fn()
    _cache[key] = (time.time(), val)
    return val


def now_msk():
    return pd.Timestamp.now(tz="Europe/Moscow").tz_localize(None)


# ---------------------------------------------------------------- ISS ------------------------------------------
def front_contracts():
    """{asset code: SECID} of the futures contract with the most open interest (one ISS request)."""
    def load():
        d = iss.get("engines/futures/markets/forts/securities.json",
                    {"iss.only": "securities,marketdata", "securities.columns": "SECID,ASSETCODE,LASTTRADEDATE",
                     "marketdata.columns": "SECID,OPENPOSITION"})
        x = iss.table(d["securities"]).merge(iss.table(d["marketdata"]), on="SECID")
        x = x[pd.to_datetime(x.LASTTRADEDATE) >= now_msk().normalize()]
        x = x.sort_values("OPENPOSITION").groupby("ASSETCODE").tail(1)
        return dict(zip(x.ASSETCODE, x.SECID))
    return _cached("front", 600, load)


def iss_candles(key, interval, days):
    """Candles of an asset from ISS: front futures contract or the TQBR share. Returns (frame, secid)."""
    code, _, kind = ASSETS[key]
    if kind == "fut":
        secid = front_contracts().get(code)
        if not secid:
            raise LookupError(f"no traded {code} futures on ISS")
        path = f"engines/futures/markets/forts/securities/{secid}/candles.json"
    else:
        secid = key
        path = f"engines/stock/markets/shares/boards/TQBR/securities/{secid}/candles.json"
    start = (now_msk() - pd.Timedelta(days=days)).strftime("%Y-%m-%d")
    rows, off = [], 0
    while True:
        d = iss.table(iss.get(path, {"interval": interval, "from": start, "start": off})["candles"])
        if d.empty:
            break
        rows.append(d)
        if len(d) < 500:
            break
        off += len(d)
    c = pd.concat(rows) if rows else pd.DataFrame(columns=["begin", "end", "close"])
    c["begin"], c["end"] = pd.to_datetime(c.begin), pd.to_datetime(c.end)
    return c, secid


def _weekday_daily(c):
    """Daily closes on weekday trading dates only (weekend sessions dropped, as for realized vol)."""
    c = c[c.begin.dt.dayofweek < 5]
    return pd.Series(c.close.astype(float).values, index=c.begin.dt.normalize()).groupby(level=0).last()


# ---------------------------------------------------------------- heatmap --------------------------------------
HORIZONS = (("1d", 1), ("1w", 7), ("1m", 30))


def _ret_since(closes, days):
    last_day = closes.index[-1]
    if days == 1:
        if len(closes) < 2:
            return None
        return float(closes.iloc[-1] / closes.iloc[-2] - 1)
    base = closes[closes.index <= last_day - pd.Timedelta(days=days)]
    return float(closes.iloc[-1] / base.iloc[-1] - 1) if len(base) else None


def heat():
    def load():
        rows = []
        for key, (code, name, kind) in ASSETS.items():
            row = dict(key=key, name=name, fut=kind == "fut")
            try:
                c, secid = iss_candles(key, 24, 45)
                closes = _weekday_daily(c)
                if len(closes) < 2:
                    raise LookupError("no candles")
                row.update(secid=secid, date=closes.index[-1].strftime("%d.%m"), close=float(closes.iloc[-1]),
                           **{h: _ret_since(closes, d) for h, d in HORIZONS})
            except Exception as e:                     # noqa: BLE001 - one asset's failure must not hide the rest
                row["error"] = str(e).splitlines()[0][:120]
            rows.append(row)
        return dict(rows=rows, asof=now_msk().strftime("%d.%m %H:%M"), horizons=[h for h, _ in HORIZONS])
    return clean(_cached("heat", 600, load))


# ---------------------------------------------------------------- distribution ---------------------------------
def _history(ticker, tf):
    path = os.path.join(HISTORY, ticker, f"continuous_{tf}.csv")
    if not os.path.exists(path):
        raise FileNotFoundError(f"no history cache for {ticker}: run `python3 -m strategies.data build {ticker}`")
    h = pd.read_csv(path)
    if tf == "D":                                       # daily file: one row per trading date
        h["begin"] = h["trading_date"] = h["date"]
    h["begin"], h["trading_date"] = pd.to_datetime(h.begin), pd.to_datetime(h.trading_date)
    return h


def dist(ticker, tf="D"):
    ticker = next((t for t in DIST_TICKERS if t.upper() == ticker.upper()), None)
    if ticker is None:
        raise KeyError(f"DIST tickers: {', '.join(DIST_TICKERS)}")
    tf = "H" if str(tf).upper() == "H" else "D"
    h = _history(ticker, tf)
    px = h.close_ratio.astype(float)
    r = np.log(px / px.shift(1))
    if tf == "H":
        r[h.trading_date != h.trading_date.shift(1)] = np.nan          # overnight gap: not an hourly return
    else:
        r[h.begin.dt.dayofweek >= 5] = np.nan
    end = h.begin.iloc[-1]
    start = end - pd.DateOffset(years=LOOKBACK_YEARS)
    note = f"last {LOOKBACK_YEARS} years of the cache"
    if ticker == "Si" and start < SI_BREAK:
        start, note = SI_BREAK, "since 2024-06-12 (Si regime break: CBR-rate settlement)"
    r = r[(h.begin >= start)].dropna()
    mu, sd = float(r.mean()), float(r.std())
    z = (r - mu) / sd
    out = dict(ticker=ticker, tf=tf, note=note, start=str(r.index.size and h.begin[r.index[0]].date()),
               end=str(end)[:16], n=int(r.size), mean=mu * 100, std=sd * 100,
               std_ann=sd * np.sqrt(252 if tf == "D" else 252 * 14) * 100,
               skew=float(r.skew()), kurt=float(r.kurt()),
               tail3=float((z.abs() > 3).mean() * 100), tail3_normal=0.27,
               returns=(r * 100).round(4).tolist(), today=None)
    try:
        out["today"] = _today_move(ticker, tf, mu, sd, r)
    except Exception as e:                             # noqa: BLE001
        out["today_error"] = str(e).splitlines()[0][:160]
    return clean(out)


def _today_move(ticker, tf, mu, sd, hist_r):
    now = now_msk()
    if tf == "D":
        c, secid = iss_candles(ticker, 24, 10)
        closes = _weekday_daily(c)
        if len(closes) < 2:
            raise LookupError("not enough ISS daily candles")
        ret = float(np.log(closes.iloc[-1] / closes.iloc[-2]))
        label = f"{closes.index[-1]:%d.%m} vs {closes.index[-2]:%d.%m}" + \
            (" · session in progress" if closes.index[-1] == now.normalize() else "")
    else:
        c, secid = iss_candles(ticker, 60, 4)
        c = c[c.end < now - ISS_DELAY + pd.Timedelta(minutes=1)]      # complete and past the ISS delay
        c = c[c.begin.dt.dayofweek < 5]
        day = c.begin.dt.normalize()
        same = day == day.shift(1)
        if not same.any():
            raise LookupError("no complete intraday hour on ISS yet")
        i = np.flatnonzero(same.values)[-1]
        ret = float(np.log(float(c.close.iloc[i]) / float(c.close.iloc[i - 1])))
        label = f"{c.begin.iloc[i]:%d.%m %H:%M} candle"
    z = (ret - mu) / sd
    rank = float((np.abs(hist_r - mu) <= abs(ret - mu)).mean() * 100)
    return dict(ret=ret * 100, sigma=z, rank=rank, label=label, secid=secid, source="ISS, 15-min delay")


# ---------------------------------------------------------------- positioning ----------------------------------
def positioning():
    out = []
    for t in POS_TICKERS:
        item = dict(ticker=t)
        try:
            d = FUTOI.load_daily(t)
        except SystemExit as e:
            item["error"] = str(e)
            out.append(item)
            continue
        d = d[d.index.dayofweek < 5]
        last = d.index[-1]
        prev = d[d.index <= last - pd.Timedelta(days=7)]
        oi = d.FIZ_pos_long + d.YUR_pos_long
        y = d[d.index >= last - pd.Timedelta(days=365)]
        row = d.iloc[-1]
        item.update(
            asof=last.strftime("%d.%m.%Y"), lag_days=int((now_msk().normalize() - last).days),
            fiz=float(row.FIZ_pos), yur=float(row.YUR_pos),
            fiz_w=float(row.FIZ_pos - prev.FIZ_pos.iloc[-1]) if len(prev) else None,
            yur_w=float(row.YUR_pos - prev.YUR_pos.iloc[-1]) if len(prev) else None,
            fiz_oi=float(row.FIZ_pos / oi.iloc[-1] * 100),
            fiz_pct=float((y.FIZ_pos <= row.FIZ_pos).mean() * 100),
            holders_long=int(row.FIZ_pos_long_num), holders_short=int(row.FIZ_pos_short_num),
            dates=y.index.strftime("%Y-%m-%d").tolist(), fiz_series=y.FIZ_pos.tolist(), yur_series=y.YUR_pos.tolist())
        out.append(item)
    return clean(dict(items=out, horizon=str(FUTOI.free_horizon()), delay=FUTOI.FREE_DELAY_DAYS))
