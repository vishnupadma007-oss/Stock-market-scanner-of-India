"""Command-line accumulation/breakout scanner for NSE F&O stocks.

Examples
  python scan.py                         one scan now, 5-minute candles
  python scan.py --interval 10m          use 10-minute candles
  python scan.py --watch                 rescan after every candle closes, alert on new signals
  python scan.py --symbols SBIN,TRENT    scan only these stocks
  python scan.py --backtest              check the signals on the last 60 days

Telegram alerts (optional): set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID.
For research and education only; not investment advice.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import warnings

import pandas as pd
import requests

from scanner import backtest, data
from scanner.patterns import Params, scan
from scanner.universe import fetch_fo_symbols

warnings.filterwarnings("ignore", category=FutureWarning)
pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 30)

COLUMNS = ["symbol", "status", "score", "price", "green", "red", "buy_vol_pct",
           "box_pct", "tightness", "volume_x", "trigger", "stop", "target"]


def build_universe(args) -> tuple[list[str], dict[str, pd.DataFrame]]:
    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
        return symbols, data.fetch_candles(symbols, args.interval, args.days)
    symbols = fetch_fo_symbols()
    candles = data.fetch_candles(symbols, args.interval, args.days)
    if args.top:
        keep = data.pick_volatile(candles, args.top, args.min_value)
        candles = {s: candles[s] for s in keep}
    return list(candles), candles


def send_telegram(text: str) -> None:
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      data={"chat_id": chat, "text": text}, timeout=10)
    except requests.RequestException as e:
        print(f"  (telegram failed: {e})")


def format_alert(r: pd.Series, interval: str) -> str:
    head = {"BREAKOUT": "🚀 BREAKOUT", "READY": "🟢 READY", "WATCH": "👀 WATCH"}[r["status"]]
    return (f"{head} {r['symbol']} @ {r['price']:.2f} ({interval}, {r['time']:%H:%M})\n"
            f"Green {r['green']} / red {r['red']} candles, {r['buy_vol_pct']}% volume on green, "
            f"box {r['box_pct']}% tall, score {r['score']:.0f}\n"
            f"Trigger {r['trigger']}  Stop {r['stop']}  Target {r['target']}")


def run_once(args, p: Params) -> pd.DataFrame:
    symbols, candles = build_universe(args)
    res = scan(candles, p)
    stamp = data.now_ist().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n[{stamp} IST] scanned {len(candles)} stocks on {args.interval} candles"
          f" — {len(res)} signal(s)")
    if not res.empty:
        res = res[res["score"] >= args.min_score]
        print(f"latest completed candle: {res['time'].max():%a %d %b %H:%M}")
        print(res[COLUMNS].to_string(index=False))
    return res


def watch(args, p: Params) -> None:
    seen: set[tuple] = set()
    print("Watching. Press Ctrl+C to stop. NSE holidays are not detected: the scanner just finds no new candles.")
    while True:
        try:
            res = run_once(args, p)
            for _, r in res.iterrows():
                if r["status"] not in args.alert_on:
                    continue
                key = (r["symbol"], r["status"], r["time"])
                if key in seen:
                    continue
                seen.add(key)
                msg = format_alert(r, args.interval)
                print("\a\n" + msg)
                send_telegram(msg)
        except Exception as e:  # keep watching through network hiccups
            print(f"scan failed: {e}")
        wait = data.seconds_to_next_candle(args.interval)
        print(f"next scan in {wait / 60:.1f} min")
        time.sleep(wait)


def run_backtest(args, p: Params) -> None:
    args.days = 60
    _, candles = build_universe(args)
    ev, summary = backtest.run(candles, p, horizon=args.horizon)
    mins = args.horizon * data.interval_minutes(args.interval)
    print(f"\nBacktest: {len(candles)} stocks, last 60 days of {args.interval} candles, "
          f"moves measured over the next {args.horizon} candles ({mins} min)\n")
    print(summary.to_string(index=False))
    print("\nA signal only helps if it beats the ALL CANDLES baseline row.")
    if args.out and not ev.empty:
        ev.to_csv(args.out, index=False)
        print(f"Signals written to {args.out}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--interval", default="5m", choices=list(data.INTERVALS))
    ap.add_argument("--symbols", help="comma-separated NSE symbols (default: all F&O stocks)")
    ap.add_argument("--top", type=int, default=60,
                    help="keep the N most volatile F&O stocks (0 = all). Default 60")
    ap.add_argument("--min-value", type=float, default=1.0,
                    help="min average traded value per candle, crore rupees. Default 1")
    ap.add_argument("--days", type=int, default=7, help="days of history to load (min ~5 for the baseline)")
    ap.add_argument("--min-score", type=float, default=0)
    ap.add_argument("--watch", action="store_true", help="keep scanning after every candle")
    ap.add_argument("--alert-on", default="BREAKOUT,READY",
                    help="statuses that trigger an alert in --watch mode. Default BREAKOUT,READY")
    ap.add_argument("--backtest", action="store_true")
    ap.add_argument("--horizon", type=int, default=12, help="backtest: candles to look ahead. Default 12")
    ap.add_argument("--out", help="backtest: CSV file for every signal")
    # pattern settings
    d = Params()
    ap.add_argument("--window", type=int, default=d.window, help=f"candles in the box. Default {d.window}")
    ap.add_argument("--green", type=float, default=d.min_green_ratio, help="min share of green candles")
    ap.add_argument("--buy-volume", type=float, default=d.min_buy_volume, help="min share of volume on green candles")
    ap.add_argument("--max-box", type=float, default=d.max_box_pct, help="max box height, %% of price")
    ap.add_argument("--max-compression", type=float, default=d.max_compression,
                    help="max box height vs the stock's usual box height")
    ap.add_argument("--breakout-volume", type=float, default=d.breakout_volume,
                    help="breakout candle volume vs box average")
    args = ap.parse_args(argv)
    args.alert_on = {s.strip().upper() for s in args.alert_on.split(",")}

    p = Params(window=args.window, min_green_ratio=args.green, min_buy_volume=args.buy_volume,
               max_box_pct=args.max_box, max_compression=args.max_compression,
               breakout_volume=args.breakout_volume)
    if args.backtest:
        run_backtest(args, p)
    elif args.watch:
        watch(args, p)
    else:
        run_once(args, p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
