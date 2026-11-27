"""UI data layer: reads the volatility engine CSVs (engines/volatility/data/<asset>/).

The computation itself (ISS download, Black-76, SVI, realized vol) lives in the engine;
this module only shapes JSON for charts and tables.
"""
import importlib
import json
import math
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE = os.path.join(ROOT, "engines", "volatility")
PAPER = os.path.join(ENGINE, "paper_trade")

TARGET_DAYS = 35            # the signal uses the series ~1 month to expiry
RICH, CHEAP = 1.25, 0.90    # IV / RV60 thresholds (same as the engine dashboard)


def _load_assets():
    """The engine's common.py reads the asset from argv on import — patch argv for the import."""
    sys.path.insert(0, ENGINE)
    argv = sys.argv
    sys.argv = [argv[0], "SBER"]
    try:
        common = importlib.import_module("common")
    finally:
        sys.argv = argv
    return common.ASSETS


ASSETS = _load_assets()


def resolve(key):
    for k in ASSETS:
        if k.upper() == key.upper():
            return k
    raise KeyError(key)


def data_dir(key):
    fut = ASSETS[key][2] == "fut"
    return os.path.join(ENGINE, "data", key + ("_fut" if fut and key in ("SBRF", "GAZR") else ""))


def has_snapshot(key):
    d = data_dir(key)
    need = ("options.csv", "svi_params.csv", "iv_points.csv", "surface_grid.csv", "rv_daily.csv", "iv_vs_rv.csv")
    return all(os.path.exists(os.path.join(d, f)) for f in need)


def clean(x):
    """NaN/inf -> None, numpy -> python, so the JSON is valid."""
    if isinstance(x, dict):
        return {k: clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, (np.floating, float)):
        return None if not math.isfinite(float(x)) else float(x)
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def svi(k, a, b, rho, m, s):
    return a + b * (rho * (k - m) + np.sqrt((k - m) ** 2 + s ** 2))


def _asof(d):
    opts = pd.read_csv(os.path.join(d, "options.csv"), usecols=["IMTIME"])
    return pd.Timestamp(opts.IMTIME.dropna().iloc[0])


def summary(key):
    """Dashboard summary: rich/cheap on the ~1-month series."""
    code, name, kind = ASSETS[key]
    base = dict(key=key, name=name, fut=kind == "fut", snapshot=has_snapshot(key))
    if not base["snapshot"]:
        return base
    d = data_dir(key)
    ivr = pd.read_csv(os.path.join(d, "iv_vs_rv.csv"))
    par = pd.read_csv(os.path.join(d, "svi_params.csv"))
    if ivr.empty:
        return dict(base, asof=_asof(d).strftime("%d.%m.%Y"), note="no quoted series")
    r = ivr.iloc[(ivr.days - TARGET_DAYS).abs().argmin()]
    p = par[par.expiry == r.expiry].iloc[0]
    ratio = r.atm_iv / r.rv60
    verdict = "rich" if ratio >= RICH else "cheap" if ratio <= CHEAP else "fair"
    spread = float(p.med_spread_pp)
    # spread wider than a third of the IV level — a paper signal, not executable at these prices
    reliable = spread <= 0.33 * r.atm_iv * 100
    return dict(base, asof=_asof(d).strftime("%d.%m.%Y"), exp=pd.Timestamp(r.expiry).strftime("%d.%m.%Y"),
                days=int(r.days), iv=r.atm_iv * 100, rv20=r.rv20 * 100, rv60=r.rv60 * 100,
                ratio=ratio, ratio20=r.iv_rv20, spread=spread, move_pct=r.move_iv / r.F * 100,
                verdict=verdict, reliable=bool(reliable))


def all_summaries():
    return clean([summary(k) for k in ASSETS])


PALETTE = ["#22d3ee", "#818cf8", "#f472b6", "#facc15", "#34d399", "#fb923c", "#a78bfa", "#60a5fa"]


def payload(key):
    """Everything the Options tab needs for one asset."""
    d = data_dir(key)
    code, name, kind = ASSETS[key]
    fut = kind == "fut"
    opts = pd.read_csv(os.path.join(d, "options.csv"))
    par = pd.read_csv(os.path.join(d, "svi_params.csv"))
    pall = pd.read_csv(os.path.join(d, "svi_params_all.csv"))
    pts = pd.read_csv(os.path.join(d, "iv_points.csv"))
    grid = pd.read_csv(os.path.join(d, "surface_grid.csv"))
    rvd = pd.read_csv(os.path.join(d, "rv_daily.csv"), parse_dates=["begin"])
    ivr = pd.read_csv(os.path.join(d, "iv_vs_rv.csv"))

    asof = _asof(d)
    spot = float(par.F.iloc[0]) if fut and len(par) else float(opts.UNDERLYINGSETTLEPRICE.median())

    g = grid.pivot(index="days", columns="moneyness", values="iv")
    surface = dict(x=[m * 100 for m in g.columns], y=[float(v) for v in g.index],
                   z=[[None if pd.isna(v) else v * 100 for v in row] for row in g.values])

    smiles = []
    for i, r in enumerate(par.itertuples()):
        s = pts[pts.expiry == r.expiry].sort_values("strike")
        k = np.linspace(s.k.min() - 0.02, s.k.max() + 0.02, 80)
        w = svi(k, r.a, r.b, r.rho, r.m, r.s)
        smiles.append(dict(
            exp=pd.Timestamp(r.expiry).strftime("%d.%m.%y"), days=int(r.days), color=PALETTE[i % len(PALETTE)],
            strike=s.strike.tolist(), iv=(s.iv * 100).tolist(), typ=s.type.tolist(), price=s.price.tolist(),
            svi_strike=(r.F * np.exp(k)).tolist(), svi_iv=(np.sqrt(np.maximum(w, 1e-10) / r.T) * 100).tolist()))

    params = [dict(exp=pd.Timestamp(r.expiry).strftime("%d.%m.%Y"), days=int(r.days), F=r.F,
                   r=None if fut else r.r_implied * 100, atm=r.atm_iv * 100, rho=r.rho,
                   n_quoted=int(r.n_quoted), spread=r.med_spread_pp, quoted=bool(r.quoted))
              for r in pall.itertuples()]

    rvd = rvd[rvd.begin >= rvd.begin.max() - pd.Timedelta(days=365)]
    rv = dict(dates=rvd.begin.dt.strftime("%Y-%m-%d").tolist(), rv20=(rvd.rv20 * 100).tolist(),
              rv60=(rvd.rv60 * 100).tolist(), p50=rvd.rv20.median() * 100,
              p75=rvd.rv20.quantile(.75) * 100, mx=rvd.rv20.max() * 100)
    rich = [dict(exp=pd.Timestamp(r.expiry).strftime("%d.%m.%Y"), date=r.expiry, days=int(r.days),
                 iv=r.atm_iv * 100, rv20=r.rv20 * 100, rv60=r.rv60 * 100, ratio=r.iv_rv20,
                 m_iv=r.move_iv, m_rv=r.move_rv) for r in ivr.itertuples()]

    otm = pts[pts.quoted].sort_values(["expiry", "strike"])
    points = [dict(exp=pd.Timestamp(r.expiry).strftime("%d.%m.%y"), typ="put" if r.type == "P" else "call",
                   strike=r.strike, price=r.price, k=r.k, iv=r.iv * 100, oi=r.oi) for r in otm.itertuples()]

    return clean(dict(key=key, name=name, fut=fut, unit="pts" if fut else "RUB", asof=asof.strftime("%d.%m.%Y"),
                      spot=spot, surface=surface, smiles=smiles, params=params, rv=rv, rich=rich,
                      points=points, summary=summary(key)))


def paper():
    """Paper trade: parameters + mark history (engine track.py)."""
    t = json.load(open(os.path.join(PAPER, "trade.json"), encoding="utf-8"))
    hp = os.path.join(PAPER, "history.csv")              # written by track.py; absent until the first MARK
    h = pd.read_csv(hp) if os.path.exists(hp) else pd.DataFrame()
    h = h.rename(columns={"pnl_close_rub": "pnl_close", "pnl_mid_rub": "pnl_mid", "pnl_settle_rub": "pnl_settle"})
    return clean(dict(trade=t, history=h.to_dict("records"), last=h.iloc[-1].to_dict() if len(h) else None))
