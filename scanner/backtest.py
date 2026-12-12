"""Check on past data whether the signals were followed by jumps.

For every signal, look at the next `horizon` candles in the same session and
measure the best rise (max high), the worst dip (min low) and where price
closed. Compare with the same numbers for *every* candle (the baseline): a
signal is only useful if it beats what you'd get by buying at random.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .patterns import Params, analyze


def forward_moves(df: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """Per candle: % move over the next `horizon` candles of the same session (NaN if not enough left)."""
    c, h, l = df["close"], df["high"], df["low"]
    fut_max = h[::-1].rolling(horizon).max()[::-1].shift(-1)
    fut_min = l[::-1].rolling(horizon).min()[::-1].shift(-1)
    fut_close = c.shift(-horizon)
    session = pd.Series(df.index.date, index=df.index)
    left = session.groupby(session).cumcount(ascending=False)  # candles remaining after this one
    ok = left >= horizon
    return pd.DataFrame(
        {
            "max_up_pct": ((fut_max / c - 1) * 100).where(ok),
            "max_down_pct": ((fut_min / c - 1) * 100).where(ok),
            "close_ret_pct": ((fut_close / c - 1) * 100).where(ok),
        },
        index=df.index,
    )


def _dedupe(idx: list[int], gap: int) -> list[int]:
    """Keep a signal only if the previous kept one was at least `gap` candles earlier."""
    kept, last = [], -10**9
    for i in idx:
        if i - last >= gap:
            kept.append(i)
            last = i
    return kept


def run(
    candles: dict[str, pd.DataFrame],
    p: Params | None = None,
    horizon: int = 6,
    statuses: tuple[str, ...] = ("BREAKOUT", "READY"),
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (events, summary).

    events:  one row per signal with its forward moves.
    summary: per status + 'ALL CANDLES' baseline: count, average best rise,
             % of times the rise reached +0.5% / +1%, average dip, average close.
    """
    p = p or Params()
    events, base = [], []
    for sym, df in candles.items():
        if len(df) < p.window * 3:
            continue
        a = analyze(df, p)
        fwd = forward_moves(df, horizon)
        base.append(fwd.dropna())
        status = a["status"].to_numpy()
        for st in statuses:
            pos = _dedupe(list(np.flatnonzero(status == st)), horizon)
            for i in pos:
                f = fwd.iloc[i]
                if f.isna().any():
                    continue
                events.append(
                    {"symbol": sym, "time": df.index[i], "status": st, "score": a["score"].iloc[i], **f.to_dict()}
                )
    ev = pd.DataFrame(events)
    groups = []
    if not ev.empty:
        for st, g in ev.groupby("status"):
            groups.append((st, g))
    if base:
        groups.append(("ALL CANDLES (baseline)", pd.concat(base)))
    rows = []
    for name, g in groups:
        rows.append(
            {
                "signal": name,
                "count": len(g),
                "avg_best_rise_%": g["max_up_pct"].mean(),
                "hit_+0.5%": (g["max_up_pct"] >= 0.5).mean() * 100,
                "hit_+1%": (g["max_up_pct"] >= 1.0).mean() * 100,
                "avg_worst_dip_%": g["max_down_pct"].mean(),
                "avg_close_ret_%": g["close_ret_pct"].mean(),
                "win_rate_%": (g["close_ret_pct"] > 0).mean() * 100,
            }
        )
    summary = pd.DataFrame(rows).round(2)
    return ev, summary
