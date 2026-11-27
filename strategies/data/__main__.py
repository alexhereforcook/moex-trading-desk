"""Futures history CLI.

    python3 -m strategies.data update [TICKER] [--force] [--no-hourly] [--offline]
                                                                         download/refresh, stitch, check
                                                                         (--offline: rebuild from the cache)
    python3 -m strategies.data check [TICKER]                            quality report from the cache
    python3 -m strategies.data show-roll TICKER [--k 3] [--days 5]       prices around rolls (+ HTML chart)
    python3 -m strategies.data options-probe [--dates ...]               research: option history coverage
    python3 -m strategies.data probe-day DATE [--market forts|options]   which SECIDs ISS lists on a date
    python3 -m strategies.data futoi [TICKER] [--offline] [--force]      open positions by participant group
                                                                         (FUTOI, Si/RTS/BR/GOLD/CNY): cache + check

Without TICKER the command runs for all tickers. Outputs:
    data/history/<TICKER>/          continuous_D.csv, weekend_D.csv, continuous_H.csv, weekend_H.csv, raw/
    data/history_meta/<TICKER>/     rolls.csv, contracts.csv, roll_config.json, check.txt (committed, for review),
                                    listed_expiries.json (ISS last trading dates of live contracts)
"""
import argparse
import json
import os
import sys

import pandas as pd

from . import continuous as C
from . import iss
from .contracts import SPECS, spec
from . import futoi as FUTOI
from . import history
from .history import contract_table, fetch_daily, fetch_hourly, listed_expiries, ticker_dir
from .quality import around_roll, report

HOLDOUT = pd.DateOffset(months=12)
HOURLY_LEAD_DAYS = 10            # hourly candles start this many days before a contract becomes front


def _read(path, **kw):
    return pd.read_csv(path, **kw) if os.path.exists(path) else pd.DataFrame()


def build(sp, daily, offline=False, min_n=None):
    """Contract table, chain, calibrated N, schedule and series start from daily contract frames."""
    meta = ticker_dir(sp.ticker, root=history.META)
    table = contract_table(daily, sp)
    listed = listed_expiries(table, os.path.join(meta, "listed_expiries.json"), offline=offline)
    table = contract_table(daily, sp, listed)
    ids, start_after, breaks = C.chain(table, sp)
    chained = {c: daily[c] for c in ids}
    exp = {c: table.expiry[c] for c in ids}
    last = max(df.index.max() for df in daily.values())
    # N is calibrated on rolls before the FIXED holdout lock (backtest.data.HOLDOUT_START), never on a window that
    # slides with new data (that would let holdout-window rolls into the calibration)
    from ..backtest.data import HOLDOUT_START
    holdout_start = min(last - HOLDOUT, HOLDOUT_START)
    crossings = C.roll_schedule(chained, exp, C.DEFAULT_N)        # crossovers do not depend on N
    n_data, pairs = C.calibrate_n(crossings, holdout_start)
    n = C.effective_n(n_data, min_n)
    sched = C.roll_schedule(chained, exp, n)
    start = C.chain_start(chained, start_after, n)
    return table, ids, start_after, breaks, chained, exp, n_data, n, pairs, sched, start, last, holdout_start


def update(ticker, force=False, hourly=True, offline=False, min_n=None):
    sp = spec(ticker)
    print(f"== {sp.ticker} ({sp.name}): daily history" + (" (offline, from cache)" if offline else ""))
    daily = fetch_daily(sp, force=force, offline=offline)
    if not daily:
        print("  no contracts found" + (" in the cache" if offline else " on ISS"))
        return
    table, ids, start_after, breaks, chained, exp, n_data, n, pairs, sched, start, last, holdout_start = \
        build(sp, daily, offline, min_n)
    if not ids:
        print("  no usable contract chain")
        return
    trunc = table[table.status == "truncated"]
    if len(trunc):
        print(f"  {len(trunc)} truncated contracts (ISS lost their rows after the code was reused): "
              f"{', '.join(trunc.index[:6])}{' ...' if len(trunc) > 6 else ''}")
    if breaks:
        print(f"  series starts after the last break ({breaks[-1][0]}: {breaks[-1][1]}), from {start.date()}")
    cont, wk = C.stitch_daily(chained, exp, sched, start)
    out = ticker_dir(sp.ticker)
    cont.to_csv(os.path.join(out, "continuous_D.csv"))
    wk.to_csv(os.path.join(out, "weekend_D.csv"))
    print(f"  {len(daily)} contracts, {len(ids)} in chain, N = {n} (data {n_data} on {pairs} pre-holdout pairs"
          f"{f', floor {min_n}' if min_n else ''}; live {max(n_data, C.LIVE_MIN_N)}), "
          f"{len(cont)} weekday bars {cont.index[0].date()} .. {cont.index[-1].date()}")

    if hourly:
        print(f"== {sp.ticker}: hourly candles")
        raw = ticker_dir(sp.ticker, "raw")
        candles = {}
        for cid, a, b in C.segments(sched, exp, start):
            df = daily[cid]
            frm = max(a, df.index.min()) - pd.Timedelta(days=HOURLY_LEAD_DAYS)
            candles[cid] = fetch_hourly(cid, frm, exp[cid], raw, secids=history.candle_secids(cid, raw),
                                        offline=offline)
        h, hw = C.stitch_hourly(candles, cont, wk)
        h.to_csv(os.path.join(out, "continuous_H.csv"), index=False)
        hw.to_csv(os.path.join(out, "weekend_H.csv"), index=False)

    meta = ticker_dir(sp.ticker, root=history.META)
    sched.to_csv(os.path.join(meta, "rolls.csv"), index=False, float_format="%.6g")
    table.assign(in_chain=table.index.isin(ids)).to_csv(os.path.join(meta, "contracts.csv"), date_format="%Y-%m-%d")
    config = {"n": n, "n_data": n_data, "min_n": min_n, "n_live": max(n_data, C.LIVE_MIN_N),
              "n_live_min": C.LIVE_MIN_N, "n_max": C.MAX_N, "calibration_pairs": pairs, "holdout_start": str(holdout_start.date()),
              "last_date": str(last.date()), "contracts": len(daily), "chain_contracts": len(ids),
              "truncated_contracts": int(len(trunc)),
              "series_start": str(cont.index[0].date()),
              "chain_break": f"{breaks[-1][0]}: {breaks[-1][1]}" if breaks else None,
              "rule": f"N weekday trading days before the front's last trading day; N = median lead of the "
                      f"sustained OI crossover (3-day volume if none) within {C.CROSS_WINDOW} trading days "
                      f"before expiry, pre-holdout pairs only, capped at {C.MAX_N}; the series uses "
                      f"max(N, --min-n); live trading uses n_live = max(N, {C.LIVE_MIN_N})"}
    with open(os.path.join(meta, "roll_config.json"), "w") as f:
        json.dump(config, f, indent=2)
    check(sp.ticker)


def _load(ticker):
    d = os.path.join(ticker_dir(ticker))
    cont = _read(os.path.join(d, "continuous_D.csv"), index_col="date", parse_dates=["date"])
    wk = _read(os.path.join(d, "weekend_D.csv"), index_col="date", parse_dates=["date"])
    h = _read(os.path.join(d, "continuous_H.csv"), parse_dates=["begin", "trading_date"])
    hw = _read(os.path.join(d, "weekend_H.csv"), parse_dates=["begin", "trading_date"])
    sched = _read(os.path.join(history.META, ticker, "rolls.csv"),
                  parse_dates=["front_expiry", "roll_date", "gap_ref_date", "oi_cross_date"])
    return cont, wk, h, hw, sched


def check(ticker):
    sp = spec(ticker)
    cont, wk, h, hw, sched = _load(sp.ticker)
    if cont.empty:
        print(f"{sp.ticker}: no cached data, run update first")
        return
    others = pd.DatetimeIndex([])
    for t in SPECS:
        if t != sp.ticker:
            o = _load(t)[0]
            others = others.union(o.index)
    with open(os.path.join(history.META, sp.ticker, "roll_config.json")) as f:
        config = json.load(f)
    text = report(sp.ticker, cont, wk, h, hw, sched, config, others)
    with open(os.path.join(ticker_dir(sp.ticker, root=history.META), "check.txt"), "w") as f:
        f.write(text + "\n")
    print(text)
    print()


def show_roll(ticker, k=3, days=5, html=True):
    sp = spec(ticker)
    cont, _, _, _, sched = _load(sp.ticker)
    if cont.empty or sched.empty:
        print(f"{sp.ticker}: no cached data, run update first")
        return
    daily = fetch_daily(sp, offline=True)
    sched = sched[sched.roll_date.isin(cont.index)]
    picks = sched.iloc[sorted({round(i * (len(sched) - 1) / max(k - 1, 1)) for i in range(k)})]   # spread over history
    tables = []
    for r in picks.itertuples():
        t = around_roll(cont, daily, r, days)
        tables.append((r, t))
        print(f"\n{sp.ticker}: {r.front} -> {r.next}, roll {r.roll_date.date()}, gap {r.gap_add:+g} "
              f"({r.gap_source}, ref {r.gap_ref_date.date() if pd.notna(r.gap_ref_date) else '-'})")
        print(t.to_string(float_format=lambda v: f"{v:,.2f}"))
    if html:
        path = os.path.join(ticker_dir(sp.ticker), "rolls.html")
        _write_html(path, sp.ticker, tables)
        print(f"\nchart: {path}")


def _write_html(path, ticker, tables):
    divs, scripts = [], []
    for i, (r, t) in enumerate(tables):
        x = [d.strftime("%Y-%m-%d") for d in t.index]
        traces = [{"x": x, "y": t[c].where(t[c].notna(), None).tolist(), "name": n, "mode": "lines+markers"}
                  for c, n in (("front", r.front), ("next", r.next), ("cont_add", "continuous (additive)"))]
        layout = {"title": f"{r.front} -> {r.next}, roll {r.roll_date.date()}", "paper_bgcolor": "#000",
                  "plot_bgcolor": "#000", "font": {"family": "IBM Plex Mono, monospace", "color": "#ffb000"},
                  "shapes": [{"type": "line", "x0": r.roll_date.strftime("%Y-%m-%d"),
                              "x1": r.roll_date.strftime("%Y-%m-%d"), "yref": "paper", "y0": 0, "y1": 1,
                              "line": {"color": "#666", "dash": "dot"}}]}
        divs.append(f'<div id="c{i}" style="height:360px"></div>')
        scripts.append(f"Plotly.newPlot('c{i}', {json.dumps(traces)}, {json.dumps(layout)});")
    with open(path, "w") as f:
        f.write(f"""<!doctype html><meta charset="utf-8"><title>{ticker} rolls</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<body style="background:#000;margin:16px">{''.join(divs)}<script>{''.join(scripts)}</script></body>""")


def futoi_cmd(tickers, offline=False, force=False):
    """Download (or rebuild) FUTOI per ticker, then the quality check against the futures calendar,
    expiries and per-contract open interest."""
    if not offline:
        iss.ping()
    for t in tickers:
        print(f"== FUTOI {t}")
        if offline:
            d = FUTOI.build_daily(FUTOI.load_raw(t))
            d.to_csv(os.path.join(FUTOI.ROOT, t, "daily.csv"))
        else:
            d = FUTOI.update(t, force=force)
        cont = _read(os.path.join(history.HISTORY, t, "continuous_D.csv"), index_col="date", parse_dates=["date"])
        rolls = _read(os.path.join(history.META, t, "rolls.csv"))
        expiries = list(rolls.front_expiry) if len(rolls) else []
        out = FUTOI.check(t, d, futures_dates=cont.index if len(cont) else None, expiries=expiries,
                          raw=FUTOI.load_raw(t))
        try:
            contracts = fetch_daily(spec(t), offline=True, log=lambda *x: None)
            cov = FUTOI.coverage_vs_contracts(t, d, contracts)
            if len(cov):
                out["lines"].append(f"  FUTOI total OI / (sum of per-contract ISS OI / 2, all expiries): median {cov['50%']:.3f}, "
                                    f"p25 {cov['25%']:.3f}, p75 {cov['75%']:.3f}, min {cov['min']:.3f}, max {cov['max']:.3f} "
                                    f"over {int(cov['count'])} dates")
        except Exception as e:                               # the coverage line is informative only
            out["lines"].append(f"  coverage vs per-contract OI: not computed ({e})")
        path = FUTOI.write_check(t, out)
        print("\n".join(out["lines"]))
        print(f"check: {path}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m strategies.data", description="Futures history")
    sub = ap.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("update")
    u.add_argument("ticker", nargs="?")
    u.add_argument("--force", action="store_true", help="ignore the daily cache")
    u.add_argument("--no-hourly", action="store_true")
    u.add_argument("--offline", action="store_true", help="no downloads: rebuild from the cache")
    u.add_argument("--min-n", type=int, default=None,
                   help="floor for the roll lead N (default: N from data; live uses at least "
                        f"{C.LIVE_MIN_N}, stored as n_live)")
    c = sub.add_parser("check")
    c.add_argument("ticker", nargs="?")
    s = sub.add_parser("show-roll")
    s.add_argument("ticker")
    s.add_argument("--k", type=int, default=3, help="number of rolls to show")
    s.add_argument("--days", type=int, default=5)
    s.add_argument("--no-html", action="store_true")
    o = sub.add_parser("options-probe")
    o.add_argument("--dates", nargs="*", help="YYYY-MM-DD; default: two per year plus the last two weeks")
    pd_ = sub.add_parser("probe-day", help="list the SECIDs ISS has on one date (diagnostics)")
    pd_.add_argument("date")
    pd_.add_argument("--market", choices=("forts", "options"), default="forts")
    pd_.add_argument("--max-pages", type=int, default=400)
    fo = sub.add_parser("futoi", help="FUTOI open positions by group: download to data/history/futoi + check")
    fo.add_argument("ticker", nargs="?")
    fo.add_argument("--offline", action="store_true", help="no downloads: rebuild daily.csv and the check")
    fo.add_argument("--force", action="store_true", help="download complete months again")
    a = ap.parse_args(argv)

    if a.cmd == "futoi":
        try:
            futoi_cmd([a.ticker] if a.ticker else list(FUTOI.CODES), offline=a.offline, force=a.force)
        except iss.ISSUnavailable as e:
            sys.exit(f"\n{e}")
        return
    tickers = [a.ticker] if getattr(a, "ticker", None) else list(SPECS)
    try:
        if a.cmd == "update":
            if not a.offline:
                iss.ping()
            for t in tickers:
                update(t, force=a.force, hourly=not a.no_hourly, offline=a.offline, min_n=a.min_n)
        elif a.cmd == "check":
            for t in tickers:
                check(t)
        elif a.cmd == "show-roll":
            show_roll(a.ticker, a.k, a.days, html=not a.no_html)
        elif a.cmd == "options-probe":
            from .options_probe import run
            iss.ping()
            run(a.dates)
        elif a.cmd == "probe-day":
            from .options_probe import probe_day
            iss.ping()
            probe_day(pd.Timestamp(a.date), a.market, a.max_pages)
    except iss.ISSUnavailable as e:
        sys.exit(f"\n{e}")


if __name__ == "__main__":
    main()
