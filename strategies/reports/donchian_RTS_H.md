# donchian on RTS (hourly)

Version `87e11f4a28`, parameters `{'entry': 80, 'exit': 30}`, period 2011-12-19 .. 2025-11-12 (instrument min start 2005-09-01; last 12 months locked).

**Verdict: FAIL**

## Protocol

| # | Check | Result | Numbers |
|---|---|---|---|
| 1 | Holdout locked | PASS | data used up to 2025-11-12; holdout locked from 2025-11-13; final run for this version: not yet |
| 2 | Trial log + Deflated Sharpe | **FAIL** | Sharpe 0.74, 184 trials of the idea (all tickers, timeframes, parameters, sizings), trial Sharpe sd 0.36, DSR 0.16 (need >= 0.95) |
| 3 | Walk-forward | **FAIL** | rolling: 6/10 test years positive (60%, need >= 70%), OOS Sharpe 0.53, WFE 0.64; parameter stability 89% (need >= 50%), 3 distinct choices; anchored: 60% positive, OOS Sharpe 0.53, WFE 0.79 |
| 4 | Costs (x1 and x2) | PASS | Sharpe gross 0.77, net 0.74, costs x2 0.70, ATR slippage k=0.01 0.68 (k=0.03 0.51); costs 56,343 RUB = 5% of gross P&L; turnover 274 contracts/year |
| 5 | No look-ahead | PASS | 20 random cuts, 0 changed past signals; scale-invariant: True |
| 6 | Parameter robustness | **FAIL** | chosen {'entry': 80, 'exit': 30} (plateau centre, smoothed Sharpe 0.54; AT GRID EDGE in entry, exit: the plateau may continue outside the grid); raw max {'entry': 80, 'exit': 30} Sharpe 0.74; 2/3 neighbours good (67%); good region around chosen 7 points; 30% of the grid > 0 and > 50% of max; grid -0.19..0.74 |
| 7 | Benchmarks | PASS | Sharpe 0.74 vs buy & hold -0.11; random entries (1000 runs) p95 0.41, strategy at p100 |
| 8 | Monte Carlo | **FAIL** | execution noise (1000 runs): 100% profitable, median Sharpe 0.57, p5 annual return +5.1% (need > 0); trade bootstrap (5000): p95 drawdown 35% of capital (limit 30%); synthetic Sharpe real 0.81, 20-day blocks 0.56, iid 0.03 |

## Metrics

Sizing: 12% annual volatility target on a fixed 1,000,000 RUB account (not compounded), whole contracts from the trailing 60-day RUB volatility of one contract, notional capped at 3x the account. Drawdowns are in % of the account.
Margin: approximated as today's ISS margin/value ratio (15.6%); ISS has no margin history.

| | Strategy | Buy & hold |
|---|---|---|
| Annual return | +7.9% | -1.4% |
| Volatility | 10.8% | 13.0% |
| Sharpe | 0.74 | -0.11 |
| Sortino | 1.21 | -0.15 |
| Max drawdown | -22.9% | -55.0% |
| Margin used, avg / max % of account | 8% / 19% | 8% / 19% |
| Longest underwater, years | 3.2 (2014-12-16 .. 2018-02-26) | 6.9 |
| Round trips | 445 | 1 |
| Hit rate | 41% | - |
| Avg holding, bars | 70.5 | - |
| Turnover, contracts/year | 274 | 46 |
| Net P&L, RUB | 1,092,614 | -200,271 |
| Costs, RUB | 56,343 | 9,159 |
| Sharpe with costs x2 | 0.70 | - |
| Sharpe, ATR slippage k=0.01 / k=0.03 | 0.68 / 0.51 | - |
| Max DD, ATR slippage k=0.01 / k=0.03 | -24.3% / -29.2% | - |

![equity](donchian_RTS_H.png)

Main chart: the walk-forward out-of-sample curve (only test windows, parameters picked on the preceding train window). The in-sample full-period curve is shown for reference only.

## By regime

Regimes with fewer than 30 trades are marked LOW SAMPLE: their Sharpe means little.

| Regime | Days | Trades | Sharpe | Return | Max DD | Note |
|---|---|---|---|---|---|---|
| R1 pre-float | 720 | 67 | 0.70 | +20.8% | -7.2% |  |
| R2 float | 1840 | 252 | 0.90 | +100.2% | -21.4% |  |
| R3 sanctions | 573 | 74 | -0.40 | -9.2% | -12.6% |  |
| R4 no USD | 349 | 52 | 1.49 | +25.4% | -9.1% |  |

## Attribution

Total net P&L 1,092,614 RUB. Time in market: long 34%, short 29%. Correlation of daily returns with buy & hold: -0.18.

| Side | Trades | P&L, RUB | Share | Hit rate |
|---|---|---|---|---|
| long | 227 | 483,771 | 44% | 44% |
| short | 218 | 608,843 | 56% | 39% |

| Period | Days | P&L, RUB | Share |
|---|---|---|---|
| 2008 crisis | 0 | 0 | 0% |
| 2014 ruble crisis | 79 | 61,560 | 6% |
| 2020 COVID | 43 | 93,314 | 9% |
| 2022 shock | 51 | 41,806 | 4% |
| all crises | 173 | 196,680 | 18% |
| outside crises | 3309 | 895,934 | 82% |

- Sharpe outside crisis windows: **0.67**; inside: 1.59
- Top 5 trades = 53% of P&L; without them 510,560 RUB, Sharpe 0.37
- Top 10 trades = 81% of P&L; without them 205,754 RUB, Sharpe 0.16
- Longest time without a new equity high: **3.2 years** (2014-12-16 .. 2018-02-26)

Best trades:

| Entry | Direction | Bars | P&L, RUB |
|---|---|---|---|
| 2020-02-25 | short | 238 | 173,700 |
| 2014-11-27 | short | 237 | 122,168 |
| 2019-12-09 | long | 315 | 100,926 |
| 2017-12-27 | long | 280 | 96,092 |
| 2014-02-26 | short | 170 | 88,978 |

## Parameter plateau

![grid](donchian_RTS_H_grid.png)

- Chosen (plateau centre, max of Sharpe averaged over +-1 grid step): `{'entry': 80, 'exit': 30}`, smoothed Sharpe 0.54, raw 0.74 — **at the grid edge** (entry, exit): the plateau may continue outside the tested range, and widening the grid now would be fitting to what we have seen
- Raw maximum: `{'entry': 80, 'exit': 30}` Sharpe 0.74, inside a good region of 7 points
- Share of the grid with Sharpe > 0 and > 50% of the maximum: 30%; connected good region around the chosen point: 7 of 23 points

## Walk-forward (rolling train window)

OOS Sharpe of the stitched test windows 0.53; walk-forward efficiency (mean OOS / mean IS Sharpe) 0.64; parameter stability 89% of moves within one grid step

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2011-12-19..2014-12-18 | 2014-12-19..2015-12-18 | {'entry': 55, 'exit': 30} | 0.73 | -0.38 | -3.9% |
| 2012-12-19..2015-12-18 | 2015-12-19..2016-12-18 | {'entry': 40, 'exit': 30} | 0.92 | -0.23 | -2.6% |
| 2013-12-19..2016-12-18 | 2016-12-19..2017-12-18 | {'entry': 40, 'exit': 30} | 0.51 | -0.49 | -5.5% |
| 2014-12-19..2017-12-18 | 2017-12-19..2018-12-18 | {'entry': 40, 'exit': 30} | -0.28 | 0.74 | +9.5% |
| 2015-12-19..2018-12-18 | 2018-12-19..2019-12-18 | {'entry': 80, 'exit': 30} | 0.31 | 1.96 | +19.8% |
| 2016-12-19..2019-12-18 | 2019-12-19..2020-12-18 | {'entry': 80, 'exit': 30} | 1.16 | 2.16 | +26.5% |
| 2017-12-19..2020-12-18 | 2020-12-19..2021-12-18 | {'entry': 80, 'exit': 30} | 1.82 | 0.51 | +5.1% |
| 2018-12-19..2021-12-18 | 2021-12-19..2022-12-18 | {'entry': 80, 'exit': 30} | 1.58 | 0.66 | +7.6% |
| 2019-12-19..2022-12-18 | 2022-12-19..2023-12-18 | {'entry': 55, 'exit': 30} | 1.09 | -0.40 | -4.5% |
| 2020-12-19..2023-12-18 | 2023-12-19..2024-12-18 | {'entry': 55, 'exit': 30} | 0.28 | 0.65 | +8.5% |

## Walk-forward (anchored train window)

OOS Sharpe of the stitched test windows 0.53; walk-forward efficiency (mean OOS / mean IS Sharpe) 0.79

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2011-12-19..2014-12-18 | 2014-12-19..2015-12-18 | {'entry': 55, 'exit': 30} | 0.73 | -0.38 | -3.9% |
| 2011-12-19..2015-12-18 | 2015-12-19..2016-12-18 | {'entry': 55, 'exit': 30} | 0.49 | -1.16 | -12.3% |
| 2011-12-19..2016-12-18 | 2016-12-19..2017-12-18 | {'entry': 40, 'exit': 30} | 0.41 | -0.49 | -5.5% |
| 2011-12-19..2017-12-18 | 2017-12-19..2018-12-18 | {'entry': 55, 'exit': 30} | 0.15 | 1.27 | +15.6% |
| 2011-12-19..2018-12-18 | 2018-12-19..2019-12-18 | {'entry': 80, 'exit': 30} | 0.50 | 1.96 | +19.8% |
| 2011-12-19..2019-12-18 | 2019-12-19..2020-12-18 | {'entry': 80, 'exit': 30} | 0.67 | 2.16 | +26.5% |
| 2011-12-19..2020-12-18 | 2020-12-19..2021-12-18 | {'entry': 80, 'exit': 30} | 0.86 | 0.51 | +5.1% |
| 2011-12-19..2021-12-18 | 2021-12-19..2022-12-18 | {'entry': 80, 'exit': 30} | 0.83 | 0.66 | +7.6% |
| 2011-12-19..2022-12-18 | 2022-12-19..2023-12-18 | {'entry': 80, 'exit': 30} | 0.81 | -0.27 | -2.6% |
| 2011-12-19..2023-12-18 | 2023-12-19..2024-12-18 | {'entry': 80, 'exit': 30} | 0.73 | 0.64 | +7.7% |

## Monte Carlo

**Trade bootstrap** (5000 resamples of 445 trades, with replacement; intra-trade drawdowns are not visible, so drawdowns are a lower bound). Percentiles p5 / p50 / p95:

- Annual return: +3.0% / +7.8% / +13.0%
- Max drawdown: -34.6% / -19.3% / -11.9%
- Longest underwater, years: 1.3 / 2.7 / 6.5
- Probability of a losing whole period: 0.3%

**Execution noise** (1000 runs: each position change delayed by one bar with probability 1/2, costs x U(1,3), slippage max(1 tick, 0.01 x ATR20)): 100% profitable, median Sharpe 0.57 (p5 0.47), annual return p5 +5.1%, median +6.1%.

**Synthetic markets** (200 paths each; simple close-to-close model, vol-scaled): Sharpe on real data 0.81; block bootstrap (20-day blocks) median 0.56 [p5 0.14, p95 0.95]; i.i.d. bars median 0.03 [p5 -0.42, p95 0.48].
The edge disappears on i.i.d. bars, as it should for a strategy that lives on serial dependence. It also weakens on 20-day blocks.


Costs: Finam 0.45 RUB/contract, exchange fee estimate (TODO-verify) 2.0 RUB, slippage 1 tick per side (stress: max(1 tick, k x ATR20)); rolls pay both legs.
