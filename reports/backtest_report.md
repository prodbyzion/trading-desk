# Backtest report: NO-GO

Period 2018-01-02 to 2026-12-15, start capital $10,000, costs 0.15% FX + 0.05% slippage per side.
Watchlist: SPY, IWM, DIA, XLE, XLF, XLV, JPM, XOM, LLY, COST, WMT, CAT, V, HD, UNH.

## Verdict

| Check | Result | Needed | Pass |
| --- | --- | --- | --- |
| Trades | 140 | >= 30 | yes |
| Profit factor | 1.07 | > 1.2 | NO |
| Last 12 months | -3.4% | > 0% | NO |
| Max drawdown | -12.2% | better than -15% | yes |
| Robustness (+-20%) | see table | all PF > 1.0 | yes |

## Desk vs. buying and holding SPY

| | Desk | SPY buy & hold |
| --- | --- | --- |
| CAGR | 0.4% | 12.8% |
| Max drawdown | -12.2% | -33.7% |
| Last 12 months | -3.4% | +3.0% |
| Final value | $10,393 | $29,468 |

## Trades

- Trades: 140, win rate 48%
- Average win +3.28%, average loss -2.64%
- Average R multiple +0.03
- Exit reasons: {'time stop': 64, 'stop': 36, 'target': 29, 'stop (gap)': 9, 'target (gap)': 2}
- Signals skipped: 36 (price ran >0.5%), 18 (all 3 slots full)
- Kill-switch pauses: 13

| Ticker | Trades | Win rate | P&L ($) |
| --- | --- | --- | --- |
| CAT | 16 | 62% | 834 |
| LLY | 15 | 67% | 445 |
| JPM | 7 | 57% | 232 |
| WMT | 13 | 38% | 111 |
| HD | 7 | 43% | 25 |
| COST | 9 | 44% | 9 |
| XLE | 3 | 67% | 5 |
| DIA | 16 | 56% | -20 |
| UNH | 7 | 43% | -28 |
| V | 10 | 40% | -49 |
| SPY | 5 | 40% | -71 |
| XLF | 11 | 36% | -217 |
| IWM | 5 | 40% | -232 |
| XLV | 13 | 38% | -288 |
| XOM | 3 | 0% | -364 |

## Robustness (each setting shifted -20% and +20%)

| Variant | Trades | PF | CAGR | Max DD | |
| --- | --- | --- | --- | --- | --- |
| Stop multiple = 1.6 | 139 | 1.21 | 1.3% | -11.6% | pass |
| Stop multiple = 2.4 | 136 | 1.08 | 0.4% | -10.5% | pass |
| Target multiple = 2.4 | 145 | 1.02 | 0.1% | -14.9% | pass |
| Target multiple = 3.6 | 138 | 1.08 | 0.5% | -11.6% | pass |
| Breakout lookback = 16 | 144 | 1.06 | 0.4% | -11.5% | pass |
| Breakout lookback = 24 | 138 | 1.03 | 0.2% | -13.4% | pass |

## Not simulated

- Earnings and Fed/CPI blackouts (the live bot applies them; history is not reliable enough here).
- Kill switch is simulated as a 5-day pause; live it stops the bot until you restart it.
- Survivorship: today's watchlist is tested on the past.