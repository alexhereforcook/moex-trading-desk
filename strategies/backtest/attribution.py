"""Where the P&L comes from: direction, crisis windows, dependence on the best trades, underwater time,
similarity to simply holding the futures. Answers "a strategy, or a bet on a few big moves?"."""
import numpy as np
import pandas as pd

from ..data.regimes import CRISES, in_crisis
from .metrics import longest_underwater, sharpe


def _sharpe_without(result, tids):
    net = result.bars.net.where(~result.bars.tid.isin(tids), 0.0)
    d = pd.DataFrame({"d": result.bars.date, "net": net, "cap": result.bars.capital}).groupby("d")
    return sharpe(d.net.sum() / d.cap.first()), float(net.sum())


def attribution(result, bh_daily=None):
    t, d = result.trades.copy(), result.daily
    t["tid"] = np.arange(1, len(t) + 1)                    # round_trips numbers trades 1..n in order
    total = float(d.net.sum())
    out = {"total_rub": total}

    rows = []
    for name, sel in (("long", t.direction > 0), ("short", t.direction < 0)):
        s = t[sel]
        rows.append({"side": name, "trades": len(s), "pnl_rub": float(s.pnl.sum()),
                     "share": float(s.pnl.sum() / total) if total else np.nan,
                     "hit_rate": float((s.pnl > 0).mean()) if len(s) else np.nan})
    out["sides"] = pd.DataFrame(rows)

    crisis = in_crisis(d.index)
    rows = [{"period": name, "pnl_rub": float(d.net[(d.index >= a) & (d.index <= b)].sum())} for name, a, b in CRISES]
    rows.append({"period": "all crises", "pnl_rub": float(d.net[crisis].sum())})
    rows.append({"period": "outside crises", "pnl_rub": float(d.net[~crisis].sum())})
    cr = pd.DataFrame(rows)
    cr["share"] = cr.pnl_rub / total if total else np.nan
    cr["days"] = [int(((d.index >= a) & (d.index <= b)).sum()) for _, a, b in CRISES] + [int(crisis.sum()), int((~crisis).sum())]
    out["crises"] = cr
    out["sharpe_ex_crises"] = sharpe(d.ret[~crisis])
    out["sharpe_crises_only"] = sharpe(d.ret[crisis])

    top = t.sort_values("pnl", ascending=False)
    for k in (5, 10):
        sh, rub = _sharpe_without(result, top.tid.head(k).tolist())
        out[f"ex_top{k}_rub"], out[f"ex_top{k}_sharpe"] = rub, sh
        out[f"top{k}_share"] = float(top.pnl.head(k).sum() / total) if total else np.nan
    out["top_trades"] = top.head(5)[["entry_date", "direction", "bars", "pnl"]]

    yrs, a, b = longest_underwater(d.ret, getattr(result, "compound", True))
    out["underwater"] = (yrs, a, b)
    if bh_daily is not None:
        j = pd.concat([d.ret, bh_daily.ret], axis=1, keys=["s", "b"]).dropna()
        with np.errstate(all="ignore"):
            out["corr_buy_hold"] = float(j.s.corr(j.b)) if len(j) > 10 and j.s.std() > 0 and j.b.std() > 0 else np.nan
    out["time_long"] = float((result.bars.pos > 0).mean())
    out["time_short"] = float((result.bars.pos < 0).mean())
    return out


def to_markdown(a):
    L = ["## Attribution", "",
         f"Total net P&L {a['total_rub']:,.0f} RUB. Time in market: long {a['time_long']:.0%}, short {a['time_short']:.0%}."
         + (f" Correlation of daily returns with buy & hold: {a['corr_buy_hold']:+.2f}." if "corr_buy_hold" in a else ""),
         "", "| Side | Trades | P&L, RUB | Share | Hit rate |", "|---|---|---|---|---|"]
    for r in a["sides"].itertuples():
        L.append(f"| {r.side} | {r.trades} | {r.pnl_rub:,.0f} | {r.share:.0%} | {r.hit_rate:.0%} |")
    L += ["", "| Period | Days | P&L, RUB | Share |", "|---|---|---|---|"]
    for r in a["crises"].itertuples():
        L.append(f"| {r.period} | {r.days} | {r.pnl_rub:,.0f} | {r.share:.0%} |")
    yrs, s, e = a["underwater"]
    L += ["", f"- Sharpe outside crisis windows: **{a['sharpe_ex_crises']:.2f}**; inside: {a['sharpe_crises_only']:.2f}",
          f"- Top 5 trades = {a['top5_share']:.0%} of P&L; without them {a['ex_top5_rub']:,.0f} RUB, Sharpe {a['ex_top5_sharpe']:.2f}",
          f"- Top 10 trades = {a['top10_share']:.0%} of P&L; without them {a['ex_top10_rub']:,.0f} RUB, Sharpe {a['ex_top10_sharpe']:.2f}",
          f"- Longest time without a new equity high: **{yrs:.1f} years**"
          + (f" ({pd.Timestamp(s).date()} .. {pd.Timestamp(e).date()})" if s is not None else ""), "",
          "Best trades:", "", "| Entry | Direction | Bars | P&L, RUB |", "|---|---|---|---|"]
    for r in a["top_trades"].itertuples():
        L.append(f"| {pd.Timestamp(r.entry_date).date()} | {'long' if r.direction > 0 else 'short'} | {r.bars} | {r.pnl:,.0f} |")
    return L
