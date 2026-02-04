from __future__ import annotations

import logging

import pandas as pd

logger = logging.getLogger(__name__)


def is_trade_in_trend_direction(df: pd.DataFrame, signal: str) -> bool:
    """Check if the proposed trade direction aligns with the current trend.

    Uses RSI, price momentum, and candle structure (no EMA dependency).
    Blocks only on strong contradictions to avoid false rejections.
    """
    if df.empty or len(df) < 10:
        return True

    rsi_value = _calculate_rsi(df)
    signal_direction = _normalize_signal(signal)

    # Price momentum: check last 10 candles
    recent_closes = df["close"].iloc[-11:]
    if len(recent_closes) >= 2:
        momentum = (float(recent_closes.iloc[-1]) - float(recent_closes.iloc[0])) / float(recent_closes.iloc[0]) * 100
    else:
        momentum = 0.0

    # Count bearish/bullish candles in last 10
    candle_diffs = recent_closes.diff().dropna()
    bearish_count = int((candle_diffs < 0).sum())
    bullish_count = int((candle_diffs > 0).sum())

    # RSI extreme zone blocks
    if signal_direction == "buy" and rsi_value < 25:
        logger.info(
            "Trend filter: buy blocked, RSI=%.1f extremely bearish.", rsi_value,
        )
        return False
    if signal_direction == "sell" and rsi_value > 75:
        logger.info(
            "Trend filter: sell blocked, RSI=%.1f extremely bullish.", rsi_value,
        )
        return False

    # Multi-factor trend detection (replaces EMA)
    trend = _detect_trend_from_momentum(momentum, rsi_value, bullish_count, bearish_count)

    if trend == "strong_up" and signal_direction == "sell":
        logger.info("Trend filter: sell blocked in strong uptrend (momentum=%.2f%%, RSI=%.1f).", momentum, rsi_value)
        return False
    if trend == "strong_down" and signal_direction == "buy":
        logger.info("Trend filter: buy blocked in strong downtrend (momentum=%.2f%%, RSI=%.1f).", momentum, rsi_value)
        return False

    # Strong momentum contradiction blocks
    if signal_direction == "buy" and momentum < -0.15:
        logger.info("Trend filter: buy blocked, strong bearish momentum (%.2f%%).", momentum)
        return False
    if signal_direction == "sell" and momentum > 0.15:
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


def _detect_trend_from_momentum(
    momentum: float,
    rsi_value: float,
    bullish_count: int,
    bearish_count: int,
) -> str:
    """Detect trend direction from momentum, RSI, and candle structure."""
    bull_signals = 0
    bear_signals = 0

    # Momentum direction
    if momentum > 0.10:
        bull_signals += 2
    elif momentum > 0.03:
        bull_signals += 1
    elif momentum < -0.10:
        bear_signals += 2
    elif momentum < -0.03:
        bear_signals += 1

    # RSI direction
    if rsi_value > 60:
        bull_signals += 1
    elif rsi_value < 40:
        bear_signals += 1

    # Candle structure
    if bullish_count >= 7:
        bull_signals += 1
    elif bearish_count >= 7:
        bear_signals += 1

    if bull_signals >= 3:
        return "strong_up"
    if bear_signals >= 3:
        return "strong_down"
    if bull_signals > bear_signals:
        return "up"
    if bear_signals > bull_signals:
        return "down"
    return "flat"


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


def _normalize_signal(signal: str) -> str:
    signal = (signal or "").lower()
    if signal in {"long", "buy"}:
        return "buy"
    if signal in {"short", "sell"}:
        return "sell"
    return "none"
