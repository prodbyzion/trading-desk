"""Trend Rotation signal - the same formulas as simulate_rotation() in the backtest."""
from __future__ import annotations

import pandas as pd


def ranking(closes: pd.DataFrame, sig: dict) -> pd.DataFrame:
    """Table for the last row of `closes`: momentum, trend average, eligible, rank."""
    mom = closes / closes.shift(int(sig["momentum_days"])) - 1
    sma = closes.rolling(int(sig["trend_sma"])).mean()
    last = closes.index[-1]
    out = pd.DataFrame({
        "close": closes.loc[last],
        "momentum_pct": 100 * mom.loc[last],
        "trend_avg": sma.loc[last],
    })
    out["above_trend"] = out["close"] > out["trend_avg"]
    out["eligible"] = out["above_trend"] & (out["momentum_pct"] > 0)
    out = out.sort_values("momentum_pct", ascending=False)
    out["rank"] = range(1, len(out) + 1)
    return out


def targets(closes: pd.DataFrame, sig: dict) -> list[str]:
    table = ranking(closes, sig)
    return list(table[table["eligible"]].index[: max(1, int(sig["top_n"]))])
