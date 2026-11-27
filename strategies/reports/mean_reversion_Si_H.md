# mean_reversion on Si (hourly)

Version `20f9db7b3d`, parameters `{'window': 20, 'k': 3.0}`, period 2011-12-19 .. 2025-11-12 (instrument min start 2006-09-01; last 12 months locked).

**Verdict: FAIL** (red flag: positive in only one regime)

## Protocol

| # | Check | Result | Numbers |
|---|---|---|---|
| 1 | Holdout locked | PASS | data used up to 2025-11-12; holdout locked from 2025-11-13; final run for this version: not yet |
| 2 | Trial log + Deflated Sharpe | **FAIL** | Sharpe -0.67, 200 trials of the idea (all tickers, timeframes, parameters, sizings), trial Sharpe sd 0.44, DSR 0.00 (need >= 0.95) |
| 3 | Walk-forward | **FAIL** | rolling: 2/10 test years positive (20%, need >= 70%), OOS Sharpe -0.57, WFE nan (WARNING < 0.5); parameter stability 78% (need >= 50%), 3 distinct choices; anchored: 30% positive, OOS Sharpe -0.38, WFE nan |
| 4 | Costs (x1 and x2) | **FAIL** | Sharpe gross -0.64, net -0.67, costs x2 -0.71, ATR slippage k=0.01 -0.75 (k=0.03 -0.93); costs 31,801 RUB = 5% of gross P&L; turnover 936 contracts/year |
| 5 | No look-ahead | PASS | 20 random cuts, 0 changed past signals; scale-invariant: True |
| 6 | Parameter robustness | **FAIL** | chosen {'window': 20, 'k': 3.0} (plateau centre, smoothed Sharpe -0.93; AT GRID EDGE in k: the plateau may continue outside the grid); raw max {'window': 20, 'k': 3.0} Sharpe -0.67 ISOLATED PEAK; 0/5 neighbours good (0%); good region around chosen 0 points; 0% of the grid > 0 and > 50% of max; grid -1.60..0.00; 1 points with < 20 trades excluded |
| 7 | Benchmarks | **FAIL** | Sharpe -0.67 vs buy & hold 0.42; random entries (1000 runs) p95 0.41, strategy at p1 |
| 8 | Monte Carlo | **FAIL** | execution noise (1000 runs): 0% profitable, median Sharpe -0.97, p5 annual return -7.3% (need > 0); trade bootstrap (5000): p95 drawdown 114% of capital (limit 30%); synthetic Sharpe real -0.89, 20-day blocks -0.69, iid -0.01 |

## Metrics

Sizing: 12% annual volatility target on a fixed 1,000,000 RUB account (not compounded), whole contracts from the trailing 60-day RUB volatility of one contract, notional capped at 3x the account. Drawdowns are in % of the account.
Margin: approximated as today's ISS margin/value ratio (15.7%); ISS has no margin history.

| | Strategy | Buy & hold |
|---|---|---|
| Annual return | -4.6% | +5.9% |
| Volatility | 6.8% | 14.0% |
| Sharpe | -0.67 | 0.42 |
| Sortino | -0.83 | 0.66 |
| Max drawdown | -67.2% | -42.5% |
| Margin used, avg / max % of account | 16% / 37% | 16% / 39% |
| Longest underwater, years | 13.3 (2012-07-18 .. 2025-11-12) | 6.1 |
| Round trips | 325 | 1 |
| Hit rate | 56% | - |
| Avg holding, bars | 19.6 | - |
| Turnover, contracts/year | 936 | 219 |
| Net P&L, RUB | -637,956 | 818,217 |
| Costs, RUB | 31,801 | 7,453 |
| Sharpe with costs x2 | -0.71 | - |
| Sharpe, ATR slippage k=0.01 / k=0.03 | -0.75 / -0.93 | - |
| Max DD, ATR slippage k=0.01 / k=0.03 | -73.9% / -89.8% | - |

![equity](mean_reversion_Si_H.png)

Main chart: the walk-forward out-of-sample curve (only test windows, parameters picked on the preceding train window). The in-sample full-period curve is shown for reference only.

## By regime

Regimes with fewer than 30 trades are marked LOW SAMPLE: their Sharpe means little.

| Regime | Days | Trades | Sharpe | Return | Max DD | Note |
|---|---|---|---|---|---|---|
| R1 pre-float | 720 | 65 | -0.58 | -11.7% | -14.6% |  |
| R2 float | 1840 | 159 | -0.58 | -26.3% | -30.6% |  |
| R3 sanctions | 587 | 63 | -0.10 | -2.1% | -8.5% |  |
| R4 no USD | 349 | 38 | -2.61 | -19.7% | -21.5% |  |

## Attribution

Total net P&L -637,956 RUB. Time in market: long 6%, short 7%. Correlation of daily returns with buy & hold: -0.19.

| Side | Trades | P&L, RUB | Share | Hit rate |
|---|---|---|---|---|
| long | 143 | -207,788 | 33% | 52% |
| short | 182 | -430,168 | 67% | 59% |

| Period | Days | P&L, RUB | Share |
|---|---|---|---|
| 2008 crisis | 0 | 0 | -0% |
| 2014 ruble crisis | 79 | -147,286 | 23% |
| 2020 COVID | 43 | -10,531 | 2% |
| 2022 shock | 65 | 7,134 | -1% |
| all crises | 187 | -150,684 | 24% |
| outside crises | 3309 | -487,272 | 76% |

- Sharpe outside crisis windows: **-0.64**; inside: -1.24
- Top 5 trades = -35% of P&L; without them -781,334 RUB, Sharpe -0.86
- Top 10 trades = -46% of P&L; without them -849,587 RUB, Sharpe -0.95
- Longest time without a new equity high: **13.3 years** (2012-07-18 .. 2025-11-12)

Best trades:

| Entry | Direction | Bars | P&L, RUB |
|---|---|---|---|
| 2012-06-08 | short | 17 | 87,091 |
| 2022-09-30 | long | 5 | 47,233 |
| 2022-02-24 | short | 15 | 38,254 |
| 2024-06-13 | long | 6 | 33,526 |
| 2014-03-03 | long | 6 | 19,905 |

## Parameter plateau

![grid](mean_reversion_Si_H_grid.png)

- Chosen (plateau centre, max of Sharpe averaged over +-1 grid step): `{'window': 20, 'k': 3.0}`, smoothed Sharpe -0.93, raw -0.67 — **at the grid edge** (k): the plateau may continue outside the tested range, and widening the grid now would be fitting to what we have seen
- Raw maximum: `{'window': 20, 'k': 3.0}` Sharpe -0.67 — **isolated peak**
- Share of the grid with Sharpe > 0 and > 50% of the maximum: 0%; connected good region around the chosen point: 0 of 25 points

## Walk-forward (rolling train window)

OOS Sharpe of the stitched test windows -0.57; walk-forward efficiency (mean OOS / mean IS Sharpe) nan — below 0.5, warning; parameter stability 78% of moves within one grid step

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2011-12-19..2014-12-18 | 2014-12-19..2015-12-18 | {'window': 20, 'k': 3.0} | -0.88 | -0.94 | -4.3% |
| 2012-12-19..2015-12-18 | 2015-12-19..2016-12-18 | {'window': 50, 'k': 3.0} | -1.34 | -0.50 | -3.8% |
| 2013-12-19..2016-12-18 | 2016-12-19..2017-12-18 | {'window': 80, 'k': 3.0} | -0.42 | -0.49 | -2.9% |
| 2014-12-19..2017-12-18 | 2017-12-19..2018-12-18 | {'window': 50, 'k': 3.0} | -0.39 | -1.35 | -13.2% |
| 2015-12-19..2018-12-18 | 2018-12-19..2019-12-18 | {'window': 80, 'k': 3.0} | -0.57 | -1.34 | -9.0% |
| 2016-12-19..2019-12-18 | 2019-12-19..2020-12-18 | {'window': 20, 'k': 3.0} | -0.64 | 0.51 | +2.5% |
| 2017-12-19..2020-12-18 | 2020-12-19..2021-12-18 | {'window': 20, 'k': 3.0} | -0.58 | -1.07 | -3.8% |
| 2018-12-19..2021-12-18 | 2021-12-19..2022-12-18 | {'window': 20, 'k': 3.0} | -0.48 | 1.24 | +8.5% |
| 2019-12-19..2022-12-18 | 2022-12-19..2023-12-18 | {'window': 20, 'k': 3.0} | 0.46 | -1.26 | -5.2% |
| 2020-12-19..2023-12-18 | 2023-12-19..2024-12-18 | {'window': 20, 'k': 3.0} | -0.03 | -0.69 | -6.2% |

## Walk-forward (anchored train window)

OOS Sharpe of the stitched test windows -0.38; walk-forward efficiency (mean OOS / mean IS Sharpe) nan — below 0.5, warning

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2011-12-19..2014-12-18 | 2014-12-19..2015-12-18 | {'window': 20, 'k': 3.0} | -0.88 | -0.94 | -4.3% |
| 2011-12-19..2015-12-18 | 2015-12-19..2016-12-18 | {'window': 20, 'k': 3.0} | -0.85 | -0.53 | -2.3% |
| 2011-12-19..2016-12-18 | 2016-12-19..2017-12-18 | {'window': 20, 'k': 3.0} | -0.80 | 0.59 | +2.2% |
| 2011-12-19..2017-12-18 | 2017-12-19..2018-12-18 | {'window': 20, 'k': 3.0} | -0.67 | -1.03 | -7.5% |
| 2011-12-19..2018-12-18 | 2018-12-19..2019-12-18 | {'window': 20, 'k': 3.0} | -0.72 | -1.14 | -4.9% |
| 2011-12-19..2019-12-18 | 2019-12-19..2020-12-18 | {'window': 20, 'k': 3.0} | -0.74 | 0.51 | +2.5% |
| 2011-12-19..2020-12-18 | 2020-12-19..2021-12-18 | {'window': 20, 'k': 3.0} | -0.64 | -1.07 | -3.8% |
| 2011-12-19..2021-12-18 | 2021-12-19..2022-12-18 | {'window': 20, 'k': 3.0} | -0.65 | 1.24 | +8.5% |
| 2011-12-19..2022-12-18 | 2022-12-19..2023-12-18 | {'window': 20, 'k': 3.0} | -0.48 | -1.26 | -5.2% |
| 2011-12-19..2023-12-18 | 2023-12-19..2024-12-18 | {'window': 20, 'k': 3.0} | -0.52 | -0.69 | -6.2% |

## Monte Carlo

**Trade bootstrap** (5000 resamples of 325 trades, with replacement; intra-trade drawdowns are not visible, so drawdowns are a lower bound). Percentiles p5 / p50 / p95:

- Annual return: -7.9% / -4.5% / -1.4%
- Max drawdown: -114.1% / -69.1% / -33.3%
- Longest underwater, years: 8.8 / 13.1 / 14.4
- Probability of a losing whole period: 99.3%

**Execution noise** (1000 runs: each position change delayed by one bar with probability 1/2, costs x U(1,3), slippage max(1 tick, 0.01 x ATR20)): 0% profitable, median Sharpe -0.97 (p5 -1.16), annual return p5 -7.3%, median -6.3%.

**Synthetic markets** (200 paths each; simple close-to-close model, vol-scaled): Sharpe on real data -0.89; block bootstrap (20-day blocks) median -0.69 [p5 -1.12, p95 -0.21]; i.i.d. bars median -0.01 [p5 -0.46, p95 0.48].
The edge disappears on i.i.d. bars, as it should for a strategy that lives on serial dependence. It also weakens on 20-day blocks.


Costs: Finam 0.45 RUB/contract, exchange fee estimate (TODO-verify) 1.0 RUB, slippage 1 tick per side (stress: max(1 tick, k x ATR20)); rolls pay both legs.
