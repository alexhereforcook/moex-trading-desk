"""Futures backtester CLI.

    python3 -m strategies.backtest protocol STRATEGY TICKER [--tf D|H] [--sizing vol|fixed] [--random 1000]
                                            full validation protocol, report in strategies/reports/
    python3 -m strategies.backtest final STRATEGY TICKER [--tf D|H]
                                            the one holdout run of this strategy version (logged)
    python3 -m strategies.backtest portfolio [--random 1000]
                                            trend portfolio (I-003) vs Donchian Si H, pre-holdout data only
    python3 -m strategies.backtest futoi [--random 1000]
                                            I-004 FUTOI retail extremes, pooled over 5 futures, pinned by its
                                            preregistration (pre-holdout data only)
    python3 -m strategies.backtest commission  Donchian Si H with a % of notional commission (diagnostic)
    python3 -m strategies.backtest consistency
                                            Donchian Si H backtest vs live rules (candle set, roll), diagnostic
    python3 -m strategies.backtest list     available strategies
"""
import argparse
import json
import re
import sys

from ..examples import STRATEGIES
from . import report
from .data import HoldoutLocked
from .protocol import final_run, run_protocol


def _strategy(name):
    if name not in STRATEGIES:
        sys.exit(f"unknown strategy {name}; available: {', '.join(STRATEGIES)}")
    return STRATEGIES[name]()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m strategies.backtest")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("protocol", "final"):
        p = sub.add_parser(c)
        p.add_argument("strategy")
        p.add_argument("ticker")
        p.add_argument("--tf", choices=("D", "H"), default="D")
        p.add_argument("--sizing", choices=("vol", "fixed"), default="vol",
                       help="vol: 12%% vol target on a fixed account (default); fixed: 1 contract per signal")
        if c == "protocol":
            p.add_argument("--random", type=int, default=1000)
        else:
            p.add_argument("--replay", action="store_true",
                           help="recompute an already-logged holdout run for reporting (no new log entry)")
            p.add_argument("--prereg", help="preregistration .md with a ```json block: pins version, params and data, "
                                            "and holds the success criteria evaluated after the run")
    sub.add_parser("list")
    pp = sub.add_parser("portfolio")
    pp.add_argument("--random", type=int, default=1000)
    pp.add_argument("--noise", type=int, default=1000)
    sub.add_parser("consistency")
    sub.add_parser("commission")
    fp = sub.add_parser("futoi")
    fp.add_argument("--random", type=int, default=1000)
    fp.add_argument("--noise", type=int, default=1000)
    a = ap.parse_args(argv)
    if a.cmd == "commission":
        from . import commission
        o = commission.evaluate()
        print(o["rows"][["label", "sharpe", "cagr", "max_dd", "trades", "cost_per_year"]].to_string(index=False))
        print("breakeven (Sharpe 0.3 / 0):", o["breakeven"])
        print(f"report: {commission.write(o)}")
        return
    if a.cmd == "consistency":
        from . import consistency
        o = consistency.evaluate()
        print(o["rows"][["label", "sharpe", "sharpe_stress", "cagr", "max_dd", "trades"]].to_string(index=False))
        print(f"report: {consistency.write(o)}")
        return
    if a.cmd == "futoi":
        from ..positioning import evaluate as fe, report as fr
        o = fe.evaluate(n_random=a.random, n_noise=a.noise)
        path = fr.write(o)
        for c in o["criteria"]:
            print(f"  {'PASS' if c['pass'] else 'FAIL'}  {c['name']}: {c['value']}")
        print("VERDICT:", o["verdict"])
        res = fe.PREREG.replace(".md", ".result.json")
        with open(res, "w") as f:
            json.dump({"version": o["version"], "data_sha256": o["data_sha256"], "start": o["start"], "end": o["end"],
                       "sharpe": o["M"]["m"]["sharpe"], "dsr": o["dsr"], "n_trials": o["n_trials"],
                       "criteria": [{"name": c["name"], "value": c["value"], "pass": c["pass"]} for c in o["criteria"]],
                       "verdict": o["verdict"]}, f, indent=2, default=lambda v: v.item() if hasattr(v, "item") else str(v))
        print(f"report: {path}\nresult: {res}")
        return
    if a.cmd == "portfolio":
        from . import portfolio_eval, portfolio_report
        o = portfolio_eval.evaluate(n_random=a.random, n_noise=a.noise)
        path = portfolio_report.write(o)
        print(o["verdict"])
        print(f"report: {path}")
        return
    if a.cmd == "list":
        for k, v in STRATEGIES.items():
            print(f"{k:16s} params {v.params}  grid {v.grid}")
        return
    if a.cmd == "protocol":
        out = run_protocol(_strategy(a.strategy), a.ticker, a.tf, n_random=a.random, sizing=a.sizing)
        path = report.write(out)
        print(f"{a.strategy} {a.ticker} {a.tf}: {'PASS' if out['passed'] else 'FAIL'}"
              + ("  [regime red flag]" if out["regime_red_flag"] else ""))
        for k, c in out["checks"].items():
            print(f"  {report.NAMES[k]:28s} {'PASS' if c['pass'] else 'FAIL'}  {c['detail']}")
        print(out["regimes"].to_string(index=False, float_format=lambda v: f"{v:.2f}"))
        print(f"report: {path}")
    else:
        pre = None
        strat = _strategy(a.strategy)
        if a.prereg:
            pre = json.loads(re.search(r"```json\n(.*?)\n```", open(a.prereg).read(), re.S).group(1))
            if pre.get("candles") == "keep_mask":           # v1.1: candle set is part of the version
                from ..data.sessions import candle_rule_tag
                strat.version_extra = candle_rule_tag()
        try:
            m = final_run(strat, a.ticker, a.tf, sizing=a.sizing, replay=a.replay,
                          expect={k: pre[k] for k in ("version", "params", "data_sha256")} if pre else None)
        except HoldoutLocked as e:
            sys.exit(str(e))
        n, st = m["normal"], m["stress"]
        print(f"holdout {n['start']}..{n['end']} {m['params']} version {m['version']}: Sharpe {n['sharpe']:.2f} "
              f"(stress slippage {st['sharpe']:.2f}), return {n['cagr']:+.1%}, max DD {n['max_dd']:.1%} "
              f"(stress {st['max_dd']:.1%}), {n["trades"]} trades" + (" (replay, not logged again)" if a.replay else " (logged in strategies/holdout_log.csv)"))
        if pre:
            c = pre["criteria"]
            res = {"Sharpe after costs with stress slippage > %g" % c["min_sharpe_stress"]: st["sharpe"] > c["min_sharpe_stress"],
                   "max drawdown (stress) not worse than %.1f%%" % (100 * c["max_drawdown"]): st["max_dd"] >= c["max_drawdown"],
                   "round trips >= %d" % c["min_trades"]: n["trades"] >= c["min_trades"]}
            for k, v in res.items():
                print(f"  {'PASS' if v else 'FAIL'}  {k}")
            print("HOLDOUT VERDICT:", "PASS" if all(res.values()) else "FAIL")
            out_path = a.prereg.replace(".md", ".result.json")
            with open(out_path, "w") as f:
                json.dump({"params": m["params"], "version": m["version"], "holdout_start": m["holdout_start"],
                           "holdout_end": n["end"], "replay": a.replay,
                           "normal": {k: n[k] for k in ("sharpe", "cagr", "max_dd", "trades", "vol")},
                           "stress": {k: st[k] for k in ("sharpe", "cagr", "max_dd")},
                           "criteria": [{"name": k, "pass": bool(v)} for k, v in res.items()],
                           "verdict": "PASS" if all(res.values()) else "FAIL"}, f, indent=2)
            print(f"result: {out_path}")


if __name__ == "__main__":
    main()
