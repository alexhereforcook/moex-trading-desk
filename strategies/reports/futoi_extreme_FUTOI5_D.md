# I-004 FUTOI retail positioning extremes (contrarian), pooled: NO RESULT

Preregistration: `preregistration/futoi_extreme_pooled.md` (committed before this run; criteria unchanged). Strategy `futoi_extreme` version `9c74e0271b`, data sha256 `1c6eab64c3196662`.
Window 2021-01-19..2025-11-12 (4.8 years), pre-holdout only (holdout from 2025-11-13 not loaded; FUTOI cut before it as well). Signal starts per instrument: Si 2021-01-19, RTS 2021-01-19, BR 2021-01-19, GOLD 2021-01-19, CNY 2023-05-04.

Spec: x = FIZ net / total OI (end of day, weekday FUTOI dates); z over the trailing 252 FUTOI dates; for a signal on date t only FUTOI up to t - 14 calendar days (free ISS delay); entry on a fresh crossing of |z| = 2 while flat, position against the individuals for 20 trading days. Daily bars, next-open execution, costs included. Sizing: shared book, equal risk per instrument, ex-ante covariance scaled to 12% vol, whole contracts, account 1,000,000 RUB.

## Verdict against the preregistered criteria

| Criterion | Value | |
|---|---|---|
| pooled Sharpe after costs >= 0.91 | 0.65 | **FAIL** |
| Sharpe at costs x2 >= 0.50 | 0.63 | PASS |
| Sharpe with ATR stress slippage (base) >= 0.50 | 0.63 | PASS |
| entries >= 40 | 55 | PASS |
| independent time clusters >= 20 | 20 | PASS |
| cluster-level t-stat of vol-normalised episode returns >= 2.0 | 0.93 | **FAIL** |
| Deflated Sharpe (positioning family) >= 0.95 | 0.64 | **FAIL** |
| instruments with a positive leg >= 4 of 5 | 4 | PASS |
| regimes with a positive Sharpe >= 2 of 3 | 3 | PASS |
| Sharpe without the 2022-02-21..03-31 stress window > 0.0 | 0.51 | PASS |
| calendar years positive >= 70% | 0.80 | PASS |
| neighbouring holds [15, 25] positive | [0.73, 0.86] | PASS |
| look-ahead check | True | PASS |
| beats random entries p95 | 90.80 | **FAIL** |
| execution noise p5 annual return > 0 | 0.06 | PASS |
| trade bootstrap p95 drawdown <= 30% | -0.32 | **FAIL** |

Any failed criterion = **no result**: I-004 is rejected, with no re-tuning on this data (a weak plus was declared a non-result in advance).

## Main run

| | Sharpe | annual return | vol | max DD | trades | costs RUB |
|---|---|---|---|---|---|---|
| costs (base) | 0.65 | +7.8% | 12.0% | -15.0% | 55 | 9,016 |
| costs x2 | 0.63 | +7.6% | 12.0% | -15.1% | 55 | 18,032 |
| ATR stress slippage 1% | 0.63 | +7.5% | 12.0% | -15.2% | 55 | 20,727 |
| ATR stress slippage 3% | 0.56 | +6.8% | 12.0% | -15.6% | 55 | 57,532 |
| no costs | 0.66 | +8.0% | 12.0% | -14.9% | 55 | 0 |

In the market (any instrument): 56% of days. Sortino 1.03, hit rate 58.2%, longest underwater 1.1 years (2022-03-09..2023-04-03). Margin used: average 10.9%, peak 22.0%.

Deflated Sharpe **0.64** over 10 trials of the positioning family (this run: main, 5 instrument legs, 4 other holding periods); probabilistic Sharpe vs 0 without deflation 0.93.

![equity](futoi_extreme_FUTOI5_D.png)

## Per instrument (legs of the pooled run)

| | from | entries (long) | Sharpe | P&L RUB | share of P&L | costs RUB | avg contracts |
|---|---|---|---|---|---|---|---|
| Si | 2021-01-19 | 11 (8) | -0.14 | -39,231 | -10.4% | 774 | 8.0 |
| RTS | 2021-01-19 | 10 (1) | 0.67 | 182,366 | +48.4% | 1,239 | 2.1 |
| BR | 2021-01-19 | 13 (10) | 0.72 | 161,705 | +42.9% | 3,318 | 5.3 |
| GOLD | 2021-01-19 | 13 (9) | 0.09 | 26,448 | +7.0% | 1,730 | 4.6 |
| CNY | 2023-05-04 | 8 (4) | 0.42 | 45,278 | +12.0% | 1,954 | 37.1 |

Each leg has 8-13 entries: a per-instrument Sharpe is noise-dominated (standard error ~0.45-0.65). Picking the good instruments afterwards would be selection on seen data; the legs are logged as trials.

## Episodes and statistical power

- Entries: **55** (58% long, i.e. individuals net short at the extreme); time clusters (union of overlapping holding windows across instruments): **20**. Instruments are correlated (Si-CNY, RTS with everything in 2022), so the effective number of independent episodes is between the two.
- Vol-normalised episode return (gross, open to open, in units of the 20-day sd): mean +0.23, t +1.26 over entries, **t +0.93 over clusters**; hit rate 53%, mean raw return +1.97% per episode.
- **Minimum detectable effect** (one-sided 5%, 80% power): 0.34 sd per episode with 55 independent episodes, 0.56 sd with 20. For a 20-day hold of a contract with 1.5% daily vol (20-day sd ~6.7%) that is an average move of 2.2%..3.7% against the individuals per episode. In annual Sharpe of the pooled strategy: **1.13** over 4.8 years (Sharpe that gives t = 2: 0.91). Any true edge below a Sharpe of ~1 is invisible on this sample: a negative result does not prove there is no effect, only that there is no large one.
- Published evidence on retail-sentiment signals (COT small speculators etc.) points to small, unstable effects, well below this threshold.

## What drives the number

- **Long bias**: 58% of entries are long (individuals are net short at most extremes), in a window where the same book held long gives Sharpe 0.58. The strategy (0.65) is only slightly better than simply being long. By direction the mean vol-normalised episode return is +0.13 sd for longs and +0.36 sd for shorts; the short side rests largely on the one episode below.
- **One episode**: the best entry is RTS short from 2022-02-07 (+46.7%, +4.1 sd), straight through the 2022-02-24 crash. Without it the mean episode is +0.16 sd, t +0.92 over entries, +0.85 over clusters.
- Instrument legs disagree across holding periods (below): Si is negative at 20 days and positive at 30, RTS the opposite at 10-15 days. That is what noise looks like with 8-13 entries per instrument.

## Holding periods (diagnostic only, preregistered: 20)

| hold | Sharpe | Sharpe x2 | annual | entries | Si | RTS | BR | GOLD | CNY |
|---|---|---|---|---|---|---|---|---|---|
| 10 | 0.52 | 0.50 | +5.6% | 72 | 0.27 | -0.00 | 0.54 | 0.02 | 0.60 |
| 15 | 0.73 | 0.71 | +8.1% | 62 | 0.31 | -0.16 | 1.06 | -0.14 | 0.90 |
| 20 (main) | 0.65 | 0.63 | +7.8% | 55 | -0.14 | 0.67 | 0.72 | 0.09 | 0.42 |
| 25 | 0.86 | 0.84 | +10.4% | 48 | 0.03 | 0.72 | 0.82 | 0.19 | 0.92 |
| 30 | 0.86 | 0.84 | +11.8% | 46 | 0.54 | 0.66 | 0.26 | 0.11 | 1.26 |

Not used to change the specification: switching to the best hold now would be fitting on seen data.

## Regimes and years

| regime | days | trades | Sharpe | return | |
|---|---|---|---|---|---|
| R2 float | 285 | 12 | 0.99 | +14.7% | LOW SAMPLE |
| R3 sanctions | 588 | 24 | 0.73 | +21.8% | LOW SAMPLE |
| R4 no USD | 349 | 19 | 0.11 | +0.8% | LOW SAMPLE |

Regimes with < 30 trades are LOW SAMPLE (all of them here). Sharpe without the stress window 2022-02-21..2022-03-31: 0.51.

| year | Sharpe | return | entries |
|---|---|---|---|
| 2021 | 0.05 | +0.4% | 8 |
| 2022 | 1.21 | +19.0% | 9 |
| 2023 | 0.07 | +0.8% | 16 |
| 2024 | 1.65 | +21.5% | 7 |
| 2025 | -0.45 | -4.0% | 15 |

## Benchmarks and Monte Carlo

- Buy & hold (long all five from their signal start, same book): Sharpe 0.58, return +8.4%, max DD -23.6%.
- Random entries (1000 runs, same number of entries per instrument, same 20-day hold, random direction): median Sharpe -0.00, p95 0.78; the strategy is at percentile 91.
- Execution noise (1000 runs: 1-day delays with p = 1/2, costs x U(1,3), ATR slippage): profitable 100%, median Sharpe 0.62, annual return p5 +5.7%, p50 +7.5%.
- Trade bootstrap (5000): max drawdown p50 -15.7%, p95 -32.4%; probability of a loss over the period 8%.
- 20-day block bootstrap of daily returns: max drawdown p50 -20.9%, p95 -39.9%.
- Look-ahead check (20 cuts; prices after the cut and FUTOI after cut - 14 days corrupted): PASS.
- Synthetic price markets (block / i.i.d.): not applicable, the signal does not come from prices.
- The trade bootstrap strings round trips one after another, while up to five overlap in time here; it is the protocol's measure and is kept as preregistered (the block bootstrap of daily returns is shown alongside).

## Deviation from the preregistration text

- The preregistration said 23 time clusters (computed before the run with holding windows from the signal date to 19 trading days later). The evaluation code, committed with the preregistration, merges windows from the execution day to the exit day (one day later and one day longer), which joins three more pairs: 20 clusters. The criterion (>= 20) still holds, at the limit. Criteria and code were not changed.

## Caveats

- **History was re-published on 2025-06-21**: every FUTOI row before mid-2025 carries that publication time, so it cannot be proven that these numbers are the ones a free user saw in real time (14 days later). Revisions are possible (no evidence of them). The whole test window is affected; only the holdout and the reserve are published point-in-time.
- ~4.8 years, almost all inside the 2022 break and the 2024 Si break; CNY has only 2.5 years.
- FIZ/YUR is the exchange's classification of accounts; market makers and brokers' own books are inside YUR.
- Exchange fees are estimates (TODO-verify); with 20-day holds costs are small, so this matters less than for the hourly trend strategy.
