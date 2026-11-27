"""Trial log (strategies/journal.csv) and holdout log (strategies/holdout_log.csv).

Every evaluation of a strategy is a trial: the main run, every point of the robustness grid and every
walk-forward selection. The Deflated Sharpe counts trials over the whole *family* of the idea
(strategies/IDEAS.md): every distinct (strategy, ticker, timeframe, parameters incl. sizing) any strategy of
the family was ever evaluated on, all versions. Trying the
same idea on another ticker or timeframe is another trial and costs significance.
"""
import csv
import hashlib
import inspect
import json
import os
from datetime import datetime

import pandas as pd

from .. import ideas

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOURNAL = os.path.join(ROOT, "journal.csv")
HOLDOUT_LOG = os.path.join(ROOT, "holdout_log.csv")
COLS = ["time", "strategy", "version", "params_hash", "params", "ticker", "tf", "kind", "start", "end",
        "sharpe", "trades", "cost_mult"]
HOLDOUT_COLS = ["time", "strategy", "version", "params_hash", "params", "ticker", "tf", "start", "end",
                "sharpe", "cagr", "max_dd", "trades"]


def params_hash(params):
    return hashlib.sha1(json.dumps(params, sort_keys=True, default=str).encode()).hexdigest()[:10]


def version(strategy):
    """Hash of the strategy's source code: any code change is a new version."""
    src = inspect.getsource(type(strategy)) + getattr(strategy, "version_extra", "")
    return hashlib.sha1(src.encode()).hexdigest()[:10]


def _append(path, cols, rows):
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in cols})


def log_trials(strategy, ticker, tf, kind, entries, path=None):
    """entries: [(params, start, end, sharpe, trades, cost_mult)]"""
    now = datetime.now().isoformat(timespec="seconds")
    rows = [{"time": now, "strategy": strategy.name, "version": version(strategy), "params_hash": params_hash(p),
             "params": json.dumps(p, sort_keys=True), "ticker": ticker, "tf": tf, "kind": kind, "start": a, "end": b,
             "sharpe": round(s, 4), "trades": n, "cost_mult": c} for p, a, b, s, n, c in entries]
    _append(path or JOURNAL, COLS, rows)


def read(path=None):
    path = path or JOURNAL
    return pd.read_csv(path) if os.path.exists(path) else pd.DataFrame(columns=COLS)


def trials(strategy_name, ticker=None, tf=None, path=None, ideas_path=None):
    """(number of distinct trials, their full-period Sharpes). A trial is a distinct (strategy, ticker, tf,
    params); by default over the whole family of the strategy's idea (strategies/IDEAS.md): every strategy of
    the family, every ticker and timeframe it was tried on."""
    names = ideas.family_strategies(ideas.family_of(strategy_name, ideas_path), ideas_path)
    j = read(path)
    j = j[(j.strategy.isin(names)) & (j.kind.isin(["main", "grid"])) & (j.cost_mult == 1.0)]
    if ticker:
        j = j[j.ticker == ticker]
    if tf:
        j = j[j.tf == tf]
    if j.empty:
        return 0, []
    last = j.drop_duplicates(["strategy", "ticker", "tf", "params_hash"], keep="last")
    return int(len(last)), last.sharpe.astype(float).tolist()


def holdout_used(strategy, params, ticker, tf, path=None):
    h = read(path or HOLDOUT_LOG)
    if h.empty:
        return False
    return bool(((h.strategy == strategy.name) & (h.version == version(strategy))
                 & (h.params_hash == params_hash(params)) & (h.ticker == ticker) & (h.tf == tf)).any())


def log_holdout(strategy, params, ticker, tf, start, end, m, path=None):
    _append(path or HOLDOUT_LOG, HOLDOUT_COLS, [{
        "time": datetime.now().isoformat(timespec="seconds"), "strategy": strategy.name,
        "version": version(strategy), "params_hash": params_hash(params), "params": json.dumps(params, sort_keys=True),
        "ticker": ticker, "tf": tf, "start": start, "end": end, "sharpe": round(m["sharpe"], 4),
        "cagr": round(m["cagr"], 4), "max_dd": round(m["max_dd"], 4), "trades": m["trades"]}])
