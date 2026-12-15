"""Free daily price data: Yahoo Finance first, Stooq as fallback."""
from __future__ import annotations

import time

import pandas as pd

COLS = ["Open", "High", "Low", "Close", "Volume"]


def _from_yahoo(ticker: str, start: str) -> pd.DataFrame:
    import yfinance as yf

    df = yf.Ticker(ticker).history(start=start, auto_adjust=True)
    if df is None or df.empty:
        raise ValueError("empty")
    df = df[COLS].copy()
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    return df


def _from_stooq(ticker: str, start: str) -> pd.DataFrame:
    url = f"https://stooq.com/q/d/l/?s={ticker.lower()}.us&i=d"
    df = pd.read_csv(url, parse_dates=["Date"], index_col="Date")
    if df.empty or "Close" not in df:
        raise ValueError("empty")
    df = df[COLS]
    return df[df.index >= pd.Timestamp(start)]


def load(ticker: str, start: str, retries: int = 3) -> pd.DataFrame:
    last_err = None
    for source in (_from_yahoo, _from_stooq):
        for attempt in range(retries):
            try:
                df = source(ticker, start).dropna()
                df = df[~df.index.duplicated(keep="last")].sort_index()
                if len(df) < 300:
                    raise ValueError(f"only {len(df)} rows")
                return df
            except Exception as err:  # noqa: BLE001 - try the next attempt/source
                last_err = err
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"No data for {ticker}: {last_err}")
