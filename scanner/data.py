"""Intraday candle data for NSE stocks, from Yahoo Finance (via yfinance).

Yahoo serves NSE 1m/5m/15m candles (5m goes back about 60 days). 10-minute
candles are built here from 5-minute ones, aligned to the 09:15 market open.
Yahoo's NSE data can lag the exchange by a minute or two.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd
import yfinance as yf

from .universe import from_yahoo, to_yahoo

IST = "Asia/Kolkata"
MARKET_OPEN = dt.time(9, 15)
MARKET_CLOSE = dt.time(15, 30)

# interval the user picks -> (interval fetched from Yahoo, resample rule or None)
INTERVALS = {
    "5m": ("5m", None),
    "10m": ("5m", "10min"),
    "15m": ("15m", None),
}
MAX_PERIOD_DAYS = {"5m": 60, "15m": 60}


def interval_minutes(interval: str) -> int:
    return int(interval.rstrip("m"))


def now_ist() -> pd.Timestamp:
    return pd.Timestamp.now(tz=IST)


def is_market_open(ts: pd.Timestamp | None = None) -> bool:
    ts = ts or now_ist()
    return ts.weekday() < 5 and MARKET_OPEN <= ts.time() < MARKET_CLOSE


def seconds_to_next_candle(interval: str, buffer_s: int = 45) -> float:
    """Seconds until just after the next candle closes (Yahoo needs a moment to publish it)."""
    now = now_ist()
    if not is_market_open(now):
        nxt = now.normalize() + pd.Timedelta(hours=9, minutes=15)
        while nxt <= now or nxt.weekday() >= 5:
            nxt += pd.Timedelta(days=1)
        return (nxt - now).total_seconds() + 60 * interval_minutes(interval) + buffer_s
    m = interval_minutes(interval)
    open_ts = now.normalize() + pd.Timedelta(hours=9, minutes=15)
    elapsed = (now - open_ts).total_seconds()
    next_close = open_ts + pd.Timedelta(seconds=(elapsed // (m * 60) + 1) * m * 60)
    return (next_close - now).total_seconds() + buffer_s


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
    df = df.dropna(subset=["open", "high", "low", "close"])
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    df.index = df.index.tz_convert(IST)
    # keep regular session candles only
    t = df.index.time
    df = df[(t >= MARKET_OPEN) & (t < MARKET_CLOSE)]
    return df[~df.index.duplicated(keep="last")].sort_index()


def resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Resample intraday candles, with bins starting at 09:15 each day."""
    out = df.resample(rule, origin="start_day", offset="15min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )
    return out.dropna(subset=["open"])


def drop_incomplete_candle(df: pd.DataFrame, interval: str, now: pd.Timestamp | None = None) -> pd.DataFrame:
    """Remove the last candle if it has not closed yet (it would mislead the pattern)."""
    if df.empty:
        return df
    now = now or now_ist()
    end_of_last = df.index[-1] + pd.Timedelta(minutes=interval_minutes(interval))
    return df.iloc[:-1] if end_of_last > now else df


def fetch_candles(symbols: list[str], interval: str = "5m", days: int = 5) -> dict[str, pd.DataFrame]:
    """Download intraday candles for many NSE symbols at once.

    Returns {symbol: DataFrame[open, high, low, close, volume]} indexed by IST
    timestamps, containing only completed candles.
    """
    if interval not in INTERVALS:
        raise ValueError(f"interval must be one of {list(INTERVALS)}")
    yf_interval, rule = INTERVALS[interval]
    days = min(days, MAX_PERIOD_DAYS[yf_interval])
    tickers = [to_yahoo(s) for s in symbols]
    raw = yf.download(
        tickers,
        period=f"{days}d",
        interval=yf_interval,
        group_by="ticker",
        auto_adjust=False,
        progress=False,
        threads=True,
    )
    out: dict[str, pd.DataFrame] = {}
    if raw is None or raw.empty:
        return out
    now = now_ist()
    for ticker in tickers:
        try:
            df = raw[ticker] if isinstance(raw.columns, pd.MultiIndex) else raw
        except KeyError:
            continue
        df = _clean(df)
        if rule:
            df = resample(df, rule)
        df = drop_incomplete_candle(df, interval, now)
        if len(df) > 0:
            out[from_yahoo(ticker)] = df
    return out


def volatility_table(candles: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Rank stocks by how much they move intraday, plus liquidity.

    avg_range_pct: average candle height (high-low) as % of price.
    day_range_pct: average day's high-low range as % of price.
    avg_value_cr:  average traded value per candle, in crore rupees.
    """
    rows = []
    for sym, df in candles.items():
        if len(df) < 20:
            continue
        day = df.groupby(df.index.date).agg(high=("high", "max"), low=("low", "min"), close=("close", "last"))
        rows.append(
            {
                "symbol": sym,
                "avg_range_pct": ((df["high"] - df["low"]) / df["close"]).mean() * 100,
                "day_range_pct": ((day["high"] - day["low"]) / day["close"]).mean() * 100,
                "avg_value_cr": (df["close"] * df["volume"]).mean() / 1e7,
            }
        )
    if not rows:
        return pd.DataFrame(columns=["symbol", "avg_range_pct", "day_range_pct", "avg_value_cr"])
    return pd.DataFrame(rows).sort_values("day_range_pct", ascending=False).reset_index(drop=True)


def pick_volatile(candles: dict[str, pd.DataFrame], top_n: int = 60, min_value_cr: float = 1.0) -> list[str]:
    """The `top_n` most volatile stocks that trade at least `min_value_cr` crore per candle."""
    vt = volatility_table(candles)
    vt = vt[vt["avg_value_cr"] >= min_value_cr]
    return vt["symbol"].head(top_n).tolist()
