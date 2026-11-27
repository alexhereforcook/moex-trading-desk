# T-Invest sandbox vs ISS: hourly candles of SiZ6

Window 2026-10-18 09:00:00 .. 2026-11-15 11:00:00 (candle start, Moscow time), incomplete candles dropped. Tick 1 point.

| | candles |
|---|---|
| T-Invest | 415 |
| ISS | 419 |
| matched | 415 |
| only T-Invest | 0 |
| only ISS | 4 |

| field | exact match | p99 diff, ticks | max diff, ticks |
|---|---|---|---|
| open | 99.8% | 0 | 5 |
| high | 100.0% | 0 | 0 |
| low | 100.0% | 0 | 0 |
| close | 100.0% | 0 | 0 |
| volume | 99.5% | ratio T-Invest/ISS median 1.000 (p5 1.000, p95 1.000) | |

One side only, by hour of day (MSK): T-Invest {}, ISS {9: 1, 10: 1, 11: 1, 12: 1}.

Largest differences:

| begin | T-Invest O/H/L/C | ISS O/H/L/C | max diff, ticks |
|---|---|---|---|
| 2026-10-21 12:00:00 | 82936/82973/82829/82909 | 82931/82973/82829/82909 | 5 |
