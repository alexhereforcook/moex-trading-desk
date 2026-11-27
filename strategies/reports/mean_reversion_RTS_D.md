# mean_reversion on RTS (daily)

Version `20f9db7b3d`, parameters `{'window': 20, 'k': 3.0}`, period 2005-09-01 .. 2025-11-12 (instrument min start 2005-09-01; last 12 months locked).

**Verdict: FAIL**

## Protocol

| # | Check | Result | Numbers |
|---|---|---|---|
| 1 | Holdout locked | PASS | data used up to 2025-11-12; holdout locked from 2025-11-13; final run for this version: not yet |
| 2 | Trial log + Deflated Sharpe | **FAIL** | Sharpe -0.21, 200 trials of the idea (all tickers, timeframes, parameters, sizings), trial Sharpe sd 0.44, DSR 0.00 (need >= 0.95) |
| 3 | Walk-forward | **FAIL** | rolling: 8/17 test years positive (47%, need >= 70%), OOS Sharpe -0.16, WFE -0.01 (WARNING < 0.5); parameter stability 69% (need >= 50%), 5 distinct choices; anchored: 59% positive, OOS Sharpe 0.02, WFE nan |
| 4 | Costs (x1 and x2) | **FAIL** | Sharpe gross -0.20, net -0.21, costs x2 -0.21, ATR slippage k=0.01 -0.22 (k=0.03 -0.23); costs 3,606 RUB = 2% of gross P&L; turnover 14 contracts/year |
| 5 | No look-ahead | PASS | 20 random cuts, 0 changed past signals; scale-invariant: True |
| 6 | Parameter robustness | **FAIL** | chosen {'window': 20, 'k': 3.0} (plateau centre, smoothed Sharpe -0.02; AT GRID EDGE in k: the plateau may continue outside the grid); raw max {'window': 30, 'k': 3.0} Sharpe 0.36 ISOLATED PEAK; 1/5 neighbours good (20%); good region around chosen 0 points; 4% of the grid > 0 and > 50% of max; grid -0.61..0.36; 4 points with < 20 trades excluded |
| 7 | Benchmarks | **FAIL** | Sharpe -0.21 vs buy & hold 0.10; random entries (1000 runs) p95 0.37, strategy at p23 |
| 8 | Monte Carlo | **FAIL** | execution noise (1000 runs): 0% profitable, median Sharpe -0.26, p5 annual return -1.7% (need > 0); trade bootstrap (5000): p95 drawdown 68% of capital (limit 30%); synthetic Sharpe real -0.27, 20-day blocks -0.06, iid -0.00 |

## Metrics

Sizing: 12% annual volatility target on a fixed 1,000,000 RUB account (not compounded), whole contracts from the trailing 60-day RUB volatility of one contract, notional capped at 3x the account. Drawdowns are in % of the account.
Margin: approximated as today's ISS margin/value ratio (15.6%); ISS has no margin history.

| | Strategy | Buy & hold |
|---|---|---|
| Annual return | -1.1% | +1.4% |
| Volatility | 5.3% | 13.1% |
| Sharpe | -0.21 | 0.10 |
| Sortino | -0.28 | 0.14 |
| Max drawdown | -43.6% | -60.5% |
| Margin used, avg / max % of account | 7% / 16% | 8% / 19% |
| Longest underwater, years | 19.8 (2006-01-10 .. 2025-11-12) | 8.8 |
| Round trips | 27 | 1 |
| Hit rate | 52% | - |
| Avg holding, bars | 18.1 | - |
| Turnover, contracts/year | 14 | 47 |
| Net P&L, RUB | -220,671 | 274,222 |
| Costs, RUB | 3,606 | 11,512 |
| Sharpe with costs x2 | -0.21 | - |
| Sharpe, ATR slippage k=0.01 / k=0.03 | -0.22 / -0.23 | - |
| Max DD, ATR slippage k=0.01 / k=0.03 | -44.1% / -45.6% | - |

![equity](mean_reversion_RTS_D.png)

Main chart: the walk-forward out-of-sample curve (only test windows, parameters picked on the preceding train window). The in-sample full-period curve is shown for reference only.

## By regime

Regimes with fewer than 30 trades are marked LOW SAMPLE: their Sharpe means little.

| Regime | Days | Trades | Sharpe | Return | Max DD | Note |
|---|---|---|---|---|---|---|
| R1 pre-float | 2276 | 12 | -0.43 | -21.7% | -27.7% | LOW SAMPLE |
| R2 float | 1840 | 11 | -0.13 | -5.8% | -19.9% | LOW SAMPLE |
| R3 sanctions | 588 | 2 | 0.62 | +4.7% | -2.8% | LOW SAMPLE |
| R4 no USD | 349 | 2 | 0.16 | +0.9% | -6.0% | LOW SAMPLE |

## Attribution

Total net P&L -220,671 RUB. Time in market: long 5%, short 4%. Correlation of daily returns with buy & hold: +0.09.

| Side | Trades | P&L, RUB | Share | Hit rate |
|---|---|---|---|---|
| long | 17 | -9,087 | 4% | 71% |
| short | 10 | -211,584 | 96% | 20% |

| Period | Days | P&L, RUB | Share |
|---|---|---|---|
| 2008 crisis | 141 | -116,064 | 53% |
| 2014 ruble crisis | 79 | 0 | -0% |
| 2020 COVID | 43 | -79,262 | 36% |
| 2022 shock | 66 | 28,394 | -13% |
| all crises | 329 | -166,933 | 76% |
| outside crises | 4724 | -53,738 | 24% |

- Sharpe outside crisis windows: **-0.06**; inside: -1.16
- Top 5 trades = -81% of P&L; without them -400,009 RUB, Sharpe -0.39
- Top 10 trades = -133% of P&L; without them -512,055 RUB, Sharpe -0.53
- Longest time without a new equity high: **19.8 years** (2006-01-10 .. 2025-11-12)

Best trades:

| Entry | Direction | Bars | P&L, RUB |
|---|---|---|---|
| 2020-10-29 | long | 5 | 42,372 |
| 2012-09-17 | short | 8 | 37,243 |
| 2024-10-29 | long | 9 | 36,136 |
| 2021-07-20 | long | 7 | 33,873 |
| 2024-02-22 | long | 4 | 29,804 |

## Parameter plateau

![grid](mean_reversion_RTS_D_grid.png)

- Chosen (plateau centre, max of Sharpe averaged over +-1 grid step): `{'window': 20, 'k': 3.0}`, smoothed Sharpe -0.02, raw -0.21 — **at the grid edge** (k): the plateau may continue outside the tested range, and widening the grid now would be fitting to what we have seen
- Raw maximum: `{'window': 30, 'k': 3.0}` Sharpe 0.36 — **isolated peak**
- Share of the grid with Sharpe > 0 and > 50% of the maximum: 4%; connected good region around the chosen point: 0 of 25 points

## Walk-forward (rolling train window)

OOS Sharpe of the stitched test windows -0.16; walk-forward efficiency (mean OOS / mean IS Sharpe) -0.01 — below 0.5, warning; parameter stability 69% of moves within one grid step

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2005-09-01..2008-08-31 | 2008-09-01..2009-08-31 | {'window': 80, 'k': 2.5} | 0.04 | -0.81 | -9.5% |
| 2006-09-01..2009-08-31 | 2009-09-01..2010-08-31 | {'window': 80, 'k': 2.5} | 0.03 | 0.71 | +5.9% |
| 2007-09-01..2010-08-31 | 2010-09-01..2011-08-31 | {'window': 80, 'k': 2.5} | -0.00 | -0.21 | -1.8% |
| 2008-09-01..2011-08-31 | 2011-09-01..2012-08-31 | {'window': 20, 'k': 3.0} | -0.52 | -0.85 | -3.2% |
| 2009-09-01..2012-08-31 | 2012-09-01..2013-08-31 | {'window': 50, 'k': 2.5} | -0.25 | 0.54 | +3.2% |
| 2010-09-01..2013-08-31 | 2013-09-01..2014-08-31 | {'window': 20, 'k': 3.0} | -0.05 | 0.54 | +2.2% |
| 2011-09-01..2014-08-31 | 2014-09-01..2015-08-31 | {'window': 20, 'k': 3.0} | 0.26 | 0.00 | +0.0% |
| 2012-09-01..2015-08-31 | 2015-09-01..2016-08-31 | {'window': 20, 'k': 3.0} | 0.76 | 0.02 | +0.1% |
| 2013-09-01..2016-08-31 | 2016-09-01..2017-08-31 | {'window': 20, 'k': 3.0} | 0.23 | 0.00 | +0.0% |
| 2014-09-01..2017-08-31 | 2017-09-01..2018-08-31 | {'window': 20, 'k': 3.0} | 0.01 | 0.03 | +0.2% |
| 2015-09-01..2018-08-31 | 2018-09-01..2019-08-31 | {'window': 30, 'k': 3.0} | 0.38 | -0.20 | -0.8% |
| 2016-09-01..2019-08-31 | 2019-09-01..2020-08-31 | {'window': 80, 'k': 2.5} | 0.20 | -0.53 | -6.2% |
| 2017-09-01..2020-08-31 | 2020-09-01..2021-08-31 | {'window': 80, 'k': 2.0} | -0.02 | -0.61 | -6.4% |
| 2018-09-01..2021-08-31 | 2021-09-01..2022-08-31 | {'window': 80, 'k': 2.5} | -0.39 | -0.71 | -8.7% |
| 2019-09-01..2022-08-31 | 2022-09-01..2023-08-31 | {'window': 20, 'k': 3.0} | -0.22 | 0.54 | +1.7% |
| 2020-09-01..2023-08-31 | 2023-09-01..2024-08-31 | {'window': 20, 'k': 3.0} | 1.11 | 1.32 | +3.0% |
| 2021-09-01..2024-08-31 | 2024-09-01..2025-08-31 | {'window': 20, 'k': 3.0} | 0.84 | 0.19 | +1.1% |

## Walk-forward (anchored train window)

OOS Sharpe of the stitched test windows 0.02; walk-forward efficiency (mean OOS / mean IS Sharpe) nan — below 0.5, warning

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2005-09-01..2008-08-31 | 2008-09-01..2009-08-31 | {'window': 80, 'k': 2.5} | 0.04 | -0.81 | -9.5% |
| 2005-09-01..2009-08-31 | 2009-09-01..2010-08-31 | {'window': 80, 'k': 2.5} | -0.21 | 0.71 | +5.9% |
| 2005-09-01..2010-08-31 | 2010-09-01..2011-08-31 | {'window': 80, 'k': 2.5} | -0.05 | -0.21 | -1.8% |
| 2005-09-01..2011-08-31 | 2011-09-01..2012-08-31 | {'window': 80, 'k': 2.5} | -0.08 | -0.10 | -0.8% |
| 2005-09-01..2012-08-31 | 2012-09-01..2013-08-31 | {'window': 80, 'k': 2.5} | -0.08 | 2.22 | +12.1% |
| 2005-09-01..2013-08-31 | 2013-09-01..2014-08-31 | {'window': 80, 'k': 2.5} | 0.10 | -0.34 | -3.8% |
| 2005-09-01..2014-08-31 | 2014-09-01..2015-08-31 | {'window': 80, 'k': 2.5} | 0.04 | 1.05 | +10.5% |
| 2005-09-01..2015-08-31 | 2015-09-01..2016-08-31 | {'window': 80, 'k': 2.5} | 0.15 | 0.32 | +2.3% |
| 2005-09-01..2016-08-31 | 2016-09-01..2017-08-31 | {'window': 80, 'k': 2.5} | 0.16 | 0.09 | +0.6% |
| 2005-09-01..2017-08-31 | 2017-09-01..2018-08-31 | {'window': 80, 'k': 2.5} | 0.16 | 0.16 | +1.9% |
| 2005-09-01..2018-08-31 | 2018-09-01..2019-08-31 | {'window': 80, 'k': 2.5} | 0.16 | 0.40 | +2.6% |
| 2005-09-01..2019-08-31 | 2019-09-01..2020-08-31 | {'window': 80, 'k': 2.5} | 0.17 | -0.53 | -6.2% |
| 2005-09-01..2020-08-31 | 2020-09-01..2021-08-31 | {'window': 80, 'k': 2.5} | 0.11 | -0.82 | -7.3% |
| 2005-09-01..2021-08-31 | 2021-09-01..2022-08-31 | {'window': 80, 'k': 2.5} | 0.05 | -0.71 | -8.7% |
| 2005-09-01..2022-08-31 | 2022-09-01..2023-08-31 | {'window': 20, 'k': 3.0} | -0.30 | 0.54 | +1.7% |
| 2005-09-01..2023-08-31 | 2023-09-01..2024-08-31 | {'window': 20, 'k': 3.0} | -0.27 | 1.32 | +3.0% |
| 2005-09-01..2024-08-31 | 2024-09-01..2025-08-31 | {'window': 20, 'k': 3.0} | -0.23 | 0.19 | +1.1% |

## Monte Carlo

**Trade bootstrap** (5000 resamples of 27 trades, with replacement; intra-trade drawdowns are not visible, so drawdowns are a lower bound). Percentiles p5 / p50 / p95:

- Annual return: -3.1% / -1.0% / +0.7%
- Max drawdown: -67.6% / -31.3% / -11.3%
- Longest underwater, years: 5.8 / 15.8 / 22.4
- Probability of a losing whole period: 82.7%

**Execution noise** (1000 runs: each position change delayed by one bar with probability 1/2, costs x U(1,3), slippage max(1 tick, 0.01 x ATR20)): 0% profitable, median Sharpe -0.26 (p5 -0.32), annual return p5 -1.7%, median -1.4%.

**Synthetic markets** (200 paths each; simple close-to-close model, vol-scaled): Sharpe on real data -0.27; block bootstrap (20-day blocks) median -0.06 [p5 -0.40, p95 0.28]; i.i.d. bars median -0.00 [p5 -0.44, p95 0.33].
The edge disappears on i.i.d. bars, as it should for a strategy that lives on serial dependence. It also weakens on 20-day blocks.


Costs: Finam 0.45 RUB/contract, exchange fee estimate (TODO-verify) 2.0 RUB, slippage 1 tick per side (stress: max(1 tick, k x ATR20)); rolls pay both legs.
