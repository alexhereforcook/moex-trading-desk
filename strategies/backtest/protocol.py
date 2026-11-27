"""Validation protocol from docs/protocol.md, enforced in code. run_protocol() evaluates a strategy on one
ticker/timeframe and returns all checks with numbers plus the per-regime table.

 1 Holdout       nothing from HOLDOUT_START (fixed, data.py) is loaded; final_run() is the only way in, logged, once
                 per version; data after RESERVE_AFTER is never loaded
 2 Trial log     every evaluation goes to strategies/journal.csv; Deflated Sharpe >= 0.95, with the number of
                 trials counted over the whole family of the idea (strategies/IDEAS.md: all strategies, tickers,
                 timeframes, parameter sets, sizings); unregistered strategies are refused
 3 Walk-forward  3y train / 1y test / 1y step, parameters picked on train by the plateau rule; >= 70% of test
                 windows positive and parameters stable between windows (>= 50% of moves within one grid step).
                 Also reported: stitched out-of-sample equity, walk-forward efficiency (OOS / IS Sharpe, < 0.5 is a
                 warning) and an anchored (expanding train) variant
 4 Costs         Sharpe > 0 after costs, with costs doubled, and with ATR-scaled stress slippage (base k)
 5 Look-ahead    corrupting bars after a cut point changes no signal before it (20 cuts), and scaling past
                 prices (what back-adjustment does) changes no signal either
 6 Robustness    parameters = plateau centre (max of the neighbourhood-smoothed Sharpe), not the raw maximum;
                 >= 70% of its neighbours positive and >= 50% of its Sharpe, connected good region >= 3 points,
                 and the raw maximum is not an isolated peak. Heatmaps before and after costs in the report
 7 Benchmarks    Sharpe above buy & hold and above the 95th percentile of 1000 random-entry runs with the
                 same number of trades and holding periods
 8 Monte Carlo   execution noise (delays, costs x U(1,3), ATR slippage): 5th percentile of annual return > 0;
                 trade bootstrap: 95th percentile drawdown within the limit; synthetic markets reported
 + Regimes       metrics per market regime; positive in only one regime with enough trades = red flag
"""
import numpy as np
import pandas as pd

from .. import ideas
from ..data.regimes import REGIMES, regime_of
from . import journal, montecarlo, plateau
from .attribution import attribution
from .config import ACCOUNT_RUB, SLIP_ATR_K, instrument
from .data import HoldoutLocked, load_bars, strategy_view
from .engine import Prepared, daily_returns, simulate
from .metrics import deflated_sharpe, sharpe, summary
from .sizing import stress_slippage, vol_target_contracts

DSR_MIN = 0.95
WF_TRAIN_YEARS, WF_TEST_YEARS = 3, 1
WF_MIN_POSITIVE = 0.70
WF_MIN_STABLE = 0.50          # share of window-to-window parameter moves within one grid step
WFE_WARN = 0.50
ROBUST_MIN_SHARE, ROBUST_MIN_RATIO = 0.70, 0.50
N_RANDOM, RANDOM_PCT = 1000, 95
LOOKAHEAD_CUTS = 20
MIN_REGIME_TRADES = 30
SEED = 7


def check_lookahead(strategy, view, cuts=LOOKAHEAD_CUTS, seed=SEED):
    """(passed, details). Corrupt everything after a random cut and compare signals up to the cut;
    then multiply all prices by a constant (back-adjustment does that to past segments) and compare."""
    rng = np.random.default_rng(seed)
    base = np.asarray(strategy.signals(view), float)
    n = len(view)
    bad_cuts = []
    for t in rng.integers(n // 10, n - 2, size=cuts):
        v = view.copy()
        noise = rng.lognormal(0, 0.2, size=(n - t - 1, 4))
        v.iloc[t + 1:, :4] = v.iloc[t + 1:, :4].to_numpy() * noise
        v.iloc[t + 1:, 4] = rng.permutation(v.iloc[t + 1:, 4].to_numpy())
        s = np.asarray(strategy.signals(v), float)
        if not np.array_equal(np.nan_to_num(base[:t + 1], nan=9), np.nan_to_num(s[:t + 1], nan=9)):
            bad_cuts.append(int(t))
    scaled = view.copy()
    scaled.iloc[:, :4] *= 4.0        # a power of two scales floats exactly: any change is the strategy's
    scale_ok = np.array_equal(np.nan_to_num(base, nan=9), np.nan_to_num(np.asarray(strategy.signals(scaled), float), nan=9))
    return (not bad_cuts and scale_ok), {"cuts": cuts, "cuts_changed": bad_cuts[:5], "n_changed": len(bad_cuts),
                                          "scale_invariant": scale_ok}


def random_benchmark(prep, trades, n_runs=N_RANDOM, seed=SEED, size=lambda x: x):
    """Sharpes of random strategies: same number of round trips, holding lengths resampled from the
    strategy's own, random direction, random non-overlapping placement, same costs."""
    rng = np.random.default_rng(seed)
    n, k = prep.n, len(trades)
    if k == 0:
        return np.array([])
    lengths = trades.bars.to_numpy(int)
    out = np.empty(n_runs)
    for j in range(n_runs):
        ln = rng.choice(lengths, size=k, replace=True)
        if ln.sum() >= n:
            ln = np.maximum(1, (ln * (n - 1) / ln.sum()).astype(int))
        free = n - ln.sum()
        gaps = np.diff(np.r_[0, np.sort(rng.integers(0, free + 1, size=k)), free])  # k+1 gaps summing to free
        pos = np.zeros(n)
        i = gaps[0]
        for g, L in zip(gaps[1:], ln):
            pos[i:i + L] = rng.choice((-1.0, 1.0))
            i += L + g
        # target is executed one bar later: shift back so the held position matches `pos`
        out[j] = sharpe(daily_returns(prep, size(np.r_[pos[1:], 0.0])))
    return out


def walk_forward(grid_returns, start, end, points, grid, anchored=False, mask=None):
    """grid_returns: {i: daily return series of points[i]}. Calendar-year windows; parameters picked on the
    train window by the plateau rule. Returns (window table, stitched out-of-sample daily returns)."""
    rows, oos = [], []
    first = pd.Timestamp(start)
    a = first
    while True:
        tr_end = a + pd.DateOffset(years=WF_TRAIN_YEARS)
        te_end = tr_end + pd.DateOffset(years=WF_TEST_YEARS)
        if te_end > pd.Timestamp(end) + pd.Timedelta(days=1):
            break
        tr_start = first if anchored else a
        tr = [sharpe(grid_returns[i][(grid_returns[i].index >= tr_start) & (grid_returns[i].index < tr_end)])
              if mask is None or mask[i] else np.nan for i in range(len(points))]
        best, _ = plateau.select(points, tr, grid) if grid else (int(np.nanargmax(tr)), None)
        te = grid_returns[best]
        te = te[(te.index >= tr_end) & (te.index < te_end)]
        oos.append(te)
        rows.append({"train": f"{tr_start.date()}..{(tr_end - pd.Timedelta(days=1)).date()}",
                     "test": f"{tr_end.date()}..{(te_end - pd.Timedelta(days=1)).date()}",
                     "params": points[best], "idx": best, "train_sharpe": tr[best], "test_sharpe": sharpe(te),
                     "test_return": float(te.sum())})
        a = a + pd.DateOffset(years=WF_TEST_YEARS)
    return pd.DataFrame(rows), (pd.concat(oos) if oos else pd.Series(dtype=float))


def param_stability(wf, points, grid):
    """Share of consecutive windows whose chosen parameters move at most one grid step (Chebyshev)."""
    if len(wf) < 2 or not grid:
        return 1.0, 0
    idx = [plateau.index_of(points[i], grid) for i in wf.idx]
    moves = [max(abs(x - y) for x, y in zip(a, b)) for a, b in zip(idx, idx[1:])]
    return float(np.mean([m <= 1 for m in moves])), int(len(set(wf.idx)))


def wf_efficiency(wf):
    """Mean OOS Sharpe / mean IS Sharpe over windows (NaN if IS <= 0)."""
    if wf.empty:
        return float("nan")
    is_ = wf.train_sharpe.mean()
    return float(wf.test_sharpe.mean() / is_) if is_ > 0 else float("nan")


def neighbours(chosen, grid, points):
    """Grid points within one step of the chosen parameters in every dimension (chosen excluded)."""
    idx = {k: grid[k].index(chosen[k]) if chosen[k] in grid[k] else None for k in grid}
    out = []
    for p in points:
        if p == {k: chosen[k] for k in grid}:
            continue
        if all(idx[k] is not None and abs(grid[k].index(p[k]) - idx[k]) <= 1 for k in grid):
            out.append(p)
    return out


def regime_table(result):
    d, t = result.daily, result.trades
    reg_d = regime_of(d.index)
    reg_t = regime_of(pd.DatetimeIndex(t.entry_date)) if len(t) else pd.Series(dtype=object)
    rows = []
    for name, a, b, _ in REGIMES:
        r = d.ret[reg_d.to_numpy() == name]
        n_tr = int((reg_t.to_numpy() == name).sum()) if len(t) else 0
        if r.empty:
            rows.append({"regime": name, "days": 0, "trades": 0, "sharpe": np.nan, "ret": np.nan, "flag": "no data"})
            continue
        rows.append({"regime": name, "days": len(r), "trades": n_tr, "sharpe": sharpe(r),
                     "ret": float((1 + r).prod() - 1),
                     "max_dd": float(((1 + r).cumprod() / (1 + r).cumprod().cummax() - 1).min()),
                     "flag": "LOW SAMPLE" if n_tr < MIN_REGIME_TRADES else ""})
    return pd.DataFrame(rows)


def _sizer(bars, inst, sizing):
    if sizing == "vol":
        n = vol_target_contracts(bars, inst)
        return ACCOUNT_RUB, (lambda sig: np.asarray(sig, float) * n)
    return None, (lambda sig: np.asarray(sig, float))


def n_entries(sig):
    """Round trips implied by a signal: number of switches into a non-zero direction."""
    s = np.sign(np.nan_to_num(np.asarray(sig, float)))
    return int(((s != np.r_[0, s[:-1]]) & (s != 0)).sum())


def evaluate_grid(strategy, view, prep, size, cost_mult=1.0):
    """([daily return series], [round trips]) for every grid point (in grid_points order)."""
    rets, trades = [], []
    for p in strategy.grid_points():
        sig = strategy.with_params(**p).signals(view)
        rets.append(daily_returns(prep, size(sig), cost_mult=cost_mult))
        trades.append(n_entries(sig))
    return rets, trades


def selectable(sharpes, trades):
    """Sharpes with untradable points (too few trades) masked as NaN for parameter selection."""
    return [s if n >= plateau.MIN_GRID_TRADES else np.nan for s, n in zip(sharpes, trades)]


def run_protocol(strategy, ticker, tf="D", n_random=N_RANDOM, journal_path=None, holdout_path=None, bars=None,
                 sizing="vol", n_boot=montecarlo.N_BOOT, n_noise=montecarlo.N_NOISE, n_synth=montecarlo.N_SYNTH):
    """sizing: "vol" (volatility target on a fixed account, default) or "fixed" (one contract per signal unit,
    capital = 3 x margin per contract). The strategy's own params are only the default when it has no grid:
    otherwise the plateau centre of the grid is used."""
    ideas.require(strategy.name)                                        # no backtest without an IDEAS.md entry
    inst = instrument(ticker)
    bars = load_bars(ticker, tf) if bars is None else bars
    view = strategy_view(bars)
    account, size = _sizer(bars, inst, sizing)
    prep = Prepared(bars, inst, account=account)
    jp = lambda p: {**p, "sizing": sizing}                               # noqa: E731
    start, end = str(bars.date.min().date()), str(bars.date.max().date())
    checks = {}

    # full grid before and after costs -> plateau choice
    points = strategy.grid_points()
    grid = strategy.grid
    if points:
        grid_ret, grid_trades = evaluate_grid(strategy, view, prep, size)
        grid_sh = [sharpe(r) for r in grid_ret]
        grid_gross = [sharpe(r) for r in evaluate_grid(strategy, view, prep, size, cost_mult=0.0)[0]]
        pl = plateau.analyse(points, selectable(grid_sh, grid_trades), grid)
        strategy = strategy.with_params(**points[pl["chosen"]])
        journal.log_trials(strategy, ticker, tf, "grid",
                           [(jp({**strategy.params, **p}), start, end, grid_sh[i], "", 1.0) for i, p in enumerate(points)],
                           path=journal_path)
    else:
        grid_ret, grid_sh, grid_gross, grid_trades, pl = [], [], [], [], None

    # main run with the chosen parameters
    sig = size(strategy.signals(view))
    res = simulate(prep, sig)
    m = summary(res)
    m2 = summary(simulate(prep, sig, cost_mult=2.0, with_trades=False), trades=res.trades)
    m0 = summary(simulate(prep, sig, cost_mult=0.0, with_trades=False), trades=res.trades)
    stress = {}
    for lvl, k in SLIP_ATR_K.items():
        sp = Prepared(bars, inst, account=account, slip_points=stress_slippage(bars, inst, k))
        stress[lvl] = summary(simulate(sp, sig, with_trades=False), trades=res.trades)
    journal.log_trials(strategy, ticker, tf, "main", [(jp(strategy.params), start, end, m["sharpe"], m["trades"], 1.0),
                                                     (jp(strategy.params), start, end, m2["sharpe"], m["trades"], 2.0)],
                       path=journal_path)

    # 1 holdout
    hs = bars.attrs["holdout_start"]
    used = journal.holdout_used(strategy, jp(strategy.params), ticker, tf, path=holdout_path)
    checks["1_holdout"] = {"pass": bool(bars.date.max() < hs),
                           "detail": f"data used up to {end}; holdout locked from {hs.date()}; "
                                     f"final run for this version: {'done' if used else 'not yet'}"}

    # 2 trial log + deflated sharpe (whole family)
    n_trials, trial_sh = journal.trials(strategy.name, path=journal_path)
    dsr = deflated_sharpe(m["sharpe"], m["days"], n_trials, trial_sh, np.nan_to_num(m["skew"]),
                          np.nan_to_num(m["kurtosis"], nan=3.0))
    checks["2_trials_dsr"] = {"pass": dsr >= DSR_MIN,
                              "detail": f"Sharpe {m['sharpe']:.2f}, {n_trials} trials of the {ideas.family_of(strategy.name)} "
                                        f"family (all strategies, tickers, timeframes, parameters, sizings), trial Sharpe sd {np.std(trial_sh):.2f}, "
                                        f"DSR {dsr:.2f} (need >= {DSR_MIN})"}

    # 3 walk-forward: rolling (decides) and anchored (comparison)
    gr = dict(enumerate(grid_ret)) if points else {0: daily_returns(prep, sig)}
    pts = points if points else [strategy.params]
    mask = [n >= plateau.MIN_GRID_TRADES for n in grid_trades] if points else None
    wf, oos = walk_forward(gr, start, end, pts, grid if points else {}, mask=mask)
    wfa, oos_a = walk_forward(gr, start, end, pts, grid if points else {}, anchored=True, mask=mask)
    share = float((wf.test_sharpe > 0).mean()) if len(wf) else 0.0
    share_a = float((wfa.test_sharpe > 0).mean()) if len(wfa) else 0.0
    stab, distinct = param_stability(wf, pts, grid if points else {})
    wfe, wfe_a = wf_efficiency(wf), wf_efficiency(wfa)
    journal.log_trials(strategy, ticker, tf, "wf", [(jp({**strategy.params, **r.params}), r.test.split("..")[0],
                                                     r.test.split("..")[1], r.test_sharpe, "", 1.0)
                                                    for r in wf.itertuples()], path=journal_path)
    checks["3_walk_forward"] = {
        "pass": len(wf) > 0 and share >= WF_MIN_POSITIVE and stab >= WF_MIN_STABLE,
        "detail": f"rolling: {int((wf.test_sharpe > 0).sum()) if len(wf) else 0}/{len(wf)} test years positive "
                  f"({share:.0%}, need >= {WF_MIN_POSITIVE:.0%}), OOS Sharpe {sharpe(oos):.2f}, WFE {wfe:.2f}"
                  f"{' (WARNING < 0.5)' if not wfe >= WFE_WARN else ''}; parameter stability {stab:.0%} "
                  f"(need >= {WF_MIN_STABLE:.0%}), {distinct} distinct choices; anchored: {share_a:.0%} positive, "
                  f"OOS Sharpe {sharpe(oos_a):.2f}, WFE {wfe_a:.2f}"}

    # 4 costs
    share_cost = m["cost_rub"] / abs(m0["net_rub"]) if m0["net_rub"] else float("nan")
    checks["4_costs"] = {"pass": m["sharpe"] > 0 and m2["sharpe"] > 0 and stress["base"]["sharpe"] > 0,
                         "detail": f"Sharpe gross {m0['sharpe']:.2f}, net {m['sharpe']:.2f}, costs x2 {m2['sharpe']:.2f}, "
                                   f"ATR slippage k={SLIP_ATR_K['base']:g} {stress['base']['sharpe']:.2f} "
                                   f"(k={SLIP_ATR_K['severe']:g} {stress['severe']['sharpe']:.2f}); "
                                   f"costs {m['cost_rub']:,.0f} RUB = {share_cost:.0%} of gross P&L; "
                                   f"turnover {m['turnover_per_year']:.0f} contracts/year"}

    # 5 look-ahead
    ok, la = check_lookahead(strategy, view)
    checks["5_lookahead"] = {"pass": ok, "detail": f"{la['cuts']} random cuts, {la['n_changed']} changed past signals; "
                                                   f"scale-invariant: {la['scale_invariant']}"}

    # 6 robustness: plateau
    if points:
        chosen = {k: strategy.params[k] for k in grid}
        nb = neighbours(chosen, grid, points)
        nb_sh = [grid_sh[points.index(p)] for p in nb]
        good = [x for x in nb_sh if x > 0 and x >= ROBUST_MIN_RATIO * m["sharpe"]]
        share_nb = len(good) / len(nb_sh) if nb_sh else 0.0
        ok6 = (m["sharpe"] > 0 and share_nb >= ROBUST_MIN_SHARE and pl["region_chosen"] >= plateau.MIN_REGION
               and not pl["best_isolated"])
        checks["6_robustness"] = {
            "pass": ok6,
            "detail": f"chosen {chosen} (plateau centre, smoothed Sharpe {pl['smoothed'][pl['chosen']]:.2f}"
                      f"{'; AT GRID EDGE in ' + ', '.join(pl['edge']) + ': the plateau may continue outside the grid' if pl['edge'] else ''}); raw max "
                      f"{points[pl['best']]} Sharpe {pl['max_sharpe']:.2f}{' ISOLATED PEAK' if pl['best_isolated'] else ''}; "
                      f"{len(good)}/{len(nb_sh)} neighbours good ({share_nb:.0%}); good region around chosen "
                      f"{pl['region_chosen']} points; {pl['good_share']:.0%} of the grid > 0 and > 50% of max; "
                      f"grid {min(grid_sh):.2f}..{max(grid_sh):.2f}"
                      + (f"; {pl['untradable']} points with < {plateau.MIN_GRID_TRADES} trades excluded" if pl["untradable"] else "")}
    else:
        checks["6_robustness"] = {"pass": False, "detail": "no parameter grid"}

    # 7 benchmarks
    bh_res = simulate(prep, size(np.ones(prep.n)))
    bh = summary(bh_res)
    rnd = random_benchmark(prep, res.trades, n_random, size=size)
    p95 = float(np.percentile(rnd, RANDOM_PCT)) if len(rnd) else float("nan")
    pct = float((rnd < m["sharpe"]).mean() * 100) if len(rnd) else float("nan")
    checks["7_benchmarks"] = {"pass": m["sharpe"] > bh["sharpe"] and m["sharpe"] > p95,
                              "detail": f"Sharpe {m['sharpe']:.2f} vs buy & hold {bh['sharpe']:.2f}; random entries "
                                        f"({len(rnd)} runs) p{RANDOM_PCT} {p95:.2f}, strategy at p{pct:.0f}"}

    # 8 monte carlo
    acct = account or float(np.nanmedian(prep.capital))
    boot = montecarlo.trade_bootstrap(res.trades, start, end, account=acct, n=n_boot)
    noise = montecarlo.execution_noise(bars, inst, sig, account, n=n_noise)
    bpd = len(bars) / max(bars.date.nunique(), 1)
    synth = montecarlo.synthetic(strategy, view, bpd, n=n_synth)
    dd95 = -boot["max_dd"]["p5"] if boot else float("nan")          # p5 of (negative) drawdown = 95th pct size
    checks["8_monte_carlo"] = {
        "pass": bool(boot) and noise["annual_return_p5"] > 0 and dd95 <= montecarlo.MAX_DD_ACCEPTABLE,
        "detail": f"execution noise ({noise['n']} runs): {noise['share_profitable']:.0%} profitable, median Sharpe "
                  f"{noise['median_sharpe']:.2f}, p5 annual return {noise['annual_return_p5']:+.1%} (need > 0); "
                  f"trade bootstrap ({boot['n'] if boot else 0}): p95 drawdown {dd95:.0%} of capital "
                  f"(limit {montecarlo.MAX_DD_ACCEPTABLE:.0%}); synthetic Sharpe real {synth['real']:.2f}, "
                  f"20-day blocks {synth['block20']['median']:.2f}, iid {synth['iid']['median']:.2f}"}

    regimes = regime_table(res)
    enough = regimes[(regimes.flag == "") & regimes.sharpe.notna()]
    pos = int((enough.sharpe > 0).sum())
    regime_flag = len(enough) >= 2 and pos <= 1
    return {"strategy": strategy, "ticker": ticker, "tf": tf, "sizing": sizing, "stress": stress,
            "attribution": attribution(res, bh_res.daily), "plateau": pl, "grid_points": points,
            "grid_sharpe": grid_sh, "grid_gross": grid_gross, "walk_forward": wf, "walk_forward_anchored": wfa,
            "oos": oos, "oos_anchored": oos_a, "wfe": wfe, "wfe_anchored": wfe_a, "param_stability": stab,
            "bootstrap": boot, "noise": noise, "synthetic": synth,
            "metrics": m, "metrics_x2": m2, "metrics_gross": m0, "buy_hold": bh, "checks": checks,
            "regimes": regimes, "regime_red_flag": regime_flag, "random": rnd, "result": res,
            "bh_daily": bh_res.daily,
            "passed": all(c["pass"] for c in checks.values()) and not regime_flag}


def final_run(strategy, ticker, tf="D", holdout_path=None, sizing="vol", expect=None, replay=False):
    """The one look at the holdout for this strategy version and parameters. Logged; a second call raises.

    Parameters come from the plateau rule on pre-holdout data. `expect` (from the preregistration) pins
    {"version", "params", "data_sha256"}: if anything differs the run is refused before the holdout is read.
    Returns holdout metrics with normal costs and with stress slippage (base k).
    replay=True recomputes an already-logged run (same version, plateau params and data) for reporting only:
    allowed only if the holdout log already has it, and nothing is logged again."""
    import hashlib
    import os

    from ..data.history import HISTORY
    ideas.require(strategy.name)
    if strategy.grid_points():                                     # same plateau rule, pre-holdout data only
        pre = load_bars(ticker, tf)
        acc, sz = _sizer(pre, instrument(ticker), sizing)
        pts = strategy.grid_points()
        rets, ntr = evaluate_grid(strategy, strategy_view(pre), Prepared(pre, instrument(ticker), account=acc), sz)
        sh = selectable([sharpe(r) for r in rets], ntr)
        strategy = strategy.with_params(**pts[plateau.select(pts, sh, strategy.grid)[0]])
    params = {**strategy.params, "sizing": sizing}
    if expect:
        path = os.path.join(HISTORY, ticker, f"continuous_{tf}.csv")
        sha = hashlib.sha256(open(path, "rb").read()).hexdigest()[:16]
        got = {"version": journal.version(strategy), "params": params, "data_sha256": sha}
        bad = {k: (expect[k], got[k]) for k in expect if expect[k] != got[k]}
        if bad:
            raise HoldoutLocked(f"preregistration mismatch, holdout not read: {bad}")
    used = journal.holdout_used(strategy, params, ticker, tf, path=holdout_path)
    if replay and not used:
        raise HoldoutLocked("replay is only for a run that is already in the holdout log")
    if used and not replay:
        raise HoldoutLocked(f"holdout already used for {strategy.name} {journal.version(strategy)} "
                            f"{strategy.params} on {ticker} {tf}: change the strategy (new version) first")
    bars = load_bars(ticker, tf, final=True)
    hs = bars.attrs["holdout_start"]
    inst = instrument(ticker)
    account, size = _sizer(bars, inst, sizing)
    sig = size(strategy.signals(strategy_view(bars)))
    from .engine import Result

    def window(prep):
        res = simulate(prep, sig)
        d = res.daily[res.daily.index >= hs]
        t = res.trades[pd.to_datetime(res.trades.entry_date) >= hs]
        return summary(Result(res.bars, d, t, compound=res.compound)), d
    m, d = window(Prepared(bars, inst, account=account))
    ms, _ = window(Prepared(bars, inst, account=account,
                            slip_points=stress_slippage(bars, inst, SLIP_ATR_K["base"])))
    if not replay:
        journal.log_holdout(strategy, params, ticker, tf, str(hs.date()), m["end"], m, path=holdout_path)
    return {"params": params, "version": journal.version(strategy), "holdout_start": str(hs.date()),
            "normal": m, "stress": ms, "daily": d}
