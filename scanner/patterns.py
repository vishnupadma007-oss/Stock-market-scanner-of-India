"""Quiet-accumulation detector: a tight sideways box made mostly of green candles.

The idea: when a stock moves sideways in a narrow range but most candles close
green, and more volume trades on green candles than on red ones, buyers are
absorbing supply. When the selling dries up the price often jumps out of the
top of the box.

For every completed candle, the last `window` candles of the same session form
the "box". A candle is flagged when:

  WATCH     the box is tight (narrow in % terms and narrower than usual for
            this stock), most candles are green, and green candles carry most
            of the volume.
  READY     WATCH, and price is closing in the top part of the box (pressing
            against the ceiling).
  BREAKOUT  the previous candle was WATCH/READY and this candle closes above
            that box's high on above-average volume.

Everything is computed with rolling windows, so the same code serves the live
scan (look at the last row) and the backtest (look at every row).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

STATUS_RANK = {"BREAKOUT": 3, "READY": 2, "WATCH": 1, "": 0}


@dataclass
class Params:
    window: int = 12                 # candles in the box (12 x 5m = 1 hour)
    min_green_ratio: float = 0.70    # green / (green + red) candles in the box
    min_buy_volume: float = 0.60     # green-candle volume / (green + red volume)
    max_box_pct: float = 1.5         # box height as % of price
    max_compression: float = 0.80    # box height vs this stock's usual box height
    ready_zone: float = 0.75         # close in the top 25% of the box = READY
    breakout_volume: float = 1.5     # breakout candle volume vs box average
    baseline_bars: int = 300         # candles used to learn the "usual" box height

    def to_dict(self) -> dict:
        return asdict(self)


def _clip01(x: pd.Series) -> pd.Series:
    return x.clip(lower=0, upper=1).fillna(0)


def analyze(df: pd.DataFrame, p: Params | None = None) -> pd.DataFrame:
    """Add pattern columns to a candle DataFrame (open/high/low/close/volume).

    The input must have a DatetimeIndex; sessions are split by calendar date so
    a box never spans the overnight gap.
    """
    p = p or Params()
    w = p.window
    o, h, l, c, v = (df[k].astype(float) for k in ("open", "high", "low", "close", "volume"))
    out = df.copy()

    green = c > o
    red = c < o
    bar_no = pd.Series(df.groupby(df.index.date).cumcount().to_numpy(), index=df.index)
    full_box = bar_no >= w - 1  # the whole window lies inside today's session

    box_high = h.rolling(w).max()
    box_low = l.rolling(w).min()
    box_height = box_high - box_low
    box_pct = box_height / ((box_high + box_low) / 2) * 100

    # How tight is this box compared with this stock's normal box height?
    usual_height = (
        box_height.where(full_box)
        .rolling(p.baseline_bars, min_periods=3 * w)
        .median()
        .shift(1)
    )
    compression = box_height / usual_height

    n_green = green.astype(int).rolling(w).sum()
    n_red = red.astype(int).rolling(w).sum()
    green_ratio = n_green / (n_green + n_red).replace(0, np.nan)

    green_vol = v.where(green, 0).rolling(w).sum()
    red_vol = v.where(red, 0).rolling(w).sum()
    buy_volume = green_vol / (green_vol + red_vol).replace(0, np.nan)

    close_pos = (c - box_low) / box_height.replace(0, np.nan)

    # Slope of the candle lows (rising lows = buyers stepping up), % of price per candle.
    t = pd.Series(np.arange(len(df), dtype=float), index=df.index)
    lows_slope = l.rolling(w).cov(t) / t.rolling(w).var()
    lows_slope_pct = lows_slope / c * 100

    setup = (
        full_box
        & (green_ratio >= p.min_green_ratio)
        & (buy_volume >= p.min_buy_volume)
        & (box_pct <= p.max_box_pct)
        & (compression <= p.max_compression)
    )
    ready = setup & (close_pos >= p.ready_zone)

    avg_vol = v.rolling(w).mean()
    breakout = (
        (bar_no >= w)
        & setup.shift(1, fill_value=False)
        & (c > box_high.shift(1))
        & (v >= p.breakout_volume * avg_vol.shift(1))
    )

    # 0-100 strength of the setup
    score = (
        30 * _clip01((1 - compression) / 0.6)          # tighter box
        + 25 * _clip01((green_ratio - 0.5) / 0.4)      # more green candles
        + 20 * _clip01((buy_volume - 0.5) / 0.35)      # more volume on green
        + 15 * _clip01(close_pos)                      # closing near the top
        + 10 * _clip01(lows_slope_pct / 0.02)          # rising lows
    )

    # For a breakout candle, report the box it broke out of (the previous one).
    ref_high = box_high.where(~breakout, box_high.shift(1))
    ref_low = box_low.where(~breakout, box_low.shift(1))

    out["status"] = np.select([breakout, ready, setup], ["BREAKOUT", "READY", "WATCH"], "")
    out["score"] = score.where(~breakout, score.shift(1)).round(1)
    out["green_candles"] = n_green.where(~breakout, n_green.shift(1))
    out["red_candles"] = n_red.where(~breakout, n_red.shift(1))
    out["green_ratio"] = green_ratio.where(~breakout, green_ratio.shift(1))
    out["buy_volume"] = buy_volume.where(~breakout, buy_volume.shift(1))
    out["box_pct"] = box_pct.where(~breakout, box_pct.shift(1))
    out["compression"] = compression.where(~breakout, compression.shift(1))
    out["close_pos"] = close_pos
    out["box_high"] = ref_high
    out["box_low"] = ref_low
    out["volume_x"] = v / avg_vol.shift(1)  # this candle's volume vs recent average
    out["bar_no"] = bar_no
    return out


def latest_signal(symbol: str, analyzed: pd.DataFrame) -> dict | None:
    """Summarise the most recent completed candle, or None if it has no signal."""
    if analyzed.empty:
        return None
    row = analyzed.iloc[-1]
    if not row["status"]:
        return None
    height = row["box_high"] - row["box_low"]
    return {
        "symbol": symbol,
        "status": row["status"],
        "score": float(row["score"]),
        "price": round(float(row["close"]), 2),
        "time": analyzed.index[-1],
        "green": int(row["green_candles"]),
        "red": int(row["red_candles"]),
        "buy_vol_pct": round(float(row["buy_volume"]) * 100, 1),
        "box_pct": round(float(row["box_pct"]), 2),
        "tightness": round(float(row["compression"]), 2),
        "volume_x": round(float(row["volume_x"]), 2) if pd.notna(row["volume_x"]) else None,
        # Reference levels taken from the box (not advice):
        "trigger": round(float(row["box_high"]), 2),   # a close above this is the breakout
        "stop": round(float(row["box_low"]), 2),       # box broken downward = idea failed
        "target": round(float(row["box_high"] + height), 2),  # box height projected up
    }


def scan(candles: dict[str, pd.DataFrame], p: Params | None = None) -> pd.DataFrame:
    """Run the detector on every stock and return the ones signalling now."""
    p = p or Params()
    hits = []
    for sym, df in candles.items():
        if len(df) < p.window + 1:
            continue
        sig = latest_signal(sym, analyze(df, p))
        if sig:
            hits.append(sig)
    if not hits:
        return pd.DataFrame()
    res = pd.DataFrame(hits)
    res["_rank"] = res["status"].map(STATUS_RANK)
    return res.sort_values(["_rank", "score"], ascending=False).drop(columns="_rank").reset_index(drop=True)
