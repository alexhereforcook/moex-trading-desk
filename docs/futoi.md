# FUTOI: open positions by participant group (research data)

Checked 2026-11-15. Loader: `strategies/data/futoi.py`, `python3 -m strategies.data futoi [TICKER] [--offline]`.
Quality reports: `data/history_meta/futoi/<TICKER>_check.txt`. Ideas on this data: `strategies/IDEAS.md` I-004 (tested
2026-11-15: no result, rejected, `strategies/reports/futoi_extreme_FUTOI5_D.md`), I-005 (registered, not tested).

## What ISS gives for free

- Endpoint: `GET https://iss.moex.com/iss/analyticalproducts/futoi/securities/<code>.json?from=YYYY-MM-DD&till=YYYY-MM-DD`
- Codes: Si `si`, RTS `ri`, BR `br`, GOLD `gd`, CNY `cr` (`gold`/`cny` return nothing). One code = the whole underlying,
  **all expiries together** (verified: FUTOI total open interest = half the sum of ISS per-contract open interest, which
  counts both sides; ratio median 0.99–1.00 on every ticker).
- Rows: a snapshot every 5 minutes during sessions (~200 per group on a weekday), one row per group:
  - `FIZ` = individuals, `YUR` = legal entities (banks, brokers' own books, funds, corporates; market makers are inside).
- Fields: `tradedate`, `tradetime`, `clgroup`, `pos` (net, contracts), `pos_long`, `pos_short` (negative), `pos_long_num`,
  `pos_short_num` (number of holders), `systime` (publication time), `sess_id`, `seqnum`, `trade_session_date`.
- **No long/short split by trade, no individual accounts, no sizes per holder**: averages only (contracts / holders).

| | from | holders, median (FIZ / YUR) | FIZ share of long OI | FIZ net / OI, median (range) |
|---|---|---|---|---|
| Si | 2020-01-03 | 18.7k / 383 | 27% | +0.18 (-0.20..+0.56) |
| RTS | 2020-01-03 | 4.4k / 82 | 54% | +0.01 (-0.61..+0.69) |
| BR | 2020-01-03 | 8.7k / 87 | 84% | +0.34 (-0.56..+0.92) |
| GOLD | 2020-01-03 | 7.2k / 97 | 52% | +0.29 (-0.43..+0.84) |
| CNY | 2022-04-21 | 10.9k / 244 | 28% | +0.19 (-0.65..+0.87) |

Individuals dominate BR (84% of longs), and are net long most of the time in BR, GOLD, Si, CNY.

## Limits

- **Free history starts 2020-01-03** (CNY 2022-04-21). Nothing older is available for free.
- **14-day delay for free users**: a request touching the last 14 days is refused (`Invalid date. Free users can't
  receive data for the last 14 days`). Live, a free user knows positions as of ~2 weeks ago. Any backtest must use
  FUTOI only up to **t − 14 days** for a signal on date t (`futoi.available_until`); fresher data needs a paid
  subscription and would be a different strategy.
- At most 1000 rows per response, newest first, `start` is ignored: the loader pages backwards by `till`.
- **Point-in-time is not verifiable before mid-2025**: every row before 2025-06 has `systime` 2025-06-21 (the history
  was re-published then). Later rows are published ~10 s after the snapshot. We cannot prove the old numbers equal
  what was shown in real time (revisions are possible but no evidence of them).
- Weekend dates: ~100 Saturday/Sunday dates per ticker since 2021-02 (working Saturdays, then weekend sessions),
  about half the weekday snapshot count. Daily research
  should use weekday dates, like realized vol.
- Intraday, the FIZ and YUR rows are not always stamped at the same moment (1.6–7% of snapshots don't net to zero);
  the end-of-day snapshot nets to zero on all but 2–8 dates. Use end-of-day (`daily.csv`).

## History is short and sits on the breaks

This is the main limitation: **~6 years of data, and almost all of it falls on structural breaks**:

- 2020-03/04: COVID crash, BR April 2020 (negative WTI, the BR contract's open interest jumped from 1.6M to 2.7M and
  collapsed by 1.6M on 2020-04-21: retail piled into oil "at the bottom").
- 2022-02/03: invasion shock, exchange halt (no FUTOI on 2022-02-28, thin 2022-03-01), non-residents locked out, so
  the composition of YUR changed for good.
- 2024-06-12: exchange USD trading stopped; Si is a different instrument after that.
- Pre-holdout data ends 2025-11-13 (the fixed holdout lock applies to FUTOI ideas too), and the signal must lag 14
  days.

What is left to test on: roughly 2020-01..2022-02 (2 years, a different market with non-residents and USD on exchange)
and 2022-04..2025-11 (3.5 years, split again in 2024 for Si). Positioning signals change slowly (weeks), so the number
of **independent** extreme episodes per ticker is small, maybe 10–20. A test will have low power: only a strong,
consistent effect across tickers and sub-periods could be told apart from noise, and a weak positive result should
be treated as no result. Expectations accordingly.

## Quality (from the check reports)

- Missing weekdays vs the futures calendar: 1 (2022-02-28, the exchange halt) on Si/RTS/BR/GOLD, none on CNY.
- Days with < 50 snapshots per group: 5–6 (2022-03-01, holiday or shortened sessions 2023-06-03, 2025-01-02, weekend
  dates).
- Calendar gaps > 5 days: only the New Year break.
- Jumps (daily change with |robust z| > 8): Si 27 (24 at expiries), GOLD 25, RTS 121, BR 221, CNY 212. The ones checked
  are real market events (expiries, 2020-03, BR 2020-04, 2022-02-21/24), not data errors. RTS/BR/CNY have many because
  their daily OI changes are fat-tailed (BR has monthly expiries). Not filtered: a strategy has to be robust to them.
- Long side = short side on every date except the 2–8 imbalance dates.

## Cache

```
data/history/futoi/<TICKER>/raw/YYYY-MM.csv   all 5-minute snapshots (complete months are not downloaded again)
data/history/futoi/<TICKER>/daily.csv         last snapshot of each date: FIZ_pos, FIZ_pos_long, FIZ_pos_short,
                                              FIZ_pos_long_num, FIZ_pos_short_num, the same for YUR, last_time, n_snapshots
```

Full download: ~35 minutes for the five tickers, one request at a time. Updates fetch only the current month.
