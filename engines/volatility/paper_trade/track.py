"""Paper trade tracker: marks the position and P&L on live MOEX quotes.

Run:  python paper_trade/track.py     -> prints a report and appends a row to paper_trade/history.csv

Marks:
  * close now — sell at bid (with exchange taker fee and broker fee) — the honest P&L;
  * mid — fair value without exit costs;
  * settlement — how variation margin is computed at clearing.
Without a two-sided quote on every leg (weekend, night, clearing) close-now and mid are not computed ("no quotes",
empty in history.csv, quotes=0) and IV / greeks come from settlement prices: an empty bid is never a price of 0.
RUB = points × point value (STEPPRICE / MINSTEP, depends on the USD rate).
"""
import csv
import json
import os

import sys as _sys
_REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
if _REPO not in _sys.path:
    _sys.path.insert(0, _REPO)
from strategies.tls import urlopen as tls_urlopen  # noqa: E402  pinned root for iss.moex.com
import time
import urllib.request
from datetime import datetime, timezone, timedelta

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

HERE = os.path.dirname(os.path.abspath(__file__))
ISS = "https://iss.moex.com/iss/"
MSK = timezone(timedelta(hours=3))


def get(path):
    for i in range(6):
        try:
            with tls_urlopen(ISS + path, timeout=14) as r:
                return json.loads(r.read().decode("utf-8-sig"))
        except Exception:
            time.sleep(2 + i)
    raise RuntimeError(f"ISS did not respond: {path}")


def quote(secid, engine):
    d = get(f"engines/futures/markets/{engine}/securities/{secid}.json?iss.meta=off&iss.only=securities,marketdata")
    s = dict(zip(d["securities"]["columns"], d["securities"]["data"][0]))
    m = dict(zip(d["marketdata"]["columns"], d["marketdata"]["data"][0]))
    return s, m


def b76(F, K, T, s, call):
    v = s * np.sqrt(T)
    d1 = (np.log(F / K) + 0.5 * v * v) / v
    d2 = d1 - v
    return F * norm.cdf(d1) - K * norm.cdf(d2) if call else K * norm.cdf(-d2) - F * norm.cdf(-d1)


def iv(p, F, K, T, call):
    try:
        return brentq(lambda s: b76(F, K, T, s, call) - p, 1e-3, 5)
    except ValueError:
        return float("nan")


def rub(x, sign=False):
    return (f"{x:+,.0f}" if sign else f"{x:,.0f}") + " RUB"


COLS = ["time_msk", "underlying", "rub_per_pt", "days_left", "bid_pts", "mid_pts", "settle_pts", "iv_mid",
        "pnl_close_rub", "pnl_mid_rub", "pnl_settle_rub", "delta", "vega_rub", "theta_rub", "quotes", "iv_source"]


def two_sided(b, a):
    """A usable quote needs both sides: an empty or zero bid/ask is no quote, never a price of 0."""
    try:
        return b is not None and a is not None and float(b) > 0 and float(a) > 0 and float(a) >= float(b)
    except (TypeError, ValueError):
        return False


ORDERS = os.path.join(HERE, "orders.json")


def load_orders(path=ORDERS):
    return json.load(open(path)) if os.path.exists(path) else []


def process_orders(orders, t, quotes, now, rub_pt):
    """Paper limit orders on legs (orders.json). A sell order fills only on a real bid on ISS (bid > 0 and
    bid >= limit) at a mark before valid_until, at the bid price, with the entry fees (exchange taker + broker per
    contract). Past valid_until an open order expires and the leg stays open. quotes: {secid: (bid, ask)}.
    Changes orders and t["legs"] in place; returns event strings."""
    fee = t["exchange_fee_taker_rub"] + t["broker_fee_rub"]
    legs = {l["secid"]: l for l in t["legs"]}
    by_id = {o["id"]: o for o in orders}
    events = []
    for o in orders:
        if o.get("status") == "pending":
            dep = by_id.get(o.get("if_unfilled"))
            if dep is not None and dep.get("status") == "filled":
                o["status"], o["closed_at"] = "cancelled", now.isoformat(timespec="minutes")
                events.append(f"order {o['id']} cancelled: {dep['id']} filled")
                continue
            if dep is not None and dep.get("status") in ("open", "pending"):
                continue                              # the earlier step of the ladder is still working
            if now >= datetime.fromisoformat(o["valid_from"]):
                o["status"] = "open"
                events.append(f"order {o['id']} activated until {o['valid_until'][11:16]}")
            else:
                continue
        if o.get("status") != "open":
            continue
        leg = legs.get(o["secid"])
        if leg is None or leg.get("closed"):
            o["status"], o["note"] = "rejected", "leg not open"
            events.append(f"order {o['id']} rejected: leg {o['secid']} not open")
            continue
        if now > datetime.fromisoformat(o["valid_until"]):
            o["status"], o["closed_at"] = "expired", now.isoformat(timespec="minutes")
            events.append(f"order {o['id']} EXPIRED unfilled at {o['valid_until'][11:16]}: {leg['name']} stays open")
            continue
        if o.get("type") == "futures_lock":
            # buy the futures at the ISS ask and exercise the (American) put: short futures at K offsets the long,
            # so K - ask is locked at once; recorded as the put leg closed at the equivalent price K - ask
            _, fask = quotes.get(o["futures"], (None, None))
            try:
                fa = float(fask) if fask is not None else 0.0
            except (TypeError, ValueError):
                fa = 0.0
            if fa > 0:
                price = (leg["strike"] - fa) if leg["type"] == "P" else (fa - leg["strike"])
                fees = o["fut_fee_rub"] * o["qty"] + (o["exercise_fee_rub"] * o["qty"] if o.get("exercise") else 0.0)
                leg["closed"] = {"price": price, "time": now.isoformat(timespec="minutes"), "rub_per_pt": rub_pt,
                                 "fee_rub": fees, "order": o["id"], "method": "futures buy at ask + put exercise",
                                 "futures_price": fa}
                o.update(status="filled", fill_price=fa, filled_at=now.isoformat(timespec="minutes"),
                         locked_pts=price)
                events.append(f"order {o['id']} FILLED: bought {o['qty']} {o['futures']} at ask {fa:g}, put exercised: "
                              f"{price:.1f} pts locked, fees {fees:.2f} RUB")
            else:
                events.append(f"order {o['id']} open: no ISS ask for {o['futures']} yet")
            continue
        bid, ask = quotes.get(o["secid"], (None, None))
        try:
            b = float(bid) if bid is not None else 0.0
        except (TypeError, ValueError):
            b = 0.0
        if o["side"] == "sell" and b > 0 and b >= o["limit"]:
            leg["closed"] = {"price": b, "time": now.isoformat(timespec="minutes"), "rub_per_pt": rub_pt,
                             "fee_rub": fee * o["qty"], "order": o["id"]}
            o.update(status="filled", fill_price=b, filled_at=now.isoformat(timespec="minutes"))
            events.append(f"order {o['id']} FILLED: sold {o['qty']} {leg['name']} at bid {b:g} (limit {o['limit']:g}), "
                          f"fee {fee * o['qty']:.2f} RUB")
        else:
            events.append(f"order {o['id']} open: sell {leg['name']} limit {o['limit']:g}, ISS bid "
                          f"{b if b > 0 else 'none'}, valid until {o['valid_until'][11:16]}")
    return events


def mark(t, F, rub_pt, now, legs):
    """Position marks. legs: [(leg dict, bid, ask, settle)] in trade.json order.
    Without a two-sided quote on every leg (weekend, night, clearing, dead series) the close-now and mid P&L are
    None ("no quotes": never a fake 0 price) and IV / greeks come from the settlement price."""
    T = max((datetime.fromisoformat(t["expiry"] + "T18:50:00+03:00") - now).total_seconds() / 86400 / 365, 1e-6)
    fee = t["exchange_fee_taker_rub"] + t["broker_fee_rub"]
    open_legs = [x for x in legs if not x[0].get("closed")]
    closed = [x[0] for x in legs if x[0].get("closed")]
    quotes = all(two_sided(b, a) for _, b, a, _ in open_legs)       # closed legs need no quote
    entry_pts = sum(l["entry"] * l["qty"] for l in t["legs"])
    n_contracts = sum(l["qty"] for l in t["legs"])
    n_open = sum(x[0]["qty"] for x in open_legs)
    realized_rub = sum(l["closed"]["price"] * l["qty"] * l["closed"]["rub_per_pt"] for l in closed)
    realized_fee = sum(l["closed"]["fee_rub"] for l in closed)
    closed_pts = sum(l["closed"]["price"] * l["qty"] for l in closed)
    bid = mid = settle = 0.0
    rows, ivs, vega, theta, delta = [], [], 0.0, 0.0, 0.0
    for l in closed:
        rows.append((l["name"] + " X", l["entry"], None, None, l["closed"]["price"], None, float("nan")))
    for l, b, a, st in open_legs:
        call = l["type"] == "C"
        md = (float(b) + float(a)) / 2 if two_sided(b, a) else None
        ref = md if quotes else st                         # IV from mid when quoted, else from settlement
        sig = iv(ref, F, l["strike"], T, call) if ref else float("nan")
        if sig == sig:
            v = sig * np.sqrt(T)
            d1 = (np.log(F / l["strike"]) + 0.5 * v * v) / v
            vega += F * norm.pdf(d1) * np.sqrt(T) / 100 * l["qty"]
            theta += -F * norm.pdf(d1) * sig / (2 * np.sqrt(T)) / 365 * l["qty"]
            delta += (norm.cdf(d1) if call else norm.cdf(d1) - 1) * l["qty"]
            ivs.append(sig)
        if quotes:
            bid += float(b) * l["qty"]
            mid += md * l["qty"]
        settle += (st or 0.0) * l["qty"]
        rows.append((l["name"], l["entry"], b if two_sided(b, a) else None, a if two_sided(b, a) else None, md, st, sig))
    # entry cost at the point value of the entry day (USD tick): a correction of 2026-11-23, see trade.json
    entry_rub = entry_pts * t.get("rub_per_point_at_entry", rub_pt) + fee * n_contracts
    done = realized_rub - realized_fee             # realized legs: exit price at the fill-time rate, fees paid
    out = {"T": T, "rows": rows, "entry_pts": entry_pts, "entry_rub": entry_rub, "quotes": quotes,
           "iv_source": ("mid" if quotes else "settle") if open_legs else "none",
           "bid_pts": bid + closed_pts if quotes else None, "mid_pts": mid + closed_pts if quotes else None,
           "settle_pts": settle + closed_pts,
           "pnl_close": bid * rub_pt - fee * n_open + done - entry_rub if quotes else None,
           "pnl_mid": mid * rub_pt + done - entry_rub if quotes else None,
           "pnl_settle": settle * rub_pt + done - entry_rub,
           "realized_rub": done, "closed_legs": [l["name"] for l in closed],
           "iv": float(np.mean(ivs)) if ivs else float("nan"), "delta": delta, "vega_rub": vega * rub_pt,
           "theta_rub": theta * rub_pt, "fee": fee, "n_contracts": n_contracts}
    return out


def append_history(path, now, F, rub_pt, m):
    """Append one mark; a history file with the old header is rewritten with the new columns first (old rows were
    all quoted: quotes=1, iv_source=mid)."""
    import pandas as pd
    if os.path.exists(path):
        h = pd.read_csv(path)
        changed = list(h.columns) != COLS
        if changed:
            h = h.assign(quotes=h.get("quotes", 1), iv_source=h.get("iv_source", "mid"))[COLS]
        # rows written before the fix with empty quotes read as 0: bid or mid of 0 is no quote, not a price.
        # Their close/mid P&L and greeks were fake (premium written off, greeks 0): blank them.
        bad = (h.quotes == 1) & ((pd.to_numeric(h.bid_pts, errors="coerce") <= 0) |
                                 (pd.to_numeric(h.mid_pts, errors="coerce") <= 0))
        if bad.any():
            h.loc[bad, ["bid_pts", "mid_pts", "pnl_close_rub", "pnl_mid_rub", "iv_mid", "delta", "vega_rub", "theta_rub"]] = None
            h.loc[bad, "quotes"], h.loc[bad, "iv_source"] = 0, "none"
            changed = True
        if changed:
            h.to_csv(path, index=False)
    r = lambda x, d=2: "" if x is None else round(x, d)   # noqa: E731
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(COLS)
        w.writerow([f"{now:%Y-%m-%d %H:%M}", F, round(rub_pt, 4), round(m["T"] * 365, 2), r(m["bid_pts"]), r(m["mid_pts"]),
                    round(m["settle_pts"], 2), round(m["iv"], 4) if m["iv"] == m["iv"] else "", r(m["pnl_close"], 0),
                    r(m["pnl_mid"], 0), round(m["pnl_settle"]), round(m["delta"], 3), round(m["vega_rub"]),
                    round(m["theta_rub"]), int(m["quotes"]), m["iv_source"]])


def main():
    t = json.load(open(os.path.join(HERE, "trade.json")))
    now = datetime.now(MSK)
    fs, fm = quote(t["underlying"], "forts")
    F = fm.get("LAST") or ((fm["BID"] + fm["OFFER"]) / 2 if two_sided(fm.get("BID"), fm.get("OFFER")) else None) \
        or fs.get("PREVSETTLEPRICE")
    rub_pt = fs["STEPPRICE"] / fs["MINSTEP"]
    legs = []
    for l in t["legs"]:
        s, m = quote(l["secid"], "options")
        legs.append((l, m.get("BID"), m.get("OFFER"), s.get("SETTLEPRICE_CLR") or s.get("PREVSETTLEPRICE")))
    orders = load_orders()
    qs = {l["secid"]: (b, a) for l, b, a, _ in legs}
    qs[t["underlying"]] = (fm.get("BID"), fm.get("OFFER"))
    events = process_orders(orders, t, qs, now, rub_pt)
    if orders:
        json.dump(orders, open(ORDERS, "w"), indent=2, ensure_ascii=False)
        json.dump(t, open(os.path.join(HERE, "trade.json"), "w"), indent=2, ensure_ascii=False)
    m = mark(t, F, rub_pt, now, legs)
    f1 = lambda x: "    -  " if x is None else f"{x:7.1f}"   # noqa: E731

    print(f"{t['name']}\nopened {t['opened']}, marked {now:%d.%m.%Y %H:%M} MSK, {m['T'] * 365:.1f} days to expiry")
    print(f"underlying {t['underlying']}: {F} (at entry {t['underlying_at_entry']}, {(F / t['underlying_at_entry'] - 1) * 100:+.2f}%), 1 pt = {rub_pt:.2f} RUB")
    print(f"{'leg':10s} {'entry':>7s} {'bid':>7s} {'ask':>7s} {'mid':>7s} {'settle':>7s} {'IV':>6s}")
    for r in m["rows"]:
        print(f"{r[0]:10s} {r[1]:7.1f} {f1(r[2])} {f1(r[3])} {f1(r[4])} {f1(r[5])} {r[6] * 100:5.1f}%")
    print(f"invested: {m['entry_pts']:.1f} pts + fees = {rub(m['entry_rub'])}")
    for e in events:
        print("ORDER: " + e)
    if m["closed_legs"]:
        print(f"closed legs: {', '.join(m['closed_legs'])} (realized {rub(m['realized_rub'], True)} incl. exit fee)")
    if m["quotes"]:
        print(f"P&L if closed now (at bid, after fees): {rub(m['pnl_close'], True)} ({m['pnl_close'] / m['entry_rub'] * 100:+.1f}%)")
        print(f"P&L at mid: {rub(m['pnl_mid'], True)} · at settlement: {rub(m['pnl_settle'], True)}")
    else:
        print("NO QUOTES: no two-sided bid/ask on every leg (market closed or no market makers). "
              "Close-now and mid P&L not computed.")
        print(f"P&L at settlement only: {rub(m['pnl_settle'], True)} (IV and greeks from settlement prices)")
    if not m["closed_legs"]:
        intrinsic = sum(max(F - l["strike"], 0) if l["type"] == "C" else max(l["strike"] - F, 0) for l in t["legs"])
        be = m["entry_pts"] + 2 * m["fee"] * m["n_contracts"] / rub_pt
        print(f"intrinsic value now: {intrinsic:.1f} pts · breakeven at expiry: {t['legs'][1]['strike'] - be:.0f} / "
              f"{t['legs'][0]['strike'] + be:.0f}")
    print(f"position greeks ({m['iv_source']} IV): delta {m['delta']:+.2f}, vega {rub(m['vega_rub'])}/vol pt, "
          f"theta {rub(m['theta_rub'])}/day")
    append_history(os.path.join(HERE, "history.csv"), now, F, rub_pt, m)


if __name__ == "__main__":
    main()
