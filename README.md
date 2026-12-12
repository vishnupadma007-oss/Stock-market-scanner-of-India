# Stock market scanner of India

Two Streamlit scanners for NSE stocks:

1. **App** (`App.py`): the original Nifty "bottom fisher" (price near S3/S4 support).
2. **Accumulation Breakout** (`pages/1_Accumulation_Breakout.py`): watches liquid, volatile
   **F&O stocks** on 5, 10 or 15-minute candles. It looks for a stock moving sideways in a tight range
   with mostly green candles, the sign that buyers are quietly absorbing supply, and flags the candle
   that breaks out of the top of that range.

> For research and education only. Not investment advice.

## How the accumulation scanner decides

For every completed candle it looks at the last *N* candles of the same session (the "box", default 12,
which is 1 hour on 5m or 2 hours on 10m):

| Check | Default | Meaning |
|---|---|---|
| Green candles | ≥ 70% of green + red | buyers win most candles |
| Volume on green candles | ≥ 60% | the buying is heavier than the selling |
| Box height | ≤ 1.5% of price | the stock is moving sideways |
| Tightness | ≤ 0.8 × the stock's usual box | quieter than normal for *this* stock |

* **WATCH**: all four checks pass.
* **READY**: WATCH, and the price is closing in the top 25% of the box (pressing the ceiling).
* **BREAKOUT**: the previous candle was WATCH/READY, and this candle closes above the box high
  on at least 1.5× the box's average volume.

Each signal comes with reference levels: **trigger** (box high), **stop** (box low) and **target**
(box height added above the box). A 0–100 **score** ranks setups by tightness, green share, volume on
green candles, how close the price is to the top of the box, and rising lows.

**Universe:** NSE's current F&O list is downloaded from NSE, with a saved copy as fallback. By default
the scanner keeps the 60 most volatile of these (by average daily range) that trade at least ₹1 crore per candle.

**Data:** Yahoo Finance via `yfinance` (free, NSE candles, 5m history about 60 days, may lag NSE by
1–2 minutes). 10-minute candles are built from 5-minute ones. The candle still forming is ignored.

## What the backtest says (read this)

Over 60 days (Sep–Dec 2026), on the 60 most volatile F&O stocks, measuring the next hour.
Settings were chosen on the first 40 days and checked on the last 20:

| Signal | 5m: signals | 5m: avg move after 1h | 5m: win rate | 10m: signals | 10m: avg move | 10m: win rate |
|---|---|---|---|---|---|---|
| BREAKOUT | 131 | +0.09% | 47% | 39 | +0.19% | 69% |
| READY | 477 | +0.05% | 49% | 172 | +0.03% | 50% |
| Any candle (baseline) | 221,772 | −0.02% | 46% | 113,283 | −0.02% | 46% |

* The pattern gives only a **small** upward tilt, and mainly on the BREAKOUT candle. A tight green box
  alone (READY/WATCH) predicts almost nothing, so use it as a watchlist, not an entry.
* +0.1% an hour is close to what brokerage, taxes and slippage cost on an intraday trade.
* 60 days and a few dozen to a few hundred signals is a small sample. The 10m result rests on 39 signals.
* Run the **Backtest** tab (or `python scan.py --backtest`) yourself after changing any setting.

Ideas worth testing next: only take breakouts when NIFTY is also rising, require price above VWAP,
skip the first 30 minutes and the last hour, and log signals daily to build a longer history.

## Run it

```bash
pip install -r Requirements.txt
streamlit run App.py            # then open "Accumulation Breakout" in the sidebar
```

Command line:

```bash
python scan.py                          # one scan now (5m candles, 60 most volatile F&O)
python scan.py --interval 10m           # 10-minute candles
python scan.py --watch                  # rescan after every candle, beep on new READY/BREAKOUT
python scan.py --watch --alert-on BREAKOUT
python scan.py --symbols SBIN,TRENT,BSE # only these stocks
python scan.py --top 0                  # all ~218 F&O stocks
python scan.py --backtest --interval 10m --horizon 6 --out signals.csv
python scan.py --help                   # all pattern settings (--window, --green, --buy-volume, ...)
```

**Phone alerts:** create a Telegram bot with @BotFather, then set `TELEGRAM_BOT_TOKEN` and
`TELEGRAM_CHAT_ID` before `python scan.py --watch`. New READY/BREAKOUT signals are sent there.

Tests: `python -m pytest tests`

## Files

```
App.py                              original bottom-fisher scanner
pages/1_Accumulation_Breakout.py    accumulation/breakout page (scan, chart, backtest, volatility ranking)
scan.py                             command-line scanner, watch mode, alerts, backtest
scanner/universe.py                 NSE F&O stock list
scanner/data.py                     candle download, 10m resampling, volatility ranking
scanner/patterns.py                 the detection rules (Params holds every threshold)
scanner/backtest.py                 forward-move measurement vs baseline
tests/test_patterns.py              unit tests on synthetic candles
```
