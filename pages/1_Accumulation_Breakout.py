"""Streamlit page: watch F&O stocks for quiet accumulation and breakouts."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scanner import backtest, data  # noqa: E402
from scanner.patterns import Params, analyze, scan  # noqa: E402
from scanner.universe import fetch_fo_symbols  # noqa: E402

st.set_page_config(page_title="Accumulation Breakout Scanner", page_icon="🟢", layout="wide")

STATUS_HELP = {
    "BREAKOUT": "closed above the box on high volume",
    "READY": "tight box, mostly green, price pressing the top",
    "WATCH": "tight box, mostly green",
}


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def fo_symbols() -> list[str]:
    return fetch_fo_symbols()


@st.cache_data(ttl=60, show_spinner=False)
def load(symbols: tuple[str, ...], interval: str, days: int) -> dict[str, pd.DataFrame]:
    return data.fetch_candles(list(symbols), interval, days)


# ---------------- sidebar ----------------
with st.sidebar:
    st.header("Settings")
    interval = st.radio("Candle size", ["5m", "10m", "15m"], horizontal=True)
    mode = st.radio("Stocks to scan", ["Most volatile F&O", "All F&O", "My list"])
    top_n, custom = 60, ""
    if mode == "Most volatile F&O":
        top_n = st.slider("How many", 10, 150, 60, 10)
        min_value = st.number_input("Min traded value per candle (₹ crore)", 0.0, 50.0, 1.0, 0.5)
    elif mode == "My list":
        custom = st.text_area("NSE symbols, comma separated", "RELIANCE, SBIN, TRENT, BSE, DIXON")

    d = Params()
    with st.expander("Pattern settings"):
        window = st.slider("Candles in the box", 6, 36, d.window,
                           help="12 candles = 1 hour on 5m, 2 hours on 10m")
        green = st.slider("Min share of green candles", 0.5, 1.0, d.min_green_ratio, 0.05)
        buy_vol = st.slider("Min share of volume on green candles", 0.5, 1.0, d.min_buy_volume, 0.05)
        max_box = st.slider("Max box height (% of price)", 0.3, 4.0, d.max_box_pct, 0.1)
        max_comp = st.slider("Max tightness (box height vs usual)", 0.3, 1.2, d.max_compression, 0.05,
                             help="0.8 = the box is 20% narrower than this stock's usual box")
        bo_vol = st.slider("Breakout volume (× box average)", 1.0, 4.0, d.breakout_volume, 0.1)
    params = Params(window=window, min_green_ratio=green, min_buy_volume=buy_vol,
                    max_box_pct=max_box, max_compression=max_comp, breakout_volume=bo_vol)
    auto = st.toggle("Auto-refresh every minute", value=False)

st.title("🟢 Accumulation → Breakout Scanner")
st.caption("Looks for F&O stocks moving sideways in a tight range with mostly green candles "
           "and more volume on green candles than on red ones, then flags the candle that breaks out of the top. "
           "Data: Yahoo Finance, may lag NSE by 1–2 minutes. For research and education only; not investment advice.")


def universe() -> dict[str, pd.DataFrame]:
    if mode == "My list":
        syms = tuple(s.strip().upper() for s in custom.replace("\n", ",").split(",") if s.strip())
        return load(syms, interval, 7)
    candles = load(tuple(fo_symbols()), interval, 7)
    if mode == "Most volatile F&O":
        keep = data.pick_volatile(candles, top_n, min_value)
        candles = {s: candles[s] for s in keep}
    return candles


def chart(symbol: str, df: pd.DataFrame) -> go.Figure:
    a = analyze(df, params)
    sessions = sorted(set(a.index.date))
    today = a[a.index.date == sessions[-1]]
    # show the current session; include the previous one early in the day
    a = today if len(today) >= 40 else a[pd.Index(a.index.date).isin(sessions[-2:])]
    x = a.index.strftime("%d %b %H:%M")  # category axis: no gaps overnight
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.75, 0.25], vertical_spacing=0.03)
    fig.add_trace(go.Candlestick(x=x, open=a["open"], high=a["high"], low=a["low"], close=a["close"],
                                 increasing_line_color="#16a34a", decreasing_line_color="#dc2626",
                                 name=symbol), row=1, col=1)
    vol_colors = ["#16a34a" if c > o else "#dc2626" for o, c in zip(a["open"], a["close"])]
    fig.add_trace(go.Bar(x=x, y=a["volume"], marker_color=vol_colors, name="Volume", opacity=0.6), row=2, col=1)
    for status, symbol_shape, color in [("BREAKOUT", "triangle-up", "#2563eb"), ("READY", "circle", "#f59e0b")]:
        m = a["status"] == status
        if m.any():
            fig.add_trace(go.Scatter(x=x[m], y=a.loc[m, "low"] * 0.998, mode="markers", name=status,
                                     marker=dict(symbol=symbol_shape, size=10, color=color)), row=1, col=1)
    last = a.iloc[-1]
    if last["status"]:
        i0 = max(0, len(a) - params.window - (1 if last["status"] == "BREAKOUT" else 0))
        i1 = len(a) - (2 if last["status"] == "BREAKOUT" else 1)
        fig.add_shape(type="rect", x0=x[i0], x1=x[i1], y0=last["box_low"], y1=last["box_high"],
                      line=dict(color="#2563eb", width=1), fillcolor="rgba(37,99,235,0.08)", row=1, col=1)
    fig.update_layout(height=560, xaxis_rangeslider_visible=False, margin=dict(l=10, r=10, t=30, b=10),
                      legend=dict(orientation="h", y=1.05), xaxis2=dict(nticks=12), xaxis=dict(nticks=12))
    return fig


tab_scan, tab_bt, tab_vol = st.tabs(["Live scan", "Backtest", "Volatility ranking"])


@st.fragment(run_every=60 if auto else None)
def live_scan() -> None:
    with st.spinner("Downloading candles…"):
        candles = universe()
    if not candles:
        st.error("No data came back. Check the symbols, or Yahoo Finance may be unavailable.")
        return
    now = data.now_ist()
    latest = max(df.index[-1] for df in candles.values())
    status = "OPEN" if data.is_market_open(now) else "CLOSED"
    c1, c2, c3 = st.columns(3)
    c1.metric("Market", status)
    c2.metric("Latest completed candle", latest.strftime("%a %H:%M"))
    c3.metric("Stocks scanned", len(candles))

    res = scan(candles, params)
    if res.empty:
        st.info("No stock matches the pattern on the latest candle.")
        return
    counts = res["status"].value_counts()
    st.write(" · ".join(f"**{counts.get(s, 0)} {s}** ({STATUS_HELP[s]})" for s in STATUS_HELP))
    show = res.drop(columns=["time"]).rename(columns={
        "buy_vol_pct": "vol on green %", "box_pct": "box height %", "tightness": "tightness",
        "volume_x": "volume ×", "trigger": "trigger (box high)", "stop": "stop (box low)",
        "target": "target (+1 box)"})
    st.dataframe(show, hide_index=True, use_container_width=True)
    pick = st.selectbox("Chart", res["symbol"].tolist())
    if pick:
        st.plotly_chart(chart(pick, candles[pick]), use_container_width=True)


with tab_scan:
    live_scan()

with tab_bt:
    st.write("Replays the rules over the last 60 days and measures what happened over the next candles. "
             "A signal is only useful if it beats the **ALL CANDLES** row, which is what you'd get by buying at random.")
    horizon = st.slider("Look ahead (candles)", 3, 24, 12)
    if st.button("Run backtest"):
        with st.spinner("Downloading 60 days of candles and replaying…"):
            if mode == "My list":
                syms = [s.strip().upper() for s in custom.replace("\n", ",").split(",") if s.strip()]
                hist = load(tuple(syms), interval, 60)
            else:
                hist = load(tuple(fo_symbols()), interval, 60)
                if mode == "Most volatile F&O":
                    keep = data.pick_volatile(hist, top_n, min_value)
                    hist = {s: hist[s] for s in keep}
            ev, summary = backtest.run(hist, params, horizon=horizon)
        st.dataframe(summary, hide_index=True, use_container_width=True)
        st.caption("best rise / worst dip = highest high / lowest low within the look-ahead; "
                   "close ret = close at the end of the look-ahead; hit = best rise reached that %.")
        if not ev.empty:
            st.dataframe(ev.sort_values("time", ascending=False).round(2), hide_index=True,
                         use_container_width=True, height=300)

with tab_vol:
    vt = data.volatility_table(load(tuple(fo_symbols()), interval, 7))
    st.write("All F&O stocks ranked by average daily range over the last ~5 sessions.")
    st.dataframe(vt.round(2), hide_index=True, use_container_width=True)
