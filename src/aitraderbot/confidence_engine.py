"""Enhanced Confidence Engine - Bayesian-inspired confidence scoring.

Calculates trade confidence across multiple independent dimensions,
then combines them using a Bayesian-inspired approach where each
factor updates the prior probability independently.

Dimensions:
1. Signal count and quality
2. ATR stability (volatility predictability)
3. Spread quality (execution cost)
4. Trend alignment (direction confirmation)
5. Session timing (liquidity/volatility window)
6. Direction coherence (all signals agree) (NEW)
7. Momentum quality (strength of immediate move) (NEW)
8. Risk/reward context (is entry price favorable) (NEW)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from .indicators import IndicatorSignals


@dataclass(frozen=True)
class ConfidenceResult:
    score: float
    should_trade: bool
    components: dict[str, float] | None = None  # NEW: breakdown of confidence


def calculate_confidence_score(
    signals: IndicatorSignals,
    atr_value: float,
    atr_mean: float | None,
    spread_pips: float | None,
    trade_direction: str,
    timestamp: datetime | None,
    min_confidence_score: int = 10,
) -> ConfidenceResult:
    """Calculate confidence score using Bayesian-inspired multi-factor approach.

    Each factor contributes independently to the final confidence.
    The Bayesian approach means factors compound - multiple weak
    confirmations can produce high confidence, while a single strong
    contradiction can significantly reduce it.
    """
    components: dict[str, float] = {}

    # Factor 1: Active signal count (max 30 pts) - includes new indicators
    active_signals = sum(
        1
        for active in (
            signals.fvg,
            signals.stochastic,
            signals.bollinger,
            signals.volume,
            signals.breakout,
        )
        if active
    )
    # Count new indicators as bonus confirmations
    new_indicator_bonus = 0.0
    if signals.macd_signal_cross != 0:
        new_indicator_bonus += 4.0  # MACD cross is very strong
    elif signals.macd_above_signal:
        new_indicator_bonus += 2.0
    if signals.adx_trending:
        new_indicator_bonus += 2.0
    if signals.adx_strong_trend:
        new_indicator_bonus += 1.0
    if signals.price_above_vwap or signals.price_below_vwap:
        new_indicator_bonus += 1.0
    signal_conf = active_signals * 5 + new_indicator_bonus  # 0-30+ based on signals
    components["signals"] = min(signal_conf, 30.0)

    # Factor 2: ATR stability (max 15 pts)
    atr_conf = 0.0
    if _is_atr_stable(atr_value, atr_mean):
        atr_conf = 15.0
    elif atr_mean and atr_mean > 0 and atr_value > 0:
        deviation = abs(atr_value - atr_mean) / atr_mean
        atr_conf = max(0, 15.0 - deviation * 20)
    components["atr_stability"] = atr_conf

    # Factor 3: Spread quality (max 10 pts)
    spread_conf = 0.0
    if spread_pips is not None:
        if spread_pips <= 3.0:
            spread_conf = 10.0
        elif spread_pips <= 5.0:
            spread_conf = 7.0
        elif spread_pips <= 8.0:
            spread_conf = 3.0
    components["spread"] = spread_conf

    # Factor 4: Trend alignment (max 20 pts)
    trend_conf = 0.0
    if _is_trend_aligned(signals, trade_direction):
        trend_conf = 20.0
    elif _is_trend_partially_aligned(signals, trade_direction):
        trend_conf = 10.0
    components["trend"] = trend_conf

    # Factor 5: Session timing (max 10 pts)
    session_conf = 10.0 if _is_high_liquidity_session(timestamp) else 3.0
    components["session"] = session_conf

    # Factor 6: Direction coherence (max 10 pts)
    coherence_conf = _calculate_direction_coherence(signals, trade_direction)
    components["coherence"] = coherence_conf

    # Factor 7: Momentum quality (max 10 pts)
    momentum_conf = _calculate_momentum_confidence(signals, trade_direction)
    components["momentum"] = momentum_conf

    # Factor 8: Ichimoku Cloud confluence (max 8 pts) - HIGH VALUE
    ichimoku_conf = 0.0
    is_long = trade_direction == "long"
    if is_long:
        if signals.ichimoku_above_cloud and signals.ichimoku_cloud_bullish:
            ichimoku_conf = 8.0
        elif signals.ichimoku_above_cloud:
            ichimoku_conf = 5.0
        elif signals.ichimoku_below_cloud:
            ichimoku_conf = -3.0  # Against cloud
        if signals.ichimoku_tk_cross_bull:
            ichimoku_conf += 3.0
    elif trade_direction == "short":
        if signals.ichimoku_below_cloud and not signals.ichimoku_cloud_bullish:
            ichimoku_conf = 8.0
        elif signals.ichimoku_below_cloud:
            ichimoku_conf = 5.0
        elif signals.ichimoku_above_cloud:
            ichimoku_conf = -3.0
        if signals.ichimoku_tk_cross_bear:
            ichimoku_conf += 3.0
    components["ichimoku"] = max(0, min(ichimoku_conf, 10.0))

    # Factor 9: OBV divergence confidence (max 8 pts) - VERY predictive
    obv_conf = 0.0
    if is_long and signals.obv_divergence_bull:
        obv_conf = 8.0  # Smart money signal
    elif not is_long and trade_direction == "short" and signals.obv_divergence_bear:
        obv_conf = 8.0
    elif is_long and signals.obv_trend_up:
        obv_conf = 3.0
    elif trade_direction == "short" and signals.obv_trend_down:
        obv_conf = 3.0
    components["obv"] = obv_conf

    # Factor 10: Reversal pattern confirmation (max 6 pts)
    reversal_conf = 0.0
    if is_long:
        if signals.bullish_engulfing or signals.morning_star:
            reversal_conf += 5.0
        if signals.bullish_pin_bar:
            reversal_conf += 3.0
    elif trade_direction == "short":
        if signals.bearish_engulfing or signals.evening_star:
            reversal_conf += 5.0
        if signals.bearish_pin_bar:
            reversal_conf += 3.0
    components["reversal_pattern"] = min(reversal_conf, 6.0)

    # Bayesian combination: start with base, each factor updates
    score = 0.0
    for component_score in components.values():
        score += component_score

    # Confluence multiplier: when multiple HIGH-VALUE signals align,
    # confidence should compound rather than just add.
    # Count how many strong directional confirmations we have
    strong_confirmations = 0
    if components.get("ichimoku", 0) >= 6:
        strong_confirmations += 1
    if components.get("obv", 0) >= 6:
        strong_confirmations += 1
    if components.get("trend", 0) >= 15:
        strong_confirmations += 1
    if components.get("coherence", 0) >= 7:
        strong_confirmations += 1
    if components.get("momentum", 0) >= 6:
        strong_confirmations += 1
    if components.get("reversal_pattern", 0) >= 4:
        strong_confirmations += 1

    # Confluence bonus: exponential reward for multiple strong confirmations
    if strong_confirmations >= 4:
        score *= 1.15  # 15% boost for 4+ strong confirmations
    elif strong_confirmations >= 3:
        score *= 1.08  # 8% boost for 3 strong confirmations
    elif strong_confirmations >= 2:
        score *= 1.03  # 3% boost for 2 strong confirmations

    # Contradiction penalty: if key indicators contradict direction, penalize
    contradiction_count = 0
    if components.get("ichimoku", 0) < 0:
        contradiction_count += 1
    if components.get("momentum", 0) < 0:
        contradiction_count += 1
    if components.get("coherence", 0) < 3:
        contradiction_count += 1

    if contradiction_count >= 2:
        score *= 0.85  # 15% penalty for multiple contradictions

    score = min(score, 100.0)

    return ConfidenceResult(
        score=score,
        should_trade=score >= min_confidence_score,
        components=components,
    )


def _calculate_direction_coherence(signals: IndicatorSignals, direction: str) -> float:
    """Calculate how coherent all signals are with the trade direction.

    High coherence = all signals pointing the same way = higher confidence.
    """
    if direction == "none":
        return 0.0

    is_long = direction == "long"
    aligned = 0
    opposed = 0

    # FVG
    if is_long:
        if signals.fvg_bullish:
            aligned += 1
        elif signals.fvg_bearish:
            opposed += 1
    else:
        if signals.fvg_bearish:
            aligned += 1
        elif signals.fvg_bullish:
            opposed += 1

    # Stochastic
    if is_long:
        if signals.stochastic:  # Oversold
            aligned += 1
        elif signals.stochastic_overbought:
            opposed += 1
    else:
        if signals.stochastic_overbought:
            aligned += 1
        elif signals.stochastic:
            opposed += 1

    # Bollinger
    if is_long:
        if signals.bollinger:  # Below lower
            aligned += 1
        elif signals.bollinger_upper:
            opposed += 1
    else:
        if signals.bollinger_upper:
            aligned += 1
        elif signals.bollinger:
            opposed += 1

    # RSI
    if is_long and signals.rsi_value > 55:
        aligned += 1
    elif not is_long and signals.rsi_value < 45:
        aligned += 1
    elif is_long and signals.rsi_value < 40:
        opposed += 1
    elif not is_long and signals.rsi_value > 60:
        opposed += 1

    # MACD direction
    if is_long and signals.macd_above_signal:
        aligned += 1
    elif not is_long and not signals.macd_above_signal:
        aligned += 1
    elif is_long and not signals.macd_above_signal:
        opposed += 1
    elif not is_long and signals.macd_above_signal:
        opposed += 1

    # ADX DI direction
    if signals.adx_trending:
        if is_long and signals.plus_di > signals.minus_di:
            aligned += 1
        elif not is_long and signals.minus_di > signals.plus_di:
            aligned += 1
        else:
            opposed += 1

    # VWAP
    if is_long and signals.price_above_vwap:
        aligned += 1
    elif not is_long and signals.price_below_vwap:
        aligned += 1

    # Ichimoku
    if is_long and signals.ichimoku_above_cloud:
        aligned += 1
    elif not is_long and signals.ichimoku_below_cloud:
        aligned += 1
    elif is_long and signals.ichimoku_below_cloud:
        opposed += 1
    elif not is_long and signals.ichimoku_above_cloud:
        opposed += 1

    # OBV
    if is_long and signals.obv_trend_up:
        aligned += 1
    elif not is_long and signals.obv_trend_down:
        aligned += 1
    elif is_long and signals.obv_trend_down:
        opposed += 1
    elif not is_long and signals.obv_trend_up:
        opposed += 1

    # EMA 200
    if is_long and signals.price_vs_ema200 > 0:
        aligned += 1
    elif not is_long and signals.price_vs_ema200 < 0:
        aligned += 1

    total = aligned + opposed
    if total == 0:
        return 3.0

    coherence_ratio = aligned / total
    return coherence_ratio * 10.0


def _calculate_momentum_confidence(signals: IndicatorSignals, direction: str) -> float:
    """Calculate momentum-based confidence."""
    if direction == "none":
        return 0.0

    is_long = direction == "long"
    score = 0.0

    # Price momentum alignment
    pm = signals.price_momentum
    if is_long:
        if pm > 0.05:
            score += 5.0
        elif pm > 0.02:
            score += 3.0
        elif pm > 0:
            score += 1.0
        elif pm < -0.03:
            score -= 2.0
    else:
        if pm < -0.05:
            score += 5.0
        elif pm < -0.02:
            score += 3.0
        elif pm < 0:
            score += 1.0
        elif pm > 0.03:
            score -= 2.0

    # RSI momentum zone
    rsi = signals.rsi_value
    if is_long and 50 < rsi < 70:
        score += 3.0
    elif not is_long and 30 < rsi < 50:
        score += 3.0
    elif is_long and rsi > 75:
        score += 1.0  # Overbought but still in direction
    elif not is_long and rsi < 25:
        score += 1.0

    return max(0.0, min(10.0, score))


def _is_atr_stable(atr_value: float, atr_mean: float | None) -> bool:
    if atr_mean is None or atr_mean <= 0 or atr_value <= 0:
        return False
    deviation = abs(atr_value - atr_mean) / atr_mean
    return deviation <= 0.50


def _is_spread_low(spread_pips: float | None) -> bool:
    if spread_pips is None:
        return False
    return spread_pips <= 5.0


def _is_trend_aligned(signals: IndicatorSignals, trade_direction: str) -> bool:
    """Check strong trend alignment using RSI and price momentum."""
    if trade_direction == "long":
        rsi_ok = signals.rsi_value > 52
        momentum_ok = signals.price_momentum > 0.01
        return rsi_ok and momentum_ok
    if trade_direction == "short":
        rsi_ok = signals.rsi_value < 48
        momentum_ok = signals.price_momentum < -0.01
        return rsi_ok and momentum_ok
    return False


def _is_trend_partially_aligned(signals: IndicatorSignals, trade_direction: str) -> bool:
    """Check partial trend alignment - at least one factor agrees."""
    if trade_direction == "long":
        return signals.rsi_value > 48 or signals.price_momentum > -0.01
    if trade_direction == "short":
        return signals.rsi_value < 52 or signals.price_momentum < 0.01
    return False


def _is_high_liquidity_session(timestamp: datetime | None) -> bool:
    if timestamp is None:
        return False
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    hour = timestamp.astimezone(timezone.utc).hour
    london_session = 7 <= hour <= 16
    ny_session = 13 <= hour <= 22
    return london_session or ny_session
