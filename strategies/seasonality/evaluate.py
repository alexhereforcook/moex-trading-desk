"""Protocol run of I-006 (tax_window) on Si, daily bars, pre-holdout data only.

Pinned by strategies/preregistration/tax_window_si.md (version, params, data hash, criteria): refuses to compute
anything with returns if the strategy code, the parameters or the data differ.

What is computed:
  * main run (short Si in the 5 trading days before the tax date), costs x2, ATR stress slippage, gross
  * diagnostics, each logged as a trial: k = 3 and 8 days, the recovery leg (long the 5 days from the tax date),
    the main spec on CNY
  * episodes: vol-normalised return of every monthly window, t-stat, statistical power
  * Deflated Sharpe over the whole seasonality family
  * look-ahead check (protocol: corrupt prices after a cut, signals and contracts up to the cut unchanged)
  * benchmarks: always short Si (the carry), random short windows of the same length placed at a random date of
    the same month (one per episode month; isolates the timing from the forward premium), buy & hold
  * Monte Carlo: execution noise, trade bootstrap
  * regimes R1..R4, calendar years, before / after the ENP switch (2023), Sharpe without the stress windows
  * descriptive profile: mean Si move by trading day relative to the tax date (not a trial, not used to choose)
Synthetic price markets are not run: the signal does not come from prices.
"""
import hashlib
import json
import os
import re

import numpy as np
import pandas as pd

from .. import ideas
from ..backtest import journal, montecarlo
from ..backtest.config import ACCOUNT_RUB, SLIP_ATR_K, TRADING_DAYS, instrument
from ..backtest.data import HOLDOUT_START, load_bars, strategy_view
from ..backtest.engine import Prepared, daily_returns, simulate
from ..backtest.metrics import deflated_sharpe, sharpe, summary
from ..backtest.protocol import check_lookahead, regime_table
from ..backtest.sizing import stress_slippage, vol_target_contracts
from ..data.regimes import BREAKS
from .tax import ENP_FROM, NAME, TaxWindow, tax_dates, window_mask

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREREG = os.path.join(ROOT, "preregistration", "tax_window_si.md")
TICKER, DIAG_TICKER = "Si", "CNY"
VOL_DAYS = 60
SEED = 7


def load(tickers=(TICKER, DIAG_TICKER)):
    return {t: load_bars(t, "D") for t in tickers}


def data_hash(bars):
    h = hashlib.sha256()
    for t in sorted(bars):
        h.update(bars[t][["date", "contract", "open", "high", "low", "close", "settle", "volume"]]
                 .to_csv(float_format="%.6g").encode())
    return h.hexdigest()[:16]


def read_prereg(path=PREREG):
    return json.loads(re.search(r"```json\n(.*?)\n```", open(path, encoding="utf-8").read(), re.S).group(1))


def check_pins(pre, strategy, dhash):
    bad = []
    if pre["version"] != journal.version(strategy):
        bad.append(f"version {journal.version(strategy)} != preregistered {pre['version']}")
    if pre["params"] != strategy.params:
        bad.append(f"params {strategy.params} != preregistered {pre['params']}")
    if pre["data_sha256"] != dhash:
        bad.append(f"data hash {dhash} != preregistered {pre['data_sha256']}")
    return bad


def tstat(x):
    x = pd.Series(x).dropna()
    return float(x.mean() / x.std() * np.sqrt(len(x))) if len(x) > 2 and x.std() > 0 else 0.0


def power(n, years, sd5=None, alpha_z=1.645, power_z=0.8416):
    k = alpha_z + power_z
    out = {"n": n, "mde_episode_sd": k / np.sqrt(n) if n else np.nan, "mde_sharpe": k / np.sqrt(years),
           "sharpe_t2": 2.0 / np.sqrt(years)}
    if sd5:
        out["mde_move"] = out["mde_episode_sd"] * sd5
    return out


class Run:
    """One strategy on one instrument with the Si H sizing (12% vol target, fixed account, whole contracts)."""

    def __init__(self, bars, ticker, account=ACCOUNT_RUB):
        self.bars, self.inst, self.account = bars, instrument(ticker), account
        self.view = strategy_view(bars)
        self.size = vol_target_contracts(bars, self.inst, account=account)
        self.prep = Prepared(bars, self.inst, account=account)
        self.stress = {lvl: Prepared(bars, self.inst, account=account, slip_points=stress_slippage(bars, self.inst, k))
                       for lvl, k in SLIP_ATR_K.items()}

    def target(self, strategy):
        return np.asarray(strategy.signals(self.view), float) * self.size

    def returns(self, target, cost_mult=1.0):
        return daily_returns(self.prep, target, cost_mult=cost_mult)


def episodes(bars, strategy):
    """One row per window: dates, direction, open-to-open return and its vol-normalised value."""
    p = strategy.params
    inw, eid = window_mask(bars.index, p["k"], p["after"])
    o = bars.adj_open.fillna(bars.mark * bars.adj_ratio).to_numpy()
    c = (bars.mark * bars.adj_ratio).to_numpy()
    vol = pd.Series(np.log(c)).diff().rolling(VOL_DAYS, min_periods=VOL_DAYS // 2).std().to_numpy()
    rows = []
    for j in sorted(set(eid[eid >= 0])):
        idx = np.flatnonzero(eid == j)
        a, z = idx[0], idx[-1] + 1
        r = float(p["side"] * np.log(o[z] / o[a]))
        rows.append({"entry": bars.index[a], "exit": bars.index[z], "ret": r,
                     "z": r / (vol[a - 1] * np.sqrt(z - a)) if a > 0 and vol[a - 1] > 0 else np.nan})
    return pd.DataFrame(rows)


def random_windows(run, strategy, runs, seed=SEED):
    """Same number of k-day windows with the same side, one per episode month, at a random trading date of that
    month (window inside the month). Keeps the carry of a short Si position, randomises the timing."""
    rng = np.random.default_rng(seed)
    p = strategy.params
    _, eid = window_mask(run.bars.index, p["k"], p["after"])
    d = pd.DatetimeIndex(run.bars.index)
    months = sorted({d[np.flatnonzero(eid == j)[0]].to_period("M") for j in set(eid[eid >= 0])})
    per = d.to_period("M")
    spans = []
    for m in months:
        ix = np.flatnonzero(per == m)
        if len(ix) >= p["k"]:
            spans.append((ix[0], ix[-1] - p["k"] + 1))
    out = np.empty(runs)
    for i in range(runs):
        pos = np.zeros(len(d))
        for a, b in spans:
            s = rng.integers(a, b + 1)
            pos[s:s + p["k"]] = p["side"]
        out[i] = sharpe(run.returns(np.r_[pos[1:], 0.0] * run.size))
    return out


def day_profile(bars, lo=-10, hi=6):
    """Mean close-to-close Si return (short sign, in %) on each trading day relative to the tax date (0 = first
    trading date on/after it). Descriptive only."""
    d = pd.DatetimeIndex(bars.index)
    c = np.log((bars.mark * bars.adj_ratio).to_numpy())
    r = np.r_[np.nan, np.diff(c)]
    rows = []
    for off in range(lo, hi):
        x = []
        for t in tax_dates(d.min(), d.max()):
            pos = d.searchsorted(t) + off
            if 1 <= pos < len(d):
                x.append(r[pos])
        x = pd.Series(x).dropna()
        rows.append({"offset": off, "mean_short": float(-x.mean() * 100), "t": tstat(-x), "n": len(x)})
    return pd.DataFrame(rows)


def evaluate(n_random=1000, n_noise=1000, n_boot=5000, journal_path=None, prereg=PREREG, data=None,
             require_pins=True):
    ideas.require(NAME)
    strat = TaxWindow()
    bars_all = data or load()
    dhash = data_hash(bars_all)
    pre = read_prereg(prereg) if prereg else None
    if pre and require_pins:
        bad = check_pins(pre, strat, dhash)
        if bad:
            raise SystemExit("refusing to run, preregistration mismatch: " + "; ".join(bad))
    p = strat.params
    bars = bars_all[TICKER]
    run = Run(bars, TICKER)
    tg = run.target(strat)
    res = simulate(run.prep, tg)
    M = {"m": summary(res), "x2": summary(simulate(run.prep, tg, cost_mult=2.0), trades=res.trades),
         "gross": summary(simulate(run.prep, tg, cost_mult=0.0), trades=res.trades)}
    for lvl in SLIP_ATR_K:
        M[lvl] = summary(simulate(run.stress[lvl], tg), trades=res.trades)
    m = M["m"]
    s0, e0 = m["start"], m["end"]
    years = (pd.Timestamp(e0) - pd.Timestamp(s0)).days / 365.25
    jp = {**p, "sizing": "vol"}
    journal.log_trials(strat, TICKER, "D", "main", [(jp, s0, e0, m["sharpe"], m["trades"], 1.0),
                                                    (jp, s0, e0, M["x2"]["sharpe"], m["trades"], 2.0)],
                       path=journal_path)
    out = {"params": p, "ticker": TICKER, "version": journal.version(strat), "data_sha256": dhash, "start": s0,
           "end": e0, "years": years, "holdout_start": str(HOLDOUT_START.date()), "account": run.account, "M": M}

    # diagnostics (logged as trials)
    diag = []
    for lab, s, tk in (("k=3", strat.with_params(k=3), TICKER), ("k=5 (main)", strat, TICKER),
                       ("k=8", strat.with_params(k=8), TICKER),
                       ("recovery: long 5 days from the tax date", strat.with_params(side=1, after=True), TICKER),
                       ("CNY, main spec", strat, DIAG_TICKER)):
        rr = run if tk == TICKER else Run(bars_all[tk], tk)
        t_ = rr.target(s)
        r = rr.returns(t_)
        ep_ = episodes(rr.bars, s)
        diag.append({"label": lab, "ticker": tk, "params": s.params, "sharpe": sharpe(r),
                     "sharpe_x2": sharpe(rr.returns(t_, 2.0)), "annual": float(r.mean() * TRADING_DAYS),
                     "episodes": len(ep_), "t_episodes": tstat(ep_.z), "start": str(r.index.min().date())})
    journal.log_trials(strat, TICKER, "D", "grid",
                       [({**d["params"], "sizing": "vol"}, d["start"], e0, d["sharpe"], d["episodes"], 1.0)
                        for d in diag if d["ticker"] == TICKER], path=journal_path)
    cn = [d for d in diag if d["ticker"] == DIAG_TICKER][0]
    journal.log_trials(strat, DIAG_TICKER, "D", "main", [({**cn["params"], "sizing": "vol"}, cn["start"], e0,
                                                          cn["sharpe"], cn["episodes"], 1.0)], path=journal_path)
    out["diag"] = diag

    # episodes and power
    ep = episodes(bars, strat)
    c = np.log(bars.mark * bars.adj_ratio)
    sd5 = float((c.shift(-p["k"]) - c).dropna()[::p["k"]].std())
    out["episodes"] = ep
    out["ep"] = {"n": int(len(ep)), "mean_z": float(ep.z.mean()), "t": tstat(ep.z), "hit": float((ep.ret > 0).mean()),
                 "mean_ret": float(ep.ret.mean()), "median_ret": float(ep.ret.median())}
    out["power"] = power(len(ep), years, sd5)
    out["sd5"] = sd5
    era = ep.entry >= ENP_FROM
    out["ep_era"] = {"before ENP (25th)": {"n": int((~era).sum()), "mean_ret": float(ep.ret[~era].mean()),
                                           "t": tstat(ep.z[~era])},
                     "ENP (28th, 2023+)": {"n": int(era.sum()), "mean_ret": float(ep.ret[era].mean()),
                                           "t": tstat(ep.z[era])}}

    # deflated sharpe over the seasonality family
    nt, tsh = journal.trials(NAME, path=journal_path)
    out["n_trials"] = nt
    out["dsr"] = deflated_sharpe(m["sharpe"], m["days"], nt, tsh, m["skew"], m["kurtosis"])
    out["psr0"] = deflated_sharpe(m["sharpe"], m["days"], 1, [], m["skew"], m["kurtosis"])

    # look-ahead: signals (protocol check) and contracts (sizing) up to a cut unchanged when later bars change
    ok, la = check_lookahead(strat, run.view)
    rng = np.random.default_rng(SEED)
    bad = []
    for cut in rng.integers(len(bars) // 5, len(bars) - 10, size=10):
        b = bars.copy()
        for col in ("open", "high", "low", "close", "mark", "adj_open", "adj_high", "adj_low", "adj_close"):
            b.iloc[cut + 1:, b.columns.get_loc(col)] *= rng.lognormal(0, 0.2, size=len(b) - cut - 1)
        if not np.array_equal(Run(b, TICKER).target(strat)[:cut + 1], tg[:cut + 1]):
            bad.append(int(cut))
    out["lookahead"] = {"pass": ok and not bad, **la, "contracts_changed": bad[:5]}

    # benchmarks
    ret = res.daily.ret
    short = run.returns(-np.ones(len(bars)) * run.size)
    out["always_short"] = {"sharpe": sharpe(short), "annual": float(short.mean() * TRADING_DAYS)}
    journal.log_trials(strat, TICKER, "D", "benchmark", [({"always_short": True, "sizing": "vol"}, s0, e0,
                                                          out["always_short"]["sharpe"], 1, 1.0)], path=journal_path)
    out["buy_hold"] = summary(simulate(run.prep, run.size))
    rnd = random_windows(run, strat, n_random) if n_random else np.array([])
    out["random"] = {"n": len(rnd), "p95": float(np.percentile(rnd, 95)) if len(rnd) else np.nan,
                     "median": float(np.median(rnd)) if len(rnd) else np.nan,
                     "pct": float((rnd < m["sharpe"]).mean() * 100) if len(rnd) else np.nan}

    # monte carlo
    out["noise"] = montecarlo.execution_noise(bars, run.inst, tg, run.account, n=n_noise) if n_noise else None
    out["trade_boot"] = montecarlo.trade_bootstrap(res.trades, s0, e0, account=run.account, n=n_boot)

    # regimes, years, stress windows
    out["regimes"] = regime_table(res)
    out["years_table"] = pd.DataFrame([{"year": y, "sharpe": sharpe(g), "ret": float(g.sum())}
                                       for y, g in ret.groupby(ret.index.year)])
    keep = np.ones(len(ret), bool)
    for b in BREAKS:
        keep &= ~((ret.index >= pd.Timestamp(b.start)) & (ret.index <= pd.Timestamp(b.end)))
    out["sharpe_ex_stress"] = sharpe(ret[keep])
    out["profile"] = day_profile(bars)
    out["res"], out["ret"] = res, ret
    if pre:
        out["criteria"] = criteria(out, pre["criteria"])
        out["verdict"] = "PASS" if all(c["pass"] for c in out["criteria"]) else "NO RESULT"
    return out


def criteria(o, c):
    m, M = o["M"]["m"], o["M"]
    reg = o["regimes"]
    reg = reg[reg.days > 0]
    dg = {d["params"]["k"]: d["sharpe"] for d in o["diag"] if d["ticker"] == TICKER and not d["params"]["after"]}
    yrs = o["years_table"]
    rows = [
        ("Sharpe after costs >= %.2f (t >= 2)" % c["min_sharpe"], m["sharpe"], m["sharpe"] >= c["min_sharpe"]),
        ("Sharpe at costs x2 >= %.2f" % c["min_sharpe_x2"], M["x2"]["sharpe"], M["x2"]["sharpe"] >= c["min_sharpe_x2"]),
        ("Sharpe with ATR stress slippage (base) >= %.2f" % c["min_sharpe_stress"], M["base"]["sharpe"],
         M["base"]["sharpe"] >= c["min_sharpe_stress"]),
        ("episodes >= %d" % c["min_episodes"], o["ep"]["n"], o["ep"]["n"] >= c["min_episodes"]),
        ("t-stat of vol-normalised episode returns >= %.1f" % c["min_episode_t"], o["ep"]["t"],
         o["ep"]["t"] >= c["min_episode_t"]),
        ("Deflated Sharpe (seasonality family) >= %.2f" % c["min_dsr"], o["dsr"], o["dsr"] >= c["min_dsr"]),
        ("beats random same-month short windows p%d" % c["random_pct"], o["random"]["pct"],
         o["random"]["pct"] >= c["random_pct"]),
        ("regimes with a positive Sharpe >= %d of %d" % (c["min_positive_regimes"], len(reg)),
         int((reg.sharpe > 0).sum()), int((reg.sharpe > 0).sum()) >= c["min_positive_regimes"]),
        ("Sharpe without the stress windows > %.1f" % c["min_sharpe_ex_stress"], o["sharpe_ex_stress"],
         o["sharpe_ex_stress"] > c["min_sharpe_ex_stress"]),
        ("calendar years positive >= %.0f%%" % (100 * c["min_positive_years"]), float((yrs.sharpe > 0).mean()),
         float((yrs.sharpe > 0).mean()) >= c["min_positive_years"]),
        ("neighbouring windows k=%s positive" % c["neighbour_k"], [round(dg[k], 2) for k in c["neighbour_k"]],
         all(dg[k] > 0 for k in c["neighbour_k"])),
        ("look-ahead check", o["lookahead"]["pass"], o["lookahead"]["pass"]),
        ("execution noise p5 annual return > %.0f" % c["noise_p5"], o["noise"]["annual_return_p5"] if o["noise"] else None,
         bool(o["noise"]) and o["noise"]["annual_return_p5"] > c["noise_p5"]),
        ("trade bootstrap p95 drawdown <= %.0f%%" % (100 * c["max_dd_p95"]),
         o["trade_boot"]["max_dd"]["p5"] if o["trade_boot"] else None,
         bool(o["trade_boot"]) and -o["trade_boot"]["max_dd"]["p5"] <= c["max_dd_p95"]),
    ]
    return [{"name": a, "value": v, "pass": bool(ok)} for a, v, ok in rows]
