# Preregistration: Donchian breakout on Si, hourly, v1.1 (live candle set)

Written and committed **before** the run (2026-11-15). Owner's decision: live trading never sees weekend sessions,
so the strategy is re-checked on the holdout **once**, as a diagnostic, with exactly that candle set. The
criteria and the decision rule below are final and are not changed after the run, whatever the result.

    python3 -m strategies.backtest final donchian Si --tf H --prereg strategies/preregistration/donchian_Si_H_v1.1.md

The command refuses to read the holdout if the strategy version (code + candle rule), the parameters chosen by
the plateau rule or the hourly data file differ from the values pinned here.

## What changes from v1.0 (`donchian_si_h.md`)

**Only the definition of the candles**: `strategies/data/sessions.keep_mask` (trading date Monday..Friday, no
Saturday/Sunday daytime candles), applied in `load_bars`. In v1.0 the series also contained the weekend-session
candles that the exchange counts inside Monday's trading date (regular since 2026-07-18: 257 hourly candles in the
holdout window). Everything else is frozen: Donchian 40/20 (same class source), 12% vol target on a fixed
1,000,000 RUB account, whole contracts, 3x notional cap, costs, stress slippage, data file, holdout window.

The candle rule is part of the version: version `47a5ef7d25` = hash of the Donchian source + the source of
`trading_date` and `keep_mask` (`sessions.candle_rule_tag`); v1.0 is `87e11f4a28`. The pre-holdout series is
unchanged by the rule (0 of 49,594 candles removed), so the plateau rule must again select entry 40 / exit 20; if
it selects anything else the command refuses.

## Frozen version

```json
{
  "strategy": "donchian",
  "ticker": "Si",
  "tf": "H",
  "version": "47a5ef7d25",
  "candles": "keep_mask",
  "params": {"entry": 40, "exit": 20, "sizing": "vol"},
  "data_sha256": "e2f21cef97f6aae4",
  "holdout_start": "2025-11-13",
  "holdout_end": "2026-11-13",
  "criteria": {"min_sharpe_stress": 0.3, "max_drawdown": -0.243, "min_trades": 41}
}
```

## Success criteria (identical to v1.0; all three must hold)

1. Sharpe after costs with stress slippage (max(1 tick, 1% x ATR20)) **> 0.3** on the holdout year.
2. Max drawdown with stress slippage **not worse than -24.3%** of the account.
3. **At least 41 round trips** in the holdout year.

## Decision rule (fixed in advance)

- **v1.1 passes the v1.0 criteria** -> status stays **provisional**; paper trading goes ahead as a test of the
  strategy (and of the infrastructure).
- **v1.1 fails any criterion** -> status **"holdout failed (v1.1)"**; paper trading goes ahead only as a test of
  the infrastructure (feed, orders, rolls, shadow replay), **not** as confirmation of the strategy.
- In both cases: parameters are not touched, there is no further holdout run of this idea on this window, and
  the v1.0 numbers stay in `strategies/holdout_log.csv` and `donchian_si_h.result.json` next to the v1.1 ones.

## What is known before the run

- v1.0 holdout result (2026-11-14): Sharpe 1.68 (1.55 with stress slippage), max DD -6.4% (-6.6%), 59 round
  trips, PASS. The holdout window of the trend family on Si is spent; this run is a diagnostic of the candle
  definition, not a fresh out-of-sample test.
- The holdout window contains 257 weekend-session candles (counted from timestamps only, no prices).
- Not known: which v1.0 trades opened or closed on weekend candles, and any v1.1 number. That breakdown is
  computed only after this run.

## Result

Single run on 2026-11-15 (`strategies/holdout_log.csv`, `donchian_Si_H_v1.1.result.json`), pins matched (plateau
again selected 40/20), criteria unchanged. **Verdict: PASS -> status stays provisional; paper trading goes ahead
as a test of the strategy.**

| | v1.0 (all candles) | v1.1 (keep_mask) | criterion | v1.1 |
|---|---|---|---|---|
| Sharpe after costs | 1.68 | **1.73** | | |
| Sharpe, stress slippage | 1.55 | **1.60** | > 0.3 | PASS |
| Annual return | +17.6% | **+18.3%** | | |
| Max drawdown | -6.4% | **-5.7%** | | |
| Max drawdown, stress slippage | -6.6% | **-5.9%** | >= -24.3% | PASS |
| Round trips | 59 | **55** | >= 41 | PASS |
| Hit rate | 47% | 45% | | |

v1.0 numbers stay as logged (2026-11-14); `load_bars(final=True, candles="all")` reproduces them exactly (Sharpe
1.6833, 59 trades), which was checked after this run.

**v1.0 trades and weekend candles** (computed after the v1.1 run): of 59 holdout round trips, **0 opened** on a
weekend-session candle and **0 closed** on one; 1 entry was decided at the close of a weekend candle (executed
at Monday's first candle); **12 trades held a position through weekend candles** (P&L marked on them). 53 of the
59 v1.0 entries are also v1.1 entries; the rest differ because weekend highs/lows moved the 40/20 channels.

Caveat unchanged: one year has a Sharpe standard error of ~1; the holdout window of the trend family on Si was
already seen, so this is a consistency check of the candle definition, not new out-of-sample evidence.
