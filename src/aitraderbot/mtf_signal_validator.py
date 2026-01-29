from __future__ import annotations

import logging

import pandas as pd

logger = logging.getLogger(__name__)


def is_mtf_signal_valid(
    df_m5: pd.DataFrame,
    df_m15: pd.DataFrame,
    df_h1: pd.DataFrame,
    signal_direction: str,
) -> bool:
    """Validate signal direction against multi-timeframe EMA alignment.

    Trend is considered up when EMA(50) > EMA(200), and down when EMA(50) < EMA(200).
    A signal is valid only if M5, M15, and H1 share the same trend direction and
    the signal aligns with that direction.
    """
    signal = _normalize_signal(signal_direction)
    if signal == "none":
        logger.info("Unknown signal direction for MTF validation: %s", signal_direction)
        return False

    trends = [
        _resolve_trend_direction(df_m5, "M5"),
        _resolve_trend_direction(df_m15, "M15"),
        _resolve_trend_direction(df_h1, "H1"),
    ]
    if any(trend == "unknown" for trend in trends):
        logger.info("MTF validation skipped due to insufficient data.")
        return False

    if not all(trend == trends[0] for trend in trends):
        logger.info("MTF trend mismatch across timeframes: %s", trends)
        return False

    trend = trends[0]
    if trend == "up" and signal == "buy":
        return True
    if trend == "down" and signal == "sell":
        return True

    logger.info("Signal direction %s does not align with MTF trend %s", signal, trend)
    return False


def _resolve_trend_direction(df: pd.DataFrame, label: str) -> str:
    if df.empty or "close" not in df.columns:
        logger.info("MTF validation missing data for %s timeframe.", label)
        return "unknown"
    if len(df) < 200:
        logger.info("MTF validation needs >=200 bars for %s timeframe.", label)
        return "unknown"

    ema_50 = df["close"].ewm(span=50, adjust=False).mean().iloc[-1]
    ema_200 = df["close"].ewm(span=200, adjust=False).mean().iloc[-1]
    if pd.isna(ema_50) or pd.isna(ema_200):
        return "unknown"
    if ema_50 > ema_200:
        return "up"
    if ema_50 < ema_200:
        return "down"
    return "flat"


def _normalize_signal(signal: str) -> str:
    signal = (signal or "").lower()
    if signal in {"long", "buy"}:
        return "buy"
    if signal in {"short", "sell"}:
        return "sell"
    return "none"
