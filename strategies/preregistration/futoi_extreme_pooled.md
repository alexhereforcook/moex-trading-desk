# Preregistration: I-004 FUTOI retail positioning extremes (contrarian), pooled over 5 futures

Written and committed **before** the first backtest of this idea (2026-11-15). The specification and criteria
below are final: they are not changed after the run, whatever the result. The run is done once:

    python3 -m strategies.backtest futoi

The command refuses to compute anything with returns if the strategy code (version hash), the parameters or
the data (hash of the pre-holdout futures prices and FUTOI values) differ from the values pinned here.

This is the protocol run on **pre-holdout data** (2020-01-03..2025-11-12). The holdout (2025-11-13..2026-11-15)
is not loaded, FUTOI included; a holdout run would need its own preregistration and is only considered if every
criterion below holds.

## Frozen version

```json
{
  "strategy": "futoi_extreme",
  "key": "FUTOI5",
  "tf": "D",
  "tickers": ["Si", "RTS", "BR", "GOLD", "CNY"],
  "version": "9c74e0271b",
  "params": {"window": 252, "z": 2.0, "hold": 20, "lag_days": 14},
  "sizing": "eq_risk_exante_cov",
  "data_sha256": "1c6eab64c3196662",
  "window": {"futures_from": "2020-01-03", "before": "2025-11-13"},
  "diagnostic_holds": [10, 15, 25, 30],
  "criteria": {
    "min_sharpe": 0.91,
    "min_sharpe_x2": 0.5,
    "min_sharpe_stress": 0.5,
    "min_entries": 40,
    "min_clusters": 20,
    "min_cluster_t": 2.0,
    "min_dsr": 0.95,
    "min_positive_legs": 4,
    "min_positive_regimes": 2,
    "min_sharpe_ex_stress": 0.0,
    "min_positive_years": 0.7,
    "neighbour_holds": [15, 25],
    "random_pct": 95,
    "noise_p5": 0.0,
    "max_dd_p95": 0.30
  }
}
```

## Specification (one main specification)

- Code: `strategies/positioning/futoi_extreme.py`, class `FutoiExtreme`, version `9c74e0271b` (class + module
  source). Evaluation: `strategies/positioning/evaluate.py` as of the commit that adds this file.
- **Input**: x = FIZ net position / total open interest (FIZ_pos / (FIZ_pos_long + YUR_pos_long)), end-of-day
  FUTOI snapshot (`data/history/futoi/<T>/daily.csv`), weekday FUTOI dates only.
- **z-score**: (x - mean) / std over the trailing **252 FUTOI dates (1 year)**, full window required. First
  signals 2021-01-19 (CNY 2023-05-04).
- **Availability**: the signal on trading date t uses the z of the last FUTOI date **<= t - 14 calendar days**
  (free ISS delay). Checked by a test and by the look-ahead check (FUTOI after cut - 14 days corrupted).
- **Entry**: on a fresh crossing of **|z| = 2** while flat (|z| >= 2 today, < 2 the previous trading date):
  position **against the individuals** (-sign z). Crossings while a position is open are ignored.
- **Hold**: **20 trading days** (4 weeks), then flat. Holds of 10/15/25/30 days are diagnostics only: every one is
  run and logged as a trial, none can replace 20.
- **Execution**: daily bars, decision after the close of t, executed at the next open; costs as in
  `strategies/backtest/config.py` (broker + estimated exchange fee + 1 tick).
- **Sizing**: the shared book of `strategies/backtest/portfolio.py`: equal risk per instrument (1 / trailing 60-day
  RUB vol of a contract), the open positions scaled together to 12% annual vol with the ex-ante covariance
  (trailing 60-day correlations), notional cap 3x, whole contracts, fixed 1,000,000 RUB account. No other sizing
  is tried.
- **Main test**: the pooled portfolio of all five instruments with identical parameters. The per-instrument legs
  are reported (and logged as trials), never used to select instruments.

## What was known before the run

- Signal-only statistics computed from FUTOI alone, no prices or returns: 55 entries (Si 11, RTS 10, BR 13,
  GOLD 13, CNY 8), 23 time clusters when overlapping holding windows across instruments are merged, 4.81 years
  from the first signal. Holds 10/15/25/30 give 72/62/48/46 entries.
- Descriptive FUTOI statistics in `docs/futoi.md` (FIZ share of OI, ranges). No return conditional on any FUTOI
  variable has been computed in this repo before this run.
- The futures price history itself has been used before (trend strategies, I-001..I-003).

## Statistical power (stated in advance)

With N independent episodes the minimum detectable effect at one-sided 5% and 80% power is 2.49 / sqrt(N)
standard deviations of the 20-day return per episode: 0.34 sd with 55 episodes, 0.52 sd with 23 clusters (the
truth is in between: Si and CNY co-move, everything co-moved in 2022). In annual Sharpe of the pooled strategy the threshold
is ~2.49 / sqrt(4.81 years) = 1.13; a Sharpe of 0.91 corresponds to t = 2. **Effects below a Sharpe of ~1 cannot be
told apart from noise on this sample.** Published evidence on retail-sentiment signals suggests effects smaller
than that, so the prior probability of passing is low.

## Success criteria (all must hold; a weak plus counts as no result)

1. **Pooled Sharpe after costs >= 0.91** (t >= 2 over 4.8 years); **>= 0.5 at costs x2** and **>= 0.5 with ATR
   stress slippage** (base, 1% of ATR).
2. **Independent episodes**: >= 40 entries and >= 20 time clusters (power gate; known in advance to hold: 55 / 23),
   and the **cluster-level t-stat of vol-normalised episode returns >= 2.0** (each cluster averaged first, so
   co-moving instruments are not counted twice).
3. **Deflated Sharpe >= 0.95** over the whole positioning family after this run is logged (main, 5 legs,
   4 other holds = 10 trials, plus any later positioning trials at the time of reading).
4. **Consistency**: positive leg Sharpe on >= 4 of 5 instruments; positive Sharpe in >= 2 of the 3 regime segments
   present (R2 part 2021-01..2022-02, R3, R4); Sharpe > 0 without the 2022-02-21..03-31 stress window; >= 70% of
   calendar years positive (2021..2025, 2025 partial).
5. **Robustness and protocol**: neighbouring holds 15 and 25 days both positive; look-ahead check passes; Sharpe
   above the 95th percentile of 1000 random-entry runs (same entries per instrument, same hold, random
   direction); execution-noise 5th-percentile annual return > 0; trade-bootstrap 95th-percentile drawdown <= 30%.

**Any criterion failing = no result**: I-004 is rejected, the idea is not re-tuned on this data (other thresholds,
windows, holds or instrument subsets would be new trials of the positioning family on the same, already seen
sample, and could only be validated on the reserve after 2026-11-15). All criteria holding = candidate for a
separate holdout preregistration, then paper trading.

## Caveats written in advance

- **FUTOI history before mid-2025 was re-published on 2025-06-21** (every such row carries that `systime`): it
  cannot be verified that the numbers equal what a free user saw in real time. The whole test window is affected.
- ~4.8 years, mostly inside the 2022 break and the 2024 Si break; CNY has 2.5 years of signals.
- A failure does not prove there is no effect; it proves there is no effect large enough to see here.

## Result

Single run on 2026-11-15 (`python3 -m strategies.backtest futoi`, result `futoi_extreme_pooled.result.json`,
report `strategies/reports/futoi_extreme_FUTOI5_D.md`), pins matched, criteria above unchanged.
**Verdict: NO RESULT, I-004 rejected.**

| Criterion | Threshold | Value | |
|---|---|---|---|
| Pooled Sharpe after costs | >= 0.91 | 0.65 | FAIL |
| Sharpe costs x2 / ATR stress | >= 0.5 | 0.63 / 0.63 | PASS |
| Entries / time clusters | >= 40 / >= 20 | 55 / 20 | PASS |
| Cluster-level t of episode returns | >= 2.0 | 0.93 | FAIL |
| Deflated Sharpe (10 positioning trials) | >= 0.95 | 0.64 | FAIL |
| Positive legs | >= 4 of 5 | 4 (Si -0.14) | PASS |
| Positive regimes / ex-stress Sharpe / years | 2 of 3 / > 0 / 70% | 3 / 0.51 / 80% | PASS |
| Holds 15 and 25 positive | both > 0 | 0.73, 0.86 | PASS |
| Look-ahead check | pass | pass | PASS |
| Random-entry percentile | >= 95 | 91 | FAIL |
| Execution noise p5 annual return | > 0 | +5.7% | PASS |
| Trade bootstrap p95 drawdown | <= 30% | 32.4% | FAIL |

Note: the "23 time clusters" above were counted before the run with windows from the signal date; the committed
evaluation code merges execution-to-exit windows and finds 20 (the criterion holds at the limit). Nothing else
differed.
