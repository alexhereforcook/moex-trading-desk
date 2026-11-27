# Strategies

Strategies and the backtester. Every strategy has to pass the protocol from docs/protocol.md:
holdout period, trial log (Deflated Sharpe), walk-forward, costs, look-ahead check, parameter robustness, benchmark comparison.

## Backtester (`strategies/backtest`)

```bash
python3 -m strategies.backtest list                              # strategies and their grids
python3 -m strategies.backtest protocol donchian Si --tf D       # all 7 checks + regimes -> strategies/reports/
python3 -m strategies.backtest final donchian Si --tf D          # the ONE holdout run of this version (logged)
```

- **Strategy interface** (`backtest/strategy.py`): `signals(view)[i]` = target position after bar i closes, from
  rows 0..i of back-adjusted OHLC + volume; executed at the next tradable bar's open. Must be scale-invariant.
- **Engine** (`backtest/engine.py`): P&L in RUB on the real contracts (rolls pay both legs at the old and new
  contract's open), costs per contract and side = Finam 0.45 RUB + exchange fee (estimate, TODO-verify) +
  1 tick slippage. Bars without trades are not traded. Capital per contract = 3 x initial margin (margin
  approximated as today's margin/value ratio x contract value); "return on margin" is a secondary line.
- **Config** (`backtest/config.py`): tick, tick value, fees, margin ratio and liquid `min_start` per instrument.
- **Sizing** (`backtest/sizing.py`): default 12% vol target on a fixed 1M RUB account (whole contracts, notional
  capped at 3x, not compounded); `--sizing fixed` = 1 contract per signal on 3x margin. Stress slippage
  max(1 tick, k x ATR20), k = 1% (base) and 3% (severe).
- **Protocol** (`backtest/protocol.py`, 8 checks): holdout lock, trial log `strategies/journal.csv` + Deflated
  Sharpe over the whole family of the idea (`strategies/IDEAS.md`; unregistered strategies are refused), walk-forward 3y/1y with plateau selection, stitched OOS curve, WFE, parameter
  stability and an anchored variant, costs x1/x2/ATR stress, look-ahead (corrupted future + scale invariance),
  parameter plateau (`backtest/plateau.py`, heatmaps), buy & hold + 1000 random entries, Monte Carlo
  (`backtest/montecarlo.py`: trade bootstrap, execution noise, synthetic markets); attribution
  (`backtest/attribution.py`: long/short, crises, without top trades, underwater); plus per-regime table (R1 < 2014-11, R2 2014-11..2022-02,
  R3 2022-03..2024-06, R4 after) with trade counts, < 30 trades = LOW SAMPLE, positive in only one regime =
  red flag. Example strategies: `strategies/examples/` (Donchian breakout, z-score mean reversion).
- **Holdout**: fixed from 2025-11-13 (`backtest/data.py` `HOLDOUT_START`); data after 2026-11-15 (`RESERVE_AFTER`) is
  the reserve for the next holdout and is never loaded.
- **Trend portfolio** (`backtest/portfolio.py`, `portfolio_eval.py`, `portfolio_report.py`;
  `python3 -m strategies.backtest portfolio`): one rule on several futures, equal risk per instrument, ex-ante
  covariance scaling to 12% vol, whole contracts; compared with Si H alone (idea I-003, rejected).
- **FUTOI positioning** (`strategies/positioning/`; `python3 -m strategies.backtest futoi`): I-004 retail extremes,
  contrarian, pooled over Si/RTS/BR/GOLD/CNY on daily bars, FUTOI lagged 14 days; the run is pinned by
  `preregistration/futoi_extreme_pooled.md` (version, params, data hash, criteria) and refuses to run on a mismatch.
  Rejected 2026-11-15.
- **Idea registry** (`strategies/IDEAS.md`, `strategies/ideas.py`): every idea is registered before its first backtest.

## Historical data (`strategies/data`)

FUTOI (open positions by participant group): `python3 -m strategies.data futoi [TICKER]`, see `docs/futoi.md`.


Futures history from MOEX ISS for Si, RTS, MIX, BR, GOLD, CNY: daily and hourly bars stitched into continuous series.

```bash
python3 -m strategies.data update [TICKER]      # download/refresh (incremental), stitch, write the check report
python3 -m strategies.data update --offline     # rebuild everything from the cache, no network
python3 -m strategies.data check [TICKER]       # quality report from the cache
python3 -m strategies.data show-roll Si --k 4   # prices around rolls + data/history/Si/rolls.html
python3 -m strategies.data options-probe        # research: how much option history ISS has
python3 -m strategies.data probe-day 2015-07-15 --market options   # every SECID ISS lists on a date
python3 -m pytest tests                         # roll/stitching tests (pip install -r requirements-dev.txt)
```

ISS rejects foreign IPs: if the command fails with "MOEX ISS is not responding", turn off the VPN or exclude `iss.moex.com`.

**History depth.** ISS renames expired contracts to `<CODE>_<YEAR>` once the short code is reused, and
the suffix follows the decade of the trade date (the 2009 rows of the 2010 contract SiH0 are under
`SiH0_2000`). The plain code holds the newest contract plus pre-2018 rows of codes reused since. Every
name is downloaded (renamed ones once, they never change) and rows are assigned to contracts by life
window. Result: daily series from Si 2002-12, RTS 2005-08, GOLD 2006-06, BR 2008-10, MIX 2011-09,
CNY 2022-04; hourly candles from 2011-12. A contract whose data still stops well before expiry is marked
`truncated` in `contracts.csv` and the series starts after it.

**Contracts.** Rows of a code are assigned to a contract by its nominal expiry (third Thursday; BR: first
business day of the month) and a 4-year life window. Expiry of an expired contract = its last day with
trades; of a live one = ISS `LSTTRADE` (cached in `listed_expiries.json`). Zero prices from ISS are NaN.

**Roll rule.** Switch to the next contract N weekday trading days before the front's last trading day.
N is the median lead of the sustained crossover: the day from which the next contract's open interest
stays above the front's until expiry, searched in the last 30 trading days only (3-day volume if OI never
crosses). Calibrated per ticker only on contracts that expired before the holdout (last 12 months), capped
at 15. On MOEX the result is 1-2 days: the front keeps most of the volume until expiry. Roll dates are known
in advance, so the rule cannot leak future information and runs identically live. `rolls.csv` compares
every roll with the actual crossover over the full history.

**Back-adjustment.** The roll gap is measured on the last weekday before the roll where both contracts have a
price (close if both traded, settlement otherwise). Each row carries `adj_add` (additive: keeps point P&L)
and `adj_ratio` (multiplicative: keeps % returns), plus the raw prices and the contract id, so P&L can be
computed on the actual contract.

**Weekend sessions** never enter the continuous series or the roll calendar; they are stored separately
(`weekend_D.csv`, `weekend_H.csv`). Hourly candles from 19:00 belong to the next trading date (FORTS evening session).

**Live option quotes.** `python3 -m strategies.data.record_options` snapshots bid/ask/last/volume/OI of
the two nearest Si and RTS option expiries (15-minute delayed ISS feed) into
`data/live_options/<TICKER>/<date>.csv.gz`. launchd runs it at 11:00, 15:00, 18:30 MSK on weekdays:
`ops/install_record_options.sh` installs the job, logs go to `~/Library/Logs/trading-desk/`. Details in
`data/live_options/README.md`.

| Path | Committed | Contents |
|---|---|---|
| `data/history/<T>/raw/` | no | ISS cache: daily history per short code, hourly candles per contract |
| `data/history/<T>/continuous_D.csv`, `continuous_H.csv` | no | stitched weekday series |
| `data/history/<T>/weekend_D.csv`, `weekend_H.csv` | no | weekend sessions |
| `data/history_meta/<T>/rolls.csv`, `contracts.csv`, `roll_config.json`, `check.txt` | yes | roll table, contract status, calibration, quality report |
| `data/history_meta/<T>/listed_expiries.json` | yes | ISS last trading dates of live contracts |
| `data/history_meta/options_coverage.csv` | yes | option history coverage (research) |
| `data/live_options/<T>/<date>.csv.gz` | yes (evening run commits) | our own live option quote snapshots |
