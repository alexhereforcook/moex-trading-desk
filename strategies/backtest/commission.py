"""Donchian Si H v1.1 with a percentage-of-notional commission (diagnostic, pre-holdout, journal kind "diagnostic").

The T-Invest sandbox charged 41.65 RUB per Si contract per side on 2026-11-16 (buy 83306 / sell 83305), i.e. 0.05%
of the notional, against 0.45 RUB broker + ~1.0 RUB exchange fee in the backtest model. Here the per-contract fixed
fees are replaced by pct x notional (open price of the execution bar x point value); slippage stays 1 tick (and the
ATR stress variant). Rolls (both legs) and vol-target resizes are traded contracts in the engine, so they pay the
commission too. Nothing is chosen from this: same strategy, same parameters.

    python3 -m strategies.backtest commission
"""
import os

import numpy as np
import pandas as pd

from ..examples.donchian import Donchian
from . import journal
from .config import ACCOUNT_RUB, SLIP_ATR_K, SLIPPAGE_TICKS, TRADING_DAYS, instrument
from .data import load_bars, strategy_view
from .engine import Prepared, simulate
from .metrics import summary
from .report import REPORTS
from .sizing import stress_slippage, vol_target_contracts

PCTS = (0.0001, 0.00025, 0.0005, 0.001, 0.0015, 0.002)   # % of notional per side; 0.05% = the sandbox
SANDBOX_PCT = 0.0005
REAL_FIXED = 4.30                              # RUB per contract and side: Finam 0.45 + MOEX taker fee 3.85 (unverified)
PARAMS = {"entry": 40, "exit": 20}


def pct_prep(bars, inst, pct, account=ACCOUNT_RUB, slip_points=None):
    """Prepared arrays with cost per contract = pct x notional + slippage (no fixed broker/exchange fee)."""
    p = Prepared(bars, inst, account=account, slip_points=slip_points)
    price = bars.open.fillna(bars.mark).to_numpy(float)
    slip = SLIPPAGE_TICKS * inst.tick if slip_points is None else np.asarray(slip_points, float)
    p.cost_per_contract = pct * price * p.pv + slip * p.pv
    return p


def fixed_prep(bars, inst, fee, account=ACCOUNT_RUB, slip_points=None):
    """Prepared arrays with cost per contract = fixed fee (broker + exchange, RUB) + slippage."""
    p = Prepared(bars, inst, account=account, slip_points=slip_points)
    slip = SLIPPAGE_TICKS * inst.tick if slip_points is None else np.asarray(slip_points, float)
    p.cost_per_contract = fee + slip * p.pv
    return p


def evaluate(journal_path=None, ticker="Si"):
    bars = load_bars(ticker, "H")                     # pre-holdout, live candle set (v1.1)
    inst = instrument(ticker)
    s = Donchian(**PARAMS)
    tg = np.asarray(s.signals(strategy_view(bars)), float) * vol_target_contracts(bars, inst)
    rows = []

    def add(label, prep, pct):
        res = simulate(prep, tg)
        m = summary(res)
        years = m["days"] / TRADING_DAYS
        rows.append({"label": label, "pct": pct, "sharpe": m["sharpe"], "cagr": m["cagr"], "max_dd": m["max_dd"],
                     "trades": m["trades"], "cost_rub": m["cost_rub"], "cost_per_year": m["cost_rub"] / years,
                     "contracts_per_year": m["turnover_per_year"], "gross_rub": m["gross_rub"], "start": m["start"],
                     "end": m["end"]})
    add("model: 0.45 + 1.0 RUB fixed + 1 tick", Prepared(bars, inst, account=ACCOUNT_RUB), None)
    stress = stress_slippage(bars, inst, SLIP_ATR_K["base"])
    add(f"real Finam: {REAL_FIXED:.2f} RUB fixed + 1 tick", fixed_prep(bars, inst, REAL_FIXED), None)
    add(f"real Finam: {REAL_FIXED:.2f} RUB fixed + ATR stress slippage", fixed_prep(bars, inst, REAL_FIXED, slip_points=stress), None)
    for pct in PCTS:
        add(f"{pct:.3%} of notional + 1 tick", pct_prep(bars, inst, pct), pct)
    add(f"{SANDBOX_PCT:.3%} of notional + ATR stress slippage", pct_prep(
        bars, inst, SANDBOX_PCT, slip_points=stress_slippage(bars, inst, SLIP_ATR_K["base"])), SANDBOX_PCT)
    out = pd.DataFrame(rows)
    def jp(r):
        com = (f"{r.pct:.5f}notional" if pd.notna(r.pct) else
               f"{REAL_FIXED:.2f}RUB" if r.label.startswith("real") else "model")
        return {**PARAMS, "sizing": "vol", "check": "commission", "commission": com, "stress": "ATR" in r.label}
    old = journal.read(journal_path)
    seen = set(old.params_hash[(old.kind == "diagnostic")]) if len(old) else set()
    new = [(jp(r), r.start, r.end, r.sharpe, r.trades, 1.0) for r in out.itertuples()
           if journal.params_hash(jp(r)) not in seen]              # each diagnostic logged once
    if new:
        journal.log_trials(s, ticker, "H", "diagnostic", new, path=journal_path)
    # commission level at which Sharpe falls to 0.3 and to 0 (linear in pct between the grid points)
    g = out[out.pct.notna() & ~out.label.str.contains("ATR")].sort_values("pct")
    be = {}
    for lvl in (0.3, 0.0):
        x, y = g.pct.to_numpy(), g.sharpe.to_numpy()
        below = np.flatnonzero(y <= lvl)
        if len(below) and below[0] > 0:
            i = below[0]
            be[lvl] = float(x[i - 1] + (lvl - y[i - 1]) * (x[i] - x[i - 1]) / (y[i] - y[i - 1]))
        else:
            be[lvl] = None
    return {"rows": out, "breakeven": be}


def write(o):
    rows = o["rows"]
    L = ["# Donchian Si H v1.1: commission as % of notional (diagnostic, pre-holdout)\n",
         "Same strategy and sizing (40/20, 12% vol target, 1M RUB), 2011-12-19..2025-11-12, live candle set. Only the "
         "commission model changes. Logged as kind `diagnostic` (not trials). The sandbox charged **0.05% of "
         "notional** per side (41.65 RUB on 83,306) on 2026-11-16.\n",
         "| commission per side | Sharpe | annual return | max DD | trades | contracts/year | costs RUB/year |",
         "|---|---|---|---|---|---|---|"]
    for r in rows.itertuples():
        L.append(f"| {r.label} | {r.sharpe:.2f} | {r.cagr:+.1%} | {r.max_dd:.1%} | {r.trades} | "
                 f"{r.contracts_per_year:,.0f} | {r.cost_per_year:,.0f} |")
    be = o["breakeven"]
    f = lambda v: f"{v:.3%}" if v is not None else "beyond the grid"   # noqa: E731
    L += ["", f"Commission per side at which Sharpe falls to 0.3: **{f(be[0.3])}** of notional; to 0: **{f(be[0.0])}**.",
          "", "Turnover is driven by vol-target resizes and rolls as much as by the ~49 round trips a year: every "
          "contract traded pays the commission. A percentage tariff is therefore much more expensive for this "
          "strategy than the per-contract model, and the real broker tariff has to be verified before real money "
          "(`docs/broker_tariffs.md`)."]
    path = os.path.join(REPORTS, "donchian_Si_H_commission.md")
    with open(path, "w") as fh:
        fh.write("\n".join(L) + "\n")
    return path
