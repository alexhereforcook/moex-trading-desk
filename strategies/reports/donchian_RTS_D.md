# donchian on RTS (daily)

Version `87e11f4a28`, parameters `{'entry': 10, 'exit': 5}`, period 2005-09-01 .. 2025-11-12 (instrument min start 2005-09-01; last 12 months locked).

**Verdict: FAIL**

## Protocol

| # | Check | Result | Numbers |
|---|---|---|---|
| 1 | Holdout locked | PASS | data used up to 2025-11-12; holdout locked from 2025-11-13; final run for this version: not yet |
| 2 | Trial log + Deflated Sharpe | **FAIL** | Sharpe 0.44, 184 trials of the idea (all tickers, timeframes, parameters, sizings), trial Sharpe sd 0.36, DSR 0.01 (need >= 0.95) |
| 3 | Walk-forward | **FAIL** | rolling: 11/17 test years positive (65%, need >= 70%), OOS Sharpe 0.33, WFE 0.44 (WARNING < 0.5); parameter stability 56% (need >= 50%), 5 distinct choices; anchored: 59% positive, OOS Sharpe 0.32, WFE 0.49 |
| 4 | Costs (x1 and x2) | PASS | Sharpe gross 0.46, net 0.44, costs x2 0.43, ATR slippage k=0.01 0.42 (k=0.03 0.35); costs 34,027 RUB = 3% of gross P&L; turnover 138 contracts/year |
| 5 | No look-ahead | PASS | 20 random cuts, 0 changed past signals; scale-invariant: True |
| 6 | Parameter robustness | PASS | chosen {'entry': 10, 'exit': 5} (plateau centre, smoothed Sharpe 0.48; AT GRID EDGE in entry, exit: the plateau may continue outside the grid); raw max {'entry': 20, 'exit': 10} Sharpe 0.54; 2/2 neighbours good (100%); good region around chosen 16 points; 70% of the grid > 0 and > 50% of max; grid 0.12..0.54 |
| 7 | Benchmarks | PASS | Sharpe 0.44 vs buy & hold 0.10; random entries (1000 runs) p95 0.39, strategy at p97 |
| 8 | Monte Carlo | **FAIL** | execution noise (1000 runs): 100% profitable, median Sharpe 0.36, p5 annual return +3.4% (need > 0); trade bootstrap (5000): p95 drawdown 53% of capital (limit 30%); synthetic Sharpe real 0.51, 20-day blocks 0.30, iid 0.01 |

## Metrics

Sizing: 12% annual volatility target on a fixed 1,000,000 RUB account (not compounded), whole contracts from the trailing 60-day RUB volatility of one contract, notional capped at 3x the account. Drawdowns are in % of the account.
Margin: approximated as today's ISS margin/value ratio (15.6%); ISS has no margin history.

| | Strategy | Buy & hold |
|---|---|---|
| Annual return | +5.3% | +1.4% |
| Volatility | 11.9% | 13.1% |
| Sharpe | 0.44 | 0.10 |
| Sortino | 0.67 | 0.14 |
| Max drawdown | -29.0% | -60.5% |
| Margin used, avg / max % of account | 8% / 19% | 8% / 19% |
| Longest underwater, years | 4.9 (2014-12-16 .. 2019-10-24) | 8.8 |
| Round trips | 259 | 1 |
| Hit rate | 44% | - |
| Avg holding, bars | 15.3 | - |
| Turnover, contracts/year | 138 | 47 |
| Net P&L, RUB | 1,063,230 | 274,222 |
| Costs, RUB | 34,027 | 11,512 |
| Sharpe with costs x2 | 0.43 | - |
| Sharpe, ATR slippage k=0.01 / k=0.03 | 0.42 / 0.35 | - |
| Max DD, ATR slippage k=0.01 / k=0.03 | -29.3% / -30.2% | - |

![equity](donchian_RTS_D.png)

Main chart: the walk-forward out-of-sample curve (only test windows, parameters picked on the preceding train window). The in-sample full-period curve is shown for reference only.

## By regime

Regimes with fewer than 30 trades are marked LOW SAMPLE: their Sharpe means little.

| Regime | Days | Trades | Sharpe | Return | Max DD | Note |
|---|---|---|---|---|---|---|
| R1 pre-float | 2276 | 114 | 0.58 | +75.1% | -25.7% |  |
| R2 float | 1840 | 100 | 0.40 | +35.9% | -21.2% |  |
| R3 sanctions | 588 | 26 | 0.02 | -0.8% | -15.1% | LOW SAMPLE |
| R4 no USD | 349 | 19 | 0.43 | +6.4% | -15.1% | LOW SAMPLE |

## Attribution

Total net P&L 1,063,230 RUB. Time in market: long 43%, short 35%. Correlation of daily returns with buy & hold: -0.13.

| Side | Trades | P&L, RUB | Share | Hit rate |
|---|---|---|---|---|
| long | 133 | 678,178 | 64% | 47% |
| short | 126 | 385,052 | 36% | 40% |

| Period | Days | P&L, RUB | Share |
|---|---|---|---|
| 2008 crisis | 141 | 138,796 | 13% |
| 2014 ruble crisis | 79 | 11,869 | 1% |
| 2020 COVID | 43 | 75,893 | 7% |
| 2022 shock | 66 | 71,609 | 7% |
| all crises | 329 | 298,167 | 28% |
| outside crises | 4724 | 765,063 | 72% |

- Sharpe outside crisis windows: **0.35**; inside: 1.38
- Top 5 trades = 73% of P&L; without them 275,623 RUB, Sharpe 0.12
- Top 10 trades = 112% of P&L; without them -141,056 RUB, Sharpe -0.07
- Longest time without a new equity high: **4.9 years** (2014-12-16 .. 2019-10-24)

Best trades:

| Entry | Direction | Bars | P&L, RUB |
|---|---|---|---|
| 2008-07-25 | short | 70 | 200,907 |
| 2020-01-28 | short | 40 | 195,159 |
| 2005-11-18 | long | 70 | 162,709 |
| 2014-12-01 | short | 16 | 113,978 |
| 2024-12-24 | long | 45 | 103,806 |

## Parameter plateau

![grid](donchian_RTS_D_grid.png)

- Chosen (plateau centre, max of Sharpe averaged over +-1 grid step): `{'entry': 10, 'exit': 5}`, smoothed Sharpe 0.48, raw 0.44 — **at the grid edge** (entry, exit): the plateau may continue outside the tested range, and widening the grid now would be fitting to what we have seen
- Raw maximum: `{'entry': 20, 'exit': 10}` Sharpe 0.54, inside a good region of 16 points
- Share of the grid with Sharpe > 0 and > 50% of the maximum: 70%; connected good region around the chosen point: 16 of 23 points

## Walk-forward (rolling train window)

OOS Sharpe of the stitched test windows 0.33; walk-forward efficiency (mean OOS / mean IS Sharpe) 0.44 — below 0.5, warning; parameter stability 56% of moves within one grid step

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2005-09-01..2008-08-31 | 2008-09-01..2009-08-31 | {'entry': 10, 'exit': 5} | 0.60 | 1.27 | +15.9% |
| 2006-09-01..2009-08-31 | 2009-09-01..2010-08-31 | {'entry': 10, 'exit': 5} | 0.63 | 0.35 | +4.0% |
| 2007-09-01..2010-08-31 | 2010-09-01..2011-08-31 | {'entry': 10, 'exit': 5} | 1.24 | 0.67 | +8.0% |
| 2008-09-01..2011-08-31 | 2011-09-01..2012-08-31 | {'entry': 20, 'exit': 15} | 0.77 | 0.36 | +3.5% |
| 2009-09-01..2012-08-31 | 2012-09-01..2013-08-31 | {'entry': 20, 'exit': 15} | 0.35 | 0.09 | +1.0% |
| 2010-09-01..2013-08-31 | 2013-09-01..2014-08-31 | {'entry': 20, 'exit': 15} | 0.40 | 0.61 | +7.9% |
| 2011-09-01..2014-08-31 | 2014-09-01..2015-08-31 | {'entry': 10, 'exit': 5} | 0.38 | 0.11 | +1.6% |
| 2012-09-01..2015-08-31 | 2015-09-01..2016-08-31 | {'entry': 20, 'exit': 15} | 0.74 | -0.08 | -0.9% |
| 2013-09-01..2016-08-31 | 2016-09-01..2017-08-31 | {'entry': 30, 'exit': 20} | 1.07 | 1.18 | +12.0% |
| 2014-09-01..2017-08-31 | 2017-09-01..2018-08-31 | {'entry': 40, 'exit': 30} | 1.22 | -0.52 | -7.2% |
| 2015-09-01..2018-08-31 | 2018-09-01..2019-08-31 | {'entry': 30, 'exit': 5} | 0.30 | -0.25 | -2.0% |
| 2016-09-01..2019-08-31 | 2019-09-01..2020-08-31 | {'entry': 10, 'exit': 5} | 0.20 | 2.38 | +30.9% |
| 2017-09-01..2020-08-31 | 2020-09-01..2021-08-31 | {'entry': 10, 'exit': 5} | 1.14 | -0.72 | -7.4% |
| 2018-09-01..2021-08-31 | 2021-09-01..2022-08-31 | {'entry': 10, 'exit': 5} | 0.83 | 1.13 | +15.9% |
| 2019-09-01..2022-08-31 | 2022-09-01..2023-08-31 | {'entry': 10, 'exit': 5} | 1.04 | -0.66 | -7.2% |
| 2020-09-01..2023-08-31 | 2023-09-01..2024-08-31 | {'entry': 40, 'exit': 30} | 0.20 | -0.86 | -10.1% |
| 2021-09-01..2024-08-31 | 2024-09-01..2025-08-31 | {'entry': 10, 'exit': 5} | 0.48 | 0.02 | +0.2% |

## Walk-forward (anchored train window)

OOS Sharpe of the stitched test windows 0.32; walk-forward efficiency (mean OOS / mean IS Sharpe) 0.49 — below 0.5, warning

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2005-09-01..2008-08-31 | 2008-09-01..2009-08-31 | {'entry': 10, 'exit': 5} | 0.60 | 1.27 | +15.9% |
| 2005-09-01..2009-08-31 | 2009-09-01..2010-08-31 | {'entry': 10, 'exit': 5} | 0.77 | 0.35 | +4.0% |
| 2005-09-01..2010-08-31 | 2010-09-01..2011-08-31 | {'entry': 10, 'exit': 5} | 0.69 | 0.67 | +8.0% |
| 2005-09-01..2011-08-31 | 2011-09-01..2012-08-31 | {'entry': 10, 'exit': 5} | 0.69 | -0.12 | -1.2% |
| 2005-09-01..2012-08-31 | 2012-09-01..2013-08-31 | {'entry': 10, 'exit': 5} | 0.59 | -0.05 | -0.6% |
| 2005-09-01..2013-08-31 | 2013-09-01..2014-08-31 | {'entry': 10, 'exit': 5} | 0.51 | 1.15 | +14.9% |
| 2005-09-01..2014-08-31 | 2014-09-01..2015-08-31 | {'entry': 10, 'exit': 5} | 0.59 | 0.11 | +1.6% |
| 2005-09-01..2015-08-31 | 2015-09-01..2016-08-31 | {'entry': 20, 'exit': 15} | 0.68 | -0.08 | -0.9% |
| 2005-09-01..2016-08-31 | 2016-09-01..2017-08-31 | {'entry': 20, 'exit': 15} | 0.62 | 0.63 | +7.0% |
| 2005-09-01..2017-08-31 | 2017-09-01..2018-08-31 | {'entry': 20, 'exit': 15} | 0.62 | -0.45 | -5.9% |
| 2005-09-01..2018-08-31 | 2018-09-01..2019-08-31 | {'entry': 20, 'exit': 15} | 0.53 | -0.18 | -2.1% |
| 2005-09-01..2019-08-31 | 2019-09-01..2020-08-31 | {'entry': 20, 'exit': 15} | 0.48 | 0.76 | +10.7% |
| 2005-09-01..2020-08-31 | 2020-09-01..2021-08-31 | {'entry': 10, 'exit': 5} | 0.54 | -0.72 | -7.4% |
| 2005-09-01..2021-08-31 | 2021-09-01..2022-08-31 | {'entry': 20, 'exit': 15} | 0.51 | 1.34 | +18.5% |
| 2005-09-01..2022-08-31 | 2022-09-01..2023-08-31 | {'entry': 10, 'exit': 5} | 0.52 | -0.66 | -7.2% |
| 2005-09-01..2023-08-31 | 2023-09-01..2024-08-31 | {'entry': 10, 'exit': 5} | 0.46 | 0.76 | +9.3% |
| 2005-09-01..2024-08-31 | 2024-09-01..2025-08-31 | {'entry': 10, 'exit': 5} | 0.47 | 0.02 | +0.2% |

## Monte Carlo

**Trade bootstrap** (5000 resamples of 259 trades, with replacement; intra-trade drawdowns are not visible, so drawdowns are a lower bound). Percentiles p5 / p50 / p95:

- Annual return: +1.0% / +5.2% / +9.9%
- Max drawdown: -52.7% / -28.5% / -17.2%
- Longest underwater, years: 2.2 / 5.0 / 12.0
- Probability of a losing whole period: 2.1%

**Execution noise** (1000 runs: each position change delayed by one bar with probability 1/2, costs x U(1,3), slippage max(1 tick, 0.01 x ATR20)): 100% profitable, median Sharpe 0.36 (p5 0.29), annual return p5 +3.4%, median +4.3%.

**Synthetic markets** (200 paths each; simple close-to-close model, vol-scaled): Sharpe on real data 0.51; block bootstrap (20-day blocks) median 0.30 [p5 -0.11, p95 0.60]; i.i.d. bars median 0.01 [p5 -0.33, p95 0.42].
The edge disappears on i.i.d. bars, as it should for a strategy that lives on serial dependence. It also weakens on 20-day blocks.


Costs: Finam 0.45 RUB/contract, exchange fee estimate (TODO-verify) 2.0 RUB, slippage 1 tick per side (stress: max(1 tick, k x ATR20)); rolls pay both legs.
