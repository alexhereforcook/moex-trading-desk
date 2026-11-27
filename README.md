# Trading Desk (MOEX)

A research desk for the Moscow Exchange: a terminal-style dashboard with options analytics, a futures backtester
that enforces a strict validation protocol in code, and a paper-trading job for a T-Invest sandbox account.

**Trading happens only in the broker's sandbox (T-Invest sandbox account), with no real money.** The adapter refuses
production hosts by design.

The point of the project is the process: every strategy idea is registered before its first backtest, every run is
logged and counted toward a Deflated Sharpe, and the holdout window can be used once per strategy version. Most ideas
tested here were rejected, and the reports say so.

![Dashboard](docs/img/dashboard.png)

*Paper trade (simulated), not real money.*

## What is in here

**Dashboard** (`app/`, FastAPI + vanilla JS + Plotly)
- Options: IV versus realized volatility across 20+ MOEX underlyings, smiles (market points + SVI fit), 3D IV
  surface, ATM term structure, Black-76 calculator. IV is computed from clearing settlement prices; expiries without
  live two-sided quotes are shown hollow and never used for signals.
- Futures: return distributions versus the normal curve, FUTOI positioning (individuals versus legal entities), a
  returns heatmap.
- Strategies tab: reads the protocol reports written by the backtester; it computes nothing on its own.

![Options tab: Si futures options](docs/img/options.png)

**Backtester** (`strategies/backtest/`): futures P&L in RUB on real contracts with rolls, per-contract fees,
slippage, 12% volatility-target sizing. The protocol (`docs/protocol.md`, `protocol.py`) has 8 checks, and a
strategy that fails one does not go to paper trading:

1. a fixed holdout window, one final run per version, preregistered criteria (`strategies/preregistration/`);
2. trial log (`strategies/journal.csv`) and a Deflated Sharpe counted over the whole idea family (`strategies/IDEAS.md`);
3. walk-forward with plateau-based parameter selection, a stitched out-of-sample curve and walk-forward efficiency;
4. costs at x1 and x2, plus ATR-scaled stress slippage;
5. a look-ahead test (corrupted future bars must not change past signals);
6. parameter robustness (plateau centre, never the raw maximum);
7. benchmarks: buy & hold and 1000 random-entry runs;
8. Monte Carlo: execution noise, trade bootstrap, synthetic markets (a trend edge must vanish on i.i.d. data).

Every strategy is also reported per market regime (2014 float, 2022, the June 2024 end of exchange USD trading).

![Strategies tab: protocol report, walk-forward curve, parameter plateau](docs/img/strategies.png)

**Data** (`strategies/data/`): MOEX ISS history (daily from 2002–2011 depending on the ticker, hourly from 2011-12),
continuous series with data-calibrated rolls, quality checks, FUTOI loader with its 14-day delay respected,
expired-contract renaming handled.

**Broker and live job** (`strategies/broker/`, `strategies/live/`): a REST adapter for the T-Invest **sandbox only**
(no SDK; it refuses production hosts; TLS verified against a pinned root certificate), candle reconciliation against
ISS, and the hourly job core: state, deterministic order ids, kill switch, and a shadow replay that rebuilds every
decision from the backtest rules. Scheduling and alerting for the paper server are not part of this repository.

## Results so far

From `strategies/STATUS.md` and `strategies/reports/`:

| Strategy | Status | Note |
|---|---|---|
| Donchian breakout, Si (USD/RUB) hourly | provisional | 7 of 8 checks: fails the Deflated Sharpe (0.81 < 0.95); passed its preregistered holdout. Paper trading in the sandbox, not real money. |
| Donchian on Si daily, RTS daily/hourly | rejected | Deflated Sharpe, walk-forward, Monte Carlo |
| Trend portfolio, 6 futures | rejected | worse than Si hourly alone |
| FUTOI retail-extremes contrarian | rejected | against its preregistration |
| Mean reversion (example) | rejected | negative in most regimes |

One year of holdout returns has a Sharpe standard error of about 1.0. Passing it makes a strategy provisional, not
proven. Nothing in this repository is investment advice or a claim of future returns.

## Run

```bash
python3 -m pip install -r requirements.txt
python3 run.py                       # http://127.0.0.1:8000
python3 -m pytest tests              # tests that need downloaded history are skipped
```

The repository ships code and reports, no market data. To fill the dashboard and run backtests:

```bash
python3 -m strategies.data build Si              # ISS history, continuous series, roll calibration -> data/
python3 -m strategies.data futoi Si              # FUTOI positioning
python3 -m strategies.backtest protocol donchian Si --tf H     # full protocol -> strategies/reports/
```

Option snapshots per asset are built from the Options tab (**BUILD FROM ISS**) or the `BUILD` command. MOEX ISS is
free and needs no key; bid/ask is delayed by 15 minutes and IV uses settlement prices (one update per day).
ISS sometimes rejects non-Russian IP addresses.

Keys `1`-`4` switch tabs, `/` focuses the command line (`HELP` lists commands: `DIST Si H`, `POS`, `HEAT`,
`BT donchian Si H`, ...).

## Layout

```
run.py                     starts the app
app/                       FastAPI routes, JSON shaping, background jobs, static UI
engines/volatility/        options engine: ISS download -> parity forwards, Black-76 IV, SVI -> realized vol
strategies/data/           ISS futures history, continuous series, rolls, quality, FUTOI, option recorder
strategies/backtest/       engine, costs, sizing, protocol, walk-forward, plateau, Monte Carlo, reports
strategies/examples/       Donchian breakout, mean reversion
strategies/positioning/    FUTOI positioning strategy (rejected)
strategies/broker/         T-Invest sandbox adapter (REST), reconciliation
strategies/live/           live candle and roll rules, hourly job core, shadow replay
strategies/reports/        protocol reports (.md + .json + charts)
strategies/preregistration/ frozen versions, parameters, data hashes and criteria before each holdout run
docs/                      protocol, option history notes, FUTOI, broker tariffs, paper-trading plan
ops/                       launchd job for the local option quote recorder (macOS)
tests/                     pytest
```
