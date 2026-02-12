from __future__ import annotations

import logging
from datetime import datetime, timezone

import pandas as pd

from .indicators import IndicatorSignals, calculate_atr

logger = logging.getLogger(__name__)


def calculate_tp_confidence_score(
    df: pd.DataFrame,
    signals: IndicatorSignals,
    atr: float,
    tick,
    config,
) -> float:
    score = 0.0

    # Primary signals - each worth 12 pts (was 15 - rebalanced for new indicators)
    active_signal_count = sum(
        [
            signals.fvg,
            signals.stochastic,
            signals.bollinger,
            signals.volume,
            signals.breakout,
        ]
    )
    score += active_signal_count * 12.0

    # NEW: MACD confirmation = strong TP predictor
    if signals.macd_signal_cross != 0:
        score += 12.0  # MACD cross = high TP probability
    elif signals.macd_above_signal or not signals.macd_above_signal:
        score += 5.0  # Clear MACD direction = moderate boost

    # NEW: ADX trending = TP more likely to be reached
    if signals.adx_trending:
        score += 8.0
    if signals.adx_strong_trend:
        score += 5.0  # Strong trend = TP very likely

    # NEW: VWAP alignment
    if signals.price_above_vwap or signals.price_below_vwap:
        score += 3.0

    atr_series = calculate_atr(df)
    recent_atr = atr_series.tail(20).dropna()
    if not recent_atr.empty:
        mean_atr = float(recent_atr.mean())
        if mean_atr > 0:
            deviation = float(recent_atr.std())
            if deviation <= mean_atr * 0.3:  # Relaxed from 0.2 to 0.3
                score += 8.0

    # Trend alignment
    if signals.ema_20 > signals.ema_50:
        score += 10.0
    elif signals.ema_20 < signals.ema_50:
        score += 8.0

    spread_pips = None
    if "spread_pips" in df.columns:
        try:
            spread_pips = float(df["spread_pips"].iloc[-1])
        except (TypeError, ValueError):
            spread_pips = None
    if spread_pips is not None and spread_pips < 5.0:
        score += 5.0

    if len(df) >= 2:
        last_green = df["close"].iloc[-1] > df["open"].iloc[-1]
        prev_green = df["close"].iloc[-2] > df["open"].iloc[-2]
        last_red = df["close"].iloc[-1] < df["open"].iloc[-1]
        prev_red = df["close"].iloc[-2] < df["open"].iloc[-2]
        if (last_green and prev_green) or (last_red and prev_red):
            score += 8.0

    current_hour = datetime.now(timezone.utc).hour
    if 7 <= current_hour < 22:  # Extended to cover full NY session
        score += 5.0

    return max(0.0, min(score, 100.0))


def should_enter_trade(
    df: pd.DataFrame,
    signals: IndicatorSignals,
    atr: float,
    tick,
    config,
) -> bool:
    score = calculate_tp_confidence_score(df, signals, atr, tick, config)
    min_score = float(config.filters.min_tp_score)
    if score < min_score:
        logger.info("Low TP score (%.0f), skipping.", score)
    return score >= min_score
