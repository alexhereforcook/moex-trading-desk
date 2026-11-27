# Donchian Si H: backtest vs live consistency (diagnostic, pre-holdout)

Same strategy (Donchian 40/20, 12% vol target, 1M RUB, costs), only the candle set and the roll rule differ. Pre-holdout data only (holdout not loaded). Logged in strategies/journal.csv as kind `diagnostic`, not as trials: nothing is selected from it.

## Candle set (weekend sessions)

- Rule (`strategies/data/sessions.py`, used by `load_bars`, live and the shadow replay): trading date Mon..Fri and no Saturday/Sunday daytime candles.
- Pre-holdout hourly rows: 49,594; removed by the rule: **0**. The history before 2025-11-13 has no weekend-session candles in the backtest series (the pipeline already dropped weekend trading dates), so the protocol metrics of Si H do not change.
- After 2025-11-13 (timestamps only, no prices read): **257** weekend-session candles, from 2026-07-18. Weekend sessions are counted by the exchange inside Monday's trading date, so the series assigned them to Monday and **the 2026-11-14 holdout run of Si H included them**; live trading will not see them. Not re-run (holdout spent); a `final --replay` now drops them and would not reproduce the logged numbers.

## Roll rule

- Backtest series: roll **N = 1** weekday trading day(s) before the front's last trading day (N calibrated from OI crossovers). Live: **n_live = 3** days before the ISS last trading day.
- Rebuilding the series from the cache with N = 1 reproduces the committed series: yes.

| series | Sharpe | Sharpe (ATR stress) | annual return | max DD | trades | costs RUB | rolls | roll fallbacks |
|---|---|---|---|---|---|---|---|---|
| backtest series (roll N = data) | 1.23 | 1.13 | +14.8% | -13.6% | 684 | 66,385 | 55 | 0 |
| roll 3 trading days before the last day | 1.23 | 1.14 | +14.8% | -13.2% | 683 | 66,836 | 55 | 0 |
| LIVE rule: roll 3 weekdays before the ISS last trading day | 1.22 | 1.13 | +14.7% | -13.2% | 682 | 66,674 | 55 | 0 |

Difference live - backtest: Sharpe -0.01, max DD +0.4 pp, trades -2.

Roll dates (first day on the next contract), last 8:

| front | last trading day | backtest | live |
|---|---|---|---|
| SiZ4_2024 | 2024-12-19 | 2024-12-18 | 2024-12-16 |
| SiH5_2025 | 2025-03-20 | 2025-03-19 | 2025-03-17 |
| SiM5_2025 | 2025-06-19 | 2025-06-18 | 2025-06-16 |
| SiU5_2025 | 2025-09-18 | 2025-09-17 | 2025-09-15 |
| SiZ5_2025 | 2025-12-18 | 2025-12-17 | 2025-12-15 |
| SiH6_2026 | 2026-03-19 | 2026-03-18 | 2026-03-16 |
| SiM6_2026 | 2026-06-18 | 2026-06-17 | 2026-06-15 |
| SiU6_2026 | 2026-09-17 | 2026-09-16 | 2026-09-14 |

Exchange holidays (backlog): the live weekday count differs from a trading-day count on 15 of 91 pre-holdout rolls, mostly June contracts (12 June holiday): live rolls 1-2 days later. SiH3_2003 2003-03-07 vs 2003-03-06, SiZ4_2004 2004-12-09 vs 2004-12-08, SiM5_2005 2005-06-09 vs 2005-06-08, SiM6_2006 2006-06-09 vs 2006-06-08, SiM7_2007 2007-06-13 vs 2007-06-07, SiM1_2011 2011-06-10 vs 2011-06-09, SiM2_2012 2012-06-13 vs 2012-06-08, SiM3_2013 2013-06-13 vs 2013-06-11, SiM4_2014 2014-06-11 vs 2014-06-10, SiM5_2015 2015-06-10 vs 2015-06-09, SiM6_2016 2016-06-10 vs 2016-06-09, SiM7_2017 2017-06-13 vs 2017-06-09, SiU0_2020 2020-09-15 vs 2020-09-10, SiM2_2022 2022-06-14 vs 2022-06-10, SiM3_2023 2023-06-13 vs 2023-06-09
