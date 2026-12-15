# Backtest report (dip): NO-GO

Period 2018-01-02 to 2026-12-15, start capital $10,000, costs 0.15% FX + 0.05% slippage per side.
Watchlist: SPY, DIA, IWM, MDY, XLF, XLV, XLE, XLI, XLP, XLU, XLB, XLRE.

## Verdict

| Check | Result | Needed | Pass |
| --- | --- | --- | --- |
| Trades | 468 | >= 30 | yes |
| Profit factor | 0.60 | > 1.2 | NO |
| Last 12 months | -1.3% | > 0% | NO |
| Max drawdown | -34.0% | better than -15% | NO |
| Robustness (+-20%) | see table | all PF > 1.0 | NO |

## Desk vs. buying and holding SPY

| | Desk | SPY buy & hold |
| --- | --- | --- |
| CAGR | -4.1% | 12.8% |
| Max drawdown | -34.0% | -33.7% |
| Last 12 months | -1.3% | +3.0% |
| Final value | $6,855 | $29,475 |

## Trades

- Trades: 468, win rate 54%
- Average win +1.17%, average loss -1.95%
- Average R multiple -0.08
- Exit reasons: {'sell signal': 398, 'stop': 58, 'stop (gap)': 7, 'open at end': 3, 'time stop': 2}
- Signals skipped: 127 (price ran >0.5%), 304 (all 3 slots full)
- Kill-switch pauses: 37

| Ticker | Trades | Win rate | P&L ($) |
| --- | --- | --- | --- |
| XLE | 42 | 57% | 5 |
| MDY | 6 | 50% | -21 |
| XLB | 44 | 61% | -57 |
| IWM | 38 | 68% | -91 |
| XLI | 43 | 60% | -194 |
| XLRE | 39 | 54% | -196 |
| SPY | 34 | 68% | -287 |
| XLU | 40 | 52% | -368 |
| DIA | 43 | 51% | -421 |
| XLF | 37 | 38% | -439 |
| XLV | 52 | 48% | -516 |
| XLP | 50 | 42% | -560 |

## Robustness (each setting shifted -20% and +20%, rounded)

| Variant | Trades | PF | CAGR | Max DD | |
| --- | --- | --- | --- | --- | --- |
| rsi_entry_below = 8 | 405 | 0.69 | -2.8% | -25.0% | FAIL |
| rsi_entry_below = 12 | 520 | 0.57 | -5.0% | -36.8% | FAIL |
| exit_sma = 4 | 498 | 0.54 | -5.0% | -37.9% | FAIL |
| exit_sma = 6 | 457 | 0.64 | -3.8% | -33.7% | FAIL |
| stop_atr_multiple = 2.4 | 472 | 0.61 | -4.7% | -37.8% | FAIL |
| stop_atr_multiple = 3.6 | 452 | 0.62 | -3.2% | -27.3% | FAIL |
| trend_sma = 160 | 451 | 0.58 | -4.3% | -34.8% | FAIL |
| trend_sma = 240 | 476 | 0.57 | -4.6% | -35.3% | FAIL |

## Not simulated

- Earnings and Fed/CPI blackouts (the live bot applies them; history is not reliable enough here).
- Kill switch is simulated as a 5-day pause; live it stops the bot until you restart it.
- Survivorship: today's watchlist is tested on the past.