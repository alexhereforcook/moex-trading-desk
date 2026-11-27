# Trend portfolio: Donchian 40/20 on Si, CNY, BR, GOLD, RTS, MIX (hourly)

Idea I-003 (`strategies/IDEAS.md`, family `trend`). Version `7c54319a63`, parameters {'entry': 40, 'exit': 20} (from Donchian Si H, not refitted), period 2011-12-19 .. 2025-11-12 (pre-holdout only; holdout locked from 2025-11-13, data after 2026-11-15 is the reserve for the next holdout).

Sizing: unit position 1/sigma per instrument (trailing 60-day RUB vol of one contract), portfolio multiplier = 12% x account / max(ex-ante vol, 1) with the trailing 60-day correlation of daily contract changes, notional cap 3x, whole contracts, 1M RUB account. Instrument start dates: Si 2011-12-19, CNY 2022-05-04, BR 2011-12-19, GOLD 2011-12-19, RTS 2011-12-19, MIX 2011-12-19.

## Caveats (read first)

- **Not out of sample.** 40/20 was picked on Si H (plateau rule on 2011-12..2025-11), so Si inside the portfolio is in-sample; RTS H was also tried before (archived). The other four instruments are new trials of the trend family with fixed parameters.
- **The Si holdout year (2025-11-13 .. 2026-11-13) has already been seen** (Si H final run). A future portfolio holdout on that window is contaminated through Si; a clean check of this idea needs the reserve data after 2026-11-15.
- Exchange fees are estimates (`strategies/backtest/config.py`, TODO-verify); margins are today's rates.
- Hourly bars exist from 2011-12, so the comparison window is 2011-12..2025-11 for both.

## Portfolio vs Si H alone (same window, same code, same costs)

| | Sharpe | costs x2 | ATR slip base | ATR slip severe | Annual return | Vol | Max DD | Longest underwater, y | DSR (trend family) | Exec. noise p5 annual | Block bootstrap DD p95 | Trades | Costs RUB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Portfolio | 0.78 | 0.55 | 0.59 | -0.14 | +10.8% | 13.8% | -18.7% | 2.8 | 0.21 | -1.9% | 39.7% | 4059 | 432k |
| Si H alone | 1.23 | 1.18 | 1.13 | 0.92 | +14.8% | 12.1% | -13.6% | 1.2 | 0.82 | +10.4% | 25.0% | 684 | 66k |

DSR counts 211 distinct trials of the trend family (all Donchian runs on every ticker and timeframe, the portfolio grid and the stand-alone instruments of this evaluation); need >= 0.95. ATR slippage: max(1 tick, k x ATR20), k = 0.01 / 0.03. Execution noise: 1-bar delays (p = 1/2), costs x U(1,3), base ATR slippage. Block bootstrap: daily returns resampled in 20-day blocks (portfolio trades overlap, so the single-instrument trade bootstrap does not apply); Si H trade bootstrap p95 DD 24% (limit 30%).

Realised volatility by year (target 12%; the ex-ante estimate misses correlation spikes): 2012 11.1%, 2013 12.0%, 2014 16.8%, 2015 12.9%, 2016 13.6%, 2017 11.1%, 2018 14.3%, 2019 12.9%, 2020 17.8%, 2021 12.8%, 2022 13.6%, 2023 13.0%, 2024 16.0%, 2025 13.4%.

## Instruments alone (Donchian 40/20, 12% vol target each)

| Instrument | From | Sharpe | Annual return | Max DD | Trades | Regimes > 0 (with >= 30 trades) |
|---|---|---|---|---|---|---|
| Si | 2011-12-19 | 1.23 | +14.8% | -13.6% | 684 | 4/4 |
| CNY | 2022-05-04 | 0.66 | +7.4% | -18.2% | 184 | 2/2 |
| BR | 2011-12-19 | 0.26 | +2.9% | -28.4% | 830 | 3/4 |
| GOLD | 2011-12-19 | 0.39 | +4.3% | -20.2% | 769 | 3/4 |
| RTS | 2011-12-19 | 0.34 | +3.8% | -33.8% | 795 | 3/4 |
| MIX | 2011-12-19 | 0.34 | +4.0% | -44.0% | 771 | 3/4 |

Correlation of stand-alone daily returns (pairs with >= 120 common days); mean off-diagonal 0.20:

| | Si | CNY | BR | GOLD | RTS | MIX |
|---|---|---|---|---|---|---|
| Si | 1.00 | 0.73 | 0.20 | 0.09 | 0.46 | 0.17 |
| CNY | 0.73 | 1.00 | 0.03 | -0.01 | 0.22 | 0.02 |
| BR | 0.20 | 0.03 | 1.00 | 0.05 | 0.16 | 0.11 |
| GOLD | 0.09 | -0.01 | 0.05 | 1.00 | 0.06 | 0.05 |
| RTS | 0.46 | 0.22 | 0.16 | 0.06 | 1.00 | 0.60 |
| MIX | 0.17 | 0.02 | 0.11 | 0.05 | 0.60 | 1.00 |

## Contribution inside the portfolio

| Instrument | Net P&L RUB | Share of P&L | Share of risk | Sharpe of its P&L | Trades | Costs RUB | Avg contracts |
|---|---|---|---|---|---|---|---|
| Si | 814,710 | 54% | 21% | 1.16 | 687 | 47,824 | 8.0 |
| CNY | 93,322 | 6% | 4% | 0.60 | 184 | 32,440 | 27.1 |
| BR | 94,749 | 6% | 17% | 0.13 | 830 | 105,393 | 5.1 |
| GOLD | 162,139 | 11% | 15% | 0.22 | 773 | 91,082 | 4.7 |
| RTS | 119,324 | 8% | 22% | 0.18 | 802 | 56,344 | 1.6 |
| MIX | 212,863 | 14% | 20% | 0.30 | 783 | 98,957 | 1.5 |

## Regimes

| Regime | Portfolio Sharpe | return | max DD | trades | Si H Sharpe | return | max DD | trades |
|---|---|---|---|---|---|---|---|---|
| R1 pre-float | 0.30 | +8.7% | -16.8% | 690 | 1.46 | +58.1% | -7.6% | 121 |
| R2 float | 0.73 | +98.6% | -17.6% | 2084 | 1.15 | +174.3% | -11.5% | 378 |
| R3 sanctions | 0.61 | +18.8% | -12.1% | 746 | 1.24 | +37.7% | -11.1% | 109 |
| R4 no USD | 2.28 | +52.8% | -5.8% | 539 | 1.17 | +17.8% | -12.8% | 76 |

Regimes with < 30 trades are LOW SAMPLE. Regime returns are compounded within the regime.

## Parameter grid (diagnostic only, every point logged)

Same parameters on all six instruments. Fixed 40/20: Sharpe 0.78, rank 12 of 23. Plateau centre would be {'entry': 80, 'exit': 30} (smoothed 1.08, at grid edge in entry, exit), raw maximum {'entry': 80, 'exit': 30} Sharpe 1.19; 78% of the grid > 0 and > 50% of max; grid 0.16..1.19. Not used to change parameters: switching to the plateau centre would be a new version fitted on this data.

![grid](donchian_portfolio_PORT6_H_grid.png)

Walk-forward on this grid (diagnostic, 3y train / 1y test): 80% of test years positive (protocol needs >= 70%), OOS Sharpe 1.07, WFE 0.94, parameter stability 100%; anchored OOS Sharpe 1.12. Fixed 40/20 in the same test years: 70% positive.

| Test year | Chosen on train | Train Sharpe | Test Sharpe | Fixed 40/20 test Sharpe |
|---|---|---|---|---|
| 2014-12-19..2015-12-18 | {'entry': 80, 'exit': 30} | 1.26 | 0.76 | -0.14 |
| 2015-12-19..2016-12-18 | {'entry': 80, 'exit': 30} | 1.61 | -0.39 | 0.45 |
| 2016-12-19..2017-12-18 | {'entry': 80, 'exit': 30} | 1.13 | 1.31 | -0.15 |
| 2017-12-19..2018-12-18 | {'entry': 80, 'exit': 30} | 0.50 | 0.83 | 0.04 |
| 2018-12-19..2019-12-18 | {'entry': 80, 'exit': 30} | 0.53 | 0.82 | 0.62 |
| 2019-12-19..2020-12-18 | {'entry': 80, 'exit': 30} | 0.97 | 2.54 | 2.46 |
| 2020-12-19..2021-12-18 | {'entry': 80, 'exit': 30} | 1.46 | -0.32 | -0.20 |
| 2021-12-19..2022-12-18 | {'entry': 80, 'exit': 20} | 1.21 | 1.47 | 1.27 |
| 2022-12-19..2023-12-18 | {'entry': 80, 'exit': 20} | 1.43 | 2.56 | 1.12 |
| 2023-12-19..2024-12-18 | {'entry': 80, 'exit': 20} | 1.23 | 1.07 | 1.20 |

## Benchmarks and look-ahead

- Buy & hold of all six with the same sizing: Sharpe 0.23, max DD -51.5%.
- Random entries (1000 runs, each instrument's own trade count and holding lengths, same sizing and costs): median Sharpe -0.28, p95 0.16; portfolio at p100.
- Look-ahead: 5 cuts, bars of every instrument corrupted after the cut, contracts before it unchanged: PASS.

## Account size (whole contracts)

Same portfolio, only the account changes (feasibility check, not logged as trials). Ideal = fractional contracts.

| Account | Median contracts when on (Si, CNY, BR, GOLD, RTS, MIX) | Signal on but 0 contracts | Vol | Sharpe | Max DD | Corr. with ideal | Margin avg / max |
|---|---|---|---|---|---|---|---|
| 0.3M | 2 / 8 / 1 / 1 / 1 / 1 | 30.7% | 13.0% | 0.59 | -22.9% | 0.882 | 21% / 68% |
| 0.5M | 3 / 13 / 2 / 2 / 1 / 1 | 13.7% | 13.9% | 0.71 | -20.4% | 0.944 | 22% / 69% |
| 1M | 6 / 26 / 4 / 4 / 1 / 1 | 2.7% | 13.8% | 0.78 | -18.7% | 0.982 | 22% / 67% |
| 2M | 11 / 52 / 8 / 8 / 3 / 3 | 1.0% | 14.0% | 0.83 | -18.1% | 0.994 | 22% / 68% |
| 3M | 17 / 78 / 12 / 12 / 4 / 4 | 0.9% | 13.8% | 0.81 | -18.5% | 0.999 | 22% / 68% |
| 5M | 28 / 130 / 20 / 20 / 7 / 6 | 0.8% | 13.7% | 0.79 | -19.1% | 1.000 | 22% / 68% |
| 10M | 56 / 259 / 40 / 41 / 13 / 13 | 0.8% | 13.7% | 0.81 | -18.7% | 1.000 | 22% / 68% |

## Verdict

Portfolio Sharpe 0.78 vs Si H 1.23, max DD -18.7% vs -13.6%, DSR 0.21 vs 0.82 (211 trend trials). Diversification did NOT help: the other instruments' trend edge with these parameters is too weak (stand-alone Sharpe 0.26..0.66) to pay for the risk budget they take from Si; Si still makes 54% of the P&L. Status: does not qualify for paper trading on its own (protocol items failed, see tables).
