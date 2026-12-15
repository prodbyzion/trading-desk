"""Desk Signal - the exact same rules as tradingview/desk_signal.pine.

Used by both the backtest and the live bot, so they can never drift apart.
Input: a daily OHLCV DataFrame with columns Open, High, Low, Close, Volume.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def rma(series: pd.Series, length: int) -> pd.Series:
    """Wilder's moving average (TradingView ta.rma), seeded with an SMA."""
    values = series.to_numpy(dtype=float)
    out = np.full(len(values), np.nan)
    alpha = 1.0 / length
    start = None
    # first window of `length` valid values -> SMA seed
    valid = 0
    for i, v in enumerate(values):
        if np.isnan(v):
            valid = 0
            continue
        valid += 1
        if valid == length:
            start = i
            break
    if start is None:
        return pd.Series(out, index=series.index)
    out[start] = np.mean(values[start - length + 1 : start + 1])
    for i in range(start + 1, len(values)):
        v = values[i]
        out[i] = out[i - 1] if np.isnan(v) else alpha * v + (1 - alpha) * out[i - 1]
    return pd.Series(out, index=series.index)


def ema(series: pd.Series, length: int) -> pd.Series:
    return series.ewm(span=length, adjust=False).mean()


def rsi(close: pd.Series, length: int) -> pd.Series:
    delta = close.diff()
    gain = rma(delta.clip(lower=0), length)
    loss = rma((-delta).clip(lower=0), length)
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(loss != 0, 100.0)


def atr(df: pd.DataFrame, length: int) -> pd.Series:
    prev_close = df["Close"].shift(1)
    tr = pd.concat(
        [
            df["High"] - df["Low"],
            (df["High"] - prev_close).abs(),
            (df["Low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    tr.iloc[0] = df["High"].iloc[0] - df["Low"].iloc[0]
    return rma(tr, length)


def compute_dip(df: pd.DataFrame, sig: dict, universe: dict | None = None) -> pd.DataFrame:
    """Dip Buyer: RSI(2) dip while above the 200-day average; exit above the 5-day average.

    Adds `buy`, `sell` (= exit condition), `atr` and `rank` (higher = deeper dip).
    """
    out = df.copy()
    c = out["Close"]
    trend_len = int(sig["trend_sma"])
    trend = c.rolling(trend_len).mean()
    exit_ma = c.rolling(int(sig["exit_sma"])).mean()
    r = rsi(c, int(sig["rsi_length"]))
    a = atr(out, int(sig["atr_length"]))

    buy = (c > trend) & (r < float(sig["rsi_entry_below"]))
    if universe:
        vol_avg = out["Volume"].rolling(20).mean()
        buy = buy & (c > float(universe["min_price"])) & (vol_avg > float(universe["min_avg_volume"]))
    sell = c > exit_ma

    out["rsi"], out["atr"] = r, a
    out["rank"] = -r
    out["buy"] = buy.fillna(False).astype(bool)
    out["sell"] = sell.fillna(False).astype(bool)
    return out


def compute_for(strategy: str, df: pd.DataFrame, sig: dict, universe: dict | None = None) -> pd.DataFrame:
    if strategy == "dip":
        return compute_dip(df, sig, universe)
    if strategy == "breakout":
        out = compute(df, sig, universe)
        out["rank"] = out["vol_ratio"]
        return out
    raise ValueError(f"unknown strategy {strategy!r}")


def compute(df: pd.DataFrame, sig: dict, universe: dict | None = None) -> pd.DataFrame:
    """Breakout Desk Signal. Return df with indicator columns plus boolean `buy` and `sell`."""
    out = df.copy()
    c = out["Close"]
    l1, l2, l3, l4 = sig["ema_lengths"]
    e1, e2, e3, e4 = ema(c, l1), ema(c, l2), ema(c, l3), ema(c, l4)
    bull = (e1 > e2) & (e2 > e3) & (e3 > e4)
    bear = (e1 < e2) & (e2 < e3) & (e3 < e4)

    n = int(sig["breakout_lookback"])
    prior_high = out["High"].rolling(n).max().shift(1)
    prior_low = out["Low"].rolling(n).min().shift(1)

    vol_avg = out["Volume"].rolling(int(sig["volume_avg_length"])).mean()
    vol_ratio = out["Volume"] / vol_avg
    vol_ok = vol_ratio >= float(sig["volume_multiple"])

    r = rsi(c, int(sig["rsi_length"]))
    a = atr(out, int(sig["atr_length"]))
    cap = a.rolling(int(sig["atr_filter_lookback"])).quantile(
        float(sig["atr_filter_percentile"]) / 100.0, interpolation="linear"
    )
    calm = a < cap

    thr = float(sig["rsi_threshold"])
    buy = bull & (c > prior_high) & vol_ok & (r > thr) & calm
    sell = bear & (c < prior_low) & vol_ok & (r < thr) & calm

    if universe:
        liquid = (c > float(universe["min_price"])) & (vol_avg > float(universe["min_avg_volume"]))
        buy = buy & liquid

    # warm-up: no signals until the slowest EMA has enough history
    warm = pd.Series(np.arange(len(out)) >= l4, index=out.index)
    out["ema_fast"], out["ema_slow"] = e1, e4
    out["rsi"], out["atr"], out["vol_ratio"] = r, a, vol_ratio
    out["buy"] = (buy & warm).fillna(False).astype(bool)
    out["sell"] = (sell & warm).fillna(False).astype(bool)
    return out
