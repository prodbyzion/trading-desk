# trading-desk

Amir's rules-based swing-trading desk. Paper first, live only after the backtest says GO.

| Folder | What |
| --- | --- |
| `config/desk_rules.yaml` | All rules and numbers. The only place to change them. |
| `desk/` | Shared code: Desk Signal and price data |
| `backtest/` | Phase 3 backtest |
| `tradingview/desk_signal.pine` | The same signal for your TradingView chart |
| `reports/` | Created by the backtest: report, trades, equity curve |

## Run the backtest

1. Actions tab, select **backtest**, click **Run workflow**.
2. After 2-5 minutes, open the finished run: the report is shown on its summary page.
3. The report is also saved as `reports/backtest_report.md`.

Your pie tickers are on `pie_blocklist` in the config. The backtest refuses to run
if any of them are on the watchlist.
