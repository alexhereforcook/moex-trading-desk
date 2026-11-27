# Preregistration: paper trading of Donchian Si H v1.1 (T-Invest sandbox, 3 months)

Written and committed **before** paper trading starts (2026-11-15). The criteria, thresholds and the decision
rule are final: they are not changed during or after the period.

**What this is**: about 12 round trips in 3 months (backtest: mean 12.3 per 63 trading days, quarterly p5..p95
8..16; the 2025-11..2026-11 holdout year had 55-59). That is a **test of execution and operations, not evidence
of an edge**: a 3-month Sharpe has a standard error of about 2, and a strategy with no edge at all passes the P&L
criterion most of the time. The edge evidence is the backtest protocol and the holdout (provisional, DSR 0.81).

## Frozen setup

```json
{
  "strategy": "donchian",
  "ticker": "Si",
  "tf": "H",
  "version": "47a5ef7d25",
  "candles": "keep_mask",
  "params": {"entry": 40, "exit": 20, "sizing": "vol"},
  "account_rub": 1000000,
  "target_vol": 0.12,
  "roll": {"rule": "n_live weekdays before the ISS last trading day", "n_live": 3},
  "venue": "T-Invest sandbox (sandbox-invest-public-api.tbank.ru)",
  "duration_trading_days": 63,
  "criteria": {
    "signal_match": 1.0,
    "max_mean_slippage_ticks": 2.0,
    "model_slippage_ticks": 1.0,
    "missed_signals": 0,
    "duplicate_orders": 0,
    "position_mismatches": 0,
    "pnl_floor": -0.0670
  },
  "reporting_only": {"morning_orders": "orders decided on the 06:00 and 07:00 candles: count and mean slippage, a separate line in every report; not a criterion"},
  "pnl_basis": "real tariff: sandbox equity + sandbox commissions - real_tariff_per_contract x contracts traded",
  "real_tariff_per_contract": 4.30,
  "pnl_reference": {"source": "python3 -m strategies.backtest.paper_bands 4.30", "window_days": 63,
                    "costs": "4.30 RUB per contract and side + 1 tick slippage",
                    "block_bootstrap_days": 20, "paths": 10000, "data": "2011-12-19..2025-11-12 (pre-holdout)",
                    "p1": -0.0801, "p5": -0.0487, "p10": -0.0325, "p50": 0.0305, "p95": 0.1468,
                    "prob_loss": 0.277,
                    "floor_statistic": "p5 of the minimum cumulative P&L inside the 63-day window",
                    "running_min_p1": -0.0943, "running_min_p5": -0.0670, "running_min_p10": -0.0531,
                    "running_min_p50": -0.0167, "running_min_rolling_windows_p5": -0.0608,
                    "prob_false_stop": 0.05, "prob_end_below_floor": 0.019,
                    "superseded": [{"floor": -0.0472, "statistic": "terminal p5, model costs 1.45 RUB", "prob_false_stop": 0.124},
                                   {"floor": -0.0657, "statistic": "running-min p5, model costs 1.45 RUB, sandbox commissions",
                                    "prob_false_stop": 0.05}]}
}
```

- Strategy: v1.1 exactly as in `donchian_Si_H_v1.1.md` (same code and parameters as the backtest; live candle set
  `strategies/data/sessions.keep_mask`; roll `strategies/live/rules.py`, last trading day from ISS). Any code or
  parameter change during the period ends this paper test (new version, new preregistration).
- Sizing: 12% vol target on the 1,000,000 RUB sandbox account, whole contracts, 3x notional cap (as backtested).
- Start: the first trading day on which the live job places orders, recorded in `strategies/paper/START` (date
  and commit); end: 63 trading days later. Weekend sessions are not traded.

## Measurement (defined in advance)

- **Signals**: for every completed hourly bar, the live target (contracts) is compared with the evening shadow
  replay (`strategies/live/shadow.py`: ISS hourly candles, live roll rule, live candle set, same engine and
  sizing). Unit: target contracts per bar.
- **Slippage**: per fill, adverse ticks = direction x (fill price - reference) / tick, where reference = open of
  the hourly candle in which the order was sent (the backtest fill price), from the broker candle (cross-checked
  with ISS). Rolls and resizes count as fills. Mean over all fills of the period.
- **Operations**: missed signal = a target change in the shadow replay without a matching order in the same bar;
  duplicate = more than one order for one (bar, target) (orderId is idempotent per bar and target); position
  mismatch = broker position != our state at any hourly reconciliation.
- **P&L** (for criterion 4): cumulative mark-to-market P&L since the start, as a fraction of the 1,000,000 RUB
  account, **with the real broker tariff**: sandbox equity change + the sandbox's commissions - 4.30 RUB x contracts
  traded (Finam 0.45 + MOEX taker fee 3.85 per contract and side; we trade at market, i.e. as taker). The live
  job's kill switch checks exactly this number every run; the P&L with the sandbox's own commissions (0.05% of
  notional) is reported alongside (`python3 -m strategies.live report`).

- **Morning orders (reporting only, added before the start on 2026-11-23)**: orders whose decision bar is the
  06:00 or 07:00 candle (the early morning session, back since 2026-07-14; the 06:00 candle trades a median 20
  contracts) are counted and their mean slippage is reported on a separate line next to the overall mean. They stay
  inside criterion 2 with the same threshold; nothing is excluded or judged separately. In the v1.1 holdout 6 of 99
  signal changes were decided on these candles. If they turn out much worse than the average, that is a candidate
  for a v1.2 early-candle filter (`strategies/IDEAS.md` I-008), to be tested only on the reserve after 2026-11-15.

## Criteria (all must hold)

1. **Signals: 100% match** between live and the shadow replay. Any mismatch -> stop trading and review.
2. **Slippage: mean actual slippage not worse than 2x the model**, i.e. **<= 2 ticks per contract per side**
   (model: 1 tick). The stress model (max(1 tick, 1% x ATR20)) is reported alongside.
3. **Operations: 0 missed signals, 0 duplicate orders, 0 position mismatches** with the broker.
4. **P&L (real tariff): cumulative P&L never below -6.70% of the account** at any check. The floor is the 5th
   percentile of the **minimum** cumulative P&L inside a 63-trading-day window, from a 20-day block bootstrap of the
   pre-holdout backtest's daily returns computed with the same costs (4.30 RUB per contract and side + 1 tick;
   10,000 paths; `pnl_reference`, `python3 -m strategies.backtest.paper_bands 4.30`).
   Because the check is daily, the statistic has to be the running minimum, not the end-of-window P&L: a strategy
   behaving exactly like its backtest then breaches the floor at some point in 3 months **5% of the time by
   construction** (false stop). A breach -> stop trading and review; the criterion is failed, no "let's wait".
   Cross-check on the historical 63-day windows themselves: p5 of the running minimum -6.08%.
   *Change made before the start (2026-11-15, owner's decision, no paper data exists yet):* the first version of
   this file used the 5th percentile of end-of-window P&L (-4.72%), which a daily check breaches ~12% of the time
   for a healthy strategy; replaced so that the false-stop rate is 5%.
   *Second change before the start (2026-11-16, owner's decision, no paper data exists yet):* the sandbox charged
   41.65 RUB per Si contract and side (0.05% of notional) in the test order, ~29x the 1.45 RUB of the backtest model
   the floor was calibrated on; judged on sandbox commissions the criterion would fail far more often than 5% for a
   reason unrelated to the strategy. The criterion is now judged on P&L with the real tariff we would pay (Finam,
   4.30 RUB per side), and the floor is recomputed on a backtest with those costs: -6.70% (was -6.57%). The MOEX fee of
   3.85 RUB is not yet verified against the official tariff page; if it differs, that is reported, not re-fitted.

## Decision rule

- **All four criteria hold** at the end of the 63 trading days -> real money at the minimum size: **1 contract**
  (not the vol-target size; P&L then compared per contract), same code, same logs and kill switches, with slippage
  measured again on real fills.
- **Any criterion fails** -> stop and review the cause (bug, data, execution, market). **No parameter fitting**:
  40/20, sizing and rules stay frozen; a fix of code or infrastructure restarts the 3-month paper test under a new
  preregistration.

## Caveats written in advance

- **Sandbox fills are optimistic**: orders are matched by T-Bank's emulator against market prices, not in the
  exchange order book; there is no queue, no market impact and likely no partial fills, and commissions are the
  emulator's, not our broker tariff (Finam 0.45 RUB + exchange fee estimate). Passing criterion 2 in the sandbox
  is necessary, not sufficient: real slippage is measured only with real orders (the 1-contract phase).
- ~12 round trips: P&L over 3 months says almost nothing about the edge (see above); the period tests signal
  fidelity, execution mechanics and operations.
- Si regime since 2024-06-12 (CBR OTC fixing) has ~1.4 years of pre-holdout history; weekend sessions are not traded.
- Exchange holidays are not counted in the live roll (backlog): around a holiday the roll is 1-2 days later than a
  trading-day count. The shadow replay uses the same rule, so this cannot cause a signal mismatch.

## Result

(filled in after the period)
