"""Record live option quotes for Si and RTS: our own quote history, which ISS does not keep.

    python3 -m strategies.data.record_options                 # one snapshot of every ticker
    python3 -m strategies.data.record_options --commit        # ... then git-commit data/live_options
                                                              (the launchd wrapper adds it from 18:00)
    python3 -m strategies.data.record_options --force --out /tmp/x   # record even with no session (testing)

Per run and ticker: every strike of the two nearest option expiries (weeklies included) with bid, ask,
last, volume, open interest, order book depth and ISS timestamps, plus the underlying futures quote and our
own snapshot time. Rows are appended to data/live_options/<TICKER>/<YYYY-MM-DD>.csv.gz.

ISS reports 0 for a missing bid, ask, last or OHLC price; those are stored as empty (NaN), never as 0.

ISS quotes are delayed by 15 minutes: a snapshot taken at 11:00 shows the market at about 10:45.
`iss_systime` is the ISS time of the data; `snapshot_msk` is when we asked.

No session today (weekend, holiday): the futures TRADE_SESSION_DATE is not today, nothing is written.
Scheduled by launchd at 11:00, 15:00 and 18:30 MSK on weekdays (ops/com.tradingdesk.record-options.plist).
"""
import argparse
import os
import subprocess
import sys

import pandas as pd

from . import iss
from .history import no_zero_prices

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "data", "live_options")
MSK = "Europe/Moscow"
ASSETS = {"Si": "Si", "RTS": "RTS"}          # ticker -> ISS option ASSETCODE
N_SERIES = 2
SLOTS = ("11:00", "15:00", "18:30")         # schedule, MSK; a run is tagged with the nearest earlier slot
LATE_MINUTES = 20                           # later than this after its slot -> flagged as late (Mac was asleep)

SEC_COLS = ["SECID", "SHORTNAME", "OPTIONTYPE", "STRIKE", "LASTTRADEDATE", "CENTRALSTRIKE", "UNDERLYINGASSET",
            "PREVSETTLEPRICE", "SETTLEPRICE_CLR", "UNDERLYINGSETTLEPRICE", "PREVOPENPOSITION", "MINSTEP", "STEPPRICE"]
MD_COLS = ["BID", "OFFER", "SPREAD", "BIDDEPTHT", "OFFERDEPTHT", "NUMBIDS", "NUMOFFERS", "LAST", "OPEN", "HIGH",
           "LOW", "NUMTRADES", "VOLTODAY", "OPENPOSITION", "OICHANGE", "UPDATETIME", "TIME", "SYSTIME",
           "TRADE_SESSION_DATE"]


QUOTE_COLS = ("bid", "ask", "last", "open", "high", "low")


def now_msk():
    return pd.Timestamp.now(tz=MSK).tz_localize(None).floor("s")


def slot_of(ts):
    """(slot label, minutes late) for a run time: the latest slot at or before ts."""
    best = None
    for s in SLOTS:
        t = ts.normalize() + pd.Timedelta(s + ":00")
        if t <= ts:
            best = (s, int((ts - t).total_seconds() // 60))
    return best or ("pre-open", 0)


def board(asset):
    d = iss.get("engines/futures/markets/options/securities.json",
                {"iss.only": "securities,marketdata", "assets": asset})
    s, m = iss.table(d["securities"]), iss.table(d["marketdata"])
    df = s[[c for c in SEC_COLS if c in s]].merge(m[["SECID", *[c for c in MD_COLS if c in m]]], on="SECID")
    df["LASTTRADEDATE"] = pd.to_datetime(df.LASTTRADEDATE)
    return df


def nearest_series(df, today, n=N_SERIES):
    """Rows of the n nearest expiries that have not expired before today."""
    exps = sorted(e for e in df.LASTTRADEDATE.dropna().unique() if pd.Timestamp(e) >= today)[:n]
    return df[df.LASTTRADEDATE.isin(exps)].copy()


def futures_quotes(secids):
    out = {}
    for f in secids:
        d = iss.get(f"engines/futures/markets/forts/securities/{f}.json", {"iss.only": "marketdata"})
        m = iss.table(d["marketdata"])
        if not m.empty:
            r = m.iloc[0]
            px = lambda k: r.get(k) if pd.notna(r.get(k)) and r.get(k) > 0 else None
            out[f] = {"fut_bid": px("BID"), "fut_ask": px("OFFER"), "fut_last": px("LAST"),
                      "fut_systime": r.get("SYSTIME"), "fut_session": r.get("TRADE_SESSION_DATE")}
    return out


def snapshot(ticker, ts, force=False):
    """Frame of one snapshot, or (None, reason) when there is no session today."""
    df = board(ASSETS[ticker])
    if df.empty:
        return None, "empty option board"
    today = ts.normalize()
    rows = nearest_series(df, today)
    fut = futures_quotes(sorted(rows.UNDERLYINGASSET.dropna().unique()))
    sessions = {v["fut_session"] for v in fut.values()}
    if not force and str(today.date()) not in sessions:
        return None, f"no session today (futures session date {', '.join(map(str, sessions)) or '-'})"
    slot, late = slot_of(ts)
    rows = rows.rename(columns=str.lower).rename(columns={"offer": "ask", "systime": "iss_systime"})
    rows = no_zero_prices(rows, QUOTE_COLS)
    rows.loc[rows.bid.isna() | rows.ask.isna(), "spread"] = float("nan")
    for k in ("fut_bid", "fut_ask", "fut_last", "fut_systime"):
        rows[k] = rows.underlyingasset.map(lambda f: fut.get(f, {}).get(k))
    rows.insert(0, "snapshot_msk", ts)
    rows.insert(1, "slot", slot)
    rows.insert(2, "late_min", late)
    return rows, None


def append(path, df):
    """Add rows to a day file (rewritten whole: gzip files cannot be appended to safely)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        df = pd.concat([pd.read_csv(path), df.astype(object)], ignore_index=True)
    tmp = path + ".tmp"
    df.to_csv(tmp, index=False, compression="gzip")
    os.replace(tmp, path)


def git_commit(paths, ts):
    """Commit data/live_options only (today's files and any left uncommitted from missed evenings), and
    only when the repo is on main with no merge/rebase in progress. Never pushes: the data goes out with
    the next regular push."""
    paths = [OUT]
    git = lambda *a: subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True)
    gd = git("rev-parse", "--git-dir").stdout.strip()
    gd = gd if os.path.isabs(gd) else os.path.join(ROOT, gd)
    busy = [f for f in ("MERGE_HEAD", "REBASE_HEAD", "rebase-merge", "rebase-apply", "index.lock")
            if os.path.exists(os.path.join(gd, f))]
    branch = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if busy or branch != "main":
        print(f"git: skipped commit (branch {branch}, in progress: {', '.join(busy) or '-'})")
        return
    git("add", "--", *paths)
    r = git("commit", "-m", f"Live option quotes {ts.date()}", "--", *paths)
    print("git: " + (r.stdout.strip().splitlines()[0] if r.returncode == 0 else "nothing to commit"))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m strategies.data.record_options")
    ap.add_argument("--force", action="store_true", help="record even without a session today")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--commit", action="store_true", help="git-commit the day files afterwards")
    a = ap.parse_args(argv)
    ts = now_msk()
    if ts.dayofweek >= 5 and not a.force:
        print(f"{ts}: weekend, nothing to do")
        return 0
    written, failed = [], False
    for t in ASSETS:
        try:
            df, why = snapshot(t, ts, a.force)
        except iss.ISSUnavailable as e:
            print(f"{ts} {t}: ISS unavailable\n{e}", file=sys.stderr)
            failed = True
            continue
        if df is None:
            print(f"{ts} {t}: {why}, nothing written")
            continue
        path = os.path.join(a.out, t, f"{ts.date()}.csv.gz")
        append(path, df)
        written.append(path)
        exps = ", ".join(str(pd.Timestamp(e).date()) for e in sorted(df.lasttradedate.unique()))
        print(f"{ts} {t}: {len(df)} rows (expiries {exps}, slot {df.slot.iloc[0]}, "
              f"late {df.late_min.iloc[0]} min, two-sided {int((df.bid.notna() & df.ask.notna()).sum())}) "
              f"-> {path} ({os.path.getsize(path) / 1024:.0f} KB)")
    if a.commit and written and a.out == OUT:
        git_commit(written, ts)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
