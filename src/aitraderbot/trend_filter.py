from __future__ import annotations

import logging

import pandas as pd

logger = logging.getLogger(__name__)


def is_trade_in_trend_direction(df: pd.DataFrame, signal: str) -> bool:
    """Check if the proposed trade direction aligns with the current trend.

    Uses multiple confirmations: EMA slopes, RSI, and price momentum.
    Stricter filtering to prevent counter-trend entries that cause large losses.
    """
    if df.empty or len(df) < 10:
        return True
    ema_20 = df["close"].ewm(span=20, adjust=False).mean()
    ema_50 = df["close"].ewm(span=50, adjust=False).mean()
    ema_20_slope = ema_20.iloc[-1] - ema_20.iloc[-4]
    ema_50_slope = ema_50.iloc[-1] - ema_50.iloc[-4]
    rsi_value = _calculate_rsi(df)
    trend = _resolve_trend_direction(ema_20_slope, ema_50_slope)
    signal_direction = _normalize_signal(signal)

    # Price momentum: check last 10 candles
    recent_closes = df["close"].iloc[-11:]
    if len(recent_closes) >= 2:
        momentum = (float(recent_closes.iloc[-1]) - float(recent_closes.iloc[0])) / float(recent_closes.iloc[0]) * 100
    else:
        momentum = 0.0

    # Count bearish/bullish candles in last 10
    candle_diffs = recent_closes.diff().dropna()
    bearish_count = (candle_diffs < 0).sum()
    bullish_count = (candle_diffs > 0).sum()

    # RSI blocks
    if signal_direction == "buy" and rsi_value < 30:
        logger.info(
            "Trend filter: buy blocked, RSI=%.1f strongly bearish.", rsi_value,
        )
        return False
    if signal_direction == "sell" and rsi_value > 70:
        logger.info(
            "Trend filter: sell blocked, RSI=%.1f strongly bullish.", rsi_value,
        )
        return False

    # EMA trend contradiction blocks
    if trend == "up" and signal_direction == "sell":
        logger.info("Trend filter: sell blocked in EMA uptrend.")
        return False
    if trend == "down" and signal_direction == "buy":
        logger.info("Trend filter: buy blocked in EMA downtrend.")
        return False

    # Strong momentum contradiction blocks (only block on very strong counter-momentum)
    if signal_direction == "buy" and momentum < -0.20:
        logger.info("Trend filter: buy blocked, strong bearish momentum (%.2f%%).", momentum)
        return False
    if signal_direction == "sell" and momentum > 0.20:
        logger.info("Trend filter: sell blocked, strong bullish momentum (%.2f%%).", momentum)
        return False

    # Candle count contradiction: if 8+ of last 10 candles go against signal
    if signal_direction == "buy" and bearish_count >= 8:
        logger.info("Trend filter: buy blocked, %d/10 bearish candles.", bearish_count)
        return False
    if signal_direction == "sell" and bullish_count >= 8:
        logger.info("Trend filter: sell blocked, %d/10 bullish candles.", bullish_count)
        return False

    return True


def _calculate_rsi(df: pd.DataFrame, period: int = 14) -> float:
    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(window=period).mean()
    loss = -delta.clip(upper=0).rolling(window=period).mean()
    rs = gain / loss.replace(0, pd.NA)
    rsi = 100 - (100 / (1 + rs))
    value = rsi.iloc[-1]
    if pd.isna(value):
        return 50.0
    return float(value)


def _resolve_trend_direction(ema_20_slope: float, ema_50_slope: float) -> str:
    if ema_20_slope > 0 and ema_50_slope > 0:
        return "up"
    if ema_20_slope < 0 and ema_50_slope < 0:
        return "down"
    return "flat"


def _normalize_signal(signal: str) -> str:
    signal = (signal or "").lower()
    if signal in {"long", "buy"}:
        return "buy"
    if signal in {"short", "sell"}:
        return "sell"
    return "none"
