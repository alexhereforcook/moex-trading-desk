"""Evaluation of the trend portfolio (I-003) against Donchian Si H alone, on pre-holdout data only.

What is computed (the protocol items that apply to a portfolio with parameters fixed in advance):
  * main run, costs x2, ATR stress slippage (base and severe), no-cost run
  * Si H alone with the same code (identical to the protocol's main run) as the reference
  * every instrument alone (Donchian 40/20, 12% vol target): correlations and stand-alone quality
  * contribution of each instrument to portfolio P&L and risk
  * Deflated Sharpe over the whole trend family (journal.trials)
  * parameter grid as a plateau diagnostic for the portfolio as a whole (same parameters on every
    instrument), plus walk-forward on that grid as a diagnostic (parameters stay 40/20)
  * look-ahead check on the portfolio (corrupt future bars of every instrument, past contracts unchanged)
  * benchmarks: buy & hold portfolio, random entries with each instrument's trade count and lengths
  * Monte Carlo: execution noise, 20-day block bootstrap of daily returns (drawdown), Si H trade bootstrap
  * regimes R1..R4
  * minimum account with whole contracts (feasibility check, not logged as trials)
Every backtest run (main, grid, stand-alone instruments) is appended to strategies/journal.csv.
"""
import numpy as np
import pandas as pd

from .. import ideas
from ..examples.donchian import Donchian
from . import journal, montecarlo, plateau
from .config import SLIP_ATR_K, TRADING_DAYS
from .data import HOLDOUT_START, RESERVE_AFTER
from .engine import Prepared
from .metrics import deflated_sharpe, max_drawdown, sharpe, summary
from .portfolio import (KEY, NAME, TICKERS, Book, block_bootstrap_dd, load_book, portfolio_strategy,
                        random_positions, signals)
from .protocol import (WF_MIN_POSITIVE, n_entries, param_stability, regime_table, selectable, walk_forward,
                       wf_efficiency)
from .sizing import stress_slippage

PARAMS = {"entry": 40, "exit": 20}               # from Donchian Si H, not refitted
SIZING = "eq_risk_exante_cov"
ACCOUNTS = (300_000, 500_000, 1_000_000, 2_000_000, 3_000_000, 5_000_000, 10_000_000)
SEED = 7


def _stress_preps(book, k):
    return {t: Prepared(book.bars[t], book.inst[t], account=book.account,
                        slip_points=stress_slippage(book.bars[t], book.inst[t], k)) for t in book.tickers}


def _metrics_set(book, n):
    """Metrics of one sized book: normal, x2, gross, stress base/severe."""
    res, per = book.simulate(n)
    m = summary(res)
    out = {"m": m, "res": res, "per": per,
           "x2": summary(book.simulate(n, cost_mult=2.0)[0], trades=res.trades),
           "gross": summary(book.simulate(n, cost_mult=0.0)[0], trades=res.trades)}
    for lvl, k in SLIP_ATR_K.items():
        out[lvl] = summary(book.simulate(n, preps=_stress_preps(book, k))[0], trades=res.trades)
    return out


def _jp(params, tickers=None):
    return {**params, "sizing": SIZING, "tickers": list(tickers)} if tickers else {**params, "sizing": "vol"}


def execution_noise(book, n, runs, seed=SEED):
    """Every position change delayed one bar with p = 1/2 (per instrument), costs x U(1,3), ATR slippage."""
    rng = np.random.default_rng(seed)
    preps = _stress_preps(book, SLIP_ATR_K["base"])
    sh, an = np.empty(runs), np.empty(runs)
    for i in range(runs):
        nn = {}
        for t in book.tickers:
            x = np.asarray(n[t], float)
            ch = np.r_[False, x[1:] != x[:-1]]
            d = ch & (rng.random(len(x)) < 0.5)
            y = x.copy()
            y[d] = x[np.maximum(np.flatnonzero(d) - 1, 0)]
            nn[t] = y
        r, _ = book.daily_returns(nn, cost_mult=rng.uniform(1, 3), preps=preps)
        sh[i], an[i] = sharpe(r), r.mean() * TRADING_DAYS
    return {"n": runs, "share_profitable": float((an > 0).mean()), "median_sharpe": float(np.median(sh)),
            "annual_return_p5": float(np.percentile(an, 5)), "annual_return_p50": float(np.median(an))}


def random_benchmark(book, trades, runs, seed=SEED):
    rng = np.random.default_rng(seed)
    out = np.empty(runs)
    for i in range(runs):
        sig = {t: random_positions(len(book.bars[t]), trades[trades.ticker == t], rng) for t in book.tickers}
        out[i] = sharpe(book.daily_returns(book.contracts(sig))[0])
    return out


def check_lookahead(bars_by, strategy, cuts=5, seed=SEED):
    """Corrupt every instrument's bars after a cut time; contracts up to the cut must not change."""
    rng = np.random.default_rng(seed)
    base_book = Book(bars_by)
    base = base_book.contracts(signals(strategy, base_book))
    times = base_book.index
    bad = []
    cols = [c for c in ("open", "high", "low", "close", "mark", "adj_open", "adj_high", "adj_low", "adj_close",
                        "roll_open") if c in next(iter(bars_by.values()))]
    for cut in rng.choice(times[len(times) // 5: -10], size=cuts, replace=False):
        cb = {}
        for t, b in bars_by.items():
            b = b.copy()
            after = b.index > cut
            noise = rng.lognormal(0, 0.2, size=int(after.sum()))
            for c in cols:
                b.loc[after, c] = b.loc[after, c].to_numpy() * noise
            cb[t] = b
        bk = Book(cb)
        got = bk.contracts(signals(strategy, bk))
        for t in bars_by:
            m = bars_by[t].index <= cut
            if not np.array_equal(base[t][m], got[t][m]):
                bad.append((str(cut), t))
    return not bad, {"cuts": cuts, "changed": bad[:5]}


def min_account(bars_by, strategy, accounts=ACCOUNTS):
    rows = []
    ref = None
    for a in accounts:
        bk = Book(bars_by, account=a)
        sig = signals(strategy, bk)
        n = bk.contracts(sig)
        if ref is None:
            ref = bk.daily_returns(bk.contracts(sig, fractional=True))[0]
        r = bk.daily_returns(n)[0]
        res, _ = bk.simulate(n)
        on = np.concatenate([np.sign(np.nan_to_num(np.asarray(sig[t], float))) != 0 for t in bk.tickers])
        # signal on but sized to zero (shifted: the executed position follows the signal one bar later)
        zero = np.concatenate([np.asarray(n[t]) == 0 for t in bk.tickers])
        med = {t: float(np.median(np.abs(n[t][n[t] != 0]))) if (n[t] != 0).any() else 0.0 for t in bk.tickers}
        rr, ff = r.align(ref, fill_value=0.0)
        rows.append({"account": a, "contracts_median": med, "flat_when_signal": float((on & zero).sum() / max(on.sum(), 1)),
                     "vol": float(r.std() * np.sqrt(TRADING_DAYS)), "sharpe": sharpe(r),
                     "max_dd": max_drawdown(r, compound=False), "corr_fractional": float(np.corrcoef(rr, ff)[0, 1]),
                     "margin_max": float(res.daily.margin_used.max()),
                     "margin_avg": float(res.daily.margin_used[res.daily.pos_abs > 0].mean())})
    return pd.DataFrame(rows)


def evaluate(n_random=1000, n_noise=1000, n_boot=5000, journal_path=None, tickers=TICKERS, book=None,
             accounts=ACCOUNTS):
    ideas.require(NAME)
    ideas.require("donchian")
    book = book or load_book(tickers)
    base = Donchian(**PARAMS)
    ps = portfolio_strategy(base)
    start = str(pd.Timestamp(min(b.date.min() for b in book.bars.values())).date())
    end = str(pd.Timestamp(max(b.date.max() for b in book.bars.values())).date())
    out = {"params": PARAMS, "tickers": list(book.tickers), "start": start, "end": end,
           "version": journal.version(ps), "holdout_start": str(HOLDOUT_START.date()),
           "reserve_after": str(RESERVE_AFTER.date()),
           "starts": {t: str(pd.Timestamp(b.date.min()).date()) for t, b in book.bars.items()}}

    # main portfolio run
    sig = signals(base, book)
    n = book.contracts(sig)
    P = _metrics_set(book, n)
    journal.log_trials(ps, KEY, "H", "main", [(_jp(PARAMS, book.tickers), start, end, P["m"]["sharpe"], P["m"]["trades"], 1.0),
                                              (_jp(PARAMS, book.tickers), start, end, P["x2"]["sharpe"], P["m"]["trades"], 2.0)],
                       path=journal_path)

    # each instrument alone (Si = the Si H reference)
    alone, alone_ret = {}, {}
    for t in book.tickers:
        bk = Book({t: book.bars[t]}, account=book.account, instruments={t: book.inst[t]})
        nt = bk.contracts({t: sig[t]})
        ms = _metrics_set(bk, nt) if t == "Si" else None
        res, _ = bk.simulate(nt)
        m = summary(res)
        alone[t] = {"m": m, "full": ms, "res": res, "book": bk, "n": nt}
        alone_ret[t] = res.daily.ret
        journal.log_trials(base, t, "H", "main", [(_jp(PARAMS), m["start"], m["end"], m["sharpe"], m["trades"], 1.0)],
                           path=journal_path)
    out["alone"] = {t: a["m"] for t, a in alone.items()}
    si = alone.get("Si")

    # correlations of stand-alone daily returns and of in-portfolio P&L
    ar = pd.DataFrame(alone_ret).sort_index()
    out["corr_alone"] = ar.corr(min_periods=120)
    per_ret = pd.DataFrame({t: r.daily.ret for t, r in P["per"].items()}).fillna(0.0).sort_index()
    out["corr_in_portfolio"] = per_ret.corr()
    port = P["res"].daily.ret
    var = port.var()
    contrib = []
    for t in book.tickers:
        r = per_ret[t].reindex(port.index).fillna(0.0)
        contrib.append({"ticker": t, "pnl_rub": float(P["per"][t].daily.net.sum()),
                        "share_pnl": float(P["per"][t].daily.net.sum() / P["res"].daily.net.sum()),
                        "risk_share": float(r.cov(port) / var) if var > 0 else np.nan,
                        "sharpe_in_portfolio": sharpe(r[r.index >= pd.Timestamp(out["starts"][t])]),
                        "trades": int(len(P["per"][t].trades)), "cost_rub": float(P["per"][t].daily.cost.sum()),
                        "avg_contracts": float(np.abs(n[t][n[t] != 0]).mean()) if (n[t] != 0).any() else 0.0})
    out["contribution"] = pd.DataFrame(contrib)
    out["corr_pairs_mean"] = float(out["corr_alone"].where(~np.eye(len(book.tickers), dtype=bool)).stack().mean())

    # grid as a plateau diagnostic for the whole portfolio (logged)
    points = base.grid_points()
    g_ret, g_sh, g_gross, g_tr = [], [], [], []
    for p in points:
        s = base.with_params(**p)
        sg = signals(s, book)
        nn = book.contracts(sg)
        r = book.daily_returns(nn)[0]
        g_ret.append(r)
        g_sh.append(sharpe(r))
        g_gross.append(sharpe(book.daily_returns(nn, cost_mult=0.0)[0]))
        g_tr.append(sum(n_entries(sg[t]) for t in book.tickers))
    journal.log_trials(ps, KEY, "H", "grid", [(_jp({**PARAMS, **p}, book.tickers), start, end, g_sh[i], g_tr[i], 1.0)
                                             for i, p in enumerate(points)], path=journal_path)
    pl = plateau.analyse(points, selectable(g_sh, g_tr), base.grid)
    fixed_i = points.index(PARAMS)
    out.update(grid_points=points, grid_sharpe=g_sh, grid_gross=g_gross, grid_trades=g_tr, plateau=pl,
               fixed_index=fixed_i, grid_rank=int((np.array(g_sh) > g_sh[fixed_i]).sum()) + 1)
    mask = [x >= plateau.MIN_GRID_TRADES for x in g_tr]
    wf, oos = walk_forward(dict(enumerate(g_ret)), start, end, points, base.grid, mask=mask)
    wfa, oos_a = walk_forward(dict(enumerate(g_ret)), start, end, points, base.grid, anchored=True, mask=mask)
    journal.log_trials(ps, KEY, "H", "wf", [(_jp({**PARAMS, **r.params}, book.tickers), r.test.split("..")[0],
                                            r.test.split("..")[1], r.test_sharpe, "", 1.0) for r in wf.itertuples()],
                       path=journal_path)
    out.update(wf=wf, oos=oos, wfa=wfa, oos_a=oos_a, wfe=wf_efficiency(wf),
               wf_share=float((wf.test_sharpe > 0).mean()) if len(wf) else 0.0,
               wf_stability=param_stability(wf, points, base.grid)[0])
    fixed_years = []
    for r in wf.itertuples():                       # the fixed 40/20 in the same test years
        a, b = r.test.split("..")
        x = g_ret[fixed_i]
        fixed_years.append(sharpe(x[(x.index >= a) & (x.index <= b)]))
    out["wf_fixed_share"] = float(np.mean(np.array(fixed_years) > 0)) if fixed_years else 0.0
    out["wf_fixed_years"] = fixed_years

    # deflated sharpe over the trend family (after logging)
    nt, tsh = journal.trials(NAME, path=journal_path)
    m = P["m"]
    out["dsr"] = deflated_sharpe(m["sharpe"], m["days"], nt, tsh, m["skew"], m["kurtosis"])
    out["n_trials"] = nt
    if si:
        sm = si["m"]
        out["dsr_si"] = deflated_sharpe(sm["sharpe"], sm["days"], nt, tsh, sm["skew"], sm["kurtosis"])

    # look-ahead
    ok, la = check_lookahead(book.bars, base)
    out["lookahead"] = {"pass": ok, **la}

    # benchmarks
    bh_n = book.contracts({t: np.ones(len(book.bars[t])) for t in book.tickers})
    out["buy_hold"] = summary(book.simulate(bh_n)[0])
    rnd = random_benchmark(book, P["res"].trades, n_random) if n_random else np.array([])
    out["random"] = {"n": len(rnd), "p95": float(np.percentile(rnd, 95)) if len(rnd) else np.nan,
                     "pct": float((rnd < m["sharpe"]).mean() * 100) if len(rnd) else np.nan,
                     "median": float(np.median(rnd)) if len(rnd) else np.nan}

    # monte carlo
    out["noise"] = execution_noise(book, n, n_noise) if n_noise else None
    out["block_dd"] = block_bootstrap_dd(port, n=n_boot)
    if si:
        out["noise_si"] = execution_noise(si["book"], si["n"], n_noise) if n_noise else None
        out["block_dd_si"] = block_bootstrap_dd(si["res"].daily.ret, n=n_boot)
        out["trade_boot_si"] = montecarlo.trade_bootstrap(si["res"].trades, si["m"]["start"], si["m"]["end"],
                                                          account=book.account, n=n_boot)

    # regimes
    out["regimes"] = regime_table(P["res"])
    out["regimes_si"] = regime_table(si["res"]) if si else None
    out["regimes_alone"] = {t: regime_table(a["res"]) for t, a in alone.items()}

    # realised vol per year (does the ex-ante estimate hit 12%?)
    out["vol_by_year"] = port.groupby(port.index.year).std() * np.sqrt(TRADING_DAYS)

    # minimum account (not logged: feasibility, not a strategy change)
    out["accounts"] = min_account(book.bars, base, accounts) if accounts else None

    out.update(P=P, si=si, account=book.account)
    return out

