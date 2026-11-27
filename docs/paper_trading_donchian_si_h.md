# Paper trading plan: Donchian Si H (provisional)

Status: T-Invest **sandbox** adapter written and tested offline (2026-11-15); live checks pending network access
(see below). Nothing is connected to production. Strategy as frozen in `strategies/preregistration/donchian_si_h.md`
(version `87e11f4a28`, entry 40 / exit 20 hourly bars, 12% vol target on a 1M RUB account); live runs **v1.1** = the same code on the live candle set (version `47a5ef7d25`, `donchian_Si_H_v1.1.md`).

## Why ISS is not enough

ISS gives quotes and trades with a **15-minute delay**. The backtest decides at the close of an hourly bar and
fills at the open of the next one. With ISS the bar would be known ~15 minutes late and the fill would happen
a quarter of the bar later than modelled; on breakout days that is exactly when the price runs. Paper trading
on delayed data would measure the delay, not the strategy. A **real-time feed from the broker** is required.

## What is needed for a real-time feed

Options (both have official APIs with tokens; pick one, the other is a fallback):

| | T-Invest (Tinkoff) API | Finam Trade API |
|---|---|---|
| Market data | real-time streaming candles (1 h and 1 min), order book, last trades | real-time quotes, order book, candles |
| Paper trading | built-in **sandbox** (virtual account, orders matched against the real book) | no sandbox: paper fills are simulated by us |
| Access | brokerage account + token (read-only token for data, separate sandbox token) | brokerage account + API token |
| Client | REST gateway with `requests` (our adapter, no SDK, see below) | gRPC API, official examples |

To set up (owner's side):
1. Brokerage account with access to FORTS (derivatives) at the chosen broker.
2. API tokens: a **read-only** token for market data and a **sandbox** token (T-Invest). Stored only in `.env`
   (gitignored), never in code or commits.
3. Confirm the instrument identifiers of Si futures in the broker's catalogue (FIGI/UID or symbol) and that the
   feed covers the evening session.

On our side:
1. `strategies/live/feed.py`: a broker adapter that streams hourly candles of the front Si contract and maps
   broker candles to our trading dates (19:00 rule) and weekday-only calendar. Compare broker candles with ISS
   history for the overlap period before trusting them (prices, volume, bar boundaries).
2. Roll calendar: front contract and roll date from our roll config, **live roll lead `n_live = 3` trading
   days** before expiry (data N is 1), i.e. roll earlier than the backtest for execution margin.
3. `strategies/live/paper.py`: on every completed hourly bar, rebuild the strategy view from history + live
   bars, compute the target position (signal x vol-target contracts) with the same code as the backtest, and
   send an order for the next bar open: to the T-Invest sandbox, or a simulated fill at the first trade/quote
   of the next bar.
4. A **shadow replay**: every evening rerun the backtest engine on the day's bars and compare signals, target
   sizes and fills with what paper trading did. Any signal mismatch is a bug to fix before going further.
5. Journal of every decision, order, fill (time, price, quote at the moment) in `strategies/paper/`.
6. Runs on an always-on machine (a Mac that sleeps misses bars): a small VPS in Russia or a home server,
   with alerts on missed bars, rejected orders, feed disconnects.

## T-Invest sandbox: what exists

- `strategies/broker/tinvest.py`: REST adapter (`requests`, no SDK). The official SDK `t-tech-investments` is
  quarantined on PyPI (no files); the archived GitHub repos are dead; a new unverified GitHub org also publishes an
  `invest-python`. T-Bank's own registry (`opensource.tbank.ru`) could not be verified from here, so no SDK is used.
- Safety: the sandbox URL is a constant; any other host, and production `invest-public-api.*` by name, raises
  `ProductionForbidden`, checked at construction and on every request. The token comes only from `.env`
  (`TINVEST_SANDBOX_TOKEN`), is redacted from every error and log line, and is never printed; account and order ids
  are not written to reports. TLS verification is never disabled: a `CERTIFICATE_VERIFY_FAILED` is reported with
  a hint (explicit CA bundle for tbank hosts only, owner's decision). Tests: `tests/test_tinvest.py`.
- CLI (`python3 -m strategies.broker ...`): `check`, `setup` (open or reuse a sandbox account, fund to 1M RUB),
  `front` (current Si front), `reconcile` (T-Invest vs ISS hourly candles of the front, report
  `strategies/reports/tinvest_vs_iss_Si_H.md`), `test-order` (buy and sell 1 Si at market, fills and commission,
  report `strategies/reports/tinvest_sandbox_test_order.md`).
- **Network and TLS (2026-11-15)**: through the VPN the TLS handshake to `*.tbank.ru` times out (T-Bank drops
  foreign exit IPs); with the VPN off it connects. The server chain is `*.tbank.ru` <- Russian Trusted Sub CA <-
  Russian Trusted Root CA (Ministry of Digital Development), a root certifi does not have. The adapter trusts
  certifi + that root, only for tbank hosts, pinned by SHA-256
  `D2:6D:2D:02:31:B7:C3:9F:92:CC:73:85:12:BA:54:10:35:19:E4:40:5D:68:B5:BD:70:3E:97:88:CA:8E:CF:31`, matched
  against three sources before use: the file from Gosuslugi (gu-st.ru), the root the sandbox server sends
  (byte-identical DER) and Sber's published fingerprint (developers.sber.ru/docs/en/smarthome/c2c/ca); the
  captured leaf + Sub CA verify against it with `openssl verify` and only that root as trust anchor. Nothing is
  installed system-wide. Tests: `tests/test_tinvest_tls.py` (forged root refused, impostor CA refused, other hosts
  never use the bundle, requests really uses the pinned context).

## T-Invest sandbox: first checks (2026-11-15, VPN off)

- `check` / `setup`: sandbox reachable with the pinned root; a new sandbox account funded with 1,000,000 RUB.
- `front`: SiZ6, lot 1, step 1. T-Invest `expirationDate` is **2026-12-18T00:00Z**, but the last trading day is
  **2026-12-17** (3rd Thursday; ISS `LASTTRADEDATE` and `LSTTRADE` both say so): the T-Invest field is the
  settlement date. Rolls use the ISS date only (`broker.expiry.iss_last_trade_date`, `tinvest.live_front_si`, roll
  date = `n_live` = 3 weekdays before it: SiZ6 -> SiH7 on 2026-12-14); no ISS date -> refuse (test in
  `tests/test_tinvest.py`).
- `reconcile --weeks 4` (SiZ6 hourly, 2026-10-18..2026-11-15, `strategies/reports/tinvest_vs_iss_Si_H.md`):
  415 candles matched, high/low/close identical to the tick on all of them, volume identical on 99.5%.
  - The 4 ISS-only candles are **Sunday 2026-10-18 09:00, 10:00, 11:00, 12:00 MSK** (weekend session), i.e. before
    the first hour requested from T-Invest (run at ~13:xx MSK, window from 13:00 four weeks earlier); ISS was
    fetched by whole days. A window artefact, not a feed gap: no hour inside the common window is missing on
    either side. Fixed: both sides are now cut to the same window and one-side candles are listed with dates.
  - The only price difference: **2026-10-21 12:00 MSK** (Wednesday, mid main session, not a session open), open
    82936 on T-Invest vs 82931 on ISS (= ISS close of 11:00), 5 ticks; high/low/close equal. Most likely the
    two feeds attribute a trade at the 12:00:00 boundary to different hours (the 0.5% volume mismatch = 2
    candles, not identified in this report). Harmless for Donchian Si H: signals use high/low/close; the open
    only enters the backtest's fill price.
  - Verdict: T-Invest hourly candles can replace ISS for live bars. Re-run `reconcile` before paper trading
    (with the fixed window) and look at weekend and evening-session hours in particular.

## Backtest vs live: one candle set, one roll rule (2026-11-15)

- **Candles**: one rule in `strategies/data/sessions.py` (`keep_mask`), used by `load_bars`, live and the shadow
  replay: trading date Monday..Friday (19:00 rule) and no Saturday/Sunday daytime candles. Weekend sessions
  (regular since 2026-07-18; the exchange counts them inside Monday's trading date) are never seen; Friday's
  evening session stays part of Monday. The pre-holdout history has no weekend-session candles in the series, so
  the Si H protocol metrics are unchanged. The holdout window has 257 of them and **the 2026-11-14 holdout run
  included them** as Monday bars. Re-checked once as v1.1 (`strategies/preregistration/donchian_Si_H_v1.1.md`, live candle set): PASS, Sharpe 1.73 (stress 1.60), max DD -5.7%, 55 trades; status stays provisional and paper trading tests the strategy.
- **Roll**: live rolls `n_live` = 3 weekdays before the ISS last trading day (`strategies/live/rules.py`); the
  backtest series rolls N = 1 trading day before it (calibrated from OI crossovers). Diagnostic run with the live
  rule (pre-holdout, journal kind `diagnostic`, `strategies/reports/donchian_Si_H_live_consistency.md`): Sharpe
  1.22 vs 1.23, ATR-stress Sharpe 1.13 vs 1.13, max DD -13.2% vs -13.6%, 682 vs 684 trades. No material
  difference; nothing changed in the strategy.
- **Shadow replay**: rebuilds the series with exactly the live roll rule (`strategies/live/shadow.build_series(...,
  roll="live")`) and loads it through `load_bars` (live candle set); live code takes the roll from
  `rules.roll_date` and the candles through `rules.keep_mask`. Tests: `tests/test_live_rules.py`.
- Holidays are not counted by the live roll (backlog in `strategies/STATUS.md`): 15 of 91 Si rolls would be 1-2 days
  later than a trading-day count, mostly June contracts.

## T-Invest sandbox: what is still needed to run Si H

1. **Network and checks** (first): direct route to `sandbox-invest-public-api.tbank.ru` working; then run
   `check`, `setup`, `front`, `reconcile --weeks 4`, `test-order` and read the reports. Reconciliation must show
   identical hourly candles (prices to the tick, same bar boundaries in MSK, evening session included) before the
   broker feed is trusted; volume differences are acceptable if explained.
2. **Server**: an always-on Linux machine **in Russia** (small VPS or a home box; a sleeping Mac misses bars, and a
   foreign IP is likely refused by T-Bank). Python 3.13, the repo, `.env` with the sandbox token only (chmod 600),
   clock synced (NTP), timezone irrelevant (all times handled in UTC/MSK explicitly), a scheduler, logs
   rotated. No production token on that machine.
3. **Schedule**: a job every hour at hh:01 MSK during sessions: fetch the last completed hourly candle of the
   front (REST `GetCandles`, `isComplete`), append it to history, compute the target, place a market order if the
   target changed. Skip weekend sessions (the strategy uses weekday bars only) and clearing breaks; if the
   candle is not complete by hh:05, skip the bar and alert.
4. **History + live join**: ISS continuous hourly series up to yesterday (`strategies/data`), T-Invest candles of
   the current front after that; the newest contract has adjustment ratio 1, so live bars append unadjusted. Roll
   to the next contract `n_live = 3` trading days before expiry (`roll_config.json`), as two orders (close old,
   open new) at the same bar open.
5. **Same code as the backtest**: `Donchian(entry=40, exit=20)` version `87e11f4a28` on `strategy_view`, sizing
   `vol_target_contracts` on a fixed 1M account; a version mismatch refuses to trade.
6. **Signal reconciliation (shadow replay)**: every evening rebuild the series with the live roll rule and the
   live candle set (`strategies/live/shadow.py`, ISS hourly candles, delayed but complete) and rerun the backtest
   engine; signals and target contracts must equal what the live job did, bar
   by bar. Any mismatch stops trading until explained. Also reconcile sandbox positions and cash with our own
   state every hour (positions from `GetSandboxPositions`).
7. **Kill switches**: (a) the adapter refuses production hosts (built); (b) a `STOP` file in the repo halts new
   orders; (c) hard cap on contracts (2x the vol-target size of the day, absolute max 30) and at most 2 orders
   per bar plus roll orders; (d) stale data: no complete candle for 2 hours during a session -> no orders; (e)
   position mismatch between broker and our state -> flatten nothing automatically, halt and alert; (f) drawdown
   10% of the account -> halt for review; (g) idempotent `orderId` per (bar, target) so a retry never doubles an
   order.
8. **Journal and alerts**: every decision, order, fill, commission and the quote at the moment in
   `strategies/paper/` (CSV, committed nightly); alerts on errors, halts, missed bars.
9. **What the sandbox can't tell us**: fills and commissions come from T-Bank's emulator, not from the exchange
   queue or our broker tariff (Finam 0.45 RUB + exchange fee estimate); measured sandbox slippage is likely
   optimistic. Signal fidelity and operations are the real test here; execution quality needs real orders later
   (1 contract).

## Rules of the paper period

The binding criteria and decision rule are in `strategies/preregistration/donchian_Si_H_paper.md` (committed before
the start); the notes below are background.


- Duration: at least **3 months** (docs/protocol.md requires >= 1 month; the strategy makes ~4 round trips a month, so a
  single month says nothing about P&L and very little about execution).
- Weekend sessions: no trading (the strategy is built on weekday bars only).
- Clearing breaks (14:00-14:05, 18:50-19:05) and the evening session: orders only at bar opens with a live market;
  log orders that could not be placed.
- Kill switch: drawdown of 10% of the account in paper -> stop and review; any signal mismatch with the shadow
  replay -> stop until fixed.

## What paper trading has to show

1. Signal fidelity: 100% of live signals equal the shadow replay.
2. Execution: measured slippage per contract vs the model (1 tick normal, max(1 tick, 1% ATR) stress). If real
   slippage is above the stress model, rerun the protocol with measured costs before anything else.
3. Operations: no missed bars, rolls executed on schedule, feed gaps handled.
4. P&L inside the trade-bootstrap band of the backtest (wide by nature over 3 months; it is a sanity check,
   not proof).

Only after that: a decision on real money, starting with the smallest size (1 contract) and the same logs.

## Known weaknesses to keep in mind

- Deflated Sharpe 0.81: after 184 trials of the trend idea the edge is not statistically established.
- Trend profile: a handful of trades make most of the P&L (99% from the top 5 in the holdout year). Months of
  small losses are normal and are not a reason to switch it off; missing one big trend is the real risk.
- Exchange fees are estimates (TODO-verify against the broker report); historical margin rates are approximated.
- Regime risk: Si now settles on the CBR OTC rate (since 2024-06-12); the strategy has ~1.4 years of history in
  this regime outside the holdout.

## Account size

Vol sizing needs enough capital for whole contracts to follow the 12% target. Pre-holdout backtest
(2011-12..2025-11), same strategy, only the account changes (not logged as trials: a feasibility check, not a
strategy change). One Si contract moves ~8.8k RUB a year (median; 2.5k..23k from calm to crisis); margin per
contract ~10k RUB (today's rate, approximation).

| Account | Contracts (median / p5) | Flat when a signal is on | Volatility | Sharpe | Max DD | Corr. with ideal fractional sizing |
|---|---|---|---|---|---|---|
| 100k | 1 / 0 | 5.1% | 12.4% | 1.02 | -17.3% | 0.966 |
| 200k | 3 / 1 | 2.1% | 12.2% | 1.17 | -12.3% | 0.988 |
| 300k | 4 / 1 | 0.8% | 12.0% | 1.29 | -13.6% | 0.995 |
| 500k | 7 / 2 | 0.8% | 12.1% | 1.22 | -13.2% | 0.999 |
| 1M | 14 / 5 | 0.8% | 12.1% | 1.23 | -13.6% | 1.000 |

- **Minimum ~300k RUB**: from there the account tracks the backtest (correlation 0.995+). Below it rounding to
  whole contracts makes risk lumpy: at 100k the position is 0, 1 or 2 contracts and the strategy sits out 5% of
  its signals; at 200k it is usable but already 1.2% off in tracking. Sharpe differences between 200k-1M rows
  are rounding noise, not an argument for a particular size.
- **Risk does not shrink with the account**: the target is 12% volatility at every size, so the expected
  drawdown in % is the same (about -13%); in RUB it is ~27k on 200k, ~68k on 500k, ~136k on 1M.
- **Margin**: peak margin use ~38% of the account at today's rates. The exchange raises margins in crises
  (2022), and the broker adds its own buffer; on a small account that can force a cut at the worst moment. Keep
  free cash well above the modelled margin, or cap contracts lower in practice.
