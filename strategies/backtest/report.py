"""Markdown report of a protocol run, plus an equity chart (PNG) next to it."""
import json
import os

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from ..data.regimes import REGIMES  # noqa: E402
from . import plateau  # noqa: E402
from .attribution import to_markdown  # noqa: E402
from .config import ACCOUNT_RUB, CAPITAL_MULT, MAX_LEVERAGE, SLIP_ATR_K, TARGET_VOL, VOL_LOOKBACK_DAYS, instrument  # noqa: E402
from .data import HOLDOUT_START  # noqa: E402
from .journal import version  # noqa: E402
from .metrics import equity  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORTS = os.path.join(ROOT, "reports")
NAMES = {"1_holdout": "Holdout locked", "2_trials_dsr": "Trial log + Deflated Sharpe", "3_walk_forward": "Walk-forward",
         "4_costs": "Costs (x1 and x2)", "5_lookahead": "No look-ahead", "6_robustness": "Parameter robustness",
         "7_benchmarks": "Benchmarks", "8_monte_carlo": "Monte Carlo"}


def _pct(v):
    return "-" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:+.1%}"


def chart(out, path):
    """Main chart: stitched out-of-sample walk-forward equity (rolling and anchored); the full-period
    in-sample curve and buy & hold for reference."""
    d = out["result"].daily
    bh = out["bh_daily"]
    cp = out["result"].compound
    fig, ax = plt.subplots(figsize=(10, 4.2), facecolor="black")
    ax.set_facecolor("black")
    for r, col, lw, lab in ((out["oos"], "#ffb000", 1.6, "walk-forward OOS (rolling)"),
                            (out["oos_anchored"], "#00bfff", 1.0, "walk-forward OOS (anchored)"),
                            (d.ret, "#776633", 0.8, "full period, chosen params (in-sample)"),
                            (bh.ret, "#666666", 0.8, "buy & hold")):
        if len(r):
            e = equity(r, cp)
            ax.plot(e.index, e.values, color=col, lw=lw, label=lab)
    for name, a, b, _ in REGIMES[1:]:
        ax.axvline(pd.Timestamp(a), color="#444444", lw=0.8, ls=":")
    if cp:
        ax.set_yscale("log")
    ax.tick_params(colors="#cccccc")
    for sp in ax.spines.values():
        sp.set_color("#444444")
    ax.legend(facecolor="black", labelcolor="#cccccc", edgecolor="#444444", fontsize=8)
    what = (f"{TARGET_VOL:.0%} vol target, {ACCOUNT_RUB / 1e6:g}M RUB account, not compounded" if not cp
            else f"equity on {CAPITAL_MULT:g}x margin per contract")
    ax.set_title(f"{out['strategy'].name} {out['ticker']} {out['tf']}: {what}",
                 color="#ffb000", fontfamily="monospace", fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=110, facecolor="black")
    plt.close(fig)


def _q(d, key, fmt):
    return " / ".join(fmt.format(d[key][p]) for p in ("p5", "p50", "p95"))


def write(out, reports=REPORTS):
    os.makedirs(reports, exist_ok=True)
    s, t, tf = out["strategy"], out["ticker"], out["tf"]
    base = f"{s.name}_{t}_{tf}" + ("" if out.get("sizing", "vol") == "vol" else "_fixed")
    png = os.path.join(reports, base + ".png")
    chart(out, png)
    if out["grid_points"]:
        plateau.heatmap(out["grid_points"], {"before costs": out["grid_gross"], "after costs": out["grid_sharpe"]},
                        s.grid, out["plateau"]["chosen"], out["plateau"]["best"],
                        os.path.join(reports, base + "_grid.png"), f"{s.name} {t} {tf}")
    m, bh, inst = out["metrics"], out["buy_hold"], instrument(t)
    vol = out.get("sizing") == "vol"
    st = out["stress"]
    L = [f"# {s.name} on {t} ({'daily' if tf == 'D' else 'hourly'})", "",
         f"Version `{version(s)}`, parameters `{s.params}`, period {m['start']} .. {m['end']} "
         f"(instrument min start {inst.min_start}; holdout locked from {HOLDOUT_START.date()}).", "",
         f"**Verdict: {'PASS' if out['passed'] else 'FAIL'}**"
         + (" (red flag: positive in only one regime)" if out["regime_red_flag"] else ""), "",
         "## Protocol", "", "| # | Check | Result | Numbers |", "|---|---|---|---|"]
    for k, c in out["checks"].items():
        L.append(f"| {k[0]} | {NAMES[k]} | {'PASS' if c['pass'] else '**FAIL**'} | {c['detail']} |")
    sizing_txt = (f"Sizing: {TARGET_VOL:.0%} annual volatility target on a fixed {ACCOUNT_RUB:,.0f} RUB account (not "
                  f"compounded), whole contracts from the trailing {VOL_LOOKBACK_DAYS}-day RUB volatility of one contract, "
                  f"notional capped at {MAX_LEVERAGE:g}x the account. Drawdowns are in % of the account." if vol else
                  f"Capital per contract = {CAPITAL_MULT:g} x initial margin (margin ~ {inst.margin_ratio:.1%} of contract value, "
                  "today's ISS rate; historical rates differed). One contract per signal.")
    L += ["", "## Metrics", "", sizing_txt,
          f"Margin: approximated as today's ISS margin/value ratio ({inst.margin_ratio:.1%}); ISS has no margin history.", "",
          "| | Strategy | Buy & hold |", "|---|---|---|",
          f"| {'Annual return' if vol else 'CAGR on capital'} | {_pct(m['cagr'])} | {_pct(bh['cagr'])} |",
          f"| Volatility | {m['vol']:.1%} | {bh['vol']:.1%} |",
          f"| Sharpe | {m['sharpe']:.2f} | {bh['sharpe']:.2f} |",
          f"| Sortino | {m['sortino']:.2f} | {bh['sortino']:.2f} |",
          f"| Max drawdown | {_pct(m['max_dd'])} | {_pct(bh['max_dd'])} |",
          (f"| Margin used, avg / max % of account | {m['margin_used_avg']:.0%} / {m['margin_used_max']:.0%} | "
           f"{bh['margin_used_avg']:.0%} / {bh['margin_used_max']:.0%} |" if vol else
           f"| CAGR on margin (secondary) | {_pct(m['cagr_margin'])} | {_pct(bh['cagr_margin'])} |"),
          f"| Longest underwater, years | {m['underwater_years']:.1f} ({m['underwater_from']} .. {m['underwater_to']}) | "
          f"{bh['underwater_years']:.1f} |",
          f"| Round trips | {m['trades']} | {bh['trades']} |",
          f"| Hit rate | {m['hit_rate']:.0%} | - |",
          f"| Avg holding, bars | {m['avg_bars']:.1f} | - |",
          f"| Turnover, contracts/year | {m['turnover_per_year']:.0f} | {bh['turnover_per_year']:.0f} |",
          f"| Net P&L{'' if vol else ' per contract'}, RUB | {m['net_rub']:,.0f} | {bh['net_rub']:,.0f} |",
          f"| Costs, RUB | {m['cost_rub']:,.0f} | {bh['cost_rub']:,.0f} |",
          f"| Sharpe with costs x2 | {out['metrics_x2']['sharpe']:.2f} | - |",
          f"| Sharpe, ATR slippage k={SLIP_ATR_K['base']:g} / k={SLIP_ATR_K['severe']:g} | "
          f"{st['base']['sharpe']:.2f} / {st['severe']['sharpe']:.2f} | - |",
          f"| Max DD, ATR slippage k={SLIP_ATR_K['base']:g} / k={SLIP_ATR_K['severe']:g} | "
          f"{_pct(st['base']['max_dd'])} / {_pct(st['severe']['max_dd'])} | - |", "",
          f"![equity]({base}.png)", "",
          "Main chart: the walk-forward out-of-sample curve (only test windows, parameters picked on the preceding "
          "train window). The in-sample full-period curve is shown for reference only.", "",
          "## By regime", "",
          f"Regimes with fewer than 30 trades are marked LOW SAMPLE: their Sharpe means little.", "",
          "| Regime | Days | Trades | Sharpe | Return | Max DD | Note |", "|---|---|---|---|---|---|---|"]
    for r in out["regimes"].itertuples():
        L.append(f"| {r.regime} | {r.days} | {r.trades} | {r.sharpe:.2f} | {_pct(r.ret)} | "
                 f"{_pct(getattr(r, 'max_dd', np.nan))} | {r.flag} |" if r.days else
                 f"| {r.regime} | 0 | 0 | - | - | - | no data |")
    L += [""] + to_markdown(out["attribution"])
    pl = out["plateau"]
    if pl:
        L += ["", "## Parameter plateau", "", f"![grid]({base}_grid.png)", "",
              f"- Chosen (plateau centre, max of Sharpe averaged over +-1 grid step): `{out['grid_points'][pl['chosen']]}`, "
              f"smoothed Sharpe {pl['smoothed'][pl['chosen']]:.2f}, raw {out['grid_sharpe'][pl['chosen']]:.2f}"
              + (f" — **at the grid edge** ({', '.join(pl['edge'])}): the plateau may continue outside the tested "
                 "range, and widening the grid now would be fitting to what we have seen" if pl["edge"] else ""),
              f"- Raw maximum: `{out['grid_points'][pl['best']]}` Sharpe {pl['max_sharpe']:.2f}"
              + (" — **isolated peak**" if pl["best_isolated"] else f", inside a good region of {pl['region_best']} points"),
              f"- Share of the grid with Sharpe > 0 and > 50% of the maximum: {pl['good_share']:.0%}; connected good "
              f"region around the chosen point: {pl['region_chosen']} of {len(out['grid_points'])} points"]
    for label, wf, oos, wfe in (("rolling", out["walk_forward"], out["oos"], out["wfe"]),
                                ("anchored", out["walk_forward_anchored"], out["oos_anchored"], out["wfe_anchored"])):
        from .metrics import sharpe as _sh
        L += ["", f"## Walk-forward ({label} train window)", "",
              f"OOS Sharpe of the stitched test windows {_sh(oos):.2f}; walk-forward efficiency (mean OOS / mean IS "
              f"Sharpe) {wfe:.2f}{' — below 0.5, warning' if not wfe >= 0.5 else ''}"
              + (f"; parameter stability {out['param_stability']:.0%} of moves within one grid step" if label == "rolling" else ""),
              "", "| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |", "|---|---|---|---|---|---|"]
        for r in wf.itertuples():
            L.append(f"| {r.train} | {r.test} | {r.params} | {r.train_sharpe:.2f} | {r.test_sharpe:.2f} | {_pct(r.test_return)} |")
    bt, nz, sy = out["bootstrap"], out["noise"], out["synthetic"]
    L += ["", "## Monte Carlo", ""]
    if bt:
        L += [f"**Trade bootstrap** ({bt['n']} resamples of {bt['trades']} trades, with replacement; intra-trade "
              "drawdowns are not visible, so drawdowns are a lower bound). Percentiles p5 / p50 / p95:", "",
              f"- Annual return: {_q(bt, 'annual_return', '{:+.1%}')}",
              f"- Max drawdown: {_q(bt, 'max_dd', '{:.1%}')}",
              f"- Longest underwater, years: {_q(bt, 'underwater_years', '{:.1f}')}",
              f"- Probability of a losing whole period: {bt['prob_loss']:.1%}", ""]
    L += [f"**Execution noise** ({nz['n']} runs: each position change delayed by one bar with probability 1/2, "
          f"costs x U(1,3), slippage max(1 tick, {SLIP_ATR_K['base']:g} x ATR20)): {nz['share_profitable']:.0%} profitable, "
          f"median Sharpe {nz['median_sharpe']:.2f} (p5 {nz['sharpe_p5']:.2f}), annual return p5 {nz['annual_return_p5']:+.1%}, "
          f"median {nz['annual_return_p50']:+.1%}.", "",
          f"**Synthetic markets** ({sy['n']} paths each; simple close-to-close model, vol-scaled): Sharpe on real data "
          f"{sy['real']:.2f}; block bootstrap (20-day blocks) median {sy['block20']['median']:.2f} "
          f"[p5 {sy['block20']['p5']:.2f}, p95 {sy['block20']['p95']:.2f}]; i.i.d. bars median {sy['iid']['median']:.2f} "
          f"[p5 {sy['iid']['p5']:.2f}, p95 {sy['iid']['p95']:.2f}].",
          ("The edge disappears on i.i.d. bars, as it should for a strategy that lives on serial dependence."
           if sy["dies_iid"] else "**The edge survives i.i.d. shuffling: it does not come from trends. Investigate.**")
          + (" It also weakens on 20-day blocks." if sy["weakens_block"] else
             " It does not weaken on 20-day blocks: the dependence it uses is shorter than 20 days (blocks keep it)."), ""]
    L += ["", "Costs: Finam 0.45 RUB/contract, exchange fee estimate (TODO-verify) "
          f"{inst.exchange_fee} RUB, slippage 1 tick per side (stress: max(1 tick, k x ATR20)); rolls pay both legs.", ""]
    path = os.path.join(reports, base + ".md")
    with open(path, "w") as f:
        f.write("\n".join(L))
    write_json(out, os.path.join(reports, base + ".json"))
    return path


def _clean(x):
    """JSON-safe: numpy scalars -> python, NaN/inf -> None, Timestamps -> ISO dates."""
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (pd.Timestamp,)):
        return str(x.date())
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return None if not np.isfinite(x) else round(float(x), 6)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def _curve(r, compound):
    if r is None or not len(r):
        return {"x": [], "y": []}
    e = equity(r, compound)
    return {"x": [str(pd.Timestamp(t).date()) for t in e.index], "y": [round(float(v), 5) for v in e.values]}


def write_json(out, path):
    """Machine-readable report for the UI (Strategies tab). Every number comes from the protocol run."""
    s, cp = out["strategy"], out["result"].compound
    pl = out["plateau"]
    wf_rows = lambda wf: [{"train": r.train, "test": r.test, "params": r.params, "train_sharpe": r.train_sharpe,  # noqa: E731
                           "test_sharpe": r.test_sharpe, "test_return": r.test_return} for r in wf.itertuples()]
    a = out["attribution"]
    doc = {
        "strategy": s.name, "ticker": out["ticker"], "tf": out["tf"], "sizing": out["sizing"], "version": version(s),
        "params": s.params, "passed": out["passed"], "regime_red_flag": out["regime_red_flag"],
        "generated": pd.Timestamp.now().isoformat(timespec="seconds"),
        "checks": {k: {"name": NAMES[k], "pass": c["pass"], "detail": c["detail"]} for k, c in out["checks"].items()},
        "metrics": {k: v for k, v in out["metrics"].items()},
        "metrics_x2": {"sharpe": out["metrics_x2"]["sharpe"]},
        "stress": {k: {"sharpe": v["sharpe"], "max_dd": v["max_dd"]} for k, v in out["stress"].items()},
        "buy_hold": {k: out["buy_hold"][k] for k in ("sharpe", "cagr", "max_dd", "vol")},
        "regimes": out["regimes"].to_dict("records"),
        "curves": {"oos": _curve(out["oos"], cp), "oos_anchored": _curve(out["oos_anchored"], cp),
                   "in_sample": _curve(out["result"].daily.ret, cp), "buy_hold": _curve(out["bh_daily"].ret, cp),
                   "compound": cp},
        "walk_forward": {"rolling": wf_rows(out["walk_forward"]), "anchored": wf_rows(out["walk_forward_anchored"]),
                         "wfe": out["wfe"], "wfe_anchored": out["wfe_anchored"], "param_stability": out["param_stability"]},
        "grid": None if not pl else {
            "keys": list(s.grid), "values": s.grid, "points": out["grid_points"], "sharpe_net": out["grid_sharpe"],
            "sharpe_gross": out["grid_gross"], "chosen": pl["chosen"], "best": pl["best"], "edge": pl["edge"],
            "good_share": pl["good_share"], "region_chosen": pl["region_chosen"], "best_isolated": pl["best_isolated"]},
        "monte_carlo": {"bootstrap": out["bootstrap"], "noise": out["noise"], "synthetic": out["synthetic"]},
        "attribution": {"sides": a["sides"].to_dict("records"), "crises": a["crises"].to_dict("records"),
                        "sharpe_ex_crises": a["sharpe_ex_crises"], "top5_share": a["top5_share"],
                        "top10_share": a["top10_share"], "ex_top10_sharpe": a["ex_top10_sharpe"],
                        "underwater_years": a["underwater"][0]},
    }
    with open(path, "w") as f:
        json.dump(_clean(doc), f)
