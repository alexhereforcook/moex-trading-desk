"""Live job: orders, idempotency, kill switches, roll legs; shadow replay agrees with the job; live roll join =
history pipeline."""
import os
import shutil

import numpy as np
import pandas as pd
import pytest

from strategies.live import feed as F
from strategies.live import job as J
from strategies.live import killswitch as K
from strategies.live import shadow as SH
from strategies.live.state import State, order_id
from strategies.live.strategy import frozen

CID = "SiZ6_2026"
INS = [{"ticker": "SiZ6", "uid": "uz", "classCode": "SPBFUT", "expirationDate": "2026-12-18T00:00:00Z"},
       {"ticker": "SiH7", "uid": "uh", "classCode": "SPBFUT", "expirationDate": "2027-03-19T00:00:00Z"}]
LAST = {"SiZ6": pd.Timestamp("2026-12-17"), "SiH7": pd.Timestamp("2027-03-18")}


def synth(days=140, start="2026-02-02", seed=3, contract=CID, p0=80000.0):
    """Day-session hourly candles 10:00..18:00 (trading date = calendar date), trending random walk."""
    rng = np.random.default_rng(seed)
    rows, p = [], p0
    for d in pd.bdate_range(start, periods=days):
        drift = 0.0015 * np.sin(d.dayofyear / 9)
        for h in range(10, 19):
            o = p
            p = p * np.exp(drift / 9 + rng.normal(0, 0.003))
            rows.append({"begin": d + pd.Timedelta(hours=h), "open": round(o), "high": round(max(o, p) + 20),
                         "low": round(min(o, p) - 20), "close": round(p), "volume": 100})
    c = pd.DataFrame(rows)
    hist = c.set_index("begin").assign(date=lambda x: x.index.normalize(), contract=contract, adj_ratio=1.0)
    return c, F.finish(hist[["date", "contract", "open", "high", "low", "close", "volume", "adj_ratio"]])


class FakeBroker:
    def __init__(self, candles_by_uid, equity=1_000_000.0):
        self.candles_by_uid, self.pos, self.equity, self.orders, self.seen = candles_by_uid, {}, equity, [], {}

    def futures(self):
        return INS

    def candles(self, uid, start, end):
        c = self.candles_by_uid.get(uid, pd.DataFrame(columns=["begin", "open", "high", "low", "close", "volume"]))
        return c.assign(complete=True)

    def futures_positions(self, account_id):
        return {k: v for k, v in self.pos.items() if v}

    def portfolio_value(self, account_id):
        return self.equity

    def market_order(self, account_id, uid, qty, direction, order_id=None):
        if order_id in self.seen:                            # broker-side idempotency
            return self.seen[order_id]
        tk = next(i["ticker"] for i in INS if i["uid"] == uid)
        self.pos[tk] = self.pos.get(tk, 0) + (qty if direction == "buy" else -qty)
        self.orders.append((tk, qty, direction, order_id))
        r = {"lotsExecuted": qty, "executedOrderPrice": {"units": "80000"}, "executedCommission": {"units": "1"},
             "executionReportStatus": "EXECUTION_REPORT_STATUS_FILL"}
        self.seen[order_id] = r
        return r


def setup(tmp_path, n_hist=100):
    c, full = synth()
    cut = full.index[n_hist * 9 - 1]
    hist = full[full.index <= cut]
    broker = FakeBroker({"uz": c[c.begin > cut]})
    deps = J.Deps(broker=broker, account_id="acc", history=lambda: hist, last_trade=LAST.get,
                  roll_ratio=lambda a, b, d: pytest.fail("no roll expected"))
    cfg = J.Config(paper_dir=str(tmp_path / "paper"), n_live=3)
    return c, full, hist, broker, deps, cfg


def test_job_trades_to_target_and_is_idempotent(tmp_path):
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    now = hist.index[-1] + pd.Timedelta(hours=1, minutes=1)            # last history bar complete, nothing newer
    r = J.run_once(now, deps, cfg)
    assert r["status"] == "ok" and r["bar"] == str(hist.index[-1])
    assert broker.futures_positions("acc") == ({"SiZ6": r["target"]} if r["target"] else {})
    n = len(broker.orders)
    assert J.run_once(now, deps, cfg)["status"] == "no_new_bar" and len(broker.orders) == n
    st = State.load(cfg.path("state.json"))
    assert st.positions == broker.futures_positions("acc") and st.start_equity == 1_000_000.0


def test_job_vs_shadow_replay_hour_by_hour(tmp_path):
    """Run the job after every hour of 20 trading days; the evening replay on the full series must agree."""
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    later = full.index[full.index > hist.index[-1]][:9 * 20]
    for b in later:
        r = J.run_once(b + pd.Timedelta(hours=1, minutes=1), deps, cfg)
        assert r["status"] == "ok", r
    dec = pd.read_csv(cfg.path("decisions.csv"))
    orders = pd.read_csv(cfg.path("orders.csv")) if os.path.exists(cfg.path("orders.csv")) else pd.DataFrame(
        columns=["bar", "contract", "leg", "order_id", "lots_executed", "price", "direction"])
    strat, _ = frozen()
    view = full[full.index <= later[-1]]
    days = sorted(set(view.date[view.index.isin(later)]))
    assert len(broker.orders) > 0
    for d in days:
        res = SH.replay(d, view, dec, orders, strat, cfg.account_rub)
        assert res["ok"] and not res["not_processed"], res
    # tampering is detected: one live target changed -> mismatch -> STOP file
    bad = dec.copy()
    bad.loc[bad.index[-1], "target"] += 1
    res = SH.replay(days[-1], view, bad, orders, strat, cfg.account_rub)
    assert res["mismatches"] and not res["ok"]
    SH.write_replay(res, cfg.paper_dir)
    assert os.path.exists(cfg.path("STOP"))
    assert J.run_once(later[-1] + pd.Timedelta(hours=2), deps, cfg)["status"] == "stopped"


def test_replay_detects_missed_signals_duplicates_and_measures_slippage():
    c, view = synth(days=120)
    strat, _ = frozen()
    tgt, _ = SH.targets(view, strat, 1_000_000)
    prev = tgt.shift(1)
    changed = view.index[(tgt != prev) & prev.notna() & (view.index < view.index[-2])]
    day = view.date[changed[-1]]                                       # a day with a target change
    bars = view.index[view.date == day]
    dec = pd.DataFrame({"bar": bars.astype(str), "trading_date": str(day.date()), "target": tgt[bars].to_numpy(),
                        "position_before": prev[bars].fillna(0).astype(int).to_numpy()})
    chg = [b for b in bars if tgt[b] != prev[b]]
    b = chg[0]
    k = list(view.index).index(b) + 1
    ref = float(view.open.iloc[k]) if k < len(view) else None
    buy = tgt[b] > prev[b]
    o = pd.DataFrame([{"bar": str(b), "contract": "SiZ6", "leg": "target", "order_id": "x1", "lots_executed": 1,
                       "price": (ref or 0) + (2 if buy else -2), "direction": "buy" if buy else "sell"}])
    o_all = pd.DataFrame([{"bar": str(x), "contract": "SiZ6", "leg": "target", "order_id": f"x{i}", "lots_executed": 1,
                           "price": (ref or 0) + (2 if buy else -2) if x == b else float("nan"),
                           "direction": "buy" if buy else "sell"} for i, x in enumerate(chg)])
    res = SH.replay(day, view, dec, o_all, strat, 1_000_000)
    assert res["ok"], res
    assert res["fills"][0]["slippage_ticks"] == pytest.approx(2.0)
    assert SH.replay(day, view, dec, o.iloc[:0], strat, 1_000_000)["missed_signals"]
    assert SH.replay(day, view, dec, pd.concat([o, o]), strat, 1_000_000)["duplicates"]


def test_stop_file_and_halt_states(tmp_path):
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    now = hist.index[-1] + pd.Timedelta(hours=1, minutes=1)
    os.makedirs(cfg.paper_dir, exist_ok=True)
    open(cfg.path("STOP"), "w").write("manual\n")
    assert J.run_once(now, deps, cfg)["status"] == "stopped" and broker.orders == []
    os.remove(cfg.path("STOP"))
    broker.pos = {"SiZ6": 5}                                             # broker holds something we don't know
    r = J.run_once(now, deps, cfg)
    assert r["status"] == "halted" and r["check"] == "positions" and broker.orders == []
    assert J.run_once(now, deps, cfg)["status"] == "halted"            # stays halted until a person clears it
    alerts = pd.read_csv(cfg.path("alerts.csv"))
    assert {"stop_file", "positions"} <= set(alerts.check)


def test_stale_data_skips_without_orders(tmp_path):
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    t = hist.index[-1]
    now = (t + pd.offsets.BDay(1)).normalize() + pd.Timedelta(hours=15)   # next weekday 15:00, nothing newer
    broker.candles_by_uid = {}
    assert J.run_once(now, deps, cfg)["status"] == "waiting"           # first the job waits for the 14:00 candle
    r = J.run_once(now, deps, cfg, wait_latest=False)                  # after the wait: stale -> skip
    assert r["status"] == "skipped" and "stale" in r["reason"] and broker.orders == []


def test_pnl_floor_and_cap_halt(tmp_path):
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    t = hist.index[-1]
    st = State(start_equity=1_000_000.0)
    st.save(cfg.path("state.json"))
    broker.equity = 1_000_000.0 * (1 - 0.0670) - 1
    r = J.run_once(t + pd.Timedelta(hours=1, minutes=1), deps, cfg)
    assert r["status"] == "halted" and r["check"] == "pnl_floor" and broker.orders == []
    c2, full2, hist2, broker2, deps2, cfg2 = setup(tmp_path / "b")
    cfg2.max_contracts = 0
    r = J.run_once(hist2.index[-1] + pd.Timedelta(hours=1, minutes=1), deps2, cfg2)
    assert (r["status"] == "halted" and r["check"] == "cap") or r.get("target") == 0


def test_crash_after_send_never_resends(tmp_path):
    """Order id is saved before sending: if the process died after the broker executed it, the rerun refuses
    (position mismatch) instead of sending the order a second time."""
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    for b in full.index[full.index >= hist.index[-1]][:9 * 30]:
        before = State.load(cfg.path("state.json"))
        now = b + pd.Timedelta(hours=1, minutes=1)
        r = J.run_once(now, deps, cfg)
        if r.get("orders"):
            break
    assert r.get("orders"), "no order in 30 days of synthetic data"
    st = State.load(cfg.path("state.json"))
    st.positions, st.last_bar = before.positions, before.last_bar          # state as if we crashed after sending
    st.save(cfg.path("state.json"))
    n = len(broker.orders)
    r2 = J.run_once(now, deps, cfg)
    assert r2["status"] == "halted" and r2["check"] == "positions" and len(broker.orders) == n


def test_version_mismatch_refuses(tmp_path):
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    pre = tmp_path / "prereg.md"
    pre.write_text(open(cfg.prereg).read().replace('"version": "47a5ef7d25"', '"version": "deadbeef00"'))
    cfg.prereg = str(pre)
    r = J.run_once(hist.index[-1] + pd.Timedelta(hours=1, minutes=1), deps, cfg)
    assert r["status"] == "halted" and r["check"] == "version" and broker.orders == []


def test_roll_closes_old_contract_and_opens_new(tmp_path):
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    t = hist.index[-1]
    # pretend today is past the SiZ6 roll date: hold SiH7; we and the broker hold 3 SiZ6
    last = {"SiZ6": t.normalize() + pd.Timedelta(days=2), "SiH7": pd.Timestamp("2027-03-18")}
    newc = c[c.begin > t].copy()
    broker.candles_by_uid = {"uh": newc}
    broker.pos = {"SiZ6": 3}
    State(positions={"SiZ6": 3}, start_equity=1_000_000.0).save(cfg.path("state.json"))
    seen = []
    deps.last_trade = last.get
    deps.roll_ratio = lambda a, b, d: seen.append((a, b)) or 1.0
    later = full.index[full.index > t][:3]
    r = J.run_once(later[-1] + pd.Timedelta(hours=1, minutes=1), deps, cfg)
    assert r["status"] == "ok" and r["contract"] == "SiH7" and seen == [(CID, "SiH7_2027")]
    assert broker.pos.get("SiZ6", 0) == 0 and broker.pos.get("SiH7", 0) == r["target"]
    assert broker.orders[0][0] == "SiZ6" and broker.orders[0][1] == 3


def test_order_ids_are_deterministic():
    assert order_id("2026-11-16 10:00:00", "SiZ6", 7, "target") == order_id("2026-11-16 10:00:00", "SiZ6", 7, "target")
    assert order_id("2026-11-16 10:00:00", "SiZ6", 7, "target") != order_id("2026-11-16 11:00:00", "SiZ6", 7, "target")


def test_killswitch_units():
    assert K.in_session("2026-11-16 10:30") and not K.in_session("2026-11-14 12:00") and not K.in_session("2026-11-16 03:00")
    assert K.stale("2026-11-16 15:05", "2026-11-16 11:00", 2) and not K.stale("2026-11-16 15:05", "2026-11-16 13:00", 2)
    assert K.cap(31, 20) and K.cap(9, 4) and not K.cap(8, 4)
    assert K.positions({"SiZ6": 2}, {"SiZ6": 2, "SiH7": 0}) is None and K.positions({"SiZ6": 2}, {}) is not None
    assert K.pnl_floor(932_000, 1_000_000, 1_000_000, -0.0670) and not K.pnl_floor(934_000, 1_000_000, 1_000_000, -0.0670)


# live roll join == history pipeline (real Si data, pre-holdout roll) ---------------------------------------

HIST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "history", "Si", "raw")


@pytest.mark.skipif(not os.path.isdir(HIST), reason="Si history cache not present")
def test_live_roll_join_equals_the_rebuilt_series(tmp_path):
    from strategies.data import continuous as C
    from strategies.data.contracts import spec
    from strategies.data.history import fetch_daily
    info = SH.build_series("Si", str(tmp_path), roll="live")
    s = F.load_series(str(tmp_path), "Si")
    sched = info["rolls"]
    r = sched[sched.front == "SiU5_2025"].iloc[0]                     # roll 2025-09: pre-holdout
    daily = fetch_daily(spec("Si"), offline=True, log=lambda *a: None)
    ref, gap, ratio, src = C.roll_gap(daily[r.front], daily[r.next], r.roll_date)
    assert ratio == pytest.approx(r.gap_ratio)                         # the function the pipeline uses
    roll_first = s.index[(s.contract == r.next) & (s.date >= r.roll_date)][0]
    before = s[s.index < roll_first]
    after = s[(s.index >= roll_first) & (s.date <= r.roll_date + pd.Timedelta(days=3))]
    scale = before.adj_ratio.iloc[-1]                                  # the eve: old contract was the newest (ratio 1)
    eve = F.finish(before[["date", "contract", "open", "high", "low", "close", "volume"]].assign(
        adj_ratio=before.adj_ratio / scale))
    candles = after.reset_index().rename(columns={"ts": "begin"})[["begin", "open", "high", "low", "close", "volume"]]
    joined = F.extend(eve, candles, r.next, roll_ratio=ratio)
    full = s[s.index <= after.index[-1]]
    assert len(joined) == len(full)
    k = full.adj_close.to_numpy() / joined.adj_close.to_numpy()        # equal up to one constant (later rolls)
    assert np.allclose(k, k[0], rtol=1e-12)


def test_dry_run_sends_and_writes_nothing(tmp_path):
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    cfg.dry_run = True
    now = hist.index[-1] + pd.Timedelta(hours=1, minutes=1)
    r = J.run_once(now, deps, cfg)
    assert r["status"] == "dry_run" and broker.orders == []
    assert not os.path.exists(cfg.paper_dir)                             # no state, journals or alerts
    if r["target"]:
        assert r["would_send"] and r["would_send"][0]["lots"] == r["target"]
    broker.pos = {"SiZ6": 5}
    r = J.run_once(now, deps, cfg)
    assert r["status"] == "would_halt" and r["check"] == "positions" and not os.path.exists(cfg.paper_dir)


def test_paper_pnl_two_ways():
    from strategies.live.paper_report import pnl_two_ways
    dec = pd.DataFrame({"bar": ["2026-11-17 10:00:00", "2026-11-17 11:00:00", "2026-11-18 10:00:00"],
                        "trading_date": ["2026-11-17", "2026-11-17", "2026-11-18"],
                        "equity": [1_000_000.0, 999_000.0, 1_002_000.0]})
    orders = pd.DataFrame({"bar": ["2026-11-17 10:00:00", "2026-11-18 10:00:00"], "lots_executed": [10, 4],
                           "commission": [416.5, 166.6], "price": [83300.0, 83300.0]})
    r = pnl_two_ways(dec, orders, 1_000_000.0, 1_000_000.0, tariff_per_contract=1.45).set_index("trading_date")
    assert r.loc["2026-11-17", "pnl_sandbox"] == pytest.approx(-0.001)
    assert r.loc["2026-11-17", "pnl_real"] == pytest.approx(-0.001 + (416.5 - 14.5) / 1e6)
    assert r.loc["2026-11-18", "comm_sandbox"] == pytest.approx(583.1) and r.loc["2026-11-18", "comm_real"] == pytest.approx(20.3)
    p = pnl_two_ways(dec, orders, 1_000_000.0, 1_000_000.0, pct_of_notional=0.0004).set_index("trading_date")
    assert p.loc["2026-11-18", "comm_real"] == pytest.approx(14 * 83300 * 0.0004)



def test_pnl_floor_is_judged_with_the_real_tariff(tmp_path):
    """Sandbox equity below the floor only because of the sandbox's 0.05% commissions: no halt (prereg basis is the
    real tariff). The same loss without commissions to add back: halt."""
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    now = hist.index[-1] + pd.Timedelta(hours=1, minutes=1)
    broker.equity = 1_000_000.0 * (1 - 0.0680)                         # -6.8% in the sandbox
    State(start_equity=1_000_000.0, comm_sandbox=20_000.0, comm_real=2_000.0).save(cfg.path("state.json"))
    assert J.run_once(now, deps, cfg)["status"] == "ok"                # real basis: -6.8% + 1.8% = -5.0%
    c2, full2, hist2, broker2, deps2, cfg2 = setup(tmp_path / "b")
    broker2.equity = 1_000_000.0 * (1 - 0.0680)
    State(start_equity=1_000_000.0, comm_sandbox=2_000.0, comm_real=2_000.0).save(cfg2.path("state.json"))
    r = J.run_once(hist2.index[-1] + pd.Timedelta(hours=1, minutes=1), deps2, cfg2)
    assert r["status"] == "halted" and r["check"] == "pnl_floor"


def test_job_accumulates_both_commissions(tmp_path):
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    for b in full.index[full.index >= hist.index[-1]][:9 * 30]:
        r = J.run_once(b + pd.Timedelta(hours=1, minutes=1), deps, cfg)
        if r.get("orders"):
            break
    st = State.load(cfg.path("state.json"))
    lots = sum(abs(o[1]) for o in broker.orders)
    assert st.comm_real == pytest.approx(4.30 * lots) and st.comm_sandbox == pytest.approx(1.0 * len(broker.orders))


def test_replay_reports_morning_orders_separately():
    c, view = synth(days=120)
    strat, _ = frozen()
    day = view.date.iloc[-1]
    bars = view.index[view.date == day]
    tgt, _ = SH.targets(view, strat, 1_000_000)
    dec = pd.DataFrame({"bar": bars.astype(str), "trading_date": str(day.date()), "target": tgt[bars].to_numpy(),
                        "position_before": tgt.shift(1)[bars].fillna(0).astype(int).to_numpy()})
    b0 = bars[0]                                                      # rename the first decision bar to 07:00
    morning_bar = b0.normalize() + pd.Timedelta(hours=7)
    view2 = view.rename(index={b0: morning_bar})
    dec.loc[0, "bar"] = str(morning_bar)
    nxt = float(view2.open.iloc[list(view2.index).index(morning_bar) + 1])
    o = pd.DataFrame([{"bar": str(morning_bar), "contract": "SiZ6", "leg": "target", "order_id": "m1", "lots_executed": 1,
                       "price": nxt + 3, "direction": "buy"},
                      {"bar": str(bars[3]), "contract": "SiZ6", "leg": "target", "order_id": "d1", "lots_executed": 1,
                       "price": float(view2.open.iloc[list(view2.index).index(bars[3]) + 1]) + 1, "direction": "buy"}])
    res = SH.replay(day, view2, dec, o, strat, 1_000_000)
    assert res["morning"] == {"fills": 1, "mean_slippage_ticks": pytest.approx(3.0)}
    assert res["mean_slippage_ticks"] == pytest.approx(2.0)


def test_hh01_decides_on_the_candle_that_just_closed(tmp_path):
    """A run at 15:01 must decide on the 14:00 candle (closed at 15:00): the backtest decides at the close of bar t
    and fills at the open of t+1. If the broker has not closed 14:00 yet, the job waits instead of reusing 13:00."""
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    later = full.index[full.index > hist.index[-1]]
    b14 = later[4]                                                       # some later bar, e.g. 14:00
    now = b14 + pd.Timedelta(hours=1, minutes=1)                         # hh:01 after it closed
    assert J.expected_bar(now) == b14
    full_c = broker.candles_by_uid["uz"]
    broker.candles_by_uid = {"uz": full_c[full_c.begin < b14]}           # broker still lacks the closed candle
    r = J.run_once(now, deps, cfg)
    assert r["status"] == "waiting" and r["expected"] == str(b14) and broker.orders == []
    broker.candles_by_uid = {"uz": full_c}
    r = J.run_once(now, deps, cfg)
    assert r["status"] == "ok" and r["bar"] == str(b14)
    assert J.expected_bar(pd.Timestamp("2026-11-21 12:01")) is None      # Saturday: weekend session, no wait
    assert J.expected_bar(pd.Timestamp("2026-11-24 00:01")) == pd.Timestamp("2026-11-23 23:00")


def test_hour_without_trades_is_no_bar_like_the_history(tmp_path):
    """No trades in the hour that just closed (e.g. the 06:50-07:00 morning slot): the broker has no candle, ISS
    history has no bar either. The job returns no_bar (no decision, no order, no alert); the nightly replay on a
    series without that hour does not count it as not processed or as a missed signal."""
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    later = full.index[full.index > hist.index[-1]]
    full_c = broker.candles_by_uid["uz"]
    for b in later[:9]:                                                  # one normal day first
        assert J.run_once(b + pd.Timedelta(hours=1, minutes=1), deps, cfg)["status"] == "ok"
    gap = later[11]                                                      # a mid-day hour with no trades
    broker.candles_by_uid = {"uz": full_c[full_c.begin != gap]}
    calls = []

    def trades_in(uid, a, b):
        calls.append((uid, a, b))
        return 0
    deps.trades_in = trades_in
    for b in later[9:18]:
        r = J.run_once(b + pd.Timedelta(hours=1, minutes=1), deps, cfg)
        assert r["status"] == ("no_bar" if b == gap else "ok"), (b, r)
    uid, a, b = calls[0]
    assert uid == "uz" and b - a == pd.Timedelta(minutes=58) and str(a.tz) == "UTC"   # [now-59min, hh:00) at hh:01
    dec = pd.read_csv(cfg.path("decisions.csv"))
    assert str(gap) not in set(dec.bar)
    assert not os.path.exists(cfg.path("alerts.csv")) or "late_candle" not in set(pd.read_csv(cfg.path("alerts.csv")).check)
    iss = full[full.index != gap]                                        # ISS: the hour is simply absent
    view = iss[iss.index <= later[17]]
    orders = pd.read_csv(cfg.path("orders.csv")) if os.path.exists(cfg.path("orders.csv")) else pd.DataFrame(
        columns=["bar", "contract", "leg", "order_id", "lots_executed", "price", "direction"])
    strat, _ = frozen()
    res = SH.replay(gap.normalize(), view, dec, orders, strat, cfg.account_rub)
    assert res["ok"] and not res["not_processed"] and not res["missed_signals"], res


def test_missing_candle_with_trades_waits_and_unknown_feed_waits(tmp_path):
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    later = full.index[full.index > hist.index[-1]]
    b = later[2]
    full_c = broker.candles_by_uid["uz"]
    broker.candles_by_uid = {"uz": full_c[full_c.begin < b]}
    now = b + pd.Timedelta(hours=1, minutes=1)
    deps.trades_in = lambda uid, a, z: 57                              # trades happened: broker just late
    assert J.run_once(now, deps, cfg)["status"] == "waiting"
    deps.trades_in = lambda uid, a, z: (_ for _ in ()).throw(RuntimeError("feed down"))
    assert J.run_once(now, deps, cfg)["status"] == "waiting"           # unknown -> old behaviour
    deps.trades_in = None
    assert J.run_once(now, deps, cfg)["status"] == "waiting"


class FlakyBroker(FakeBroker):
    """Executes the order, then the next call fails (lost response / 504 right after the fill)."""
    def __init__(self, *a, fail_after_order=True, fail_before_order=False, **k):
        super().__init__(*a, **k)
        self.fail_after_order, self.fail_before_order, self.sent_ids = fail_after_order, fail_before_order, []

    def market_order(self, account_id, uid, qty, direction, order_id=None):
        self.sent_ids.append(order_id)
        if self.fail_before_order:
            self.fail_before_order = False
            raise RuntimeError("HTTP 504 before execution")
        r = super().market_order(account_id, uid, qty, direction, order_id=order_id)
        if self.fail_after_order:
            self.fail_after_order = False
            raise RuntimeError("HTTP 504 after execution (response lost)")
        return r


@pytest.mark.parametrize("executed", [True, False])
def test_retry_in_the_same_hour_is_idempotent(tmp_path, executed):
    """A scheduled run fails while sending the order; the scheduled retry at hh:04 decides the same bar, resends the
    same order id, the broker executes it at most once, and positions/journals end up as after one clean run."""
    c, full, hist, broker, deps, cfg = setup(tmp_path)
    fb = FlakyBroker(broker.candles_by_uid, fail_after_order=executed, fail_before_order=not executed)
    deps.broker = fb
    later = full.index[full.index > hist.index[-1]]
    for b in later:                                                     # find an hour whose decision sends an order
        now = b + pd.Timedelta(hours=1, minutes=1)
        before = len(fb.sent_ids)
        try:
            r = J.run_once(now, deps, cfg)
        except RuntimeError:
            break
        assert r["status"] == "ok"
        if len(fb.sent_ids) > before:
            pytest.fail("an order went through before the flaky one")
    else:
        pytest.fail("no order in the sample")
    first_id = fb.sent_ids[-1]
    st = State.load(cfg.path("state.json"))
    assert first_id in st.pending and st.last_bar != str(b)               # nothing confirmed, bar not done
    r = J.run_once(now + pd.Timedelta(minutes=3), deps, cfg)             # the retry at hh:04
    assert r["status"] == "ok" and r["bar"] == str(b), r
    assert fb.sent_ids[-1] == first_id                                    # same order id resent
    assert sum(1 for o in fb.orders if o[3] == first_id) == 1             # executed once
    st = State.load(cfg.path("state.json"))
    assert not st.pending and st.positions == fb.futures_positions("acc") and st.last_bar == str(b)
    dec = pd.read_csv(cfg.path("decisions.csv"))
    assert (dec.bar == str(b)).sum() == 1
    assert J.run_once(now + pd.Timedelta(minutes=6), deps, cfg)["status"] == "no_new_bar"


def test_positions_check_accepts_pending_fills_only():
    pend = {"o1": {"contract": "SiZ6", "qty": 5}}
    assert K.positions({}, {"SiZ6": 5}, pend) is None and K.positions({}, {}, pend) is None
    assert K.positions({}, {"SiZ6": 4}, pend) and K.positions({}, {"SiZ6": 5}, None)
