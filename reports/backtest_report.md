# Backtest report (trend, from 2007): GO

Period 2007-01-03 to 2026-12-15, start capital $10,000, costs 0.15% FX + 0.05% slippage per side.
Watchlist: SPY, IWM, EFA, EEM, IEF, TLT, GLD, DBC.

## Verdict

| Check | Result | Needed | Pass |
| --- | --- | --- | --- |
| Trades | 148 | >= 30 | yes |
| Robustness (+-20%) | see table | all PF > 1.0 | yes |
| CAGR vs SPY | 9.3% vs 10.3% | at most 2.0 pts below | yes |
| Max drawdown vs SPY | -20.3% vs -55.2% | at most 50% of SPY's | yes |

## Desk vs. buying and holding SPY

| | Desk | SPY buy & hold |
| --- | --- | --- |
| CAGR | 9.3% | 10.3% |
| Max drawdown | -20.3% | -55.2% |
| Last 12 months | +4.7% | +2.9% |
| Final value | $59,444 | $70,249 |

## Calendar years (Desk vs SPY)

| Year | Desk | SPY |
| --- | --- | --- |
| 2007 | +20.6% | +5.3% |
| 2008 | +11.5% | -36.8% |
| 2009 | +8.3% | +26.4% |
| 2010 | +8.0% | +15.1% |
| 2011 | +15.4% | +1.9% |
| 2012 | +0.7% | +16.0% |
| 2013 | +22.9% | +32.3% |
| 2014 | +7.9% | +13.5% |
| 2015 | -11.8% | +1.2% |
| 2016 | +11.8% | +12.0% |
| 2017 | +15.0% | +21.7% |
| 2018 | -4.5% | -4.6% |
| 2019 | +3.2% | +31.2% |
| 2020 | +28.5% | +18.3% |
| 2021 | +23.2% | +28.7% |
| 2022 | -5.3% | -18.2% |
| 2023 | -2.4% | +26.2% |
| 2024 | +10.4% | +24.9% |
| 2025 | +29.5% | +17.7% |
| 2026 | +4.7% | +2.4% |

## Trades

- Trades: 148, win rate 57%
- Average win +10.54%, average loss -4.40%
- Average R multiple +0.35
- Exit reasons: {'rotation': 142, 'stop': 5, 'stop (gap)': 1}
- Signals skipped: 0 (price ran >0.5%), 0 (all 3 slots full)
- Kill-switch pauses: 0

| Ticker | Trades | Win rate | P&L ($) |
| --- | --- | --- | --- |
| GLD | 20 | 60% | 17,447 |
| DBC | 13 | 54% | 8,613 |
| EFA | 15 | 80% | 6,956 |
| TLT | 12 | 83% | 5,171 |
| EEM | 20 | 45% | 4,732 |
| IWM | 27 | 44% | 3,483 |
| SPY | 23 | 48% | 2,030 |
| IEF | 18 | 67% | 1,012 |

## Robustness (each setting shifted -20% and +20%, rounded)

| Variant | Trades | PF | CAGR | Max DD | |
| --- | --- | --- | --- | --- | --- |
| momentum_days = 101 | 177 | 2.07 | 6.8% | -22.9% | pass |
| momentum_days = 151 | 148 | 2.10 | 6.5% | -32.3% | pass |
| trend_sma = 168 | 151 | 3.20 | 10.3% | -18.1% | pass |
| trend_sma = 252 | 145 | 2.89 | 9.2% | -17.4% | pass |
| top_n = 2 | 144 | 1.72 | 7.4% | -29.9% | pass |
| top_n = 4 | 176 | 2.78 | 7.8% | -17.9% | pass |
| disaster_stop_pct = 10 | 150 | 2.62 | 9.0% | -21.7% | pass |
| disaster_stop_pct = 14 | 148 | 2.92 | 9.6% | -20.3% | pass |

## Not simulated

- Earnings and Fed/CPI blackouts (the live bot applies them; history is not reliable enough here).
- Kill switch is simulated as a 5-day pause; live it stops the bot until you restart it.
- Survivorship: today's watchlist is tested on the past.