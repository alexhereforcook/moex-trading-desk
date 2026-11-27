# donchian on Si (hourly)

Version `87e11f4a28`, parameters `{'entry': 40, 'exit': 20}`, period 2011-12-19 .. 2025-11-12 (instrument min start 2006-09-01; last 12 months locked).

**Verdict: FAIL**

## Protocol

| # | Check | Result | Numbers |
|---|---|---|---|
| 1 | Holdout locked | PASS | data used up to 2025-11-12; holdout locked from 2025-11-13; final run for this version: done |
| 2 | Trial log + Deflated Sharpe | **FAIL** | Sharpe 1.23, 184 trials of the idea (all tickers, timeframes, parameters, sizings), trial Sharpe sd 0.36, DSR 0.81 (need >= 0.95) |
| 3 | Walk-forward | PASS | rolling: 9/10 test years positive (90%, need >= 70%), OOS Sharpe 0.83, WFE 0.60; parameter stability 78% (need >= 50%), 4 distinct choices; anchored: 90% positive, OOS Sharpe 0.81, WFE 0.55 |
| 4 | Costs (x1 and x2) | PASS | Sharpe gross 1.27, net 1.23, costs x2 1.18, ATR slippage k=0.01 1.13 (k=0.03 0.92); costs 66,385 RUB = 3% of gross P&L; turnover 1953 contracts/year |
| 5 | No look-ahead | PASS | 20 random cuts, 0 changed past signals; scale-invariant: True |
| 6 | Parameter robustness | PASS | chosen {'entry': 40, 'exit': 20} (plateau centre, smoothed Sharpe 1.17); raw max {'entry': 40, 'exit': 15} Sharpe 1.28; 7/7 neighbours good (100%); good region around chosen 23 points; 100% of the grid > 0 and > 50% of max; grid 0.89..1.28 |
| 7 | Benchmarks | PASS | Sharpe 1.23 vs buy & hold 0.42; random entries (1000 runs) p95 0.45, strategy at p100 |
| 8 | Monte Carlo | PASS | execution noise (1000 runs): 100% profitable, median Sharpe 0.98, p5 annual return +10.4% (need > 0); trade bootstrap (5000): p95 drawdown 24% of capital (limit 30%); synthetic Sharpe real 1.22, 20-day blocks 1.02, iid 0.02 |

## Metrics

Sizing: 12% annual volatility target on a fixed 1,000,000 RUB account (not compounded), whole contracts from the trailing 60-day RUB volatility of one contract, notional capped at 3x the account. Drawdowns are in % of the account.
Margin: approximated as today's ISS margin/value ratio (15.7%); ISS has no margin history.

| | Strategy | Buy & hold |
|---|---|---|
| Annual return | +14.8% | +5.9% |
| Volatility | 12.1% | 14.0% |
| Sharpe | 1.23 | 0.42 |
| Sortino | 2.08 | 0.66 |
| Max drawdown | -13.6% | -42.5% |
| Margin used, avg / max % of account | 16% / 39% | 16% / 39% |
| Longest underwater, years | 1.2 (2016-12-13 .. 2018-02-08) | 6.1 |
| Round trips | 684 | 1 |
| Hit rate | 44% | - |
| Avg holding, bars | 52.8 | - |
| Turnover, contracts/year | 1953 | 219 |
| Net P&L, RUB | 2,051,157 | 818,217 |
| Costs, RUB | 66,385 | 7,453 |
| Sharpe with costs x2 | 1.18 | - |
| Sharpe, ATR slippage k=0.01 / k=0.03 | 1.13 / 0.92 | - |
| Max DD, ATR slippage k=0.01 / k=0.03 | -14.2% / -15.7% | - |

![equity](donchian_Si_H.png)

Main chart: the walk-forward out-of-sample curve (only test windows, parameters picked on the preceding train window). The in-sample full-period curve is shown for reference only.

## By regime

Regimes with fewer than 30 trades are marked LOW SAMPLE: their Sharpe means little.

| Regime | Days | Trades | Sharpe | Return | Max DD | Note |
|---|---|---|---|---|---|---|
| R1 pre-float | 720 | 121 | 1.46 | +58.1% | -7.6% |  |
| R2 float | 1840 | 378 | 1.15 | +174.3% | -11.5% |  |
| R3 sanctions | 587 | 109 | 1.24 | +37.7% | -11.1% |  |
| R4 no USD | 349 | 76 | 1.17 | +17.8% | -12.8% |  |

## Attribution

Total net P&L 2,051,157 RUB. Time in market: long 36%, short 36%. Correlation of daily returns with buy & hold: +0.28.

| Side | Trades | P&L, RUB | Share | Hit rate |
|---|---|---|---|---|
| long | 336 | 1,441,722 | 70% | 43% |
| short | 348 | 609,435 | 30% | 46% |

| Period | Days | P&L, RUB | Share |
|---|---|---|---|
| 2008 crisis | 0 | 0 | 0% |
| 2014 ruble crisis | 79 | 237,990 | 12% |
| 2020 COVID | 43 | 66,931 | 3% |
| 2022 shock | 65 | 187,769 | 9% |
| all crises | 187 | 492,690 | 24% |
| outside crises | 3309 | 1,558,467 | 76% |

- Sharpe outside crisis windows: **1.07**; inside: 2.86
- Top 5 trades = 29% of P&L; without them 1,456,875 RUB, Sharpe 0.96
- Top 10 trades = 47% of P&L; without them 1,084,087 RUB, Sharpe 0.75
- Longest time without a new equity high: **1.2 years** (2016-12-13 .. 2018-02-08)

Best trades:

| Entry | Direction | Bars | P&L, RUB |
|---|---|---|---|
| 2014-11-26 | long | 222 | 218,211 |
| 2012-05-23 | long | 137 | 109,704 |
| 2024-11-13 | long | 186 | 97,648 |
| 2014-01-14 | long | 220 | 87,641 |
| 2018-04-06 | long | 53 | 80,778 |

## Parameter plateau

![grid](donchian_Si_H_grid.png)

- Chosen (plateau centre, max of Sharpe averaged over +-1 grid step): `{'entry': 40, 'exit': 20}`, smoothed Sharpe 1.17, raw 1.23
- Raw maximum: `{'entry': 40, 'exit': 15}` Sharpe 1.28, inside a good region of 23 points
- Share of the grid with Sharpe > 0 and > 50% of the maximum: 100%; connected good region around the chosen point: 23 of 23 points

## Walk-forward (rolling train window)

OOS Sharpe of the stitched test windows 0.83; walk-forward efficiency (mean OOS / mean IS Sharpe) 0.60; parameter stability 78% of moves within one grid step

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2011-12-19..2014-12-18 | 2014-12-19..2015-12-18 | {'entry': 10, 'exit': 5} | 2.09 | 0.48 | +5.0% |
| 2012-12-19..2015-12-18 | 2015-12-19..2016-12-18 | {'entry': 10, 'exit': 5} | 1.97 | 0.64 | +6.6% |
| 2013-12-19..2016-12-18 | 2016-12-19..2017-12-18 | {'entry': 20, 'exit': 5} | 1.77 | 0.35 | +2.9% |
| 2014-12-19..2017-12-18 | 2017-12-19..2018-12-18 | {'entry': 10, 'exit': 5} | 0.42 | 0.70 | +9.0% |
| 2015-12-19..2018-12-18 | 2018-12-19..2019-12-18 | {'entry': 10, 'exit': 5} | 0.50 | 0.20 | +2.0% |
| 2016-12-19..2019-12-18 | 2019-12-19..2020-12-18 | {'entry': 80, 'exit': 20} | 1.20 | 1.38 | +15.8% |
| 2017-12-19..2020-12-18 | 2020-12-19..2021-12-18 | {'entry': 80, 'exit': 20} | 1.59 | -0.27 | -2.5% |
| 2018-12-19..2021-12-18 | 2021-12-19..2022-12-18 | {'entry': 80, 'exit': 20} | 1.10 | 1.16 | +13.4% |
| 2019-12-19..2022-12-18 | 2022-12-19..2023-12-18 | {'entry': 40, 'exit': 20} | 1.10 | 2.17 | +25.3% |
| 2020-12-19..2023-12-18 | 2023-12-19..2024-12-18 | {'entry': 40, 'exit': 20} | 1.26 | 1.05 | +14.0% |

## Walk-forward (anchored train window)

OOS Sharpe of the stitched test windows 0.81; walk-forward efficiency (mean OOS / mean IS Sharpe) 0.55

| Train | Test | Params picked | Train Sharpe | Test Sharpe | Test return |
|---|---|---|---|---|---|
| 2011-12-19..2014-12-18 | 2014-12-19..2015-12-18 | {'entry': 10, 'exit': 5} | 2.09 | 0.48 | +5.0% |
| 2011-12-19..2015-12-18 | 2015-12-19..2016-12-18 | {'entry': 20, 'exit': 5} | 1.85 | 1.01 | +9.2% |
| 2011-12-19..2016-12-18 | 2016-12-19..2017-12-18 | {'entry': 10, 'exit': 5} | 1.55 | 0.11 | +1.1% |
| 2011-12-19..2017-12-18 | 2017-12-19..2018-12-18 | {'entry': 10, 'exit': 5} | 1.34 | 0.70 | +9.0% |
| 2011-12-19..2018-12-18 | 2018-12-19..2019-12-18 | {'entry': 10, 'exit': 5} | 1.24 | 0.20 | +2.0% |
| 2011-12-19..2019-12-18 | 2019-12-19..2020-12-18 | {'entry': 40, 'exit': 30} | 1.15 | 1.36 | +19.9% |
| 2011-12-19..2020-12-18 | 2020-12-19..2021-12-18 | {'entry': 40, 'exit': 30} | 1.17 | -0.65 | -7.5% |
| 2011-12-19..2021-12-18 | 2021-12-19..2022-12-18 | {'entry': 30, 'exit': 20} | 1.17 | 1.37 | +17.8% |
| 2011-12-19..2022-12-18 | 2022-12-19..2023-12-18 | {'entry': 40, 'exit': 20} | 1.23 | 2.17 | +25.3% |
| 2011-12-19..2023-12-18 | 2023-12-19..2024-12-18 | {'entry': 40, 'exit': 20} | 1.31 | 1.05 | +14.0% |

## Monte Carlo

**Trade bootstrap** (5000 resamples of 684 trades, with replacement; intra-trade drawdowns are not visible, so drawdowns are a lower bound). Percentiles p5 / p50 / p95:

- Annual return: +9.1% / +14.7% / +20.7%
- Max drawdown: -24.3% / -14.8% / -9.9%
- Longest underwater, years: 0.8 / 1.5 / 3.2
- Probability of a losing whole period: 0.0%

**Execution noise** (1000 runs: each position change delayed by one bar with probability 1/2, costs x U(1,3), slippage max(1 tick, 0.01 x ATR20)): 100% profitable, median Sharpe 0.98 (p5 0.86), annual return p5 +10.4%, median +12.6%.

**Synthetic markets** (200 paths each; simple close-to-close model, vol-scaled): Sharpe on real data 1.22; block bootstrap (20-day blocks) median 1.02 [p5 0.58, p95 1.41]; i.i.d. bars median 0.02 [p5 -0.47, p95 0.45].
The edge disappears on i.i.d. bars, as it should for a strategy that lives on serial dependence. It does not weaken on 20-day blocks: the dependence it uses is shorter than 20 days (blocks keep it).


Costs: Finam 0.45 RUB/contract, exchange fee estimate (TODO-verify) 1.0 RUB, slippage 1 tick per side (stress: max(1 tick, k x ATR20)); rolls pay both legs.
