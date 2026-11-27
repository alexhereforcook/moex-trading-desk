"""Paper-trading P&L in two variants (owner's request, 2026-11-16):

    sandbox  = sandbox equity change (fills and commissions from T-Bank's emulator: 0.05% of notional per side)
    real     = the same fills with the real broker's tariff instead of the sandbox commission:
               sandbox P&L + sandbox commissions - (broker + exchange fee) x contracts traded
The real tariff is a parameter; the default is the preregistered 4.30 RUB per contract and side (Finam 0.45 + MOEX
taker fee 3.85, donchian_Si_H_paper.md), which is also what criterion 4 and the live kill switch use.
"""
import pandas as pd

from ..backtest.config import BROKER_FEE, instrument


def default_tariff(ticker="Si"):
    """The preregistered real tariff (donchian_Si_H_paper.md, real_tariff_per_contract), else the backtest model."""
    try:
        from .strategy import read_prereg
        v = read_prereg().get("real_tariff_per_contract")
        if v is not None:
            return float(v)
    except (OSError, ValueError, AttributeError):
        pass
    return BROKER_FEE + instrument(ticker).exchange_fee


def pnl_two_ways(decisions, orders, start_equity, account, tariff_per_contract=None, pct_of_notional=None):
    """Per trading date: equity, P&L with sandbox commissions, sandbox commissions, real commissions, P&L with the
    real tariff (fixed RUB per contract, or pct_of_notional x fill price for a percentage tariff)."""
    tariff = default_tariff() if tariff_per_contract is None and pct_of_notional is None else tariff_per_contract
    d = decisions.copy()
    d = d[pd.to_numeric(d.equity, errors="coerce").notna()]
    if d.empty:
        return pd.DataFrame(columns=["trading_date", "equity", "pnl_sandbox", "comm_sandbox", "comm_real", "pnl_real"])
    d["equity"] = d.equity.astype(float)
    eq = d.groupby("trading_date").equity.last()
    o = orders.copy()
    if len(o):
        day_of_bar = decisions.drop_duplicates("bar", keep="last").set_index("bar").trading_date
        o["trading_date"] = o.bar.map(day_of_bar)
        lots = pd.to_numeric(o.lots_executed, errors="coerce").fillna(0)
        o["comm_sandbox"] = pd.to_numeric(o.commission, errors="coerce").fillna(0).abs()
        if pct_of_notional is not None:
            o["comm_real"] = lots * pd.to_numeric(o.price, errors="coerce").fillna(0) * pct_of_notional
        else:
            o["comm_real"] = lots * tariff
        c = o.groupby("trading_date")[["comm_sandbox", "comm_real"]].sum()
    else:
        c = pd.DataFrame(columns=["comm_sandbox", "comm_real"], dtype=float)
    out = pd.DataFrame({"equity": eq}).join(c, how="left").fillna(0.0)
    out["comm_sandbox"], out["comm_real"] = out.comm_sandbox.cumsum(), out.comm_real.cumsum()
    out["pnl_sandbox"] = (out.equity - start_equity) / account
    out["pnl_real"] = out.pnl_sandbox + (out.comm_sandbox - out.comm_real) / account
    return out.reset_index()[["trading_date", "equity", "pnl_sandbox", "comm_sandbox", "comm_real", "pnl_real"]]
