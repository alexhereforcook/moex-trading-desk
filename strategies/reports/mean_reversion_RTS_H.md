# mean_reversion on RTS (hourly)

Version `20f9db7b3d`, parameters `{'window': 20, 'k': 3.0}`, period 2011-12-19 .. 2025-11-12 (instrument min start 2005-09-01; last 12 months locked).

**Verdict: FAIL**

## Protocol

| # | Check | Result | Numbers |
|---|---|---|---|
| 1 | Holdout locked | PASS | data used up to 2025-11-12; holdout locked from 2025-11-13; final run for this version: not yet |
| 2 | Trial log + Deflated Sharpe | **FAIL** | Sharpe -0.11, 200 trials of the idea (all tickers, timeframes, parameters, sizings), trial Sharpe sd 0.44, DSR 0.00 (need >= 0.95) |
| 3 | Walk-forward | **FAIL** | rolling: 3/10 test years positive (30%, need >= 70%), OOS Sharpe -0.12, WFE nan (WARNING < 0.5); parameter stability 56% (need >= 50%), 6 distinct choices; anchored: 40% positive, OOS Sharpe -0.51, WFE nan |
| 4 | Costs (x1 and x2) | **FAIL** | Sharpe gross -0.05, net -0.11, costs x2 -0.16, ATR slippage k=0.01 -0.20 (k=0.03 -0.46); costs 32,531 RUB = 102% of gross P&L; turnover 163 contracts/year |
| 5 | No look-ahead | PASS | 20 random cuts, 0 changed past signals; scale-invariant: True |
| 6 | Parameter robustness | **FAIL** | chosen {'window': 20, 'k': 3.0} (plateau centre, smoothed Sharpe -0.42; AT GRID EDGE in k: the plateau may continue outside the grid); raw max {'window': 20, 'k': 3.0} Sharpe -0.11 ISOLATED PEAK; 0/5 neighbours good (0%); good region around chosen 0 points; 0% of the grid > 0 and > 50% of max; grid -1.01..0.00; 1 points with < 20 trades excluded |
| 7 | Benchmarks | **FAIL** | Sharpe -0.11 vs buy & hold -0.11; random entries (1000 runs) p95 0.38, strategy at p44 |
| 8 | Monte Carlo | **FAIL** | execution noise (1000 runs): 0% profitable, median Sharpe -0.33, p5 annual return -2.0% (need > 0); trade bootstrap (5000): p95 drawdown 40% of capital (limit 30%); synthetic Sharpe real -0.08, 20-day blocks -0.08, iid -0.04 |

## Metrics

Sizing: 12% annual volatility target on a fixed 1,000,000 RUB account (not compounded), whole contracts from the trailing 60-day RUB volatility of one contract, notional capped at 3x the account. Drawdowns are in % of the account.
Margin: approximated as today's ISS margin/value ratio (15.6%); ISS has no margin history.

| | Strategy | Buy & hold |
|---|---|---|
| Annual return | -0.5% | -1.4% |
| Volatility | 4.3% | 13.0% |
| Sharpe | -0.11 | -0.11 |
| Sortino | -0.14 | -0.15 |
| Max drawdown | -14.2% | -55.0% |
| Margin used, avg / max % of account | 9% / 19% | 8% / 19% |
| Longest underwater, years | 10.5 (2012-03-05 .. 2022-08-25) | 6.9 |
| Round trips | 289 | 1 |
| Hit rate | 60% | - |
| Avg holding, bars | 17.4 | - |
| Turnover, contracts/year | 163 | 46 |
| Net P&L, RUB | -64,517 | -200,271 |
| Costs, RUB | 32,531 | 9,159 |
| Sharpe with costs x2 | -0.16 | - |
| Sharpe, ATR slippage k=0.01 / k=0.03 | -0.20 / -0.46 | - |
| Max DD, ATR slippage k=0.01 / k=0.03 | -15.9% / -28.9% | - |

![equity](mean_reversion_RTS_H.png)

Main chart: the walk-forward out-of-sample curve (only test windows, parameters picked on the preceding train window). The in-sample full-period curve is shown for reference only.

## By regime

Regimes with fewer than 30 trades are marked LOW SAMPLE: their Sharpe means little.

| Regime | Days | Trades | Sharpe | Return | Max DD | Note |
|---|---|---|---|---|---|---|
| R1 pre-float | 720 | 61 | -0.56 | -6.6% | -8.2% |  |
| R2 float | 1840 | 130 | 0.17 | +4.6% | -9.7% |  |
| R3 sanctions | 573 | 58 | 0.77 | +7.5% | -5.7% |  |
| R4 no USD | 349 | 40 | -1.66 | -12.0% | -13.4% |  |

## Attribution

Total net P&L -64,517 RUB. Time in market: long 5%, short 5%. Correlation of daily returns with buy & hold: +0.10.

| Side | Trades | P&L, RUB | Share | Hit rate |
|---|---|---|---|---|
| long | 154 | -91,081 | 141% | 56% |
| short | 135 | 26,564 | -41% | 64% |

| Period | Days | P&L, RUB | Share |
|---|---|---|---|
| 2008 crisis | 0 | 0 | -0% |
| 2014 ruble crisis | 79 | -6,017 | 9% |
| 2020 COVID | 43 | -9,052 | 14% |
| 2022 shock | 51 | 42,197 | -65% |
| all crises | 173 | 27,128 | -42% |
| outside crises | 3309 | -91,646 | 142% |

- Sharpe outside crisis windows: **-0.17**; inside: 0.58
- Top 5 trades = -147% of P&L; without them -159,847 RUB, Sharpe -0.28
- Top 10 trades = -235% of P&L; without them -216,498 RUB, Sharpe -0.39
- Longest time without a new equity high: **10.5 years** (2012-03-05 .. 2022-08-25)

Best trades:

| Entry | Direction | Bars | P&L, RUB |
|---|---|---|---|
| 2022-02-24 | long | 14 | 30,828 |
| 2024-06-13 | long | 1 | 20,978 |
| 2024-06-20 | long | 13 | 17,002 |
| 2022-09-30 | short | 3 | 13,365 |
| 2017-12-04 | long | 6 | 12,944 |

## Parameter plateau

![grid](mean_reversion_RTS_H_grid.png)

- Chosen (plateau centre, max of Sharpe averaged over +-1 grid step): `{'window': 20, 'k': 3.0}`, smoothed Sharpe -0.42, raw -0.11 — **at the grid edge** (k): the plateau may continue outside the tested range, and widening the grid now would be fitting to what we have seen
- Raw maximum: `{'window': 20, 'k': 3.0}` Sharpe -0.11 — **isolated peak**
- Share of the grid with Sharpe > 0 and > 50% of the maximum: 0%; connected good region around the chosen point: 0 of 25 points

## Walk-forward (rolling train window)

OOS Sharpe of the stitched test windows -0.12; walk-forward efficiency (mean OOS / mean IS Sharpe) nan — below 0.5, warning; parameter stability 56% of moves within one grid step

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2011-12-19..2014-12-18 | 2014-12-19..2015-12-18 | {'window': 10, 'k': 1.0} | -0.50 | -0.05 | -0.5% |
| 2012-12-19..2015-12-18 | 2015-12-19..2016-12-18 | {'window': 10, 'k': 2.5} | 0.49 | -1.69 | -5.6% |
| 2013-12-19..2016-12-18 | 2016-12-19..2017-12-18 | {'window': 80, 'k': 3.0} | -0.19 | 1.49 | +7.5% |
| 2014-12-19..2017-12-18 | 2017-12-19..2018-12-18 | {'window': 80, 'k': 3.0} | 0.80 | -1.32 | -11.0% |
| 2015-12-19..2018-12-18 | 2018-12-19..2019-12-18 | {'window': 80, 'k': 2.5} | -0.41 | -0.33 | -2.6% |
| 2016-12-19..2019-12-18 | 2019-12-19..2020-12-18 | {'window': 10, 'k': 1.5} | -0.51 | -0.20 | -2.3% |
| 2017-12-19..2020-12-18 | 2020-12-19..2021-12-18 | {'window': 10, 'k': 2.5} | -0.57 | -0.29 | -1.0% |
| 2018-12-19..2021-12-18 | 2021-12-19..2022-12-18 | {'window': 10, 'k': 2.5} | -0.65 | 1.58 | +6.9% |
| 2019-12-19..2022-12-18 | 2022-12-19..2023-12-18 | {'window': 20, 'k': 3.0} | 0.64 | -0.38 | -1.8% |
| 2020-12-19..2023-12-18 | 2023-12-19..2024-12-18 | {'window': 20, 'k': 3.0} | 0.45 | 0.39 | +2.3% |

## Walk-forward (anchored train window)

OOS Sharpe of the stitched test windows -0.51; walk-forward efficiency (mean OOS / mean IS Sharpe) nan — below 0.5, warning

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2011-12-19..2014-12-18 | 2014-12-19..2015-12-18 | {'window': 10, 'k': 1.0} | -0.50 | -0.05 | -0.5% |
| 2011-12-19..2015-12-18 | 2015-12-19..2016-12-18 | {'window': 10, 'k': 1.0} | -0.40 | -1.45 | -14.8% |
| 2011-12-19..2016-12-18 | 2016-12-19..2017-12-18 | {'window': 30, 'k': 1.0} | -0.72 | 0.59 | +6.7% |
| 2011-12-19..2017-12-18 | 2017-12-19..2018-12-18 | {'window': 30, 'k': 1.0} | -0.52 | -1.87 | -24.0% |
| 2011-12-19..2018-12-18 | 2018-12-19..2019-12-18 | {'window': 30, 'k': 1.0} | -0.72 | 0.04 | +0.4% |
| 2011-12-19..2019-12-18 | 2019-12-19..2020-12-18 | {'window': 30, 'k': 1.0} | -0.63 | -1.36 | -18.7% |
| 2011-12-19..2020-12-18 | 2020-12-19..2021-12-18 | {'window': 10, 'k': 2.5} | -0.40 | -0.29 | -1.0% |
| 2011-12-19..2021-12-18 | 2021-12-19..2022-12-18 | {'window': 10, 'k': 2.5} | -0.39 | 1.58 | +6.9% |
| 2011-12-19..2022-12-18 | 2022-12-19..2023-12-18 | {'window': 10, 'k': 2.5} | -0.19 | -1.12 | -6.0% |
| 2011-12-19..2023-12-18 | 2023-12-19..2024-12-18 | {'window': 20, 'k': 3.0} | -0.00 | 0.39 | +2.3% |

## Monte Carlo

**Trade bootstrap** (5000 resamples of 289 trades, with replacement; intra-trade drawdowns are not visible, so drawdowns are a lower bound). Percentiles p5 / p50 / p95:

- Annual return: -2.4% / -0.4% / +1.4%
- Max drawdown: -40.1% / -19.3% / -9.1%
- Longest underwater, years: 3.6 / 10.0 / 14.2
- Probability of a losing whole period: 66.2%

**Execution noise** (1000 runs: each position change delayed by one bar with probability 1/2, costs x U(1,3), slippage max(1 tick, 0.01 x ATR20)): 0% profitable, median Sharpe -0.33 (p5 -0.49), annual return p5 -2.0%, median -1.4%.

**Synthetic markets** (200 paths each; simple close-to-close model, vol-scaled): Sharpe on real data -0.08; block bootstrap (20-day blocks) median -0.08 [p5 -0.47, p95 0.31]; i.i.d. bars median -0.04 [p5 -0.44, p95 0.43].
The edge disappears on i.i.d. bars, as it should for a strategy that lives on serial dependence. It also weakens on 20-day blocks.


Costs: Finam 0.45 RUB/contract, exchange fee estimate (TODO-verify) 2.0 RUB, slippage 1 tick per side (stress: max(1 tick, k x ATR20)); rolls pay both legs.
