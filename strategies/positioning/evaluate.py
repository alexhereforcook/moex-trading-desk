"""Protocol run of I-004 (futoi_extreme), pooled over Si/RTS/BR/GOLD/CNY, pre-holdout data only.

The run is pinned by strategies/preregistration/futoi_extreme_pooled.md (version, params, data hash, criteria):
it refuses to compute anything with returns if the strategy code, the parameters or the data differ.

What is computed:
  * main pooled run (hold 20), costs x2, ATR stress slippage (base, severe), gross
  * per-instrument legs of the pooled run (logged as trials: looking at them is selection potential)
  * holding periods 10/15/25/30 days as diagnostics (logged as trials)
  * episodes: vol-normalised return of every entry, time clusters (union of holding windows across
    instruments), cluster-level t-stat; statistical power (minimum detectable effect)
  * Deflated Sharpe over the whole positioning family (journal.trials, after logging this run)
  * look-ahead check: corrupt prices after a cut and FUTOI after cut - lag; positions up to the cut unchanged
  * benchmarks: buy & hold book, random entries with the same count and holding period per instrument
  * Monte Carlo: execution noise, trade bootstrap, 20-day block bootstrap of daily returns
  * regimes, calendar years, Sharpe without the 2022-02-21..03-31 stress window
Synthetic price markets (block / i.i.d.) are not run: the signal does not come from prices.
"""
import hashlib
import json
import os
import re

import numpy as np
import pandas as pd

from .. import ideas
from ..backtest import journal, montecarlo
from ..backtest.config import SLIP_ATR_K, TRADING_DAYS
from ..backtest.data import HOLDOUT_START, load_bars
from ..backtest.engine import Prepared, Result
from ..backtest.metrics import deflated_sharpe, sharpe, summary
from ..backtest.portfolio import Book, block_bootstrap_dd, random_positions
from ..backtest.protocol import regime_table
from ..backtest.sizing import stress_slippage
from ..data import futoi as F
from ..data.regimes import BREAKS
from .futoi_extreme import KEY, NAME, TICKERS, FutoiExtreme, entries, load_futoi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PREREG = os.path.join(ROOT, "preregistration", "futoi_extreme_pooled.md")
START = "2020-01-03"                 # first FUTOI date; z needs one year before the first signal
SIZING = "eq_risk_exante_cov"
DIAG_HOLDS = (10, 15, 25, 30)
VOL_DAYS = 60
SEED = 7
STRESS = BREAKS[0]                    # 2022-02-21..2022-03-31


# data --------------------------------------------------------------------------------------------------

def load(tickers=TICKERS):
    bars = {t: load_bars(t, "D") for t in tickers}
    bars = {t: b[b.date >= pd.Timestamp(START)] for t, b in bars.items()}
    fut = {t: load_futoi(t, HOLDOUT_START) for t in tickers}
    return bars, fut


def data_hash(bars, fut):
    """sha256 prefix of the raw futures prices and FUTOI values used (pre-holdout only)."""
    h = hashlib.sha256()
    for t in sorted(bars):
        b = bars[t][["date", "contract", "open", "high", "low", "close", "settle", "volume"]]
        h.update(b.to_csv(float_format="%.6g").encode())
        f = fut[t][[c for c in fut[t].columns if c.startswith(("FIZ_", "YUR_"))]]
        h.update(f.to_csv().encode())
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


# helpers -----------------------------------------------------------------------------------------------

def trim(res, start):
    return Result(res.bars, res.daily[res.daily.index >= pd.Timestamp(start)], res.trades, compound=False)


def valid_starts(strategy, bars, fut):
    out = {}
    for t, b in bars.items():
        zl = strategy.zl(b.date.to_numpy(), fut[t])
        out[t] = zl.first_valid_index()
    return out


def all_signals(strategy, bars, fut):
    return {t: strategy.signals_for(bars[t], fut[t]) for t in bars}


def _stress_preps(book, k):
    return {t: Prepared(book.bars[t], book.inst[t], account=book.account,
                        slip_points=stress_slippage(book.bars[t], book.inst[t], k)) for t in book.tickers}


def _jp(params, tickers=None, sizing=SIZING):
    return {**params, "sizing": sizing, **({"tickers": list(tickers)} if tickers else {})}


def episodes(strategy, bars, sig, hold):
    """One row per entry: ticker, dates, direction, vol-normalised return (gross, open to open)."""
    rows = []
    for t, b in bars.items():
        v = b.adj_open.fillna(b.mark * b.adj_ratio).to_numpy()
        c = (b.mark * b.adj_ratio).to_numpy()
        lr = pd.Series(np.log(c)).diff()
        vol = lr.rolling(VOL_DAYS, min_periods=VOL_DAYS // 2).std().to_numpy()
        s = np.asarray(sig[t])
        for i in entries(s):
            a, z = i + 1, min(i + 1 + hold, len(b) - 1)
            if a >= len(b):
                continue
            r = float(np.sign(s[i]) * np.log(v[z] / v[a]))
            rows.append({"ticker": t, "signal_date": b.date.iloc[i], "entry": b.date.iloc[a], "exit": b.date.iloc[z],
                         "direction": int(np.sign(s[i])), "ret": r,
                         "z": r / (vol[i] * np.sqrt(z - a)) if vol[i] > 0 and z > a else np.nan})
    ep = pd.DataFrame(rows).sort_values("entry").reset_index(drop=True)
    cl, end = [], None
    for r in ep.itertuples():
        if end is None or r.entry > end:
            cl.append((cl[-1] + 1) if cl else 0)
            end = r.exit
        else:
            cl.append(cl[-1])
            end = max(end, r.exit)
    ep["cluster"] = cl
    return ep


def tstat(x):
    x = pd.Series(x).dropna()
    return float(x.mean() / x.std() * np.sqrt(len(x))) if len(x) > 2 and x.std() > 0 else 0.0


def power(n_eff, years, alpha_z=1.645, power_z=0.8416):
    """Minimum detectable effect (one-sided 5%, 80% power): per episode in sd units and as annual Sharpe."""
    k = alpha_z + power_z
    return {"n": n_eff, "mde_episode_sd": k / np.sqrt(n_eff) if n_eff else np.nan, "mde_sharpe": k / np.sqrt(years),
            "sharpe_t2": 2.0 / np.sqrt(years)}


def check_lookahead(bars, fut, strategy, cuts=20, seed=SEED):
    """Corrupt prices after a cut date and FUTOI after cut - lag_days: positions up to the cut must not change."""
    rng = np.random.default_rng(seed)
    lag = pd.Timedelta(days=strategy.params["lag_days"])
    bk = Book(bars)
    base = bk.contracts(all_signals(strategy, bars, fut))
    cols = ["open", "high", "low", "close", "mark", "adj_open", "adj_high", "adj_low", "adj_close", "roll_open"]
    dates = pd.DatetimeIndex(sorted(set().union(*[set(b.date) for b in bars.values()])))
    bad = []
    for cut in rng.choice(dates[len(dates) // 4: -10], size=cuts, replace=False):
        cut = pd.Timestamp(cut)
        cb, cf = {}, {}
        for t, b in bars.items():
            b = b.copy()
            after = b.date > cut
            noise = rng.lognormal(0, 0.2, size=int(after.sum()))
            for c in cols:
                if c in b:
                    b.loc[after, c] = b.loc[after, c].to_numpy() * noise
            cb[t] = b
            f = fut[t].copy()
            late = f.index > cut - lag
            for c in [c for c in f.columns if c.startswith(("FIZ_pos", "YUR_pos"))]:
                f.loc[late, c] = (f.loc[late, c].to_numpy() * rng.lognormal(0, 0.5, size=int(late.sum()))).round()
            cf[t] = f
        got = Book(cb).contracts(all_signals(strategy, cb, cf))
        for t, b in bars.items():
            m = (b.date <= cut).to_numpy()
            if not np.array_equal(base[t][m], got[t][m]):
                bad.append((str(cut.date()), t))
    return not bad, {"cuts": cuts, "changed": bad[:5]}


def random_benchmark(book, sig, starts, hold, runs, start, seed=SEED):
    """Random entries per instrument: same number of entries, same holding period, random direction, placed
    inside the instrument's own signal window."""
    rng = np.random.default_rng(seed)
    out = np.empty(runs)
    for i in range(runs):
        rs = {}
        for t in book.tickers:
            b = book.bars[t]
            k = len(entries(sig[t]))
            off = int((b.date < starts[t]).sum())
            x = np.zeros(len(b))
            x[off:] = random_positions(len(b) - off, pd.DataFrame({"bars": [hold] * k}), rng)
            rs[t] = x
        r = book.daily_returns(book.contracts(rs))[0]
        out[i] = sharpe(r[r.index >= start])
    return out


def execution_noise(book, n, runs, start, seed=SEED):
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
        r = r[r.index >= start]
        sh[i], an[i] = sharpe(r), r.mean() * TRADING_DAYS
    return {"n": runs, "share_profitable": float((an > 0).mean()), "median_sharpe": float(np.median(sh)),
            "annual_return_p5": float(np.percentile(an, 5)), "annual_return_p50": float(np.median(an))}


# main ----------------------------------------------------------------------------------------------------

def evaluate(n_random=1000, n_noise=1000, n_boot=5000, journal_path=None, prereg=PREREG, data=None,
             require_pins=True):
    ideas.require(NAME)
    strat = FutoiExtreme()
    bars, fut = data or load()
    dhash = data_hash(bars, fut)
    pre = read_prereg(prereg) if prereg else None
    if pre and require_pins:
        bad = check_pins(pre, strat, dhash)
        if bad:
            raise SystemExit("refusing to run, preregistration mismatch: " + "; ".join(bad))
    p = strat.params
    hold = p["hold"]
    book = Book(bars)
    starts = valid_starts(strat, bars, fut)
    start = min(starts.values())
    end = max(b.date.max() for b in bars.values())
    years = (end - start).days / 365.25
    out = {"params": p, "tickers": list(bars), "version": journal.version(strat), "data_sha256": dhash,
           "start": str(start.date()), "end": str(end.date()), "years": years,
           "starts": {t: str(s.date()) for t, s in starts.items()}, "holdout_start": str(HOLDOUT_START.date()),
           "account": book.account}
    s0, e0 = out["start"], out["end"]

    # main pooled run
    sig = all_signals(strat, bars, fut)
    n = book.contracts(sig)
    res, per = book.simulate(n)
    M = {"m": summary(trim(res, start))}
    M["x2"] = summary(trim(book.simulate(n, cost_mult=2.0)[0], start), trades=res.trades)
    M["gross"] = summary(trim(book.simulate(n, cost_mult=0.0)[0], start), trades=res.trades)
    for lvl, k in SLIP_ATR_K.items():
        M[lvl] = summary(trim(book.simulate(n, preps=_stress_preps(book, k))[0], start), trades=res.trades)
    m = M["m"]
    journal.log_trials(strat, KEY, "D", "main", [(_jp(p, bars), s0, e0, m["sharpe"], m["trades"], 1.0),
                                                 (_jp(p, bars), s0, e0, M["x2"]["sharpe"], m["trades"], 2.0)],
                       path=journal_path)
    out["M"] = M

    # per-instrument legs of the pooled run (logged)
    legs = []
    for t in bars:
        r = per[t].daily.ret
        r = r[r.index >= starts[t]]
        legs.append({"ticker": t, "start": str(starts[t].date()), "entries": int(len(entries(sig[t]))),
                     "long": int((np.asarray(sig[t])[entries(sig[t])] > 0).sum()), "sharpe": sharpe(r),
                     "pnl_rub": float(per[t].daily.net.sum()), "cost_rub": float(per[t].daily.cost.sum()),
                     "share_pnl": float(per[t].daily.net.sum() / res.daily.net.sum()) if res.daily.net.sum() else np.nan,
                     "avg_contracts": float(np.abs(n[t][n[t] != 0]).mean()) if (n[t] != 0).any() else 0.0,
                     "regimes": regime_table(trim(per[t], starts[t]))})
    for lg in legs:
        journal.log_trials(strat, lg["ticker"], "D", "main",
                           [(_jp(p, sizing="pooled_leg"), lg["start"], e0, lg["sharpe"], lg["entries"], 1.0)],
                           path=journal_path)
    out["legs"] = legs

    # holding period diagnostics (logged)
    diag = []
    for h in (10, 15, 20, 25, 30):
        sh_ = strat.with_params(hold=h)
        sg = all_signals(sh_, bars, fut)
        nn = book.contracts(sg)
        r, pr = book.daily_returns(nn)
        r = r[r.index >= start]
        r2 = book.daily_returns(nn, cost_mult=2.0)[0]
        diag.append({"hold": h, "sharpe": sharpe(r), "sharpe_x2": sharpe(r2[r2.index >= start]),
                     "entries": int(sum(len(entries(sg[t])) for t in bars)), "annual": float(r.mean() * TRADING_DAYS),
                     "per_ticker": {t: sharpe(pr[t][pr.index >= starts[t]]) for t in bars}})
    journal.log_trials(strat, KEY, "D", "grid", [(_jp({**p, "hold": d["hold"]}, bars), s0, e0, d["sharpe"],
                                                 d["entries"], 1.0) for d in diag], path=journal_path)
    out["diag"] = diag

    # episodes and power
    ep = episodes(strat, bars, sig, hold)
    cz = ep.groupby("cluster").z.mean()
    out["episodes"] = ep
    out["ep"] = {"entries": int(len(ep)), "clusters": int(ep.cluster.nunique()), "mean_z": float(ep.z.mean()),
                 "t_entries": tstat(ep.z), "t_clusters": tstat(cz), "hit": float((ep.ret > 0).mean()),
                 "mean_ret": float(ep.ret.mean()), "long_share": float((ep.direction > 0).mean())}
    out["power"] = {"entries": power(len(ep), years), "clusters": power(int(ep.cluster.nunique()), years)}

    # deflated sharpe over the positioning family
    nt, tsh = journal.trials(NAME, path=journal_path)
    out["n_trials"] = nt
    out["dsr"] = deflated_sharpe(m["sharpe"], m["days"], nt, tsh, m["skew"], m["kurtosis"])
    out["psr0"] = deflated_sharpe(m["sharpe"], m["days"], 1, [], m["skew"], m["kurtosis"])

    # look-ahead
    ok, la = check_lookahead(bars, fut, strat)
    out["lookahead"] = {"pass": ok, **la}

    # benchmarks
    bh = book.contracts({t: np.where(bars[t].date >= starts[t], 1.0, 0.0) for t in bars})
    out["buy_hold"] = summary(trim(book.simulate(bh)[0], start))
    rnd = random_benchmark(book, sig, starts, hold, n_random, start) if n_random else np.array([])
    out["random"] = {"n": len(rnd), "p95": float(np.percentile(rnd, 95)) if len(rnd) else np.nan,
                     "median": float(np.median(rnd)) if len(rnd) else np.nan,
                     "pct": float((rnd < m["sharpe"]).mean() * 100) if len(rnd) else np.nan}

    # monte carlo
    ret = trim(res, start).daily.ret
    out["noise"] = execution_noise(book, n, n_noise, start) if n_noise else None
    out["trade_boot"] = montecarlo.trade_bootstrap(res.trades, s0, e0, account=book.account, n=n_boot)
    out["block_dd"] = block_bootstrap_dd(ret, n=n_boot)

    # regimes, years, stress window
    out["regimes"] = regime_table(trim(res, start))
    out["years_table"] = pd.DataFrame([{"year": y, "sharpe": sharpe(g), "ret": float(g.sum()),
                                        "entries": int(sum(((ep.entry.dt.year == y)).astype(int)))}
                                       for y, g in ret.groupby(ret.index.year)])
    ex = ret[(ret.index < pd.Timestamp(STRESS.start)) | (ret.index > pd.Timestamp(STRESS.end))]
    out["sharpe_ex_stress"] = sharpe(ex)
    out["res"], out["per"], out["ret"] = res, per, ret
    if pre:
        out["criteria"] = criteria(out, pre["criteria"])
        out["verdict"] = "PASS" if all(c["pass"] for c in out["criteria"]) else "NO RESULT"
    return out


def criteria(o, c):
    m, M = o["M"]["m"], o["M"]
    reg = o["regimes"]
    reg = reg[reg.days > 0]
    diag = {d["hold"]: d["sharpe"] for d in o["diag"]}
    yrs = o["years_table"]
    rows = [
        ("pooled Sharpe after costs >= %.2f" % c["min_sharpe"], m["sharpe"], m["sharpe"] >= c["min_sharpe"]),
        ("Sharpe at costs x2 >= %.2f" % c["min_sharpe_x2"], M["x2"]["sharpe"], M["x2"]["sharpe"] >= c["min_sharpe_x2"]),
        ("Sharpe with ATR stress slippage (base) >= %.2f" % c["min_sharpe_stress"], M["base"]["sharpe"],
         M["base"]["sharpe"] >= c["min_sharpe_stress"]),
        ("entries >= %d" % c["min_entries"], o["ep"]["entries"], o["ep"]["entries"] >= c["min_entries"]),
        ("independent time clusters >= %d" % c["min_clusters"], o["ep"]["clusters"],
         o["ep"]["clusters"] >= c["min_clusters"]),
        ("cluster-level t-stat of vol-normalised episode returns >= %.1f" % c["min_cluster_t"], o["ep"]["t_clusters"],
         o["ep"]["t_clusters"] >= c["min_cluster_t"]),
        ("Deflated Sharpe (positioning family) >= %.2f" % c["min_dsr"], o["dsr"], o["dsr"] >= c["min_dsr"]),
        ("instruments with a positive leg >= %d of %d" % (c["min_positive_legs"], len(o["legs"])),
         sum(lg["sharpe"] > 0 for lg in o["legs"]), sum(lg["sharpe"] > 0 for lg in o["legs"]) >= c["min_positive_legs"]),
        ("regimes with a positive Sharpe >= %d of %d" % (c["min_positive_regimes"], len(reg)),
         int((reg.sharpe > 0).sum()), int((reg.sharpe > 0).sum()) >= c["min_positive_regimes"]),
        ("Sharpe without the 2022-02-21..03-31 stress window > %.1f" % c["min_sharpe_ex_stress"], o["sharpe_ex_stress"],
         o["sharpe_ex_stress"] > c["min_sharpe_ex_stress"]),
        ("calendar years positive >= %.0f%%" % (100 * c["min_positive_years"]), float((yrs.sharpe > 0).mean()),
         float((yrs.sharpe > 0).mean()) >= c["min_positive_years"]),
        ("neighbouring holds %s positive" % c["neighbour_holds"], [round(diag[h], 2) for h in c["neighbour_holds"]],
         all(diag[h] > 0 for h in c["neighbour_holds"])),
        ("look-ahead check", o["lookahead"]["pass"], o["lookahead"]["pass"]),
        ("beats random entries p%d" % c["random_pct"], o["random"]["pct"], o["random"]["pct"] >= c["random_pct"]),
        ("execution noise p5 annual return > %.0f" % c["noise_p5"], o["noise"]["annual_return_p5"] if o["noise"] else None,
         bool(o["noise"]) and o["noise"]["annual_return_p5"] > c["noise_p5"]),
        ("trade bootstrap p95 drawdown <= %.0f%%" % (100 * c["max_dd_p95"]),
         o["trade_boot"]["max_dd"]["p5"] if o["trade_boot"] else None,
         bool(o["trade_boot"]) and -o["trade_boot"]["max_dd"]["p5"] <= c["max_dd_p95"]),
    ]
    return [{"name": a, "value": v, "pass": bool(ok)} for a, v, ok in rows]
