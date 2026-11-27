# Donchian Si H v1.1: commission as % of notional (diagnostic, pre-holdout)

Same strategy and sizing (40/20, 12% vol target, 1M RUB), 2011-12-19..2025-11-12, live candle set. Only the commission model changes. Logged as kind `diagnostic` (not trials). The sandbox charged **0.05% of notional** per side (41.65 RUB on 83,306) on 2026-11-16.

| commission per side | Sharpe | annual return | max DD | trades | contracts/year | costs RUB/year |
|---|---|---|---|---|---|---|
| model: 0.45 + 1.0 RUB fixed + 1 tick | 1.23 | +14.8% | -13.6% | 684 | 1,953 | 4,785 |
| real Finam: 4.30 RUB fixed + 1 tick | 1.18 | +14.2% | -13.7% | 684 | 1,953 | 10,352 |
| real Finam: 4.30 RUB fixed + ATR stress slippage | 1.09 | +13.2% | -14.4% | 684 | 1,953 | 21,044 |
| 0.010% of notional + 1 tick | 1.16 | +14.0% | -14.0% | 684 | 1,953 | 12,669 |
| 0.025% of notional + 1 tick | 1.02 | +12.4% | -14.7% | 684 | 1,953 | 28,743 |
| 0.050% of notional + 1 tick | 0.79 | +9.7% | -17.2% | 684 | 1,953 | 55,534 |
| 0.100% of notional + 1 tick | 0.35 | +4.4% | -26.2% | 684 | 1,953 | 109,114 |
| 0.150% of notional + 1 tick | -0.08 | -1.0% | -58.1% | 684 | 1,953 | 162,695 |
| 0.200% of notional + 1 tick | -0.49 | -6.4% | -103.6% | 684 | 1,953 | 216,275 |
| 0.050% of notional + ATR stress slippage | 0.70 | +8.6% | -18.6% | 684 | 1,953 | 66,226 |

Commission per side at which Sharpe falls to 0.3: **0.106%** of notional; to 0: **0.141%**.

Turnover is driven by vol-target resizes and rolls as much as by the ~49 round trips a year: every contract traded pays the commission. A percentage tariff is therefore much more expensive for this strategy than the per-contract model, and the real broker tariff has to be verified before real money (`docs/broker_tariffs.md`).
