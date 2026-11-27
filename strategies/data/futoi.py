"""FUTOI: open positions of futures by participant group (MOEX ISS analytical product), research data.

Endpoint  GET /iss/analyticalproducts/futoi/securities/<code>.json?from=YYYY-MM-DD&till=YYYY-MM-DD
Codes     Si -> si, RTS -> ri, BR -> br, GOLD -> gd, CNY -> cr (the underlying's short code, all expiries)
Rows      5-minute snapshots during sessions, one row per group: FIZ (individuals), YUR (legal entities)
Columns   sess_id, seqnum, tradedate, tradetime, ticker, clgroup, pos (net, contracts), pos_long, pos_short
          (pos_short is negative), pos_long_num, pos_short_num (number of holders), systime, trade_session_date
Limits    free users: history from 2020-01-03 (CNY from 2022-04-21), nothing for the last 14 days (the
          request is refused with an error row); at most 1000 rows per response, newest first, `start` is
          ignored. We page backwards: request [from, till], keep complete dates, move `till` to the oldest
          (possibly truncated) date and repeat.

Cache (data/history/futoi/, gitignored):
    <TICKER>/raw/YYYY-MM.csv   every snapshot of the month (complete months are never downloaded again)
    <TICKER>/daily.csv         last snapshot of each trading date per group, one row per date (FIZ_*, YUR_*)
Quality report: data/history_meta/futoi/<TICKER>_check.txt (committed).

See docs/futoi.md. Research only: any strategy on this data must use FUTOI only up to t - 14 days for a
signal on date t (IDEAS.md I-004 / I-005), because that is what the free feed delivers live.
"""
import os
from datetime import date, timedelta

import pandas as pd

from . import iss
from .history import HISTORY, META

CODES = {"Si": "si", "RTS": "ri", "BR": "br", "GOLD": "gd", "CNY": "cr"}
FREE_FROM = {"Si": "2020-01-03", "RTS": "2020-01-03", "BR": "2020-01-03", "GOLD": "2020-01-03", "CNY": "2022-04-21"}
FREE_DELAY_DAYS = 14
MAX_ROWS = 1000
ROOT = os.path.join(HISTORY, "futoi")
META_DIR = os.path.join(META, "futoi")
COLS = ["sess_id", "seqnum", "tradedate", "tradetime", "ticker", "clgroup", "pos", "pos_long", "pos_short",
        "pos_long_num", "pos_short_num", "systime", "trade_session_date"]
VALUES = ["pos", "pos_long", "pos_short", "pos_long_num", "pos_short_num"]


class FreeDelay(RuntimeError):
    pass


def _parse(d):
    """Rows of one ISS response as a frame; raises FreeDelay on the 'last 14 days' error row."""
    block = d["futoi"]
    if block["columns"] == ["ERROR_MESSAGE"]:
        msg = block["data"][0][0] if block["data"] else "error"
        raise FreeDelay(msg)
    return pd.DataFrame(block["data"], columns=block["columns"])


def fetch_range(ticker, start, end, get=None, log=print):
    """All snapshots with tradedate in [start, end] (strings or dates), paging backwards."""
    get = get or iss.get
    code = CODES[ticker]
    start, till = pd.Timestamp(start), pd.Timestamp(end)
    parts = []
    while till >= start:
        df = _parse(get(f"analyticalproducts/futoi/securities/{code}.json",
                        {"from": str(start.date()), "till": str(till.date())}))
        if df.empty:
            break
        df["tradedate"] = pd.to_datetime(df.tradedate)
        if len(df) < MAX_ROWS:
            parts.append(df)
            break
        oldest = df.tradedate.min()
        if oldest == till:                                   # one date with >= 1000 rows: cannot page it
            raise RuntimeError(f"FUTOI {ticker}: >= {MAX_ROWS} rows on {till.date()}, paging impossible")
        parts.append(df[df.tradedate > oldest])
        till = oldest
    if not parts:
        return pd.DataFrame(columns=COLS)
    out = pd.concat(parts, ignore_index=True)
    out = out.drop_duplicates(["tradedate", "tradetime", "clgroup", "seqnum", "sess_id"])
    return out.sort_values(["tradedate", "tradetime", "clgroup"]).reset_index(drop=True)


def free_horizon(today=None):
    """Last date the free feed delivers: today - 14 days (ISS refuses requests touching later dates)."""
    today = pd.Timestamp(today or date.today())
    return today - timedelta(days=FREE_DELAY_DAYS + 1)


def _month_path(ticker, month, root=ROOT):
    return os.path.join(root, ticker, "raw", f"{month:%Y-%m}.csv")


def update(ticker, today=None, root=ROOT, get=None, log=print, force=False):
    """Download missing months into the raw cache (the last, incomplete month is always refreshed) and
    rebuild daily.csv. One request at a time."""
    horizon = free_horizon(today)
    first = pd.Timestamp(FREE_FROM[ticker])
    os.makedirs(os.path.join(root, ticker, "raw"), exist_ok=True)
    months = pd.period_range(first, horizon, freq="M")
    for p in months:
        a = max(p.start_time.normalize(), first)
        b = min(p.end_time.normalize(), horizon)
        path = _month_path(ticker, p.start_time, root)
        complete = p.end_time.normalize() <= horizon
        if os.path.exists(path) and complete and not force:
            continue
        df = fetch_range(ticker, a, b, get=get, log=log)
        df.to_csv(path, index=False)
        log(f"  FUTOI {ticker} {p}: {len(df)} rows, {df.tradedate.nunique() if len(df) else 0} dates")
    d = build_daily(load_raw(ticker, root))
    d.to_csv(os.path.join(root, ticker, "daily.csv"))
    return d


def load_raw(ticker, root=ROOT):
    folder = os.path.join(root, ticker, "raw")
    files = sorted(f for f in os.listdir(folder) if f.endswith(".csv")) if os.path.isdir(folder) else []
    frames = [pd.read_csv(os.path.join(folder, f), parse_dates=["tradedate"]) for f in files]
    frames = [f for f in frames if len(f)]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLS)


def build_daily(raw):
    """Last snapshot of each trading date per group, wide: FIZ_pos, FIZ_pos_long, ..., YUR_pos_short_num,
    plus last_time (time of that snapshot) and n_snapshots (per group, min of the two)."""
    if raw.empty:
        return pd.DataFrame()
    r = raw.sort_values(["tradedate", "tradetime"])
    last = r.groupby(["tradedate", "clgroup"]).tail(1).set_index(["tradedate", "clgroup"])
    wide = last[VALUES].unstack("clgroup")
    wide.columns = [f"{g}_{v}" for v, g in wide.columns]
    wide = wide[[f"{g}_{v}" for g in ("FIZ", "YUR") for v in VALUES if f"{g}_{v}" in wide.columns]]
    wide["last_time"] = last.reset_index().groupby("tradedate").tradetime.max()
    wide["n_snapshots"] = r.groupby(["tradedate", "clgroup"]).size().unstack().min(axis=1)
    wide.index.name = "date"
    return wide


def load_daily(ticker, root=ROOT):
    path = os.path.join(root, ticker, "daily.csv")
    if not os.path.exists(path):
        raise SystemExit(f"{path} not found: run `python3 -m strategies.data futoi {ticker}` first")
    return pd.read_csv(path, index_col="date", parse_dates=["date"])


def available_until(signal_date):
    """Last FUTOI date a signal on `signal_date` may use (free-feed availability rule, IDEAS.md I-004/I-005)."""
    return pd.Timestamp(signal_date) - timedelta(days=FREE_DELAY_DAYS)


# quality ---------------------------------------------------------------------------------------------

def _robust_z(x):
    med = x.median()
    mad = (x - med).abs().median() * 1.4826
    if not mad > 0:                                    # mostly constant series: fall back to the mean deviation
        mad = (x - med).abs().mean()
    return (x - med) / mad if mad > 0 else x * 0.0


def check(ticker, daily, futures_dates=None, expiries=(), raw=None, z_jump=8.0, min_snapshots=50):
    """Quality report (dict of findings + text lines).
    futures_dates: trading dates of the futures over the same span (missing FUTOI days are measured against it)
    expiries: contract expiry/roll dates; OI jumps within 3 trading days of one are flagged 'expiry'."""
    out, L = {}, []
    d = daily.sort_index()
    out["first"], out["last"], out["dates"] = str(d.index.min().date()), str(d.index.max().date()), len(d)
    L.append(f"FUTOI {ticker}: {out['first']} .. {out['last']}, {len(d)} dates")
    if futures_dates is not None:
        fd = pd.DatetimeIndex(futures_dates)
        fd = fd[(fd >= d.index.min()) & (fd <= d.index.max()) & (fd.dayofweek < 5)]
        missing = fd.difference(d.index)
        extra = d.index.difference(pd.DatetimeIndex(futures_dates))
        out["missing_days"] = [str(x.date()) for x in missing]
        out["extra_days"] = [str(x.date()) for x in extra]
        L.append(f"  weekday futures dates without FUTOI: {len(missing)}"
                 + (f" ({', '.join(out['missing_days'][:15])}{' ...' if len(missing) > 15 else ''})" if len(missing) else ""))
        L.append(f"  FUTOI dates that are not futures trading dates (weekend sessions etc.): {len(extra)}")
    thin = d[d.n_snapshots < min_snapshots]
    out["thin_days"] = [str(x.date()) for x in thin.index]
    L.append(f"  dates with < {min_snapshots} snapshots per group: {len(thin)}"
             + (f" ({', '.join(out['thin_days'][:10])}{' ...' if len(thin) > 10 else ''})" if len(thin) else ""))
    # FIZ + YUR net positions must cancel (every contract has a long and a short holder)
    if {"FIZ_pos", "YUR_pos"} <= set(d.columns):
        bal = (d.FIZ_pos + d.YUR_pos).abs()
        out["net_imbalance_days"] = int((bal > 0).sum())
        out["net_imbalance_max"] = float(bal.max())
        L.append(f"  FIZ net + YUR net != 0 on {out['net_imbalance_days']} dates (max |sum| {out['net_imbalance_max']:.0f} contracts)")
    if raw is not None and len(raw):
        g = raw.pivot_table(index=["tradedate", "tradetime"], columns="clgroup", values="pos", aggfunc="last")
        if {"FIZ", "YUR"} <= set(g.columns):
            s = (g.FIZ + g.YUR).abs()
            out["snapshot_imbalance_share"] = float((s > 0).mean())
            L.append(f"  snapshots with FIZ net + YUR net != 0: {out['snapshot_imbalance_share']:.2%}")
    # total open interest and long/short sides
    if {"FIZ_pos_long", "YUR_pos_long", "FIZ_pos_short", "YUR_pos_short"} <= set(d.columns):
        oi_l = d.FIZ_pos_long + d.YUR_pos_long
        oi_s = -(d.FIZ_pos_short + d.YUR_pos_short)
        out["oi_long_short_mismatch_days"] = int(((oi_l - oi_s).abs() > 0).sum())
        L.append(f"  total long != total short on {out['oi_long_short_mismatch_days']} dates "
                 f"(max {float((oi_l - oi_s).abs().max()):.0f})")
        d = d.assign(oi=oi_l)
    exp = pd.DatetimeIndex(pd.to_datetime(list(expiries))) if len(expiries) else pd.DatetimeIndex([])
    near = pd.Series(False, index=d.index)
    if len(exp):
        pos = d.index.searchsorted(exp)
        for p in pos:
            near.iloc[max(p - 3, 0): p + 4] = True
    jumps = []
    for col in [c for c in ("oi", "FIZ_pos", "YUR_pos", "FIZ_pos_long_num", "FIZ_pos_short_num") if c in d.columns]:
        ch = d[col].diff()
        z = _robust_z(ch.dropna()).reindex(d.index)
        for t in d.index[(z.abs() > z_jump).fillna(False)]:
            jumps.append({"date": str(t.date()), "col": col, "change": float(ch[t]), "z": float(z[t]),
                          "level_before": float(d[col].shift()[t]), "near_expiry": bool(near[t])})
    out["jumps"] = jumps
    nx = [j for j in jumps if not j["near_expiry"]]
    L.append(f"  daily jumps |robust z| > {z_jump:g}: {len(jumps)} ({len(jumps) - len(nx)} within 3 days of an expiry)")
    for j in nx[:25]:
        L.append(f"    {j['date']} {j['col']}: {j['change']:+,.0f} from {j['level_before']:,.0f} (z {j['z']:+.1f})")
    if len(nx) > 25:
        L.append(f"    ... {len(nx) - 25} more")
    # long gaps between consecutive dates
    gaps = d.index.to_series().diff().dt.days
    big = gaps[gaps > 5]
    out["gaps_over_5_days"] = [f"{(t - pd.Timedelta(days=int(g))).date()}..{t.date()}" for t, g in big.items()]
    L.append(f"  calendar gaps > 5 days: {len(big)}" + (f" ({', '.join(out['gaps_over_5_days'])})" if len(big) else ""))
    out["lines"] = L
    return out


def write_check(ticker, out, meta_dir=META_DIR):
    os.makedirs(meta_dir, exist_ok=True)
    path = os.path.join(meta_dir, f"{ticker}_check.txt")
    with open(path, "w") as f:
        f.write("\n".join(out["lines"]) + "\n")
    return path


def coverage_vs_contracts(ticker, daily, contracts_daily):
    """Ratio of FUTOI total open interest (long side) to half the sum of `oi` over all contracts of the
    underlying on the same date (ISS per-contract open interest counts both sides, long + short: verified
    2024-03-05 Si, 6.82M vs FUTOI 3.41M): ~1 means FUTOI covers every expiry."""
    oi = pd.concat([df["oi"].rename(c) for c, df in contracts_daily.items() if "oi" in df], axis=1).sum(axis=1, min_count=1)
    tot = daily.FIZ_pos_long + daily.YUR_pos_long
    j = pd.concat([tot.rename("futoi"), oi.rename("contracts")], axis=1, join="inner").dropna()
    j = j[j.contracts > 0]
    j["contracts"] = j.contracts / 2.0
    return (j.futoi / j.contracts).describe() if len(j) else pd.Series(dtype=float)

