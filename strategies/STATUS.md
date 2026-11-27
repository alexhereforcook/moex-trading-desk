# Strategy status

Read by the Strategies tab of the desk. Statuses: `wip` (code exists, never run), `archived` (failed or superseded, kept for the record),
`provisional` (passed the holdout but not every protocol item: paper trading only), `paper` (in paper trading),
`live` (trading real money). Key = `<strategy> <ticker> <tf>` as used by `python3 -m strategies.backtest`.

| Key | Status | Since | Note |
|---|---|---|---|
| donchian Si H | provisional | 2026-11-14 | Protocol 7/8 (Deflated Sharpe 0.81 < 0.95); holdout PASS on all preregistered criteria (`strategies/preregistration/donchian_si_h.md`). Next: paper trading on a real-time broker feed (`docs/paper_trading_donchian_si_h.md`). Live-rule consistency (2026-11-15, pre-holdout): live candle set + live roll (T-3 weekdays before the ISS last trading day) give Sharpe 1.22 vs 1.23, max DD -13.2% vs -13.6%, 682 vs 684 trades (`strategies/reports/donchian_Si_H_live_consistency.md`). Holdout v1.1 (live candle set, no weekend sessions; `strategies/preregistration/donchian_Si_H_v1.1.md`, single diagnostic run 2026-11-15): PASS, Sharpe 1.73 (stress 1.60), max DD -5.7%, 55 trades; v1.0 (all candles) 1.68 / -6.4% / 59 kept for the record. Paper trading preregistered before start (`strategies/preregistration/donchian_Si_H_paper.md`: 3 months in the T-Invest sandbox, signals 100% vs shadow replay, slippage <= 2 ticks, 0 operational errors, P&L floor -6.70% on P&L with the real tariff 4.30 RUB per contract and side = p5 of the running minimum of 3-month P&L, 5% false stops). |
| donchian Si D | archived | 2026-11-14 | Fails Deflated Sharpe (0.53) and Monte Carlo drawdown (p95 38% > 30%); top 10 trades = 68% of P&L. Superseded by the hourly version. |
| donchian RTS D | archived | 2026-11-14 | Fails Deflated Sharpe, walk-forward, Monte Carlo. |
| donchian RTS H | archived | 2026-11-14 | Fails Deflated Sharpe, walk-forward, plateau, Monte Carlo. |
| mean_reversion Si D | archived | 2026-11-14 | Example strategy: negative in most regimes. |
| mean_reversion Si H | archived | 2026-11-14 | Example strategy: negative in most regimes, regime red flag. |
| mean_reversion RTS D | archived | 2026-11-14 | Example strategy: negative. |
| mean_reversion RTS H | archived | 2026-11-14 | Example strategy: negative. |
| tax_window Si D | wip | 2026-11-15 | I-006 tax-period seasonality (`strategies/seasonality/`): **not run**. Needs an entry in `strategies/IDEAS.md` and a committed preregistration before the first backtest (the code refuses to run until it is registered). |

Any change to a strategy's code or parameters is a new version: new trial count, new holdout data needed.

## Backlog

- **Exchange holidays in the live roll count** (`strategies/live/rules.py` `roll_date`): live counts weekdays, not
  trading days, so around holidays (mostly 12 June for June contracts) it rolls 1-2 days later than a trading-day
  count; 15 of 91 pre-holdout Si rolls differ (`strategies/reports/donchian_Si_H_live_consistency.md`). Needs the
  FORTS trading calendar (T-Invest TradingSchedules or ISS) in both the live roll and the shadow replay.
- **Holidays in the live candle rule** (`strategies/data/sessions.py` `trading_date` without a calendar): next
  weekday instead of next trading date; only the date label is affected, not which candles are kept, except on
  production-calendar working Saturdays.
- **Exchange fee for Si** (`strategies/backtest/config.py`, 1.0 RUB estimate): the moex.com contract card shows 3.85 RUB
  per trade registration; verify on the MOEX tariff page or a broker report and update the model
  (`docs/broker_tariffs.md`).
- **Broker tariff for real money**: the sandbox charges 0.05% of notional per side (~29x the model); at that cost
  Si H drops to Sharpe 0.79 (`strategies/reports/donchian_Si_H_commission.md`). A per-contract tariff (Finam) is
  required for this strategy; T-Invest percentage tariffs (0.015-0.04%) cost 0.2-0.35 Sharpe.
- **Finam Trade API adapter** for real money (per-contract tariff; the T-Invest adapter stays sandbox-only):
  same interface as `strategies/broker/tinvest.Sandbox` (futures, candles, positions, portfolio value, market
  orders with idempotent ids), production host allow-list decided by the owner, its own token in `.env`.
- **Verify the MOEX taker fee for Si (3.85 RUB)** on moex.com/s93 (taker/maker table) once the site or ISS is
  reachable; the paper prereg criterion 4 and `strategies/backtest/commission.py` use it (Finam total 4.30 RUB).
