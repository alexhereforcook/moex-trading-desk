"""Report of the I-004 pooled run: strategies/reports/futoi_extreme_FUTOI5_D.{md,json,png}."""
import json
import os

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from ..backtest.config import SLIP_ATR_K, TARGET_VOL  # noqa: E402
from ..backtest.protocol import MIN_REGIME_TRADES  # noqa: E402
from ..backtest.report import REPORTS, _clean  # noqa: E402
from .evaluate import PREREG, STRESS, tstat  # noqa: E402
from .futoi_extreme import KEY, NAME  # noqa: E402

COLORS = {"Si": "#ffb000", "CNY": "#e6d200", "BR": "#00bfff", "GOLD": "#c0a060", "RTS": "#ff6060"}


def _p(v):
    return "-" if v is None or (isinstance(v, float) and not np.isfinite(v)) else f"{v:+.1%}"


def _f(v, fmt="{:.2f}"):
    return "-" if v is None or (isinstance(v, float) and not np.isfinite(v)) else fmt.format(v)


def chart(o, path):
    fig, ax = plt.subplots(figsize=(10, 4.6), facecolor="black")
    ax.set_facecolor("black")
    acct = o["account"]
    ax.plot(o["ret"].index, 1 + o["ret"].cumsum().values, color="#ffffff", lw=1.6, label="pooled (5 futures)")
    for t, r in o["per"].items():
        x = r.daily.net[r.daily.index >= pd.Timestamp(o["start"])].cumsum() / acct
        ax.plot(x.index, 1 + x.values, color=COLORS.get(t, "#888"), lw=0.9, alpha=0.85, label=t)
    ax.axvspan(pd.Timestamp(STRESS.start), pd.Timestamp(STRESS.end), color="#ff6060", alpha=0.12)
    ax.axhline(1, color="#444", lw=0.6)
    ax.set_title(f"I-004 FUTOI retail extremes, contrarian, hold {o['params']['hold']}d (pre-holdout, costs incl.)",
                 color="#ffb000", fontsize=10, family="monospace")
    ax.tick_params(colors="#bbb", labelsize=8)
    for s in ax.spines.values():
        s.set_color("#444")
    ax.legend(facecolor="black", edgecolor="#444", labelcolor="#ddd", fontsize=8, ncol=6, loc="upper left")
    fig.tight_layout()
    fig.savefig(path, dpi=110, facecolor="black")
    plt.close(fig)


def md(o):
    m, M = o["M"]["m"], o["M"]
    L = []
    a = L.append
    a(f"# I-004 FUTOI retail positioning extremes (contrarian), pooled: {o['verdict']}\n")
    a(f"Preregistration: `{os.path.relpath(PREREG, os.path.dirname(REPORTS))}` (committed before this run; "
      f"criteria unchanged). Strategy `{NAME}` version `{o['version']}`, data sha256 `{o['data_sha256']}`.")
    a(f"Window {o['start']}..{o['end']} ({o['years']:.1f} years), pre-holdout only (holdout from {o['holdout_start']} "
      f"not loaded; FUTOI cut before it as well). Signal starts per instrument: "
      + ", ".join(f"{t} {s}" for t, s in o["starts"].items()) + ".\n")
    a("Spec: x = FIZ net / total OI (end of day, weekday FUTOI dates); z over the trailing 252 FUTOI dates; for a "
      "signal on date t only FUTOI up to t - 14 calendar days (free ISS delay); entry on a fresh crossing of |z| = 2 "
      "while flat, position against the individuals for 20 trading days. Daily bars, next-open execution, costs "
      f"included. Sizing: shared book, equal risk per instrument, ex-ante covariance scaled to {TARGET_VOL:.0%} vol, "
      f"whole contracts, account {o['account']:,.0f} RUB.\n")

    a("## Verdict against the preregistered criteria\n")
    a("| Criterion | Value | |\n|---|---|---|")
    for c in o["criteria"]:
        v = c["value"]
        v = _f(v) if isinstance(v, float) else v
        a(f"| {c['name']} | {v} | {'PASS' if c['pass'] else '**FAIL**'} |")
    a("")
    a("Any failed criterion = **no result**: I-004 is rejected, with no re-tuning on this data (a weak plus was "
      "declared a non-result in advance).\n" if o["verdict"] != "PASS" else
      "All criteria hold: I-004 becomes a candidate for its own holdout run (separate preregistration).\n")

    a("## Main run\n")
    a("| | Sharpe | annual return | vol | max DD | trades | costs RUB |\n|---|---|---|---|---|---|---|")
    for k, lab in (("m", "costs (base)"), ("x2", "costs x2"), ("base", f"ATR stress slippage {SLIP_ATR_K['base']:.0%}"),
                   ("severe", f"ATR stress slippage {SLIP_ATR_K['severe']:.0%}"), ("gross", "no costs")):
        s = M[k]
        a(f"| {lab} | {_f(s['sharpe'])} | {_p(s['cagr'])} | {_p(s['vol'])[1:]} | {_p(s['max_dd'])} | {s['trades']} | "
          f"{s['cost_rub']:,.0f} |")
    a(f"\nIn the market (any instrument): {o['in_market']:.0%} of days. Sortino {_f(m['sortino'])}, hit rate "
      f"{_p(m['hit_rate'])[1:]}, longest underwater {m['underwater_years']:.1f} years "
      f"({m['underwater_from']}..{m['underwater_to']}). Margin used: average {_p(m['margin_used_avg'])[1:]}, peak "
      f"{_p(m['margin_used_max'])[1:]}.\n")
    a(f"Deflated Sharpe **{o['dsr']:.2f}** over {o['n_trials']} trials of the positioning family (this run: main, "
      f"5 instrument legs, 4 other holding periods); probabilistic Sharpe vs 0 without deflation {o['psr0']:.2f}.\n")
    a("![equity](futoi_extreme_FUTOI5_D.png)\n")

    a("## Per instrument (legs of the pooled run)\n")
    a("| | from | entries (long) | Sharpe | P&L RUB | share of P&L | costs RUB | avg contracts |\n|---|---|---|---|---|---|---|---|")
    for lg in o["legs"]:
        a(f"| {lg['ticker']} | {lg['start']} | {lg['entries']} ({lg['long']}) | {_f(lg['sharpe'])} | {lg['pnl_rub']:,.0f} | "
          f"{_p(lg['share_pnl'])} | {lg['cost_rub']:,.0f} | {lg['avg_contracts']:.1f} |")
    a("\nEach leg has 8-13 entries: a per-instrument Sharpe is noise-dominated (standard error ~0.45-0.65). Picking "
      "the good instruments afterwards would be selection on seen data; the legs are logged as trials.\n")

    a("## Episodes and statistical power\n")
    e = o["ep"]
    a(f"- Entries: **{e['entries']}** ({e['long_share']:.0%} long, i.e. individuals net short at the extreme); time "
      f"clusters (union of overlapping holding windows across instruments): **{e['clusters']}**. Instruments are "
      "correlated (Si-CNY, RTS with everything in 2022), so the effective number of independent episodes is between "
      "the two.")
    a(f"- Vol-normalised episode return (gross, open to open, in units of the 20-day sd): mean {e['mean_z']:+.2f}, "
      f"t {e['t_entries']:+.2f} over entries, **t {e['t_clusters']:+.2f} over clusters**; hit rate {e['hit']:.0%}, "
      f"mean raw return {e['mean_ret']:+.2%} per episode.")
    pe, pc = o["power"]["entries"], o["power"]["clusters"]
    a(f"- **Minimum detectable effect** (one-sided 5%, 80% power): {pe['mde_episode_sd']:.2f} sd per episode with "
      f"{pe['n']} independent episodes, {pc['mde_episode_sd']:.2f} sd with {pc['n']}. For a 20-day hold of a contract "
      "with 1.5% daily vol (20-day sd ~6.7%) that is an average move of "
      f"{pe['mde_episode_sd'] * 0.067:.1%}..{pc['mde_episode_sd'] * 0.067:.1%} against the individuals per episode. "
      f"In annual Sharpe of the pooled strategy: **{pe['mde_sharpe']:.2f}** over {o['years']:.1f} years (Sharpe that "
      f"gives t = 2: {pe['sharpe_t2']:.2f}). Any true edge below a Sharpe of ~1 is invisible on this sample: a "
      "negative result does not prove there is no effect, only that there is no large one.")
    a("- Published evidence on retail-sentiment signals (COT small speculators etc.) points to small, unstable effects, "
      "well below this threshold.\n")

    ep = o["episodes"]
    top = ep.loc[ep.z.idxmax()]
    rest = ep.drop(index=top.name)
    a("## What drives the number\n")
    a(f"- **Long bias**: {e['long_share']:.0%} of entries are long (individuals are net short at most extremes), "
      f"in a window where the same book held long gives Sharpe {_f(o['buy_hold']['sharpe'])}. The strategy "
      f"({_f(m['sharpe'])}) is only slightly better than simply being long. By direction the mean vol-normalised "
      f"episode return is {ep[ep.direction > 0].z.mean():+.2f} sd for longs and {ep[ep.direction < 0].z.mean():+.2f} sd "
      "for shorts; the short side rests largely on the one episode below.")
    a(f"- **One episode**: the best entry is {top.ticker} {'long' if top.direction > 0 else 'short'} from "
      f"{pd.Timestamp(top.entry).date()} ({top.ret:+.1%}, {top.z:+.1f} sd), straight through the 2022-02-24 crash. "
      f"Without it the mean episode is {rest.z.mean():+.2f} sd, t {tstat(rest.z):+.2f} over entries, "
      f"{tstat(rest.groupby('cluster').z.mean()):+.2f} over clusters.")
    a("- Instrument legs disagree across holding periods (below): Si is negative at 20 days and positive at 30, "
      "RTS the opposite at 10-15 days. That is what noise looks like with 8-13 entries per instrument.\n")
    a("## Holding periods (diagnostic only, preregistered: 20)\n")
    a("| hold | Sharpe | Sharpe x2 | annual | entries | " + " | ".join(o["tickers"]) + " |\n" + "|---" * (5 + len(o["tickers"])) + "|")
    for d in o["diag"]:
        a(f"| {d['hold']}{' (main)' if d['hold'] == o['params']['hold'] else ''} | {_f(d['sharpe'])} | {_f(d['sharpe_x2'])} | "
          f"{_p(d['annual'])} | {d['entries']} | " + " | ".join(_f(d['per_ticker'][t]) for t in o["tickers"]) + " |")
    a("\nNot used to change the specification: switching to the best hold now would be fitting on seen data.\n")

    a("## Regimes and years\n")
    a("| regime | days | trades | Sharpe | return | |\n|---|---|---|---|---|---|")
    for r in o["regimes"].itertuples():
        if r.days:
            a(f"| {r.regime} | {r.days} | {r.trades} | {_f(r.sharpe)} | {_p(r.ret)} | {r.flag} |")
    a(f"\nRegimes with < {MIN_REGIME_TRADES} trades are LOW SAMPLE (all of them here). Sharpe without the stress "
      f"window {STRESS.start}..{STRESS.end}: {_f(o['sharpe_ex_stress'])}.\n")
    a("| year | Sharpe | return | entries |\n|---|---|---|---|")
    for r in o["years_table"].itertuples():
        a(f"| {r.year} | {_f(r.sharpe)} | {_p(r.ret)} | {r.entries} |")
    a("")

    a("## Benchmarks and Monte Carlo\n")
    bh, rd = o["buy_hold"], o["random"]
    a(f"- Buy & hold (long all five from their signal start, same book): Sharpe {_f(bh['sharpe'])}, return "
      f"{_p(bh['cagr'])}, max DD {_p(bh['max_dd'])}.")
    a(f"- Random entries ({rd['n']} runs, same number of entries per instrument, same 20-day hold, random direction): "
      f"median Sharpe {_f(rd['median'])}, p95 {_f(rd['p95'])}; the strategy is at percentile {_f(rd['pct'], '{:.0f}')}.")
    nz = o["noise"]
    if nz:
        a(f"- Execution noise ({nz['n']} runs: 1-day delays with p = 1/2, costs x U(1,3), ATR slippage): profitable "
          f"{nz['share_profitable']:.0%}, median Sharpe {_f(nz['median_sharpe'])}, annual return p5 "
          f"{_p(nz['annual_return_p5'])}, p50 {_p(nz['annual_return_p50'])}.")
    tb = o["trade_boot"]
    if tb:
        a(f"- Trade bootstrap ({tb['n']}): max drawdown p50 {_p(tb['max_dd']['p50'])}, p95 {_p(tb['max_dd']['p5'])}; "
          f"probability of a loss over the period {tb['prob_loss']:.0%}.")
    a(f"- 20-day block bootstrap of daily returns: max drawdown p50 {_p(o['block_dd']['p50'])}, p95 "
      f"{_p(o['block_dd']['p5'])}.")
    a(f"- Look-ahead check ({o['lookahead']['cuts']} cuts; prices after the cut and FUTOI after cut - 14 days "
      f"corrupted): {'PASS' if o['lookahead']['pass'] else 'FAIL ' + str(o['lookahead']['changed'])}.")
    a("- Synthetic price markets (block / i.i.d.): not applicable, the signal does not come from prices.")
    a("- The trade bootstrap strings round trips one after another, while up to five overlap in time here; it is the "
      "protocol's measure and is kept as preregistered (the block bootstrap of daily returns is shown alongside).\n")
    a("## Deviation from the preregistration text\n")
    a("- The preregistration said 23 time clusters (computed before the run with holding windows from the signal date "
      "to 19 trading days later). The evaluation code, committed with the preregistration, merges windows from the "
      "execution day to the exit day (one day later and one day longer), which joins three more pairs: 20 clusters. "
      "The criterion (>= 20) still holds, at the limit. Criteria and code were not changed.\n")

    a("## Caveats\n")
    a("- **History was re-published on 2025-06-21**: every FUTOI row before mid-2025 carries that publication "
      "time, so it cannot be proven that these numbers are the ones a free user saw in real time (14 days later). "
      "Revisions are possible (no evidence of them). The whole test window is affected; only the holdout and the "
      "reserve are published point-in-time.")
    a("- ~4.8 years, almost all inside the 2022 break and the 2024 Si break; CNY has only 2.5 years.")
    a("- FIZ/YUR is the exchange's classification of accounts; market makers and brokers' own books are inside YUR.")
    a("- Exchange fees are estimates (TODO-verify); with 20-day holds costs are small, so this matters less than "
      "for the hourly trend strategy.")
    return "\n".join(L) + "\n"


def write(o):
    base = os.path.join(REPORTS, f"{NAME}_{KEY}_D")
    o["in_market"] = float((o["res"].daily.pos_abs[o["res"].daily.index >= pd.Timestamp(o["start"])] > 0).mean())
    chart(o, base + ".png")
    with open(base + ".md", "w") as f:
        f.write(md(o))
    j = {k: o[k] for k in ("params", "tickers", "version", "data_sha256", "start", "end", "years", "starts",
                           "holdout_start", "dsr", "psr0", "n_trials", "ep", "power", "diag", "random", "noise",
                           "trade_boot", "block_dd", "sharpe_ex_stress", "lookahead", "criteria", "verdict", "in_market")}
    j["main"] = {k: o["M"][k] for k in ("m", "x2", "base", "severe", "gross")}
    j["legs"] = [{k: v for k, v in lg.items() if k != "regimes"} for lg in o["legs"]]
    j["regimes"] = o["regimes"].to_dict("records")
    j["years_table"] = o["years_table"].to_dict("records")
    j["episodes"] = o["episodes"].assign(**{c: o["episodes"][c].astype(str) for c in ("signal_date", "entry", "exit")}
                                         ).to_dict("records")
    with open(base + ".json", "w") as f:
        json.dump(_clean(j), f, indent=1, default=str)
    return base + ".md"
