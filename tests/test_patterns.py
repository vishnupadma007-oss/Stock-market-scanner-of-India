import numpy as np
import pandas as pd

from scanner import backtest
from scanner.data import drop_incomplete_candle, resample
from scanner.patterns import Params, analyze, latest_signal, scan


def session(day: str, n: int = 75, freq: str = "5min") -> pd.DatetimeIndex:
    return pd.date_range(f"{day} 09:15", periods=n, freq=freq, tz="Asia/Kolkata")


def noisy_history(days=("2026-12-07", "2026-12-08", "2026-12-09"), seed=0) -> pd.DataFrame:
    """Several sessions of ordinary random candles, to give the detector its 'usual' box height."""
    rng = np.random.default_rng(seed)
    frames, price = [], 100.0
    for d in days:
        idx = session(d)
        closes = price + np.cumsum(rng.normal(0, 0.35, len(idx)))
        opens = np.r_[price, closes[:-1]]
        hi = np.maximum(opens, closes) + rng.uniform(0.05, 0.3, len(idx))
        lo = np.minimum(opens, closes) - rng.uniform(0.05, 0.3, len(idx))
        frames.append(pd.DataFrame({"open": opens, "high": hi, "low": lo, "close": closes,
                                    "volume": rng.integers(8_000, 12_000, len(idx))}, index=idx))
        price = closes[-1]
    return pd.concat(frames)


def accumulation_day(day="2026-12-10", base=100.0, breakout=False) -> pd.DataFrame:
    """20 ordinary candles, then 12 tight candles (10 green, heavy volume on green), optional breakout."""
    rng = np.random.default_rng(1)
    rows = []
    p = base
    for _ in range(20):
        c = p + rng.normal(0, 0.35)
        rows.append((p, max(p, c) + 0.2, min(p, c) - 0.2, c, 10_000))
        p = c
    box_low = p - 0.15
    pattern = "GGRGGGGRGGGG"
    for i, k in enumerate(pattern):
        o = box_low + 0.05 + i * 0.01
        c = o + 0.12 if k == "G" else o - 0.04
        rows.append((o, max(o, c) + 0.02, min(o, c) - 0.02, c, 14_000 if k == "G" else 6_000))
    if breakout:
        top = max(r[1] for r in rows[-12:])
        o = rows[-1][3]
        rows.append((o, top + 0.6, o - 0.02, top + 0.5, 40_000))
    idx = session(day, len(rows))
    return pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"], index=idx)


def test_detects_ready_setup():
    df = pd.concat([noisy_history(), accumulation_day()])
    sig = latest_signal("TEST", analyze(df, Params()))
    assert sig is not None
    assert sig["status"] == "READY"
    assert sig["green"] == 10 and sig["red"] == 2
    assert sig["trigger"] > sig["stop"]


def test_detects_breakout_and_reports_prior_box():
    df = pd.concat([noisy_history(), accumulation_day(breakout=True)])
    a = analyze(df, Params())
    sig = latest_signal("TEST", a)
    assert sig["status"] == "BREAKOUT"
    assert sig["price"] > sig["trigger"]          # closed above the old box
    assert sig["volume_x"] >= 1.5
    assert a["status"].iloc[-2] in {"READY", "WATCH"}


def test_random_walk_is_mostly_quiet():
    df = noisy_history(days=[f"2026-11-{d:02d}" for d in range(2, 28) if pd.Timestamp(f"2026-11-{d:02d}").weekday() < 5])
    a = analyze(df, Params())
    assert (a["status"] != "").mean() < 0.05


def test_box_never_spans_overnight():
    df = pd.concat([noisy_history(), accumulation_day()])
    a = analyze(df, Params(window=12))
    first_bars = a[a["bar_no"] < 11]
    assert (first_bars["status"] == "").all()


def test_red_heavy_box_is_rejected():
    df = pd.concat([noisy_history(), accumulation_day()])
    flipped = df.copy()
    last = flipped.index[-12:]
    flipped.loc[last, ["open", "close"]] = flipped.loc[last, ["close", "open"]].to_numpy()
    assert latest_signal("TEST", analyze(flipped, Params())) is None


def test_scan_sorts_breakout_first():
    candles = {
        "A": pd.concat([noisy_history(), accumulation_day()]),
        "B": pd.concat([noisy_history(), accumulation_day(breakout=True)]),
    }
    res = scan(candles, Params())
    assert list(res["symbol"]) == ["B", "A"]


def test_resample_10m_aligns_to_open():
    df = noisy_history(days=("2026-12-07",))
    r = resample(df, "10min")
    assert r.index[0].strftime("%H:%M") == "09:15"
    assert r.index[1].strftime("%H:%M") == "09:25"
    assert r["volume"].iloc[0] == df["volume"].iloc[:2].sum()
    assert r["high"].iloc[0] == df["high"].iloc[:2].max()


def test_drop_incomplete_candle():
    df = noisy_history(days=("2026-12-07",))
    now = df.index[-1] + pd.Timedelta(minutes=2)  # last 5m candle still forming
    assert len(drop_incomplete_candle(df, "5m", now)) == len(df) - 1
    now = df.index[-1] + pd.Timedelta(minutes=5)
    assert len(drop_incomplete_candle(df, "5m", now)) == len(df)


def test_forward_moves_stay_in_session():
    df = noisy_history(days=("2026-12-07", "2026-12-08"))
    f = backtest.forward_moves(df, 6)
    day1 = f[f.index.date == df.index[0].date()]
    assert day1.iloc[-6:].isna().all().all()     # not enough candles left that day
    assert day1.iloc[:-6].notna().all().all()
    i = 10
    expected = (df["high"].iloc[i + 1:i + 7].max() / df["close"].iloc[i] - 1) * 100
    assert abs(f["max_up_pct"].iloc[i] - expected) < 1e-9
