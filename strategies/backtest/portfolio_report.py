"""Report of the trend portfolio evaluation: strategies/reports/donchian_portfolio_PORT6_H.{md,json,png}
plus the plateau heatmap (_grid.png)."""
import json
import os

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from ..data.regimes import REGIMES  # noqa: E402
from ..examples.donchian import Donchian  # noqa: E402
from . import montecarlo, plateau  # noqa: E402
from .config import MAX_LEVERAGE, SLIP_ATR_K, TARGET_VOL, VOL_LOOKBACK_DAYS  # noqa: E402
from .metrics import deflated_sharpe  # noqa: E402,F401
from .portfolio import KEY, NAME  # noqa: E402
from .protocol import DSR_MIN, MIN_REGIME_TRADES, WF_MIN_POSITIVE  # noqa: E402
from .report import REPORTS, _clean  # noqa: E402

COLORS = {"Si": "#ffb000", "CNY": "#e6d200", "BR": "#00bfff", "GOLD": "#c0a060", "RTS": "#ff6060", "MIX": "#a0a0ff"}


def _p(v, signed=True):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return "-"
    return f"{v:+.1%}" if signed else f"{v:.1%}"


def _f(v, fmt="{:.2f}"):
    return "-" if v is None or (isinstance(v, float) and not np.isfinite(v)) else fmt.format(v)


def chart(o, path):
    fig, ax = plt.subplots(figsize=(10, 4.6), facecolor="black")
    ax.set_facecolor("black")
    acct = o["account"]
    port = o["P"]["res"].daily.ret.cumsum()
    ax.plot(port.index, 1 + port.values, color="#ffffff", lw=1.6, label="portfolio (6 futures)")
    if o["si"]:
        si = o["si"]["res"].daily.ret.cumsum()
        ax.plot(si.index, 1 + si.values, color="#ffb000", lw=1.2, label="Si H alone")
    for t, r in o["P"]["per"].items():
        c = (r.daily.net / acct).cumsum()
        ax.plot(c.index, c.values, color=COLORS.get(t, "#888888"), lw=0.7, ls="--", label=f"{t} in portfolio (P&L share)")
    for name, a, b, _ in REGIMES[1:]:
        ax.axvline(pd.Timestamp(a), color="#444444", lw=0.8, ls=":")
    ax.tick_params(colors="#cccccc")
    for sp in ax.spines.values():
        sp.set_color("#444444")
    ax.legend(facecolor="black", labelcolor="#cccccc", edgecolor="#444444", fontsize=7, ncol=2)
    ax.set_title(f"Trend portfolio vs Si H: {TARGET_VOL:.0%} vol target, {acct / 1e6:g}M RUB, not compounded "
                 f"(pre-holdout, in-sample parameters)", color="#ffb000", fontfamily="monospace", fontsize=9)
    fig.tight_layout()
    fig.savefig(path, dpi=110, facecolor="black")
    plt.close(fig)


def _mrow(label, P, n=None, noise=None, bdd=None, dsr=None):
    m = P["m"]
    return (f"| {label} | {m['sharpe']:.2f} | {P['x2']['sharpe']:.2f} | {P['base']['sharpe']:.2f} | "
            f"{P['severe']['sharpe']:.2f} | {_p(m['cagr'])} | {_p(m['vol'], False)} | {_p(m['max_dd'])} | "
            f"{m['underwater_years']:.1f} | {_f(dsr)} | {_p(noise['annual_return_p5']) if noise else '-'} | "
            f"{_p(-bdd['p5'], False) if bdd else '-'} | {m['trades']} | {m['cost_rub'] / 1e3:,.0f}k |")


def _corr_md(c):
    t = list(c.columns)
    L = ["| | " + " | ".join(t) + " |", "|---" * (len(t) + 1) + "|"]
    for a in t:
        L.append(f"| {a} | " + " | ".join(_f(c.loc[a, b]) for b in t) + " |")
    return L


def verdict(o):
    """Plain comparison with Si H alone, from the numbers only."""
    m, si = o["P"]["m"], (o["si"]["m"] if o["si"] else None)
    if not si:
        return "No Si H reference in this run."
    better_sh = m["sharpe"] > si["sharpe"]
    better_dd = m["max_dd"] > si["max_dd"]
    top = o["contribution"].sort_values("share_pnl", ascending=False).iloc[0]
    txt = (f"Portfolio Sharpe {m['sharpe']:.2f} vs Si H {si['sharpe']:.2f}, max DD {m['max_dd']:.1%} vs {si['max_dd']:.1%}, "
           f"DSR {o['dsr']:.2f} vs {o.get('dsr_si', float('nan')):.2f} ({o['n_trials']} trend trials). ")
    if better_sh and better_dd:
        txt += "Diversification improved both risk-adjusted return and drawdown."
    elif not better_sh and not better_dd:
        txt += ("Diversification did NOT help: the other instruments' trend edge with these parameters is too weak "
                f"(stand-alone Sharpe {min(a['sharpe'] for t, a in o['alone'].items() if t != 'Si'):.2f}.."
                f"{max(a['sharpe'] for t, a in o['alone'].items() if t != 'Si'):.2f}) to pay for the risk budget they take "
                f"from Si; {top.ticker} still makes {top.share_pnl:.0%} of the P&L.")
    else:
        txt += "Mixed: " + ("higher Sharpe but deeper drawdown." if better_sh else "smaller drawdown but lower Sharpe.")
    passed = (o["dsr"] >= DSR_MIN and o["wf_share"] >= WF_MIN_POSITIVE and o["P"]["x2"]["sharpe"] > 0
              and o["P"]["base"]["sharpe"] > 0 and (o["noise"] or {}).get("annual_return_p5", -1) > 0
              and -o["block_dd"]["p5"] <= montecarlo.MAX_DD_ACCEPTABLE and o["lookahead"]["pass"]
              and o["P"]["m"]["sharpe"] > o["random"]["p95"])
    txt += (" Status: does not qualify for paper trading on its own (protocol items failed, see tables)." if not passed
            else " Protocol-style checks pass, but parameters are in-sample for Si and the holdout is contaminated: "
                 "provisional at best until the reserve data allows a clean holdout.")
    return txt


def write(o, reports=REPORTS):
    os.makedirs(reports, exist_ok=True)
    base = f"{NAME}_{KEY}_H"
    chart(o, os.path.join(reports, base + ".png"))
    grid = Donchian.grid
    pl = o["plateau"]
    plateau.heatmap(o["grid_points"], {"before costs": o["grid_gross"], "after costs": o["grid_sharpe"]}, grid,
                    o["fixed_index"], pl["best"], os.path.join(reports, base + "_grid.png"), f"{NAME} {KEY} H")
    P, si = o["P"], o["si"]
    m = P["m"]
    L = [f"# Trend portfolio: Donchian 40/20 on {', '.join(o['tickers'])} (hourly)", "",
         f"Idea I-003 (`strategies/IDEAS.md`, family `trend`). Version `{o['version']}`, parameters {o['params']} "
         f"(from Donchian Si H, not refitted), period {o['start']} .. {o['end']} (pre-holdout only; holdout locked "
         f"from {o['holdout_start']}, data after {o['reserve_after']} is the reserve for the next holdout).", "",
         f"Sizing: unit position 1/sigma per instrument (trailing {VOL_LOOKBACK_DAYS}-day RUB vol of one contract), "
         f"portfolio multiplier = {TARGET_VOL:.0%} x account / max(ex-ante vol, 1) with the trailing "
         f"{VOL_LOOKBACK_DAYS}-day correlation of daily contract changes, notional cap {MAX_LEVERAGE:g}x, whole "
         f"contracts, {o['account'] / 1e6:g}M RUB account. Instrument start dates: "
         + ", ".join(f"{t} {d}" for t, d in o["starts"].items()) + ".", "",
         "## Caveats (read first)", "",
         "- **Not out of sample.** 40/20 was picked on Si H (plateau rule on 2011-12..2025-11), so Si inside the "
         "portfolio is in-sample; RTS H was also tried before (archived). The other four instruments are new "
         "trials of the trend family with fixed parameters.",
         f"- **The Si holdout year ({o['holdout_start']} .. 2026-11-13) has already been seen** (Si H final run). A "
         "future portfolio holdout on that window is contaminated through Si; a clean check of this idea needs the "
         f"reserve data after {o['reserve_after']}.",
         "- Exchange fees are estimates (`strategies/backtest/config.py`, TODO-verify); margins are today's rates.",
         "- Hourly bars exist from 2011-12, so the comparison window is 2011-12..2025-11 for both.", "",
         "## Portfolio vs Si H alone (same window, same code, same costs)", "",
         "| | Sharpe | costs x2 | ATR slip base | ATR slip severe | Annual return | Vol | Max DD | Longest underwater, y "
         "| DSR (trend family) | Exec. noise p5 annual | Block bootstrap DD p95 | Trades | Costs RUB |",
         "|---" * 14 + "|",
         _mrow("Portfolio", P, noise=o["noise"], bdd=o["block_dd"], dsr=o["dsr"])]
    if si:
        L.append(_mrow("Si H alone", si["full"], noise=o.get("noise_si"), bdd=o.get("block_dd_si"), dsr=o.get("dsr_si")))
    L += ["", f"DSR counts {o['n_trials']} distinct trials of the trend family (all Donchian runs on every ticker and "
              f"timeframe, the portfolio grid and the stand-alone instruments of this evaluation); need >= {DSR_MIN}. "
              f"ATR slippage: max(1 tick, k x ATR20), k = {SLIP_ATR_K['base']:g} / {SLIP_ATR_K['severe']:g}. "
              "Execution noise: 1-bar delays (p = 1/2), costs x U(1,3), base ATR slippage. Block bootstrap: daily "
              "returns resampled in 20-day blocks (portfolio trades overlap, so the single-instrument trade bootstrap "
              "does not apply)" + (f"; Si H trade bootstrap p95 DD {-o['trade_boot_si']['max_dd']['p5']:.0%} "
                                   f"(limit {montecarlo.MAX_DD_ACCEPTABLE:.0%})" if si and o.get("trade_boot_si") else "") + ".",
          "", f"Realised volatility by year (target {TARGET_VOL:.0%}; the ex-ante estimate misses correlation spikes): "
          + ", ".join(f"{y} {v:.1%}" for y, v in o["vol_by_year"].items() if v > 0) + ".", "",
          "## Instruments alone (Donchian 40/20, 12% vol target each)", "",
          "| Instrument | From | Sharpe | Annual return | Max DD | Trades | Regimes > 0 (with >= 30 trades) |", "|---|---|---|---|---|---|---|"]
    for t, a in o["alone"].items():
        rt = o["regimes_alone"][t]
        ok = rt[(rt.flag == "") & rt.sharpe.notna()]
        L.append(f"| {t} | {o['starts'][t]} | {a['sharpe']:.2f} | {_p(a['cagr'])} | {_p(a['max_dd'])} | {a['trades']} | "
                 f"{int((ok.sharpe > 0).sum())}/{len(ok)} |")
    L += ["", "Correlation of stand-alone daily returns (pairs with >= 120 common days); mean off-diagonal "
              f"{o['corr_pairs_mean']:.2f}:", ""] + _corr_md(o["corr_alone"])
    L += ["", "## Contribution inside the portfolio", "",
          "| Instrument | Net P&L RUB | Share of P&L | Share of risk | Sharpe of its P&L | Trades | Costs RUB | Avg contracts |",
          "|---|---|---|---|---|---|---|---|"]
    for r in o["contribution"].itertuples():
        L.append(f"| {r.ticker} | {r.pnl_rub:,.0f} | {r.share_pnl:.0%} | {r.risk_share:.0%} | {r.sharpe_in_portfolio:.2f} | "
                 f"{r.trades} | {r.cost_rub:,.0f} | {r.avg_contracts:.1f} |")
    L += ["", "## Regimes", "", "| Regime | Portfolio Sharpe | return | max DD | trades | Si H Sharpe | return | max DD | trades |",
          "|---|---|---|---|---|---|---|---|---|"]
    rs = o["regimes_si"]
    for i, r in o["regimes"].iterrows():
        s = rs.iloc[i] if rs is not None else None
        L.append(f"| {r.regime} | {_f(r.sharpe)} | {_p(r.ret)} | {_p(r.get('max_dd'))} | {r.trades}{' ' + r.flag if r.flag else ''} | "
                 + (f"{_f(s.sharpe)} | {_p(s.ret)} | {_p(s.get('max_dd'))} | {s.trades}{' ' + s.flag if s.flag else ''} |" if s is not None else "- | - | - | - |"))
    L += ["", f"Regimes with < {MIN_REGIME_TRADES} trades are LOW SAMPLE. Regime returns are compounded within the regime.", "",
          "## Parameter grid (diagnostic only, every point logged)", "",
          f"Same parameters on all six instruments. Fixed 40/20: Sharpe {o['grid_sharpe'][o['fixed_index']]:.2f}, rank "
          f"{o['grid_rank']} of {len(o['grid_points'])}. Plateau centre would be {o['grid_points'][pl['chosen']]} "
          f"(smoothed {pl['smoothed'][pl['chosen']]:.2f}{', at grid edge in ' + ', '.join(pl['edge']) if pl['edge'] else ''}), "
          f"raw maximum {o['grid_points'][pl['best']]} Sharpe {pl['max_sharpe']:.2f}"
          f"{' (isolated peak)' if pl['best_isolated'] else ''}; {pl['good_share']:.0%} of the grid > 0 and > 50% of max; "
          f"grid {min(o['grid_sharpe']):.2f}..{max(o['grid_sharpe']):.2f}. Not used to change parameters: switching to "
          "the plateau centre would be a new version fitted on this data.", "",
          f"![grid]({base}_grid.png)", "",
          f"Walk-forward on this grid (diagnostic, 3y train / 1y test): {o['wf_share']:.0%} of test years positive "
          f"(protocol needs >= {WF_MIN_POSITIVE:.0%}), OOS Sharpe {_f(_sh(o['oos']))}, WFE {_f(o['wfe'])}, parameter "
          f"stability {o['wf_stability']:.0%}; anchored OOS Sharpe {_f(_sh(o['oos_a']))}. Fixed 40/20 in the same test "
          f"years: {o['wf_fixed_share']:.0%} positive.", "",
          "| Test year | Chosen on train | Train Sharpe | Test Sharpe | Fixed 40/20 test Sharpe |", "|---|---|---|---|---|"]
    for r, fx in zip(o["wf"].itertuples(), o["wf_fixed_years"]):
        L.append(f"| {r.test} | {r.params} | {r.train_sharpe:.2f} | {r.test_sharpe:.2f} | {fx:.2f} |")
    rnd, bh = o["random"], o["buy_hold"]
    L += ["", "## Benchmarks and look-ahead", "",
          f"- Buy & hold of all six with the same sizing: Sharpe {bh['sharpe']:.2f}, max DD {_p(bh['max_dd'])}.",
          f"- Random entries ({rnd['n']} runs, each instrument's own trade count and holding lengths, same sizing and "
          f"costs): median Sharpe {_f(rnd['median'])}, p95 {_f(rnd['p95'])}; portfolio at p{_f(rnd['pct'], '{:.0f}')}.",
          f"- Look-ahead: {o['lookahead']['cuts']} cuts, bars of every instrument corrupted after the cut, contracts "
          f"before it {'unchanged: PASS' if o['lookahead']['pass'] else 'CHANGED: FAIL ' + str(o['lookahead']['changed'])}.", ""]
    if o["accounts"] is not None:
        L += ["## Account size (whole contracts)", "",
              "Same portfolio, only the account changes (feasibility check, not logged as trials). Ideal = fractional "
              "contracts.", "",
              "| Account | Median contracts when on (" + ", ".join(o["tickers"]) + ") | Signal on but 0 contracts | Vol | "
              "Sharpe | Max DD | Corr. with ideal | Margin avg / max |", "|---|---|---|---|---|---|---|---|"]
        for r in o["accounts"].itertuples():
            L.append(f"| {r.account / 1e6:g}M | " + " / ".join(f"{r.contracts_median[t]:g}" for t in o["tickers"])
                     + f" | {r.flat_when_signal:.1%} | {r.vol:.1%} | {r.sharpe:.2f} | {_p(r.max_dd)} | "
                       f"{r.corr_fractional:.3f} | {r.margin_avg:.0%} / {r.margin_max:.0%} |")
        L.append("")
    o["verdict"] = verdict(o)
    L += ["## Verdict", "", o["verdict"], ""]
    path = os.path.join(reports, base + ".md")
    with open(path, "w") as f:
        f.write("\n".join(L))
    write_json(o, os.path.join(reports, base + ".json"))
    return path


def _sh(r):
    from .metrics import sharpe
    return sharpe(r) if r is not None and len(r) else float("nan")


def write_json(o, path):
    keys = ("sharpe", "cagr", "vol", "max_dd", "trades", "cost_rub", "underwater_years")
    d = {"strategy": NAME, "ticker": KEY, "tf": "H", "version": o["version"], "params": o["params"],
         "tickers": o["tickers"], "period": [o["start"], o["end"]], "holdout_start": o["holdout_start"],
         "reserve_after": o["reserve_after"], "portfolio": {k: o["P"]["m"][k] for k in keys},
         "portfolio_x2_sharpe": o["P"]["x2"]["sharpe"], "portfolio_stress_sharpe": o["P"]["base"]["sharpe"],
         "si_h": {k: o["si"]["m"][k] for k in keys} if o["si"] else None,
         "dsr": o["dsr"], "dsr_si": o.get("dsr_si"), "n_trials": o["n_trials"],
         "alone": {t: {k: a[k] for k in keys} for t, a in o["alone"].items()},
         "corr_alone": o["corr_alone"].round(3).to_dict(), "contribution": o["contribution"].to_dict("records"),
         "regimes": o["regimes"].to_dict("records"), "noise": o["noise"], "block_dd": o["block_dd"],
         "random": o["random"], "lookahead": o["lookahead"],
         "accounts": o["accounts"].to_dict("records") if o["accounts"] is not None else None,
         "grid": [{**p, "sharpe": s, "trades": n} for p, s, n in zip(o["grid_points"], o["grid_sharpe"], o["grid_trades"])],
         "verdict": o.get("verdict")}
    with open(path, "w") as f:
        json.dump(_clean(d), f, indent=1)
