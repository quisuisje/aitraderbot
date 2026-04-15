from __future__ import annotations

import sys
import time
from dataclasses import asdict, replace
from pathlib import Path

import MetaTrader5 as mt5
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dotenv import set_key

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bot.config import BotConfig, load_config
from bot.execution import ExecutionService
from bot.indicators import StrategyIndicator, VolumeIndicator
from bot.mt5_client import MT5Client
from bot.risk_manager import RiskManager


TIMEFRAME_OPTIONS = ["M1", "M5", "M15", "M30", "H1", "H4", "D1"]
ENV_PATH = Path(".env")


def _safe_index(options: list[str], value: str) -> int:
    value = value.upper()
    return options.index(value) if value in options else 0


def _tf_to_mt5(tf: str) -> int:
    mapping = {
        "M1": mt5.TIMEFRAME_M1,
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "M30": mt5.TIMEFRAME_M30,
        "H1": mt5.TIMEFRAME_H1,
        "H4": mt5.TIMEFRAME_H4,
        "D1": mt5.TIMEFRAME_D1,
    }
    return mapping.get(tf.upper(), mt5.TIMEFRAME_M15)


def _apply_theme() -> None:
    st.set_page_config(page_title="AI TraderBot Pro Dashboard", page_icon="📈", layout="wide")
    st.markdown(
        """
        <style>
          .main {background: linear-gradient(135deg,#0a0f1f 0%,#111a2d 100%);} 
          .stMetric {background: rgba(17,26,45,.55); border: 1px solid #27476b; border-radius: 14px; padding: 8px;}
          .block-container {padding-top: 1.2rem;}
          .card {background: rgba(20,30,50,.65); border: 1px solid #284365; border-radius: 14px; padding: 12px;}
          .title {font-size: 1.9rem; font-weight: 700; color: #ecf3ff;}
          .sub {color:#9fb7d4;}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _save_config_to_env(cfg: BotConfig) -> None:
    ENV_PATH.touch(exist_ok=True)
    values = {
        "BOT_SYMBOL": cfg.symbol,
        "BOT_TIMEFRAME": cfg.timeframe,
        "BOT_MAGIC_NUMBER": str(cfg.magic_number),
        "BOT_LOOP_SECONDS": str(cfg.loop_seconds),
        "BOT_DRY_RUN": "true" if cfg.dry_run else "false",
        "RISK_MAX_SPREAD_POINTS": str(cfg.max_spread_points),
        "RISK_MAX_OPEN_TRADES": str(cfg.max_open_trades),
        "RISK_MAX_DAILY_LOSS": str(cfg.max_daily_loss),
        "IND_VOLUME_TIMEFRAMES": ",".join(cfg.volume_timeframes),
        "IND_EMA_PERIOD": str(cfg.ema_period),
        "IND_EMA_TIMEFRAME": cfg.ema_timeframe,
        "IND_STRUCTURE_LOOKBACK": str(cfg.structure_lookback),
        "IND_STRUCTURE_TIMEFRAME": cfg.structure_timeframe,
        "LOT_ATR_PERIOD": str(cfg.lot_atr_period),
        "LOT_ATR_TIMEFRAME": cfg.lot_atr_timeframe,
        "LOT_RISK_FRACTION": str(cfg.lot_risk_fraction),
        "TIMED_MAX_MINUTES": str(cfg.timed_max_minutes),
        "TIMED_TP_RATIO": str(cfg.timed_tp_ratio),
    }
    for key, value in values.items():
        set_key(str(ENV_PATH), key, value)


def _positions_df(symbol: str, magic: int) -> pd.DataFrame:
    positions = mt5.positions_get(symbol=symbol)
    if not positions:
        return pd.DataFrame()
    rows = []
    for p in positions:
        if getattr(p, "magic", 0) != magic:
            continue
        rows.append(
            {
                "ticket": p.ticket,
                "type": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
                "volume": p.volume,
                "open": p.price_open,
                "sl": p.sl,
                "tp": p.tp,
                "profit": p.profit,
                "minutes_open": round((pd.Timestamp.now(tz="UTC").timestamp() - float(p.time)) / 60, 2),
            }
        )
    return pd.DataFrame(rows)


def _build_chart(symbol: str, cfg: BotConfig) -> go.Figure:
    rates = mt5.copy_rates_from_pos(symbol, _tf_to_mt5(cfg.ema_timeframe), 0, 200)
    if rates is None or len(rates) == 0:
        return go.Figure()

    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")
    df = df.sort_values("time")

    df["ema"] = df["close"].rolling(cfg.ema_period).mean()
    last_hh = df["high"].tail(cfg.structure_lookback).max()
    last_ll = df["low"].tail(cfg.structure_lookback).min()

    fig = go.Figure()
    fig.add_trace(
        go.Candlestick(
            x=df["time"],
            open=df["open"],
            high=df["high"],
            low=df["low"],
            close=df["close"],
            name=f"{cfg.ema_timeframe} Candles",
        )
    )
    fig.add_trace(go.Scatter(x=df["time"], y=df["ema"], name=f"EMA{cfg.ema_period}", line={"color": "#f0c419"}))
    fig.add_hline(y=last_hh, line_dash="dash", line_color="#2ecc71", annotation_text="HH")
    fig.add_hline(y=last_ll, line_dash="dash", line_color="#e74c3c", annotation_text="LL")
    fig.update_layout(
        template="plotly_dark",
        height=560,
        margin={"l": 10, "r": 10, "t": 30, "b": 10},
        xaxis_rangeslider_visible=False,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    return fig


def _settings_panel(cfg: BotConfig) -> BotConfig:
    st.sidebar.markdown("## ⚙️ Bot Ayarları")
    symbol = st.sidebar.text_input("Sembol", value=cfg.symbol)
    timeframe = st.sidebar.selectbox("Bot Timeframe", TIMEFRAME_OPTIONS, index=_safe_index(TIMEFRAME_OPTIONS, cfg.timeframe))
    loop_seconds = st.sidebar.number_input("Loop Saniye", min_value=1, value=cfg.loop_seconds)
    dry_run = st.sidebar.toggle("Dry Run", value=cfg.dry_run)

    st.sidebar.markdown("### İndikatör")
    ema_period = st.sidebar.number_input("EMA Period", min_value=2, value=cfg.ema_period)
    ema_timeframe = st.sidebar.selectbox("EMA Timeframe", TIMEFRAME_OPTIONS, index=_safe_index(TIMEFRAME_OPTIONS, cfg.ema_timeframe))
    structure_lookback = st.sidebar.number_input("HH/LL Lookback", min_value=2, value=cfg.structure_lookback)
    structure_timeframe = st.sidebar.selectbox(
        "HH/LL Timeframe", TIMEFRAME_OPTIONS, index=_safe_index(TIMEFRAME_OPTIONS, cfg.structure_timeframe)
    )
    volume_timeframes_text = st.sidebar.text_input("Volume Timeframes", value=",".join(cfg.volume_timeframes))

    st.sidebar.markdown("### Lot Yönetimi")
    lot_atr_period = st.sidebar.number_input("ATR Period", min_value=2, value=cfg.lot_atr_period)
    lot_atr_timeframe = st.sidebar.selectbox(
        "ATR Timeframe", TIMEFRAME_OPTIONS, index=_safe_index(TIMEFRAME_OPTIONS, cfg.lot_atr_timeframe)
    )
    lot_risk_fraction = st.sidebar.number_input("Risk Fraction", min_value=0.0001, value=float(cfg.lot_risk_fraction))

    st.sidebar.markdown("### Zaman Bazlı İşlem")
    timed_max_minutes = st.sidebar.number_input("Max Süre (dk)", min_value=1, value=cfg.timed_max_minutes)
    timed_tp_ratio = st.sidebar.slider("TP Ratio", min_value=0.01, max_value=1.0, value=float(cfg.timed_tp_ratio), step=0.01)

    updated = replace(
        cfg,
        symbol=symbol,
        timeframe=timeframe,
        loop_seconds=int(loop_seconds),
        dry_run=dry_run,
        ema_period=int(ema_period),
        ema_timeframe=ema_timeframe,
        structure_lookback=int(structure_lookback),
        structure_timeframe=structure_timeframe,
        volume_timeframes=[x.strip().upper() for x in volume_timeframes_text.split(",") if x.strip()],
        lot_atr_period=int(lot_atr_period),
        lot_atr_timeframe=lot_atr_timeframe,
        lot_risk_fraction=float(lot_risk_fraction),
        timed_max_minutes=int(timed_max_minutes),
        timed_tp_ratio=float(timed_tp_ratio),
    )

    if st.sidebar.button("💾 Ayarları .env dosyasına kaydet", use_container_width=True):
        _save_config_to_env(updated)
        st.sidebar.success("Ayarlar .env dosyasına kaydedildi.")

    return updated


def main() -> None:
    _apply_theme()
    st.markdown("<div class='title'>AI TraderBot Professional Control Center</div>", unsafe_allow_html=True)
    st.markdown("<div class='sub'>Canlı durum, strateji sinyalleri, dinamik lot, işlem yönetimi ve tüm ayarlar tek ekranda.</div>", unsafe_allow_html=True)

    cfg = _settings_panel(load_config())

    mt5_client = MT5Client(cfg)
    connected = False
    try:
        mt5_client.connect()
        connected = True
    except Exception as exc:
        st.error(f"MT5 bağlantısı kurulamadı: {exc}")

    if not connected:
        st.stop()

    risk = RiskManager(cfg, mt5_client)
    volume_indicator = VolumeIndicator(mt5_client, cfg.volume_timeframes)
    strategy_indicator = StrategyIndicator(mt5_client, cfg)
    execution = ExecutionService(cfg)

    risk_ok = risk.can_trade()
    suggested_lot = execution.suggest_lot(cfg.symbol)
    volumes = volume_indicator.read(cfg.symbol)
    snapshot = strategy_indicator.read(cfg.symbol)
    positions = _positions_df(cfg.symbol, cfg.magic_number)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Bot Durumu", "AKTİF" if connected else "PASİF")
    c2.metric("Risk Kontrol", "UYGUN" if risk_ok else "ENGELLİ")
    c3.metric("Dinamik Lot", f"{suggested_lot:.2f}")
    c4.metric("Açık İşlem", int(len(positions)))

    left, right = st.columns([2, 1])
    with left:
        st.markdown("### 📊 İşlem Grafiği ve Sinyaller")
        st.plotly_chart(_build_chart(cfg.symbol, cfg), use_container_width=True)

    with right:
        st.markdown("### 🧠 Bot Karar Özeti")
        st.json(
            {
                "symbol": cfg.symbol,
                "risk_ok": risk_ok,
                "volume": [{"tf": v.timeframe, "tick_volume": v.tick_volume} for v in volumes],
                "strategy": asdict(snapshot) if snapshot else None,
                "suggested_lot": suggested_lot,
                "timed_rule": {
                    "max_minutes": cfg.timed_max_minutes,
                    "tp_ratio": cfg.timed_tp_ratio,
                },
            }
        )

    st.markdown("### 📌 Açık Pozisyonlar")
    if positions.empty:
        st.info("Bot magic number'ına ait açık pozisyon bulunamadı.")
    else:
        st.dataframe(positions, use_container_width=True)

    st.caption("Tema: Dark Pro • Data source: MetaTrader5 • Otomatik yenileme: 5 saniye")
    time.sleep(5)
    st.rerun()


if __name__ == "__main__":
    main()
