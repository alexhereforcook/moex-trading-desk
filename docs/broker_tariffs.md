# Futures commissions: Finam vs T-Invest, Si contract (as of 2026-11-16)

Why this matters: Donchian Si H trades ~1,950 contracts a year (round trips plus vol-target resizes and rolls), so a
percentage tariff costs an order of magnitude more than a per-contract one
(`strategies/reports/donchian_Si_H_commission.md`, `python3 -m strategies.backtest commission`).

Per side, for one Si contract at 83,300 points (notional 83,300 RUB, Si point value 1 RUB):

| Venue / tariff | Broker fee | Exchange fee | Per side, Si | Backtest Sharpe at that cost* | Status |
|---|---|---|---|---|---|
| Backtest model | 0.45 RUB (Finam) | 1.0 RUB (estimate) | 1.45 RUB (0.002%) | 1.23 | model, exchange fee **not verified** |
| Finam "Единый дневной" | 0.45 RUB per contract | charged separately | 0.45 + exchange | **1.18** at 4.30 RUB (stress 1.09), computed | broker fee from the official tariff page via search, page not opened by us |
| T-Invest "Трейдер" (since 2026-06) | 0.04% of contract value (daily turnover <= 5M RUB), 0.03% (5-10M), 0.025% (> 10M) | not stated in the source | 33.3 RUB at 0.04% | ~0.88 (interpolated) | T-Bank's own post, page not opened by us; exchange fee on top **unknown** |
| T-Invest "Премиум" (since 2025-09-19) | 0.025% (turnover <= 12M), 0.02% (12-17M), 0.015% (> 17M) | not stated | 20.8 RUB at 0.025% | ~1.02 | two sources agree; one T-Bank help page says 0.06%, another 0.015% flat: **conflicting** |
| T-Invest "Инвестор" | not found | - | - | - | **not found** |
| T-Invest sandbox (observed) | 0.05% of notional | included? | 41.65 RUB (buy 83,306 / sell 83,305, 2026-11-16) | 0.79 | **measured** (our test order) |
| MOEX exchange fee, Si | - | 3.85 RUB "сбор за регистрацию сделки" on the SiU6 contract card | - | - | seen in a search snippet of moex.com; participant category (taker/maker) unclear; MOEX charges takers only (makers 0) under the asymmetric model. **Not verified**: moex.com and ISS were not reachable from this machine when checked |

\* From the diagnostic grid (pre-holdout, 2011-12..2025-11, same strategy): 0.01% -> 1.16, 0.025% -> 1.02, 0.05% -> 0.79,
0.1% -> 0.35; Sharpe falls to 0.3 at 0.106% and to 0 at 0.141% of notional per side. Historical Si prices were lower
(30-60k), so a percentage tariff cost less per contract in early years than at today's 83k.

## What follows

- **Finam per-contract pricing suits this strategy far better** than any T-Invest percentage tariff: ~4-5 RUB per side
  vs 20-40 RUB. T-Invest stays the data/sandbox venue; real money is a broker decision for the owner.
- **The exchange fee in the model (1.0 RUB) is probably too low**: if 3.85 RUB is the taker fee for Si, the model
  should use ~4.30 RUB per side (Sharpe ~1.2, still far from the percentage tariffs). To verify on moex.com
  ("Тарифы срочного рынка", s93/a90) or from a broker report, then update `strategies/backtest/config.py`.
- **Owner's decision (2026-11-16)**: the real tariff is 4.30 RUB per contract and side (Finam 0.45 + MOEX taker
  fee 3.85, we trade at market). Backtest at 4.30: Sharpe 1.18 (ATR stress 1.09), +14.2% a year, max DD -13.7% vs the
  model's 1.23 / +14.8% / -13.6%. Paper criterion 4 is judged on P&L with this tariff (floor -6.70%).
- **Paper trading P&L** is reported in two variants (`python3 -m strategies.live report`): with the sandbox's
  commissions and with a real tariff (default: the backtest model per contract; `--per-contract` or `--pct` to
  change).

## Sources

- Finam "Единый дневной": https://broker.finam.ru/landing/tariffs-n2-day/ ; overview https://www.sravni.ru/invest/brokerskoe-obsluzhivanie/broker/finam-broker/
- T-Invest "Трейдер" futures cut (2026-06-08): https://www.tbank.ru/invest/social/profile/T-Investments/snizhaem-komissii-po-fyuchersam/
- T-Invest "Премиум" futures (2025-09-19): https://finuslugi.ru/navigator/news/novosti_bankovskoj_otrasli/t_investitsii_snizili_komissiyu_na_torgovlyu_fyuchersami_dlya_polzovatelej_tarifa_premium ;
  https://www.tbank.ru/bank/help/general/premium/services/investment/ ; https://www.tbank.ru/invest/trader/
- MOEX derivatives tariffs: https://www.moex.com/s93 , https://www.moex.com/a90 ; Si contract card: https://www.moex.com/ru/derivatives/futures-on-currency/siu6
