"""Background jobs: rebuild options data for an asset and mark the paper trade.

Engine scripts run as separate processes, exactly as from a terminal,
and their output is streamed line by line into a log the UI shows live.
"""
import subprocess
import sys
import threading
import time
import uuid

import os

from .vol_api import ENGINE

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PIPELINE = [
    ("Downloading option board and candles from ISS (5–10 min)", "fetch_moex.py"),
    ("Forwards, Black-76 IV, SVI smoothing", "model.py"),
    ("Realized volatility vs IV", "realized.py"),
]

SKIP_REST = 3      # a step exits with this code: nothing to do (e.g. market closed), stop without an error

_jobs = {}
_lock = threading.Lock()


def _run(job, steps):
    job["status"] = "running"
    for i, step in enumerate(steps):
        title, cmd = step[0], step[1]
        cwd = step[2] if len(step) > 2 else ENGINE
        job["step"], job["step_title"] = i + 1, title
        job["log"].append(f"▶ {title}")
        p = subprocess.Popen([sys.executable, "-u", *cmd], cwd=cwd, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, bufsize=1)
        for line in p.stdout:
            job["log"].append(line.rstrip())
            del job["log"][:-400]
        code = p.wait()
        if code == SKIP_REST:
            job["warning"] = "market closed: last snapshot kept, nothing rebuilt"
            job["log"].append(f"⚠ {job['warning']} (remaining steps skipped)")
            break
        if code != 0:
            job["status"] = "error"
            job["log"].append(f"✖ step failed (exit code {p.returncode})")
            job["finished"] = time.time()
            return
    job["status"] = "done"
    job["log"].append("✔ done")
    job["finished"] = time.time()


def busy():
    return next((j for j in _jobs.values() if j["status"] in ("queued", "running")), None)


def start(kind, title, steps):
    with _lock:
        b = busy()
        if b:
            return b, False          # ISS dislikes parallel downloads — one job at a time
        jid = uuid.uuid4().hex[:8]
        job = dict(id=jid, kind=kind, title=title, status="queued", step=0, steps=len(steps),
                   step_title="", log=[], started=time.time(), finished=None)
        _jobs[jid] = job
    threading.Thread(target=_run, args=(job, steps), daemon=True).start()
    return job, True


def rebuild(key):
    return start("rebuild", f"Rebuild {key}", [(t, [c, key]) for t, c in PIPELINE])


def mark_paper():
    return start("paper", "Mark paper trade", [("Live quotes and P&L", ["paper_trade/track.py"])])


def backtest(strategy, ticker, tf):
    """Full validation protocol as a background job (python3 -m strategies.backtest protocol ...)."""
    return start("backtest", f"Backtest {strategy} {ticker} {tf}",
                 [(f"Protocol: {strategy} {ticker} {tf} (8 checks, Monte Carlo; 1-3 min)",
                   ["-m", "strategies.backtest", "protocol", strategy, ticker, "--tf", tf], ROOT)])


def futoi(tickers):
    """FUTOI download up to the free-feed horizon (today - 14 days) + quality check, one ticker after another."""
    return start("futoi", "Update FUTOI " + " ".join(tickers),
                 [(f"FUTOI {t}: download to data/history/futoi + check", ["-m", "strategies.data", "futoi", t], ROOT)
                  for t in tickers])


def get(jid):
    return _jobs.get(jid)
