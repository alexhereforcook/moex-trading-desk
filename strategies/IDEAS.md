# Idea registry

Every idea gets an entry here **before its first backtest** (rule in docs/protocol.md; `strategies/ideas.py` makes the
backtester refuse unregistered strategies). An entry states the hypothesis, the economic logic (why it should
work and who is on the other side), the family, the data and the registration date.

**Family** = the unit the Deflated Sharpe counts trials over (`journal.trials`): every strategy, ticker,
timeframe, parameter set and sizing ever tried within a family adds to one trial count. A new variant of an
old idea goes into the old family, not a fresh one.

The ```json block of each entry is machine-read: `id`, `family`, `strategies` (names in code), `registered`,
`status` (`registered` = not tested yet, `tested`, `rejected`, `provisional`, `paper`, `live`).

Families: `trend`, `mean_reversion`, `positioning`.

---

## I-001 Donchian breakout (trend following)

```json
{"id": "I-001", "family": "trend", "strategies": ["donchian"], "registered": "2026-11-15", "status": "provisional",
 "note": "registered retroactively; first backtest 2026-11-14"}
```

- **Hypothesis**: a close beyond the N-bar channel starts a move that persists longer than chance; following it
  (long above the 40-bar high, short below the 40-bar low, exit on the 20-bar opposite channel) earns a positive
  return after costs.
- **Economic logic**: slow information diffusion and herding; hedgers and exporters/importers adjust positions
  gradually; central-bank and capital-control shocks on MOEX (2014, 2022) reprice in steps, not at once; stop
  orders and margin calls extend breakouts. The other side: mean-reversion traders and liquidity providers who
  fade moves, and hedgers who pay for immediacy.
- **Data**: continuous futures (`strategies/data`), daily and hourly; Si, RTS (D and H) tried so far.
- **Results**: Si H provisional (holdout PASS, DSR 0.81); Si D, RTS D, RTS H archived (`strategies/STATUS.md`).
- **Holdout**: the Si holdout window (2025-11-13..2026-11-13) is spent for this family; see docs/protocol.md.

## I-002 Z-score mean reversion (example)

```json
{"id": "I-002", "family": "mean_reversion", "strategies": ["mean_reversion"], "registered": "2026-11-15",
 "status": "rejected", "note": "registered retroactively; example strategy used to validate the backtester"}
```

- **Hypothesis**: deviations of the close from its rolling mean beyond k standard deviations (z-score) revert.
- **Economic logic**: liquidity providers are paid for absorbing temporary order imbalances. Weak on futures
  dominated by macro trends; kept as a negative control for the backtester.
- **Data**: continuous futures, Si and RTS, D and H. All negative (`strategies/STATUS.md`).

## I-003 Trend portfolio: Donchian 40/20 on six futures, equal risk, 12% vol target

```json
{"id": "I-003", "family": "trend", "strategies": ["donchian_portfolio"], "registered": "2026-11-15",
 "status": "rejected"}
```

- **Hypothesis**: the same trend rule (Donchian 40/20 on hourly bars, parameters taken from Si H, not refitted
  per instrument) on Si, CNY, BR, GOLD, RTS and MIX, with equal risk per instrument and the whole portfolio
  scaled to 12% annual volatility, has a higher Sharpe and smaller drawdowns than Si H alone.
- **Economic logic**: trend premia across asset classes (FX, oil, gold, equity index) are driven by different
  shocks and are weakly correlated; diversification cuts the long flat/losing stretches of a single trend
  market. On MOEX RTS/MIX/BR/GOLD are partly FX-driven (USD-denominated or ruble-sensitive), so less
  diversification than in global CTA portfolios is expected.
- **Family**: `trend` (continues the trial count of I-001).
- **Data**: hourly continuous futures from 2011-12 (CNY from its liquidity date 2022-05), up to the fixed
  holdout start 2025-11-13. Si's parameters were chosen on Si data, so Si inside the portfolio is not out of
  sample; the Si holdout year has already been seen.
- **Sizing (fixed before the test, the only sizing tried)**: unit position 1/sigma_i (trailing 60-day RUB vol of
  one contract), multiplier from the ex-ante portfolio volatility (current positions, trailing 60-day
  correlation), no instrument above its stand-alone 12% size, notional cap 3x, whole contracts.
- **Parameter grid**: only as a plateau diagnostic for the portfolio as a whole; every point logged.
- **Result (2026-11-15)**: rejected. Sharpe 0.78 vs 1.23 for Si H alone, max DD -18.7% vs -13.6%, DSR 0.21; execution
  noise p5 annual return < 0, block-bootstrap p95 drawdown 40% > 30%. The other five instruments have stand-alone
  Sharpe 0.26..0.66 with these parameters. Report: `strategies/reports/donchian_portfolio_PORT6_H.md`. The grid prefers
  slower channels (80/30 at the grid edge); that is a diagnostic on seen data, not a new parameter choice.

## I-004 Retail positioning extremes (contrarian), FUTOI

```json
{"id": "I-004", "family": "positioning", "strategies": ["futoi_extreme"], "registered": "2026-11-15",
 "status": "rejected", "data_lag_days": 14}
```

- **Hypothesis**: when individuals' (FIZ) net position in a futures underlying is extreme relative to its own
  past (e.g. z-score of FIZ net position / total open interest over the trailing year above +2 or below -2), the
  price moves against the individuals over the following 2-6 weeks.
- **Economic logic**: individuals on MOEX futures are mostly small, leveraged, short-horizon traders who chase
  past moves and buy dips (noise traders); legal entities on the other side include banks, exporters and funds
  that hedge or trade on better information. Extreme retail crowding means fuel for a squeeze (margin calls
  force retail out in the direction against them). Published evidence for retail sentiment indicators (COT
  "small speculators") is weak and unstable, so the prior is low.
- **Family**: `positioning` (new family, trial count starts at zero).
- **Data**: ISS FUTOI (`docs/futoi.md`): Si, RTS, BR, GOLD, CNY open positions by FIZ/YUR, daily end-of-day
  snapshot, from 2020-01-03 (CNY from 2022-04-21); continuous futures for returns.
- **Mandatory availability rule**: the free ISS feed is delayed by 14 days, so in the backtest the signal for date
  t may use FUTOI data only up to **t - 14 calendar days** (the same as what is available live for free). A
  backtest that uses fresher FUTOI is invalid unless a paid real-time feed is in place.
- **Caveat**: ~6 years of history, mostly inside the 2022 and 2024 breaks; low statistical power.
- **Status**: preregistered 2026-11-15 (owner approved the test): one main specification and the success
  criteria are frozen in `strategies/preregistration/futoi_extreme_pooled.md` (strategy `futoi_extreme`,
  `strategies/positioning/futoi_extreme.py`): z-score window 252 FUTOI dates, |z| >= 2, hold 20 trading days,
  contrarian, pooled over Si/RTS/BR/GOLD/CNY with the shared vol-target book. Holds 10/15/25/30 are diagnostics
  only. Pre-holdout data only.
- **Result (2026-11-15): no result, rejected** (`strategies/reports/futoi_extreme_FUTOI5_D.md`). Pooled Sharpe 0.65
  after costs (needed 0.91), cluster-level t 0.93 (needed 2.0), DSR 0.64, random-entry percentile 91 (needed 95),
  trade-bootstrap p95 drawdown 32% (limit 30%). 58% of entries long, long book alone Sharpe 0.58; the best
  episode (RTS short into 2022-02-24) carries much of it. Not re-tuned: other thresholds, windows or holds on this
  sample would be new positioning trials on seen data (DSR counts them), testable only on the reserve after
  2026-11-15. The 10 trials of this run stay in the family count.

## I-005 Crowd vs concentration (number of holders), FUTOI

```json
{"id": "I-005", "family": "positioning", "strategies": [], "registered": "2026-11-15", "status": "registered",
 "data_lag_days": 14}
```

- **Hypothesis**: the imbalance between the *number* of individuals holding longs and shorts (crowd sentiment,
  `pos_long_num / (pos_long_num + pos_short_num)` of FIZ) relative to the *size* of their net position predicts
  returns contrarily: many small holders on one side with legal entities concentrated on the other side means
  the large side is the informed one, and the price drifts in its direction over the next 2-6 weeks.
- **Economic logic**: the head count measures how widespread an opinion is among small traders (sentiment),
  contracts per holder measure conviction and capital. A one-sided crowd of small accounts is typically late
  to a move; concentrated legal-entity positions are hedgers or informed traders who can hold through noise.
- **Family**: `positioning` (same family as I-004: both are positioning signals; trials add up).
- **Data**: as I-004.
- **Mandatory availability rule**: the signal for date t uses FUTOI only up to **t - 14 calendar days** (free ISS
  delay); same as I-004.
- **Caveat**: same short history inside structural breaks; overlaps with I-004 (both are retail-contrarian), so a
  positive I-004 makes I-005 less informative, not independent confirmation.
- **Status**: registered, not tested (owner review first).

## I-007 Rebalancing threshold for the vol-target size (lower turnover), Donchian Si H

```json
{"id": "I-007", "family": "trend", "strategies": [], "registered": "2026-11-16", "status": "registered"}
```

- **Hypothesis**: changing the position only when the vol-target size deviates from the held size by more than X%
  (entries, exits and rolls always executed) cuts turnover a lot at a small cost in tracking, so Sharpe after
  realistic costs rises, most for percentage tariffs.
- **Economic logic**: about half of Si H's ~1,950 contracts a year are vol-target resizes and rolls, not signal
  changes (`strategies/reports/donchian_Si_H_commission.md`). Small resizes carry little risk information (60-day
  vol moves slowly) but pay full costs: 4.30 RUB per side costs 0.05 Sharpe, 0.05% of notional costs 0.43.
- **Family**: `trend` (an execution/sizing variant of I-001; adds to the trend trial count, and X is a parameter
  of the family's DSR).
- **Data**: Si hourly as I-001, live candle set (v1.1).
- **Holdout caveat**: the Si holdout window (2025-11-13..2026-11-15) is **already spent** for the trend family
  (I-001 v1.0 and v1.1 final runs). Any pre-holdout test of I-007 can only be confirmed on the reserve after
  2026-11-15 (`RESERVE_AFTER`, owner's decision to open) or in paper trading; it cannot use the holdout window.
- **Status**: registered, **not to be run** (owner, 2026-11-16). Not part of the current paper test, which runs
  v1.1 unchanged.

## I-008 Early-morning candle filter for Donchian Si H (v1.2 candidate)

```json
{"id": "I-008", "family": "trend", "strategies": [], "registered": "2026-11-23", "status": "registered"}
```

- **Trigger (owner, 2026-11-23)**: only if paper trading of v1.1 shows that orders decided on the 06:00/07:00 candles
  have slippage much worse than the average (separate reporting line, `strategies/preregistration/donchian_Si_H_paper.md`).
- **Hypothesis**: dropping the early-morning candles (06:00, possibly 07:00) from the strategy's candle set removes
  false channel breakouts from thin prints and fills in an empty book, at no loss of signal.
- **Facts known at registration**: the early morning session returned on 2026-07-14 (06:00 and 07:00 candles); the
  pre-holdout history has no 06:00 candles and 07:00 only in 2021-03..2022-02. The 06:00 candle trades a median
  20 contracts (07:00: 13k, 09:00: 46k). v1.1 includes them (sessions.keep_mask does not filter by hour); in its
  holdout run 6 of 99 signal changes were decided on these candles.
- **Family**: `trend` (a candle-set variant of I-001: a new version, adds to the trend trial count).
- **Holdout caveat**: the Si holdout window is spent for the trend family; a v1.2 can be validated only on the reserve
  after 2026-11-15 (owner's decision to open it) or in its own paper test. Not to be run before the trigger.
