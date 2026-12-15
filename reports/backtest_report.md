# Backtest report (trend): NO-GO

Period 2018-01-02 to 2026-12-15, start capital $10,000, costs 0.15% FX + 0.05% slippage per side.
Watchlist: SPY, IWM, EFA, EEM, IEF, TLT, GLD, DBC.

## Verdict

| Check | Result | Needed | Pass |
| --- | --- | --- | --- |
| Trades | 69 | >= 30 | yes |
| Profit factor | 2.37 | > 1.2 | yes |
| Last 12 months | +4.7% | > 0% | yes |
| Max drawdown | -20.3% | better than -15% | NO |
| Robustness (+-20%) | see table | all PF > 1.0 | yes |
| Return / max drawdown vs SPY | 0.41 vs 0.38 | higher than SPY | yes |

## Desk vs. buying and holding SPY

| | Desk | SPY buy & hold |
| --- | --- | --- |
| CAGR | 8.4% | 12.8% |
| Max drawdown | -20.3% | -33.7% |
| Last 12 months | +4.7% | +2.9% |
| Final value | $20,542 | $29,455 |

## Trades

- Trades: 69, win rate 45%
- Average win +14.29%, average loss -4.60%
- Average R multiple +0.32
- Exit reasons: {'rotation': 66, 'stop': 3}
- Signals skipped: 0 (price ran >0.5%), 0 (all 3 slots full)
- Kill-switch pauses: 0

| Ticker | Trades | Win rate | P&L ($) |
| --- | --- | --- | --- |
| GLD | 9 | 56% | 5,214 |
| DBC | 6 | 33% | 2,435 |
| EFA | 9 | 78% | 1,252 |
| TLT | 4 | 75% | 640 |
| EEM | 10 | 20% | 556 |
| IWM | 14 | 36% | 495 |
| IEF | 5 | 60% | 115 |
| SPY | 12 | 33% | -165 |

## Robustness (each setting shifted -20% and +20%, rounded)

| Variant | Trades | PF | CAGR | Max DD | |
| --- | --- | --- | --- | --- | --- |
| momentum_days = 101 | 79 | 2.10 | 6.8% | -18.1% | pass |
| momentum_days = 151 | 63 | 2.01 | 6.7% | -23.4% | pass |
| trend_sma = 168 | 69 | 2.93 | 9.9% | -18.1% | pass |
| trend_sma = 252 | 66 | 2.60 | 9.0% | -17.4% | pass |
| top_n = 2 | 63 | 1.38 | 3.9% | -28.6% | pass |
| top_n = 4 | 82 | 2.39 | 6.6% | -17.9% | pass |
| disaster_stop_pct = 10 | 70 | 2.18 | 7.7% | -21.7% | pass |
| disaster_stop_pct = 14 | 69 | 2.54 | 8.7% | -20.3% | pass |

## Not simulated

- Earnings and Fed/CPI blackouts (the live bot applies them; history is not reliable enough here).
- Kill switch is simulated as a 5-day pause; live it stops the bot until you restart it.
- Survivorship: today's watchlist is tested on the past.