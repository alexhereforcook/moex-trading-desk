# Option price history on MOEX ISS (Si, RTS)

Research note, November 2026. Source: `python3 -m strategies.data options-probe` (two sample dates per year
since 2006 plus the last two weeks) and `probe-day` on single dates. Raw numbers:
`data/history_meta/options_coverage.csv`, `data/history_meta/options_columns.txt`.

## Where the data is

- Endpoint: `history/engines/futures/markets/options/securities.json?date=YYYY-MM-DD`. It returns the whole
  options market for the day (36 550 rows on 2024-07-15, about 1 100 in 2010) with no filter by underlying.
  Rows are sorted by SECID **case-insensitively**, so the Si/RI blocks can be found by binary search over pages.
- Per-option history: `history/engines/futures/markets/options/securities/<SECID>.json`.
- SECID formats:
  - current: `Si72500BC4`, `RI120000BL5D` (strike, settlement type `B`, month letter A–L call / M–X put,
    year digit, optional weekly letter);
  - before ~2009: no settlement letter, e.g. `Si22300I8_2008`, `RI150000H8_2008`;
  - expired series are renamed `<SECID>_<YEAR>` once the code is reused. As with futures, the suffix follows
    the **decade of the trade date**, not the expiry: `RI...BF0_2000` traded in 2009 is a June 2010 option.
    The contract year has to come from the trade date plus the year digit.

An earlier version of the probe missed all three, so it reported "no options before mid-2016". That was
wrong: the history is there.

## Coverage

Median per sample date in each year. Series = expiries listed that day; front strikes = strikes of the nearest
monthly series; traded = front strikes with volume > 0 that day; OI = option rows with open interest > 0.

| Year | Si series | Si front strikes | Si front traded | Si rows with OI | RI series | RI front strikes | RI front traded | RI rows with OI |
|---|---|---|---|---|---|---|---|---|
| 2006 | 1 | 10 | 0 | 0 | 2–3 | 19 | 7 | 25 |
| 2008 | 1–2 | 24 | 3–4 | 21 | 3 | 25 | 13 | 68 |
| 2010 | 1–2 | 30 | 10 | 42 | 3–4 | 26 | 12 | 97 |
| 2012 | 2 | 30 | 15 | 50 | 6–7 | 28 | 18 | 142 |
| 2014 | 8–9 | 35 | 10 | 103 | 9–10 | 37 | 21 | 169 |
| 2016 | 5–6 | 124 | 46 | 428 | 6 | 62 | 23 | 232 |
| 2018 | 9–10 | 108 | 29 | 313 | 10–11 | 66 | 16 | 269 |
| 2020 | 10 | 112 | 30 | 403 | 10 | 63 | 22 | 257 |
| 2022 | 10 | 145 | 58 | 553 | 10 | 66 | 38 | 317 |
| 2024 | 10 | 76 | 31 | 350 | 10 | 61 | 15 | 177 |
| 2026 | 7 | 68 | 30 | 284 | 7 | 32 | 15 | 138 |

- **Weekly series** appear in 2017 (1 listed) and reach 2–3 from 2020.
- **Settlement price**: present on practically every row in every year (`SETTLEPRICE`, the exchange's model
  price from its own volatility curve).
- **Continuity**: the most-held option of each recent sample has a row on every trading day of its life
  (the 1–8 "missing" weekdays per option are exchange holidays).
- **Liquidity**: only about a third of front-month strikes trade on a given day (Si 30 of 68, RI 15 of 32 in
  2026). Back months and weeklies trade far less. Before 2014 Si options are a handful of strikes.

## What the history does not have

- **No bid/ask.** Every year has the same columns: `OPEN, LOW, HIGH, CLOSE, VOLUME, OPENPOSITION,
  SETTLEPRICE, WAPRICE, NUMTRADES, ...` (`THEOR_PRICE` is filled only in the last few days). Quotes exist only
  on today's live board (15 minutes delayed), and ISS keeps no history of them.
- Settlement is not an execution price. On rows that did trade, the median gap between `SETTLEPRICE` and the
  day's volume-weighted price `WAPRICE` is **6–17% of the option price** (2016–2026 samples). That gap mixes
  the intraday move with the spread, but it shows how far marking at settlement can be from a real fill.
- No intraday option data (no candles) in what we probed.

## Can we backtest option strategies?

**Yes, at daily frequency for Si and RTS, with hard limits.**

What works:
- Volatility research on daily settlement: IV surfaces from settlement prices, IV vs realized, term
  structure, skew. Settlement is consistent day to day and exists for every strike. Usable history: RTS from
  ~2008, Si from ~2014 (earlier Si is too thin), dense strike grids from 2016.
- Strategies that trade **front-month, near-the-money** Si/RI options at daily or slower frequency, where
  daily volume shows the strike actually traded.

Limits that must be in the backtester:
1. **Fills**: no bid/ask history, so fill at settlement (or `WAPRICE` on traded days) **plus an explicit
   spread cost**. Calibrate the spread from today's live board (Si/RTS front ATM spreads) and widen it for OTM,
   back months and weeklies. docs/protocol.md liquidity rules still apply: series without a live market are model
   prices and are not tradable.
2. **Tradability filter**: allow a trade on a strike only if it had volume that day (or OI above a floor).
   Otherwise the backtest trades on numbers nobody could have traded.
3. **Settlement-only marks are model prices.** P&L between trades marked at settlement is fine for risk;
   entry/exit at settlement on a no-trade day is not.
4. **Sample size**: two dates per year were probed. Before building on a period, download every day of it and
   recheck coverage.
5. **Regimes**: 2022-02/03 and the 2024-06-12 Si break (see docs/protocol.md) change option behaviour too. Test
   these periods separately.

Not feasible with ISS data: intraday option strategies, market making, anything that relies on quoted
spreads or queue position. For those we need to **start recording the live board now** (daily bid/ask
snapshot of Si/RTS options). In a year that gives our own quote history to calibrate spreads and check
settlement-based backtests against.
