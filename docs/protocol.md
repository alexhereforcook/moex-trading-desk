# Validation protocol and market rules

The rules every strategy in this repository is held to, and the MOEX specifics they depend on. The protocol is
enforced in code (`strategies/backtest/protocol.py`); the current status of each strategy is in `strategies/STATUS.md`.

## Validation protocol (mandatory for every strategy)

Enforced in `strategies/backtest/protocol.py` (`python3 -m strategies.backtest protocol <strategy> <ticker>`). A strategy that fails any item does not go to paper trading.

**No backtest without an entry in `strategies/IDEAS.md`** (hypothesis, economic logic, family, data, registration date),
written before the first run. The code refuses unregistered strategies (`strategies/ideas.py`). The **family** is the
unit of the trial count: the Deflated Sharpe counts every strategy, ticker, timeframe, parameter set and sizing ever
tried in the family; a variant of an old idea goes into the old family.

Also required: the per-regime table (R1 < 2014-11, R2 2014-11..2022-02, R3 2022-03..2024-06, R4 after; `strategies/data/regimes.py`), regimes with < 30 trades are LOW SAMPLE, positive in only one regime = red flag. Exchange fees in `strategies/backtest/config.py` are estimates (TODO-verify); costs are also tested at x2.

1. **Holdout**: fixed lock from **2025-11-13** (`HOLDOUT_START` in `strategies/backtest/data.py`; it no longer slides with
   new data). Running on it requires an explicit `final=True` and is logged; one final run per strategy version.
   - The holdout window is **spent for the trend family on Si** (Donchian Si H final run 2026-11-14). Any later trend
     test that includes Si cannot use that window as a clean holdout.
   - For new ideas the window 2025-11-13..2026-11-15 stays locked as before.
   - Data after **2026-11-15** is the **reserve for the next holdout**: never loaded (`RESERVE_AFTER`), not even with
     `final=True`. Moving either date is the owner's decision.
2. **Trial log**: every backtest run is appended to `strategies/journal.csv` (strategy, params hash, period, Sharpe, trades). Report Deflated Sharpe adjusted for the number of trials, counted over the **whole family** of the idea (`strategies/IDEAS.md`): every strategy, ticker, timeframe, parameter set and sizing ever tried in it.
3. **Walk-forward**: rolling train/test windows, parameters picked on train by the plateau rule; ≥70% of test windows positive and parameters stable between windows (≥50% of moves within one grid step). Report the stitched out-of-sample curve (main chart), walk-forward efficiency (OOS/IS Sharpe, <0.5 is a warning) and an anchored variant.
4. **Costs from day one**: broker + exchange fees per contract, slippage (default 1 tick; use per-asset spreads for options). Must stay positive at costs ×2 and with ATR-scaled stress slippage. Default sizing: 12% vol target on a fixed account; "return on margin" only as a secondary line.
5. **No look-ahead**: strategy sees data up to bar t only, fills at bar t+1. Include a test that corrupts future bars and checks past signals don't change.
6. **Parameter robustness**: parameters = plateau centre (max of neighbourhood-smoothed Sharpe), never the raw maximum; grid points with <20 trades can't be chosen; neighbours must hold up, the good region around the choice ≥3 points, the raw maximum must not be an isolated peak. Heatmaps before/after costs in the report.
7. **Benchmarks**: buy & hold and ≥1000 random-entry runs with the same trade count; must beat the 95th percentile.
8. **Monte Carlo**: execution noise (1-bar delays, costs ×U(1,3), ATR slippage, 1000 runs) with 5th-percentile annual return > 0; trade bootstrap (5000) with 95th-percentile drawdown ≤ 30% of the account at the 12% vol target; synthetic markets (20-day block and i.i.d. bootstrap) reported — a trend edge must vanish on i.i.d. data.

Path to live: passes all 8 → at least one month of paper trading → only then real money. A strategy that passes the holdout but not every item is **provisional**: paper trading only. Before any holdout run, commit a preregistration (`strategies/preregistration/`, frozen version, params, data hash, criteria in a json block) and run `final --prereg`; criteria never change after the run.

## MOEX specifics

- MOEX futures options are **margined**: no discounting, forward from parity `F = K + C − P`, price with **Black-76**.
- Stock options are premium-paid: forward and discount factor from parity regression `C − P = DF·(F − K)`.
- An expiry counts as **live** only with ≥4 two-sided OTM quotes and median spread ≤30 vol pts (≤15 for futures options). Other series are exchange model prices: show them as hollow/grey, never trade on them.
- Liquidity is concentrated in **Si and RTS** (~90% of option turnover), then CNY. Gold/Brent/gas/SBRF are thin (5–10 pp spreads). GAZP stock options, Eu, SILV, NASD effectively have no market.
- Realized vol uses **weekday closes only** (MOEX weekend sessions understate vol); returns across dividend gaps are dropped.
- `engines/volatility/common.py` reads the asset from `sys.argv` at import; `app/vol_api.py` patches argv to import it. Don't import engine scripts elsewhere without the same trick.
- Futures `SBRF`/`GAZR` store data in `data/<KEY>_fut/` to avoid clashing with stock options folders.
- **Structural breaks** (`strategies/data/regimes.py`, also printed in every `check.txt`):
  - **Feb–Mar 2022** (stress 2022-02-21..2022-03-31): invasion shock, exchange halt, limit-locked prices, capital controls. All tickers.
  - **2024-06-12**: exchange USD trading stopped; Si settles on the CBR rate from OTC trades. Si before and after are **different regimes**; don't fit across the break without checking each side.
  - Every strategy is evaluated on these periods separately, and must not depend on them for its edge.
- Futures roll: N is calibrated from data (1–2 days on MOEX, the front keeps volume until expiry). Backtests use data N; live trading uses `n_live = max(N, 3)` from `roll_config.json` (`--min-n` floors N in the series). Live rule (`strategies/live/rules.py`): roll `n_live` weekdays before the **ISS** last trading day (never the broker's expirationDate); the shadow replay rebuilds the series with exactly this rule (`strategies/live/shadow.py`). Si H with the live rules: Sharpe 1.22 vs 1.23 (`python3 -m strategies.backtest consistency`).
- **Weekend sessions** (Sat/Sun daytime, regular since 2026-07) are counted by the exchange in Monday's trading date. No strategy sees them: `strategies/data/sessions.keep_mask`, applied in `load_bars` and live. Pre-holdout history has none; the Si H v1.0 holdout run (2026-11-14) included 257 of them, v1.1 (2026-11-15) none.
