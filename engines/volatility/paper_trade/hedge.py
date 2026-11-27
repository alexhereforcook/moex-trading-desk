"""Exit variant for an unsellable deep in-the-money put: lock it with the futures (paper analysis only, no order).

Run:  python paper_trade/hedge.py      -> prints the analysis on live ISS quotes

A long put has NEGATIVE delta (it gains when gold falls). Locking it therefore means BUYING the futures, not selling:
    put + long futures = max(K - F_T, 0) + (F_T - F0) = max(K - F0, F_T - F0) >= K - F0
i.e. the put's intrinsic value K - F0 (at the futures ask) is locked as a floor and the pair behaves like a call
(put-call parity, margined options: P = C + K - F). At expiry an in-the-money put is exercised into a short
futures at K, which offsets the long futures: the floor is realized without ever needing a bid for the put.
Selling the futures instead would double the short exposure.

Delta-neutral alternative: buy round(|delta_put|) contracts (delta from the settlement IV). With one put, 1 contract is
both the lock and the neutral hedge whenever |delta| > 0.5.
"""
import json
import os

import numpy as np
from scipy.stats import norm

import track

HERE = os.path.dirname(os.path.abspath(__file__))
FINAM_RUB = 0.45                # Finam broker fee per contract (futures; for an option exercise assumed, NOT VERIFIED)
FUT_FEE_RUB = FINAM_RUB + 38.91  # + MOEX BUYSELLFEE of GDZ6 from ISS (2026-11-23); main() reads the live value
EXERCISE_FEE_RUB = FINAM_RUB + 14.28   # MOEX EXERCISEFEE of GD3950BX6 (ISS) + assumed broker fee


def analyse(t, F_bid, F_ask, rub_pt, call_q, put_settle, T, margin_rub=None, fut_fee=FUT_FEE_RUB,
            exercise_fee=EXERCISE_FEE_RUB):
    """call_q: (bid, ask) of the call; put_settle: last settlement of the put. Returns a dict (points and RUB)."""
    call, put = t["legs"][0], t["legs"][1]
    K = put["strike"]
    sig = track.iv(put_settle, (F_bid + F_ask) / 2, K, T, False)
    d1 = (np.log((F_bid + F_ask) / 2 / K) + 0.5 * sig ** 2 * T) / (sig * np.sqrt(T)) if sig == sig else np.nan
    delta_put = float(norm.cdf(d1) - 1) if d1 == d1 else -1.0
    n_fut = max(1, int(round(abs(delta_put) * put["qty"])))
    floor_pts = (K - F_ask) * put["qty"]                       # locked intrinsic value of the put leg
    cb, ca = call_q
    call_mid = (cb + ca) / 2 if track.two_sided(cb, ca) else None
    fee = t["exchange_fee_taker_rub"] + t["broker_fee_rub"]
    n_opt = sum(l["qty"] for l in t["legs"])
    entry_rub = sum(l["entry"] * l["qty"] for l in t["legs"]) * t.get("rub_per_point_at_entry", rub_pt) + fee * n_opt
    fut_costs = 2 * fut_fee * n_fut                            # buy now + offset at expiry (exercise)
    pnl_floor = floor_pts * rub_pt - entry_rub - fut_costs     # gold ends <= K: call worthless, put + futures = K - F0
    pnl_now_mid = ((floor_pts + (call_mid or 0) * call["qty"] + (call_mid or 0) * put["qty"]) * rub_pt
                   - entry_rub - fut_costs) if call_mid is not None else None
    # American put: exercise now + buy the futures -> K - ask realized at once, no margin after the clearing nets the
    # long and the delivered short; gives up the put's time value (= the call price by parity)
    ex_done = floor_pts * rub_pt - (fut_fee + exercise_fee) * put["qty"]
    ex = {"realized_put_rub": ex_done,
          "pnl_call_mid_rub": ex_done + (call_mid or 0) * call["qty"] * rub_pt - entry_rub if call_mid is not None else None,
          "pnl_call_bid_rub": (ex_done + cb * call["qty"] * rub_pt - fee * call["qty"] - entry_rub)
          if track.two_sided(cb, ca) else None,
          "time_value_given_up_rub": (call_mid or 0) * put["qty"] * rub_pt, "fees_rub": (fut_fee + exercise_fee) * put["qty"]}
    return {"K": K, "F_ask": F_ask, "delta_put": delta_put, "early_exercise": ex, "iv_put_settle": sig, "n_futures": n_fut,
            "floor_pts": floor_pts, "pnl_floor_rub": pnl_floor, "pnl_floor_pct": pnl_floor / entry_rub,
            "pnl_now_mid_rub": pnl_now_mid, "entry_rub": entry_rub, "fut_costs_rub": fut_costs,
            "margin_rub": margin_rub, "upside_per_pt_above_K": 2 * call["qty"] * rub_pt,
            "sell_put_at": {lim: (lim - (K - F_ask)) * put["qty"] * rub_pt for lim in (305.0, 295.0)}}


def main():
    from datetime import datetime
    t = json.load(open(os.path.join(HERE, "trade.json")))
    now = datetime.now(track.MSK)
    fs, fm = track.quote(t["underlying"], "forts")
    rub_pt = fs["STEPPRICE"] / fs["MINSTEP"]
    cs, cm = track.quote(t["legs"][0]["secid"], "options")
    ps, _ = track.quote(t["legs"][1]["secid"], "options")
    T = max((datetime.fromisoformat(t["expiry"] + "T18:50:00+03:00") - now).total_seconds() / 86400 / 365, 1e-6)
    a = analyse(t, fm["BID"], fm["OFFER"], rub_pt, (cm.get("BID"), cm.get("OFFER")),
                ps.get("SETTLEPRICE_CLR") or ps.get("PREVSETTLEPRICE"), T, fs.get("INITIALMARGIN"),
                fut_fee=FINAM_RUB + float(fs.get("BUYSELLFEE") or 38.91),
                exercise_fee=FINAM_RUB + float(ps.get("EXERCISEFEE") or 14.28))
    print(f"put {a['K']} delta {a['delta_put']:+.2f} (settle IV {a['iv_put_settle'] * 100:.1f}%): BUY {a['n_futures']} "
          f"{t['underlying']} at {a['F_ask']} (selling would double the short exposure)")
    print(f"locked put value: {a['floor_pts']:.1f} pts; worst case at expiry (gold <= {a['K']}): "
          f"{a['pnl_floor_rub']:+,.0f} RUB ({a['pnl_floor_pct']:+.1%} of {a['entry_rub']:,.0f}) after futures fees "
          f"{a['fut_costs_rub']:.0f} RUB (estimate)")
    if a["pnl_now_mid_rub"] is not None:
        print(f"value now at call mid (same as parity): {a['pnl_now_mid_rub']:+,.0f} RUB; above {a['K']} each point "
              f"adds {a['upside_per_pt_above_K']:.0f} RUB (real + synthetic call)")
    print(f"futures initial margin: {a['margin_rub']} RUB per contract (blocked until expiry without exercise)")
    e = a["early_exercise"]
    print(f"EARLY EXERCISE (American put) + buy futures: put realized {e['realized_put_rub']:+,.0f} RUB after fees "
          f"{e['fees_rub']:.2f}; position P&L with the call at mid {e['pnl_call_mid_rub']:+,.0f}, at bid "
          f"{e['pnl_call_bid_rub']:+,.0f}; no margin after the clearing; time value given up "
          f"{e['time_value_given_up_rub']:,.0f} RUB")
    for lim, v in a["sell_put_at"].items():
        print(f"vs selling the put at {lim:g}: {v:+,.0f} RUB better than the locked floor (but needs a real bid)")


if __name__ == "__main__":
    main()
