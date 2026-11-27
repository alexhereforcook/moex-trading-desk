"""T-Invest SANDBOX command line (production is refused by the adapter).

    python3 -m strategies.broker check              sandbox reachable, token accepted, accounts count
    python3 -m strategies.broker setup [--rub N]    open (or reuse) a sandbox account, fund it to N RUB (1,000,000)
    python3 -m strategies.broker front              current Si front contract
    python3 -m strategies.broker reconcile [--weeks 4]
                                                    T-Invest vs ISS hourly candles of the Si front
                                                    -> strategies/reports/tinvest_vs_iss_Si_H.md
    python3 -m strategies.broker positions          READ ONLY: RUB, futures positions, open orders, recent operations
    python3 -m strategies.broker close [--yes]      flatten futures positions at market (plan only without --yes)
    python3 -m strategies.broker test-order         buy then sell 1 Si at market in the sandbox; refuses if a position
                                                    or open order exists; fixed order ids per day (never buys twice)
                                                    -> strategies/reports/tinvest_sandbox_test_order.md
The token comes from .env (TINVEST_SANDBOX_TOKEN) and is never printed. Account and order ids are not printed
or written to reports.
"""
import argparse
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import pandas as pd

from ..backtest.config import instrument
from ..backtest.report import REPORTS
from . import ops
from . import reconcile as R
from .expiry import iss_last_trade_date, roll_n_live
from .tinvest import Sandbox, TInvestError, front_si, live_front_si, q


def _front(sb):
    f = front_si(sb.futures())
    return f, f.get("uid") or f.get("figi")


def _fills(resp):
    return {"status": resp.get("executionReportStatus"), "lots_executed": int(resp.get("lotsExecuted", 0) or 0),
            "price_points": q(resp.get("executedOrderPrice")), "total_rub": q(resp.get("totalOrderAmount")),
            "commission_initial": q(resp.get("initialCommission")), "commission_executed": q(resp.get("executedCommission"))}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m strategies.broker")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    s = sub.add_parser("setup")
    s.add_argument("--rub", type=float, default=1_000_000)
    sub.add_parser("front")
    r = sub.add_parser("reconcile")
    r.add_argument("--weeks", type=int, default=4)
    sub.add_parser("test-order")
    sub.add_parser("positions")
    cl = sub.add_parser("close")
    cl.add_argument("--yes", action="store_true", help="really send the orders (default: show the plan only)")
    a = ap.parse_args(argv)
    try:
        sb = Sandbox()
        if a.cmd == "check":
            print(f"sandbox OK, {len(sb.accounts())} sandbox account(s)")
        elif a.cmd == "setup":
            _, bal = sb.ensure_account(a.rub)
            print(f"sandbox account ready, RUB balance {bal:,.2f}")
        elif a.cmd == "front":
            ins = sb.futures()
            f = front_si(ins)
            lt = iss_last_trade_date(f["ticker"])
            print(f"Si exchange front: {f['ticker']} lot {f.get('lot')} step {q(f.get('minPriceIncrement'))} "
                  f"class {f.get('classCode')}")
            print(f"  last trading day (ISS LASTTRADEDATE): {lt.date() if lt is not None else 'NOT FOUND'}; "
                  f"T-Invest expirationDate {f['expirationDate']} (settlement, not used for rolls)")
            n_live = roll_n_live("Si")
            hold, hlt, rd = live_front_si(ins, iss_last_trade_date, n_live=n_live)
            print(f"  contract to hold today: {hold['ticker']} (last trading day {hlt.date()}, roll to the next "
                  f"contract on {rd.date()}, n_live {n_live})")
        elif a.cmd == "reconcile":
            f, iid = _front(sb)
            now = datetime.now(timezone.utc)
            start = (now - timedelta(weeks=a.weeks)).replace(minute=0, second=0, microsecond=0)
            ti = sb.candles(iid, start, now)
            ix = R.iss_hourly(f["ticker"], start + timedelta(hours=3), now + timedelta(hours=3))
            tick = instrument("Si").tick
            cutoff = (pd.Timestamp(now).tz_localize(None) + timedelta(hours=3)).floor("h") - timedelta(hours=1)
            start_msk = pd.Timestamp(start).tz_convert("UTC").tz_localize(None) + timedelta(hours=3)
            out, merged = R.compare(ti, ix, tick=tick, cutoff=cutoff, start=start_msk)
            path = os.path.join(REPORTS, "tinvest_vs_iss_Si_H.md")
            with open(path, "w") as fh:
                fh.write(R.report_md(out, merged, f["ticker"], tick))
            print({k: out[k] for k in ("tinvest", "iss", "matched", "only_tinvest", "only_iss")})
            print({c: out[c] for c in R.PRICES}, out["volume"])
            print(f"report: {path}")
        elif a.cmd == "positions":
            print("\n".join(ops.overview(sb)))
        elif a.cmd == "close":
            lines = ops.close_all(sb, yes=a.yes)
            print("\n".join(lines) if lines else "no futures positions: nothing to close")
            if lines and not a.yes:
                print("plan only, nothing sent: rerun with --yes to send these orders")
        elif a.cmd == "test-order":
            r = ops.test_order(sb)
            buy, sell = _fills(r["buy"]), _fills(r["sell"])
            lines = [f"# T-Invest sandbox test order: buy and sell 1 {r['ticker']}\n",
                     f"Run {r['time']} UTC, market orders, sandbox only (orders never reach the exchange; fills and "
                     "fees come from the sandbox emulator, not from our broker tariff).\n",
                     "| leg | status | lots | price, points | amount, RUB | commission initial | commission executed |",
                     "|---|---|---|---|---|---|---|"]
            for leg, x in (("buy", buy), ("sell", sell)):
                lines.append(f"| {leg} | {x['status']} | {x['lots_executed']} | {x['price_points']:g} | {x['total_rub']:,.2f} | "
                             f"{x['commission_initial']:.2f} | {x['commission_executed']:.2f} |")
            bal, bal2 = r["balance_before"], r["balance_after"]
            lines += ["", f"RUB balance before {bal:,.2f}, after {bal2:,.2f} (change {bal2 - bal:+,.2f}).", "",
                      "Operations reported by the sandbox:", ""]
            if r["operations_error"]:
                lines.append(f"(not available: {r['operations_error']})")
            else:
                lines += ["| type | RUB | price | qty |", "|---|---|---|---|"]
                lines += [f"| {o.get('operationType') or o.get('type')} | {q(o.get('payment')):+,.2f} | {q(o.get('price')):g} | "
                          f"{o.get('quantity')} |" for o in r["operations"]]
            path = os.path.join(REPORTS, "tinvest_sandbox_test_order.md")
            with open(path, "w") as fh:
                fh.write("\n".join(lines) + "\n")
            print("\n".join(lines))
            print(f"report: {path}")
    except TInvestError as e:
        sys.exit(f"T-Invest sandbox error: {e}")


if __name__ == "__main__":
    main()
