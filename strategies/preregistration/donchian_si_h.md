# Preregistration: Donchian breakout on Si, hourly

Written and committed **before** the holdout run. The criteria below are final: they are not changed after
the run, whatever the result. The run is done once:

    python3 -m strategies.backtest final donchian Si --tf H --prereg strategies/preregistration/donchian_si_h.md

The command refuses to read the holdout if the strategy code (version hash), the parameters picked by the
plateau rule or the hourly data file differ from the values pinned here.

## Frozen version

```json
{
  "strategy": "donchian",
  "ticker": "Si",
  "tf": "H",
  "version": "87e11f4a28",
  "params": {"entry": 40, "exit": 20, "sizing": "vol"},
  "data_sha256": "e2f21cef97f6aae4",
  "holdout_start": "2025-11-13",
  "holdout_end": "2026-11-13",
  "criteria": {"min_sharpe_stress": 0.3, "max_drawdown": -0.243, "min_trades": 41}
}
```

- Code: `strategies/examples/donchian.py`, class `Donchian`, source hash `87e11f4a28`. Engine, costs and protocol
  as of the commit that adds this file.
- Parameters: entry channel 40 hourly bars, exit channel 20 bars, long and short. Chosen by the plateau rule
  (max of the neighbourhood-smoothed Sharpe) on pre-holdout data; interior point of the grid, the whole grid
  is positive after costs (0.89..1.28), see `strategies/reports/donchian_Si_H_grid.png`.
- Sizing: 12% annual volatility target on a fixed 1,000,000 RUB account, whole contracts, notional capped at
  3x the account, not compounded.
- Costs: Finam 0.45 RUB + exchange fee estimate 1.0 RUB (TODO-verify) per contract and side; the criteria use
  the **stress** slippage max(1 tick, 1% x ATR20).
- Data: `data/history/Si/continuous_H.csv` (sha256 prefix `e2f21cef97f6aae4`), hourly from 2011-12-19 to
  2026-11-13; holdout = trading dates 2025-11-13 .. 2026-11-13, never loaded before this run.

## In-sample reference (2011-12-19 .. 2025-11-12)

Sharpe 1.23 net (1.13 with stress slippage), annual return +14.8%, max drawdown -13.6%, 684 round trips,
walk-forward 9/10 test years positive (OOS Sharpe 0.83), Deflated Sharpe 0.81 over 184 trials of the idea
(below the 0.95 bar: the strategy is provisional at best).

## Success criteria on the holdout (all three must hold)

1. **Sharpe after costs with stress slippage > 0.3** (annualised from daily returns on the holdout year).
2. **Max drawdown, with stress slippage, not worse than -24.3% of the account**: the 95th percentile of the
   trade-bootstrap drawdown distribution in the in-sample report (p5 / p50 / p95 = -24.3% / -14.8% / -9.9%).
3. **At least 41 round trips** in the holdout year. History: 49 per year on average (684 over 13.9 years);
   full calendar years 2012-2024 ranged 39..65, rolling 12-month windows have a 5th percentile of 41 and a
   minimum of 39. The threshold is the 5th percentile rather than the mean: requiring the mean (49) would fail
   about half of normal years by chance; fewer than 41 trades means the strategy behaved unlike its history
   (or the data/execution path broke).

## What counts as failure

- Any criterion not met → **FAIL**: the strategy goes to the archive (no re-tuning, no new parameters on the
  same idea to "fix" it; any new version starts a new trial count and needs fresh out-of-sample data).
- The command refusing to run because of a mismatch is not a result: fix the cause without looking at the
  holdout, document it here in a dated note, and run once.
- A crash during the run after the holdout was read: report it, fix the code, rerun once, and say so in the
  result section. The holdout log keeps both entries.

## Caveat written in advance

One year of daily returns gives a Sharpe estimate with a standard error of about 1.0. Passing does not prove
the edge, and a narrow failure would not disprove it; the bar is low on purpose (it catches a broken or
regime-dead strategy, not a mediocre one). Passing only makes the strategy **provisional** (DSR 0.81) and
eligible for paper trading, which is the real test.

## Result

Single run on 2026-11-14 (holdout log: `strategies/holdout_log.csv`), criteria above unchanged.

| Criterion | Threshold | Holdout | Verdict |
|---|---|---|---|
| Sharpe after costs, stress slippage | > 0.3 | **1.55** (1.68 with normal costs) | PASS |
| Max drawdown, stress slippage | not worse than -24.3% | **-6.6%** (-6.4% normal) | PASS |
| Round trips | >= 41 | **59** | PASS |

**HOLDOUT VERDICT: PASS.** Return +17.6% on the account over the year.

Checks on the same run (no parameter changes): P&L split evenly between shorts (+89.9k RUB, 31 trades) and
longs (+87.2k RUB, 28 trades); Si front went 81.6k -> 71.3k -> 87.3k -> 83.0k, no devaluation, correlation of
daily returns with Si ~0.06; 9 of 13 months positive; 4 rolls, no roll-price fallbacks, no untradable bars.
Typical trend profile: the top 5 trades made ~99% of the year's P&L, hit rate 47%.

Holdout Sharpe 1.68 is above the in-sample 1.23; with a one-year standard error of ~1.0 that is noise, not
an improvement. Status: **provisional** (Deflated Sharpe 0.81 < 0.95), eligible for paper trading only:
see `docs/paper_trading_donchian_si_h.md`.
