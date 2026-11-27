# donchian on Si (daily)

Version `87e11f4a28`, parameters `{'entry': 10, 'exit': 5}`, period 2006-09-01 .. 2025-11-12 (instrument min start 2006-09-01; last 12 months locked).

**Verdict: FAIL**

## Protocol

| # | Check | Result | Numbers |
|---|---|---|---|
| 1 | Holdout locked | PASS | data used up to 2025-11-12; holdout locked from 2025-11-13; final run for this version: not yet |
| 2 | Trial log + Deflated Sharpe | **FAIL** | Sharpe 1.01, 184 trials of the idea (all tickers, timeframes, parameters, sizings), trial Sharpe sd 0.36, DSR 0.53 (need >= 0.95) |
| 3 | Walk-forward | PASS | rolling: 12/16 test years positive (75%, need >= 70%), OOS Sharpe 0.93, WFE 0.73; parameter stability 67% (need >= 50%), 7 distinct choices; anchored: 81% positive, OOS Sharpe 0.97, WFE 0.83 |
| 4 | Costs (x1 and x2) | PASS | Sharpe gross 1.03, net 1.01, costs x2 0.99, ATR slippage k=0.01 0.99 (k=0.03 0.94); costs 46,726 RUB = 2% of gross P&L; turnover 1000 contracts/year |
| 5 | No look-ahead | PASS | 20 random cuts, 0 changed past signals; scale-invariant: True |
| 6 | Parameter robustness | PASS | chosen {'entry': 10, 'exit': 5} (plateau centre, smoothed Sharpe 1.02; AT GRID EDGE in entry, exit: the plateau may continue outside the grid); raw max {'entry': 20, 'exit': 5} Sharpe 1.09; 2/2 neighbours good (100%); good region around chosen 23 points; 100% of the grid > 0 and > 50% of max; grid 0.63..1.09 |
| 7 | Benchmarks | PASS | Sharpe 1.01 vs buy & hold 0.24; random entries (1000 runs) p95 0.43, strategy at p100 |
| 8 | Monte Carlo | **FAIL** | execution noise (1000 runs): 100% profitable, median Sharpe 0.92, p5 annual return +11.3% (need > 0); trade bootstrap (5000): p95 drawdown 38% of capital (limit 30%); synthetic Sharpe real 1.07, 20-day blocks 0.69, iid 0.01 |

## Metrics

Sizing: 12% annual volatility target on a fixed 1,000,000 RUB account (not compounded), whole contracts from the trailing 60-day RUB volatility of one contract, notional capped at 3x the account. Drawdowns are in % of the account.
Margin: approximated as today's ISS margin/value ratio (15.7%); ISS has no margin history.

| | Strategy | Buy & hold |
|---|---|---|
| Annual return | +13.1% | +3.4% |
| Volatility | 13.0% | 14.0% |
| Sharpe | 1.01 | 0.24 |
| Sortino | 1.64 | 0.38 |
| Max drawdown | -19.0% | -43.6% |
| Margin used, avg / max % of account | 19% / 48% | 19% / 48% |
| Longest underwater, years | 2.3 (2012-06-01 .. 2014-09-15) | 6.1 |
| Round trips | 220 | 1 |
| Hit rate | 41% | - |
| Avg holding, bars | 16.8 | - |
| Turnover, contracts/year | 1000 | 339 |
| Net P&L, RUB | 2,502,190 | 649,979 |
| Costs, RUB | 46,726 | 15,852 |
| Sharpe with costs x2 | 0.99 | - |
| Sharpe, ATR slippage k=0.01 / k=0.03 | 0.99 / 0.94 | - |
| Max DD, ATR slippage k=0.01 / k=0.03 | -19.4% / -20.7% | - |

![equity](donchian_Si_D.png)

Main chart: the walk-forward out-of-sample curve (only test windows, parameters picked on the preceding train window). The in-sample full-period curve is shown for reference only.

## By regime

Regimes with fewer than 30 trades are marked LOW SAMPLE: their Sharpe means little.

| Regime | Days | Trades | Sharpe | Return | Max DD | Note |
|---|---|---|---|---|---|---|
| R1 pre-float | 2029 | 96 | 1.06 | +159.9% | -18.0% |  |
| R2 float | 1840 | 90 | 0.71 | +90.1% | -15.7% |  |
| R3 sanctions | 588 | 23 | 1.44 | +61.7% | -11.5% | LOW SAMPLE |
| R4 no USD | 349 | 11 | 1.78 | +30.3% | -7.6% | LOW SAMPLE |

## Attribution

Total net P&L 2,502,190 RUB. Time in market: long 35%, short 42%. Correlation of daily returns with buy & hold: +0.31.

| Side | Trades | P&L, RUB | Share | Hit rate |
|---|---|---|---|---|
| long | 108 | 1,627,868 | 65% | 35% |
| short | 112 | 874,322 | 35% | 47% |

| Period | Days | P&L, RUB | Share |
|---|---|---|---|
| 2008 crisis | 141 | 350,513 | 14% |
| 2014 ruble crisis | 79 | 157,193 | 6% |
| 2020 COVID | 43 | 103,220 | 4% |
| 2022 shock | 66 | 246,091 | 10% |
| all crises | 329 | 857,017 | 34% |
| outside crises | 4477 | 1,645,173 | 66% |

- Sharpe outside crisis windows: **0.80**; inside: 2.59
- Top 5 trades = 39% of P&L; without them 1,538,186 RUB, Sharpe 0.72
- Top 10 trades = 68% of P&L; without them 802,844 RUB, Sharpe 0.39
- Longest time without a new equity high: **2.3 years** (2012-06-01 .. 2014-09-15)

Best trades:

| Entry | Direction | Bars | P&L, RUB |
|---|---|---|---|
| 2020-01-28 | long | 47 | 212,162 |
| 2025-01-22 | short | 114 | 197,394 |
| 2014-09-29 | long | 39 | 190,191 |
| 2014-11-28 | long | 17 | 184,697 |
| 2022-02-22 | long | 16 | 181,877 |

## Parameter plateau

![grid](donchian_Si_D_grid.png)

- Chosen (plateau centre, max of Sharpe averaged over +-1 grid step): `{'entry': 10, 'exit': 5}`, smoothed Sharpe 1.02, raw 1.01 — **at the grid edge** (entry, exit): the plateau may continue outside the tested range, and widening the grid now would be fitting to what we have seen
- Raw maximum: `{'entry': 20, 'exit': 5}` Sharpe 1.09, inside a good region of 23 points
- Share of the grid with Sharpe > 0 and > 50% of the maximum: 100%; connected good region around the chosen point: 23 of 23 points

## Walk-forward (rolling train window)

OOS Sharpe of the stitched test windows 0.93; walk-forward efficiency (mean OOS / mean IS Sharpe) 0.73; parameter stability 67% of moves within one grid step

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2006-09-01..2009-08-31 | 2009-09-01..2010-08-31 | {'entry': 10, 'exit': 5} | 1.31 | 1.43 | +16.5% |
| 2007-09-01..2010-08-31 | 2010-09-01..2011-08-31 | {'entry': 10, 'exit': 5} | 1.60 | 0.63 | +7.5% |
| 2008-09-01..2011-08-31 | 2011-09-01..2012-08-31 | {'entry': 10, 'exit': 5} | 1.34 | 1.07 | +12.2% |
| 2009-09-01..2012-08-31 | 2012-09-01..2013-08-31 | {'entry': 10, 'exit': 5} | 1.04 | -0.89 | -9.1% |
| 2010-09-01..2013-08-31 | 2013-09-01..2014-08-31 | {'entry': 20, 'exit': 15} | 0.71 | 1.36 | +17.6% |
| 2011-09-01..2014-08-31 | 2014-09-01..2015-08-31 | {'entry': 30, 'exit': 15} | 0.95 | 3.00 | +63.8% |
| 2012-09-01..2015-08-31 | 2015-09-01..2016-08-31 | {'entry': 30, 'exit': 20} | 1.72 | 0.63 | +7.2% |
| 2013-09-01..2016-08-31 | 2016-09-01..2017-08-31 | {'entry': 30, 'exit': 20} | 1.68 | 0.24 | +2.5% |
| 2014-09-01..2017-08-31 | 2017-09-01..2018-08-31 | {'entry': 20, 'exit': 15} | 1.60 | -0.42 | -6.2% |
| 2015-09-01..2018-08-31 | 2018-09-01..2019-08-31 | {'entry': 40, 'exit': 5} | 0.74 | -0.77 | -5.3% |
| 2016-09-01..2019-08-31 | 2019-09-01..2020-08-31 | {'entry': 40, 'exit': 5} | 0.25 | 1.63 | +19.4% |
| 2017-09-01..2020-08-31 | 2020-09-01..2021-08-31 | {'entry': 30, 'exit': 5} | 0.88 | -0.97 | -7.5% |
| 2018-09-01..2021-08-31 | 2021-09-01..2022-08-31 | {'entry': 10, 'exit': 5} | 0.29 | 1.04 | +20.0% |
| 2019-09-01..2022-08-31 | 2022-09-01..2023-08-31 | {'entry': 10, 'exit': 5} | 0.78 | 2.30 | +27.0% |
| 2020-09-01..2023-08-31 | 2023-09-01..2024-08-31 | {'entry': 40, 'exit': 30} | 1.09 | 0.06 | +0.9% |
| 2021-09-01..2024-08-31 | 2024-09-01..2025-08-31 | {'entry': 10, 'exit': 5} | 1.23 | 2.27 | +25.2% |

## Walk-forward (anchored train window)

OOS Sharpe of the stitched test windows 0.97; walk-forward efficiency (mean OOS / mean IS Sharpe) 0.83

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2006-09-01..2009-08-31 | 2009-09-01..2010-08-31 | {'entry': 10, 'exit': 5} | 1.31 | 1.43 | +16.5% |
| 2006-09-01..2010-08-31 | 2010-09-01..2011-08-31 | {'entry': 10, 'exit': 5} | 1.34 | 0.63 | +7.5% |
| 2006-09-01..2011-08-31 | 2011-09-01..2012-08-31 | {'entry': 10, 'exit': 5} | 1.19 | 1.07 | +12.2% |
| 2006-09-01..2012-08-31 | 2012-09-01..2013-08-31 | {'entry': 10, 'exit': 5} | 1.17 | -0.89 | -9.1% |
| 2006-09-01..2013-08-31 | 2013-09-01..2014-08-31 | {'entry': 10, 'exit': 5} | 0.90 | 1.19 | +14.2% |
| 2006-09-01..2014-08-31 | 2014-09-01..2015-08-31 | {'entry': 10, 'exit': 5} | 0.94 | 2.35 | +49.6% |
| 2006-09-01..2015-08-31 | 2015-09-01..2016-08-31 | {'entry': 10, 'exit': 5} | 1.17 | 0.84 | +9.7% |
| 2006-09-01..2016-08-31 | 2016-09-01..2017-08-31 | {'entry': 10, 'exit': 5} | 1.14 | 0.20 | +2.1% |
| 2006-09-01..2017-08-31 | 2017-09-01..2018-08-31 | {'entry': 10, 'exit': 5} | 1.07 | 0.64 | +8.7% |
| 2006-09-01..2018-08-31 | 2018-09-01..2019-08-31 | {'entry': 10, 'exit': 5} | 1.03 | -0.48 | -4.9% |
| 2006-09-01..2019-08-31 | 2019-09-01..2020-08-31 | {'entry': 10, 'exit': 5} | 0.93 | 1.70 | +24.3% |
| 2006-09-01..2020-08-31 | 2020-09-01..2021-08-31 | {'entry': 10, 'exit': 5} | 0.99 | -0.97 | -9.3% |
| 2006-09-01..2021-08-31 | 2021-09-01..2022-08-31 | {'entry': 10, 'exit': 5} | 0.89 | 1.04 | +20.0% |
| 2006-09-01..2022-08-31 | 2022-09-01..2023-08-31 | {'entry': 10, 'exit': 5} | 0.90 | 2.30 | +27.0% |
| 2006-09-01..2023-08-31 | 2023-09-01..2024-08-31 | {'entry': 10, 'exit': 5} | 0.97 | 0.67 | +9.3% |
| 2006-09-01..2024-08-31 | 2024-09-01..2025-08-31 | {'entry': 10, 'exit': 5} | 0.96 | 2.27 | +25.2% |

## Monte Carlo

**Trade bootstrap** (5000 resamples of 220 trades, with replacement; intra-trade drawdowns are not visible, so drawdowns are a lower bound). Percentiles p5 / p50 / p95:

- Annual return: +7.2% / +13.0% / +19.5%
- Max drawdown: -37.7% / -21.4% / -13.6%
- Longest underwater, years: 1.2 / 2.4 / 5.4
- Probability of a losing whole period: 0.0%

**Execution noise** (1000 runs: each position change delayed by one bar with probability 1/2, costs x U(1,3), slippage max(1 tick, 0.01 x ATR20)): 100% profitable, median Sharpe 0.92 (p5 0.85), annual return p5 +11.3%, median +12.2%.

**Synthetic markets** (200 paths each; simple close-to-close model, vol-scaled): Sharpe on real data 1.07; block bootstrap (20-day blocks) median 0.69 [p5 0.29, p95 1.04]; i.i.d. bars median 0.01 [p5 -0.32, p95 0.38].
The edge disappears on i.i.d. bars, as it should for a strategy that lives on serial dependence. It also weakens on 20-day blocks.


Costs: Finam 0.45 RUB/contract, exchange fee estimate (TODO-verify) 1.0 RUB, slippage 1 tick per side (stress: max(1 tick, k x ATR20)); rolls pay both legs.
