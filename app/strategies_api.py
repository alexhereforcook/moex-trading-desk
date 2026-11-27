"""Strategies tab: status list from strategies/STATUS.md, protocol reports (strategies/reports/*.json),
holdout results (strategies/preregistration/*.md + *.result.json). Nothing is computed here: the UI only
shows what the backtester wrote."""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STRAT = os.path.join(ROOT, "strategies")
STATUS = os.path.join(STRAT, "STATUS.md")
REPORTS = os.path.join(STRAT, "reports")
PREREG = os.path.join(STRAT, "preregistration")
STATUSES = ("wip", "archived", "provisional", "paper", "live")


def slug(strategy, ticker, tf):
    return f"{strategy}_{ticker}_{tf}"


def parse_status(path=None):
    """Rows of the status table: [{key, strategy, ticker, tf, slug, status, since, note}]."""
    path = path or STATUS
    rows = []
    if not os.path.exists(path):
        return rows
    for line in open(path, encoding="utf-8"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4 or not line.lstrip().startswith("|") or cells[0] in ("Key", "") or set(cells[0]) <= {"-"}:
            continue
        parts = cells[0].split()
        if len(parts) != 3:
            continue
        status = cells[1].lower()
        rows.append({"key": cells[0], "strategy": parts[0], "ticker": parts[1], "tf": parts[2],
                     "slug": slug(*parts), "status": status if status in STATUSES else "unknown",
                     "since": cells[2], "note": cells[3]})
    return rows


def _report(sl):
    path = os.path.join(REPORTS, sl + ".json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def _holdouts():
    """{slug: {prereg, criteria, result}} from preregistration files."""
    out = {}
    if not os.path.isdir(PREREG):
        return out
    for name in sorted(os.listdir(PREREG), key=str.lower):          # x.md before x_v1.1.md: latest wins
        if not name.endswith(".md"):
            continue
        text = open(os.path.join(PREREG, name), encoding="utf-8").read()
        m = re.search(r"```json\n(.*?)\n```", text, re.S)
        if not m:
            continue
        pre = json.loads(m.group(1))
        if not all(k in pre for k in ("strategy", "ticker", "tf", "holdout_start")):
            continue                     # not a single-ticker holdout preregistration (pooled protocol run, paper test)
        res_path = os.path.join(PREREG, name.replace(".md", ".result.json"))
        res = json.load(open(res_path)) if os.path.exists(res_path) else None
        key = slug(pre["strategy"], pre["ticker"], pre["tf"])
        prev = out.get(key)
        out[key] = {
            "prereg_file": f"strategies/preregistration/{name}", "frozen": {k: pre.get(k) for k in
            ("version", "params", "data_sha256", "holdout_start", "holdout_end")},
            "criteria": pre.get("criteria"), "result": res,
            "previous": ([{k: prev[k] for k in ("prereg_file", "frozen", "result")}] + prev.get("previous", [])) if prev else []}
    return out


def summary_list():
    hold = _holdouts()
    items = []
    for row in parse_status():
        rep = _report(row["slug"])
        item = dict(row, has_report=rep is not None, holdout=(hold.get(row["slug"]) or {}).get("result"))
        if rep:
            checks = rep["checks"]
            item.update(passed=rep["passed"], checks_passed=sum(c["pass"] for c in checks.values()),
                        checks_total=len(checks), sharpe=rep["metrics"]["sharpe"],
                        oos_sharpe=_sharpe_of(rep), max_dd=rep["metrics"]["max_dd"],
                        regime_red_flag=rep["regime_red_flag"], generated=rep["generated"])
        items.append(item)
    return items


def _sharpe_of(rep):
    """OOS Sharpe as written in the walk-forward check detail (single source of truth: the report)."""
    m = re.search(r"OOS Sharpe (-?[\d.]+)", rep["checks"].get("3_walk_forward", {}).get("detail", ""))
    return float(m.group(1)) if m else None


def detail(sl):
    rows = {r["slug"]: r for r in parse_status()}
    if sl not in rows:
        raise KeyError(sl)
    return {"status": rows[sl], "report": _report(sl), "holdout": _holdouts().get(sl)}


def available():
    """Strategies the backtester knows and the tickers/timeframes it accepts."""
    from strategies.backtest.config import INSTRUMENTS
    from strategies.examples import STRATEGIES
    return {"strategies": sorted(STRATEGIES), "tickers": sorted(INSTRUMENTS), "tfs": ["D", "H"]}
