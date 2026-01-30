from __future__ import annotations

import logging

import pandas as pd

logger = logging.getLogger(__name__)


def is_trade_in_trend_direction(df: pd.DataFrame, signal: str) -> bool:
    """Check if the proposed trade direction aligns with the current trend.

    Uses EMA slopes for trend direction and RSI for momentum confirmation.
    A neutral RSI zone (40-60) is used instead of a hard 50 cutoff to avoid
    over-filtering in choppy/ranging markets.
    """
    if df.empty or len(df) < 5:
        return True
    ema_20 = df["close"].ewm(span=20, adjust=False).mean()
    ema_50 = df["close"].ewm(span=50, adjust=False).mean()
    ema_20_slope = ema_20.iloc[-1] - ema_20.iloc[-4]
    ema_50_slope = ema_50.iloc[-1] - ema_50.iloc[-4]
    rsi_value = _calculate_rsi(df)
    trend = _resolve_trend_direction(ema_20_slope, ema_50_slope)
    signal_direction = _normalize_signal(signal)

    # RSI neutral zone: 40-60 is considered neutral and does not block trades.
    # Only extreme RSI values contradict a trade direction.
    if signal_direction == "buy" and rsi_value < 35:
        logger.info(
            "Trade direction mismatch: buy signal with RSI=%.1f (strongly bearish). Skipped.",
            rsi_value,
        )
        return False
    if signal_direction == "sell" and rsi_value > 65:
        logger.info(
            "Trade direction mismatch: sell signal with RSI=%.1f (strongly bullish). Skipped.",
            rsi_value,
        )
        return False

    # EMA trend must strongly contradict the signal to block it
    if trend == "up" and signal_direction == "sell":
        # Allow sell if RSI is overbought (potential reversal)
        if rsi_value > 70:
            return True
        logger.info(
            "Trade direction mismatch: sell signal in uptrend (EMA). Skipped.",
        )
        return False
    if trend == "down" and signal_direction == "buy":
        # Allow buy if RSI is oversold (potential reversal)
        if rsi_value < 30:
            return True
        logger.info(
            "Trade direction mismatch: buy signal in downtrend (EMA). Skipped.",
        )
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
