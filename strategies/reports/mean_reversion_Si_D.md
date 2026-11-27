# mean_reversion on Si (daily)

Version `20f9db7b3d`, parameters `{'window': 20, 'k': 3.0}`, period 2006-09-01 .. 2025-11-12 (instrument min start 2006-09-01; last 12 months locked).

**Verdict: FAIL**

## Protocol

| # | Check | Result | Numbers |
|---|---|---|---|
| 1 | Holdout locked | PASS | data used up to 2025-11-12; holdout locked from 2025-11-13; final run for this version: not yet |
| 2 | Trial log + Deflated Sharpe | **FAIL** | Sharpe -0.17, 200 trials of the idea (all tickers, timeframes, parameters, sizings), trial Sharpe sd 0.44, DSR 0.00 (need >= 0.95) |
| 3 | Walk-forward | **FAIL** | rolling: 7/16 test years positive (44%, need >= 70%), OOS Sharpe -0.36, WFE nan (WARNING < 0.5); parameter stability 73% (need >= 50%), 5 distinct choices; anchored: 31% positive, OOS Sharpe -0.20, WFE nan |
| 4 | Costs (x1 and x2) | **FAIL** | Sharpe gross -0.16, net -0.17, costs x2 -0.17, ATR slippage k=0.01 -0.18 (k=0.03 -0.19); costs 6,091 RUB = 3% of gross P&L; turnover 130 contracts/year |
| 5 | No look-ahead | PASS | 20 random cuts, 0 changed past signals; scale-invariant: True |
| 6 | Parameter robustness | **FAIL** | chosen {'window': 20, 'k': 3.0} (plateau centre, smoothed Sharpe -0.45; AT GRID EDGE in k: the plateau may continue outside the grid); raw max {'window': 20, 'k': 3.0} Sharpe -0.17 ISOLATED PEAK; 0/5 neighbours good (0%); good region around chosen 0 points; 0% of the grid > 0 and > 50% of max; grid -1.14..0.00; 3 points with < 20 trades excluded |
| 7 | Benchmarks | **FAIL** | Sharpe -0.17 vs buy & hold 0.24; random entries (1000 runs) p95 0.44, strategy at p29 |
| 8 | Monte Carlo | **FAIL** | execution noise (1000 runs): 0% profitable, median Sharpe -0.22, p5 annual return -2.1% (need > 0); trade bootstrap (5000): p95 drawdown 85% of capital (limit 30%); synthetic Sharpe real -0.16, 20-day blocks -0.33, iid 0.02 |

## Metrics

Sizing: 12% annual volatility target on a fixed 1,000,000 RUB account (not compounded), whole contracts from the trailing 60-day RUB volatility of one contract, notional capped at 3x the account. Drawdowns are in % of the account.
Margin: approximated as today's ISS margin/value ratio (15.7%); ISS has no margin history.

| | Strategy | Buy & hold |
|---|---|---|
| Annual return | -1.1% | +3.4% |
| Volatility | 6.6% | 14.0% |
| Sharpe | -0.17 | 0.24 |
| Sortino | -0.22 | 0.38 |
| Max drawdown | -41.9% | -43.6% |
| Margin used, avg / max % of account | 20% / 47% | 19% / 48% |
| Longest underwater, years | 12.7 (2013-02-25 .. 2025-11-12) | 6.1 |
| Round trips | 25 | 1 |
| Hit rate | 56% | - |
| Avg holding, bars | 18.3 | - |
| Turnover, contracts/year | 130 | 339 |
| Net P&L, RUB | -211,571 | 649,979 |
| Costs, RUB | 6,091 | 15,852 |
| Sharpe with costs x2 | -0.17 | - |
| Sharpe, ATR slippage k=0.01 / k=0.03 | -0.18 / -0.19 | - |
| Max DD, ATR slippage k=0.01 / k=0.03 | -42.4% / -43.6% | - |

![equity](mean_reversion_Si_D.png)

Main chart: the walk-forward out-of-sample curve (only test windows, parameters picked on the preceding train window). The in-sample full-period curve is shown for reference only.

## By regime

Regimes with fewer than 30 trades are marked LOW SAMPLE: their Sharpe means little.

| Regime | Days | Trades | Sharpe | Return | Max DD | Note |
|---|---|---|---|---|---|---|
| R1 pre-float | 2029 | 10 | -0.35 | -15.0% | -19.1% | LOW SAMPLE |
| R2 float | 1840 | 11 | -0.07 | -4.9% | -16.6% | LOW SAMPLE |
| R3 sanctions | 588 | 3 | -0.22 | -6.6% | -5.2% | LOW SAMPLE |
| R4 no USD | 349 | 1 | 0.73 | +2.8% | -1.5% | LOW SAMPLE |

## Attribution

Total net P&L -211,571 RUB. Time in market: long 2%, short 7%. Correlation of daily returns with buy & hold: -0.36.

| Side | Trades | P&L, RUB | Share | Hit rate |
|---|---|---|---|---|
| long | 6 | 64,070 | -30% | 67% |
| short | 19 | -275,640 | 130% | 53% |

| Period | Days | P&L, RUB | Share |
|---|---|---|---|
| 2008 crisis | 141 | -73,174 | 35% |
| 2014 ruble crisis | 79 | 53,084 | -25% |
| 2020 COVID | 43 | -51,870 | 25% |
| 2022 shock | 66 | -92,085 | 44% |
| all crises | 329 | -164,044 | 78% |
| outside crises | 4477 | -47,527 | 22% |

- Sharpe outside crisis windows: **-0.05**; inside: -0.73
- Top 5 trades = -148% of P&L; without them -525,570 RUB, Sharpe -0.46
- Top 10 trades = -194% of P&L; without them -623,100 RUB, Sharpe -0.57
- Longest time without a new equity high: **12.7 years** (2013-02-25 .. 2025-11-12)

Best trades:

| Entry | Direction | Bars | P&L, RUB |
|---|---|---|---|
| 2014-12-17 | short | 5 | 106,627 |
| 2024-06-20 | long | 10 | 74,368 |
| 2009-07-13 | short | 6 | 54,042 |
| 2011-08-10 | short | 14 | 41,152 |
| 2009-12-09 | short | 12 | 37,570 |

## Parameter plateau

![grid](mean_reversion_Si_D_grid.png)

- Chosen (plateau centre, max of Sharpe averaged over +-1 grid step): `{'window': 20, 'k': 3.0}`, smoothed Sharpe -0.45, raw -0.17 — **at the grid edge** (k): the plateau may continue outside the tested range, and widening the grid now would be fitting to what we have seen
- Raw maximum: `{'window': 20, 'k': 3.0}` Sharpe -0.17 — **isolated peak**
- Share of the grid with Sharpe > 0 and > 50% of the maximum: 0%; connected good region around the chosen point: 0 of 25 points

## Walk-forward (rolling train window)

OOS Sharpe of the stitched test windows -0.36; walk-forward efficiency (mean OOS / mean IS Sharpe) nan — below 0.5, warning; parameter stability 73% of moves within one grid step

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2006-09-01..2009-08-31 | 2009-09-01..2010-08-31 | {'window': 20, 'k': 3.0} | -0.03 | -0.09 | -0.8% |
| 2007-09-01..2010-08-31 | 2010-09-01..2011-08-31 | {'window': 20, 'k': 3.0} | -0.15 | 1.19 | +4.1% |
| 2008-09-01..2011-08-31 | 2011-09-01..2012-08-31 | {'window': 20, 'k': 3.0} | 0.27 | 1.00 | +0.7% |
| 2009-09-01..2012-08-31 | 2012-09-01..2013-08-31 | {'window': 20, 'k': 3.0} | 0.26 | -0.13 | -0.7% |
| 2010-09-01..2013-08-31 | 2013-09-01..2014-08-31 | {'window': 20, 'k': 3.0} | 0.36 | 0.00 | +0.0% |
| 2011-09-01..2014-08-31 | 2014-09-01..2015-08-31 | {'window': 80, 'k': 2.5} | -0.13 | -2.47 | -50.7% |
| 2012-09-01..2015-08-31 | 2015-09-01..2016-08-31 | {'window': 30, 'k': 3.0} | -0.62 | 0.00 | +0.0% |
| 2013-09-01..2016-08-31 | 2016-09-01..2017-08-31 | {'window': 30, 'k': 3.0} | -0.71 | 0.24 | +1.8% |
| 2014-09-01..2017-08-31 | 2017-09-01..2018-08-31 | {'window': 20, 'k': 3.0} | -0.54 | -0.79 | -7.4% |
| 2015-09-01..2018-08-31 | 2018-09-01..2019-08-31 | {'window': 20, 'k': 3.0} | -0.42 | 0.27 | +1.6% |
| 2016-09-01..2019-08-31 | 2019-09-01..2020-08-31 | {'window': 80, 'k': 2.5} | 0.03 | -0.03 | -0.3% |
| 2017-09-01..2020-08-31 | 2020-09-01..2021-08-31 | {'window': 80, 'k': 2.5} | -0.06 | 0.67 | +3.7% |
| 2018-09-01..2021-08-31 | 2021-09-01..2022-08-31 | {'window': 80, 'k': 2.0} | 0.26 | -0.71 | -12.9% |
| 2019-09-01..2022-08-31 | 2022-09-01..2023-08-31 | {'window': 50, 'k': 3.0} | -0.46 | -0.65 | -5.5% |
| 2020-09-01..2023-08-31 | 2023-09-01..2024-08-31 | {'window': 30, 'k': 3.0} | -0.59 | 1.12 | +7.8% |
| 2021-09-01..2024-08-31 | 2024-09-01..2025-08-31 | {'window': 30, 'k': 3.0} | -0.35 | 1.01 | +5.5% |

## Walk-forward (anchored train window)

OOS Sharpe of the stitched test windows -0.20; walk-forward efficiency (mean OOS / mean IS Sharpe) nan — below 0.5, warning

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2006-09-01..2009-08-31 | 2009-09-01..2010-08-31 | {'window': 20, 'k': 3.0} | -0.03 | -0.09 | -0.8% |
| 2006-09-01..2010-08-31 | 2010-09-01..2011-08-31 | {'window': 20, 'k': 3.0} | -0.05 | 1.19 | +4.1% |
| 2006-09-01..2011-08-31 | 2011-09-01..2012-08-31 | {'window': 20, 'k': 3.0} | 0.12 | 1.00 | +0.7% |
| 2006-09-01..2012-08-31 | 2012-09-01..2013-08-31 | {'window': 20, 'k': 3.0} | 0.13 | -0.13 | -0.7% |
| 2006-09-01..2013-08-31 | 2013-09-01..2014-08-31 | {'window': 20, 'k': 3.0} | 0.09 | 0.00 | +0.0% |
| 2006-09-01..2014-08-31 | 2014-09-01..2015-08-31 | {'window': 20, 'k': 3.0} | 0.08 | -0.98 | -12.7% |
| 2006-09-01..2015-08-31 | 2015-09-01..2016-08-31 | {'window': 20, 'k': 3.0} | -0.18 | 0.00 | +0.0% |
| 2006-09-01..2016-08-31 | 2016-09-01..2017-08-31 | {'window': 20, 'k': 3.0} | -0.17 | -0.07 | -0.4% |
| 2006-09-01..2017-08-31 | 2017-09-01..2018-08-31 | {'window': 20, 'k': 3.0} | -0.16 | -0.79 | -7.4% |
| 2006-09-01..2018-08-31 | 2018-09-01..2019-08-31 | {'window': 20, 'k': 3.0} | -0.24 | 0.27 | +1.6% |
| 2006-09-01..2019-08-31 | 2019-09-01..2020-08-31 | {'window': 20, 'k': 3.0} | -0.20 | -0.90 | -6.8% |
| 2006-09-01..2020-08-31 | 2020-09-01..2021-08-31 | {'window': 20, 'k': 3.0} | -0.26 | 0.00 | +0.0% |
| 2006-09-01..2021-08-31 | 2021-09-01..2022-08-31 | {'window': 20, 'k': 3.0} | -0.25 | -0.65 | -9.2% |
| 2006-09-01..2022-08-31 | 2022-09-01..2023-08-31 | {'window': 20, 'k': 3.0} | -0.29 | 0.34 | +1.7% |
| 2006-09-01..2023-08-31 | 2023-09-01..2024-08-31 | {'window': 20, 'k': 3.0} | -0.27 | 1.06 | +7.4% |
| 2006-09-01..2024-08-31 | 2024-09-01..2025-08-31 | {'window': 20, 'k': 3.0} | -0.19 | 0.00 | +0.0% |

## Monte Carlo

**Trade bootstrap** (5000 resamples of 25 trades, with replacement; intra-trade drawdowns are not visible, so drawdowns are a lower bound). Percentiles p5 / p50 / p95:

- Annual return: -4.0% / -1.0% / +1.6%
- Max drawdown: -85.2% / -36.5% / -11.2%
- Longest underwater, years: 4.8 / 14.0 / 21.1
- Probability of a losing whole period: 74.0%

**Execution noise** (1000 runs: each position change delayed by one bar with probability 1/2, costs x U(1,3), slippage max(1 tick, 0.01 x ATR20)): 0% profitable, median Sharpe -0.22 (p5 -0.32), annual return p5 -2.1%, median -1.5%.

**Synthetic markets** (200 paths each; simple close-to-close model, vol-scaled): Sharpe on real data -0.16; block bootstrap (20-day blocks) median -0.33 [p5 -0.71, p95 0.11]; i.i.d. bars median 0.02 [p5 -0.40, p95 0.37].
The edge disappears on i.i.d. bars, as it should for a strategy that lives on serial dependence. It also weakens on 20-day blocks.


Costs: Finam 0.45 RUB/contract, exchange fee estimate (TODO-verify) 1.0 RUB, slippage 1 tick per side (stress: max(1 tick, k x ATR20)); rolls pay both legs.
