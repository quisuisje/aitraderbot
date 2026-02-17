"""Enhanced Scoring Engine - Multi-dimensional trade scoring with direction awareness.

Scores trades across 9 dimensions with dynamic weighting:
1. Signal score - Number and quality of active signals
2. Time score - Trading session quality
3. Trend score - Trend strength and consistency
4. Candle score - Candlestick pattern confirmation
5. Spread score - Spread impact on profitability
6. Volume score - Volume confirmation
7. TP score - Take-profit feasibility
8. Direction alignment score - Signal-direction coherence (NEW)
9. Momentum score - Immediate momentum quality (NEW)
"""

from __future__ import annotations

from dataclasses import dataclass

from .indicators import IndicatorSignals


@dataclass(frozen=True)
class ScoreBreakdown:
    total: float
    signal_score: float
    time_score: float
    trend_score: float
    candle_score: float
    spread_score: float
    volume_score: float
    tp_score: float
    direction_score: float = 0.0  # NEW: direction alignment bonus
    momentum_score: float = 0.0  # NEW: momentum quality score


def calculate_total_score(
    signals: IndicatorSignals,
    tp_score: float,
    trend_strength: float,
    time_quality_ok: bool,
    candle_ok: bool,
    spread_pips: float | None,
    volume_strength: float,
    trade_direction: str = "none",
) -> ScoreBreakdown:
    signal_score = _score_signals(signals)
    time_score = 10.0 if time_quality_ok else 0.0
    _safe_trend = trend_strength if trend_strength == trend_strength else 50.0  # NaN guard
    trend_score = min(_safe_trend, 100.0) * 0.2
    candle_score = 10.0 if candle_ok else 0.0
    spread_score = _score_spread(spread_pips)
    volume_score = _score_volume(volume_strength)
    tp_component = min(tp_score, 100.0) * 0.25

    # NEW: Direction alignment score - reward signals aligned with direction
    direction_score = _score_direction_alignment(signals, trade_direction)

    # NEW: Momentum quality score
    momentum_score = _score_momentum_quality(signals, trade_direction)

    total = (
        signal_score + time_score + trend_score + candle_score
        + spread_score + volume_score + tp_component
        + direction_score + momentum_score
    )
    total = max(0.0, min(total, 100.0))

    return ScoreBreakdown(
        total=total,
        signal_score=signal_score,
        time_score=time_score,
        trend_score=trend_score,
        candle_score=candle_score,
        spread_score=spread_score,
        volume_score=volume_score,
        tp_score=tp_component,
        direction_score=direction_score,
        momentum_score=momentum_score,
    )


def _score_signals(signals: IndicatorSignals) -> float:
    # Quality-weighted signal scoring
    # Not all signals are equal - weight by predictive power
    score = 0.0

    # PRIMARY signals (base weight)
    primary_active = sum(
        [signals.fvg, signals.stochastic, signals.bollinger, signals.volume, signals.breakout]
    )
    score += primary_active * 4.0

    # HIGH-VALUE secondary signals (stronger weight)
    has_macd_cross = signals.macd_signal_cross != 0
    has_macd = signals.macd_above_signal and not has_macd_cross
    has_adx = signals.adx_trending
    has_adx_strong = signals.adx_strong_trend
    has_vwap = signals.price_above_vwap or signals.price_below_vwap

    if has_macd_cross:
        score += 6.0  # MACD cross is very high value
    elif has_macd:
        score += 3.0
    if has_adx:
        score += 3.0
    if has_adx_strong:
        score += 2.0  # Extra for strong trend
    if has_vwap:
        score += 2.0

    # ADVANCED indicators (highest predictive power)
    has_ichimoku_full = ((signals.ichimoku_above_cloud and signals.ichimoku_cloud_bullish) or
                         (signals.ichimoku_below_cloud and not signals.ichimoku_cloud_bullish))
    has_ichimoku_partial = (signals.ichimoku_above_cloud or signals.ichimoku_below_cloud) and not has_ichimoku_full
    has_obv_divergence = signals.obv_divergence_bull or signals.obv_divergence_bear
    has_obv_trend = (signals.obv_trend_up or signals.obv_trend_down) and not has_obv_divergence
    has_strong_reversal = (signals.bullish_engulfing or signals.bearish_engulfing or
                           signals.morning_star or signals.evening_star)
    has_pin_bar = (signals.bullish_pin_bar or signals.bearish_pin_bar) and not has_strong_reversal
    has_tk_cross = signals.ichimoku_tk_cross_bull or signals.ichimoku_tk_cross_bear
    has_williams = signals.williams_oversold or signals.williams_overbought

    if has_ichimoku_full:
        score += 5.0  # Full Ichimoku alignment is very predictive
    elif has_ichimoku_partial:
        score += 2.5
    if has_tk_cross:
        score += 3.0
    if has_obv_divergence:
        score += 6.0  # OBV divergence is the strongest predictive signal
    elif has_obv_trend:
        score += 2.0
    if has_strong_reversal:
        score += 4.0
    elif has_pin_bar:
        score += 2.0
    if has_williams:
        score += 1.5

    # Confluence multiplier: quality signals compound
    high_quality_count = sum([
        has_macd_cross,
        has_ichimoku_full,
        has_obv_divergence,
        has_strong_reversal,
        has_adx_strong,
    ])
    if high_quality_count >= 3:
        score *= 1.15  # 15% bonus for 3+ high-quality signals
    elif high_quality_count >= 2:
        score *= 1.08

    return min(score, 40.0)  # Cap at 40


def _score_spread(spread_pips: float | None) -> float:
    if spread_pips is None:
        return 0.0
    # GOLD/XAUUSD uses pip_value=0.01 so typical spread is often 30-50 pips.
    if spread_pips <= 30.0:
        return 10.0
    if spread_pips <= 50.0:
        return 6.0
    if spread_pips <= 80.0:
        return 3.0
    return 0.0


def _score_volume(volume_strength: float) -> float:
    if volume_strength >= 1.5:
        return 10.0
    if volume_strength >= 1.2:
        return 6.0
    if volume_strength >= 1.0:
        return 3.0
    return 0.0


def _score_direction_alignment(signals: IndicatorSignals, direction: str) -> float:
    """Score how well all signals align with the trade direction.

    Directionally aligned signals are much more valuable than
    generic signals. This bonus rewards coherent setups.
    """
    if direction == "none":
        return 0.0

    score = 0.0
    is_long = direction == "long"

    # FVG alignment
    if is_long and signals.fvg_bullish:
        score += 3.0
    elif not is_long and signals.fvg_bearish:
        score += 3.0
    elif is_long and signals.fvg_bearish:
        score -= 2.0  # Contradictory
    elif not is_long and signals.fvg_bullish:
        score -= 2.0

    # Stochastic alignment
    if is_long and signals.stochastic:  # Oversold for long
        score += 2.0
    elif not is_long and signals.stochastic_overbought:
        score += 2.0
    elif is_long and signals.stochastic_overbought:
        score -= 1.5
    elif not is_long and signals.stochastic:
        score -= 1.5

    # Bollinger alignment
    if is_long and signals.bollinger:  # Below lower band for long
        score += 2.0
    elif not is_long and signals.bollinger_upper:
        score += 2.0

    # RSI confirmation
    if is_long and signals.rsi_value > 55:
        score += 1.5
    elif not is_long and signals.rsi_value < 45:
        score += 1.5

    # Momentum alignment
    if is_long and signals.price_momentum > 0.02:
        score += 1.5
    elif not is_long and signals.price_momentum < -0.02:
        score += 1.5

    # MACD alignment (high value)
    if is_long and signals.macd_signal_cross == 1:
        score += 3.0
    elif not is_long and signals.macd_signal_cross == -1:
        score += 3.0
    elif is_long and signals.macd_above_signal:
        score += 1.5
    elif not is_long and not signals.macd_above_signal:
        score += 1.5

    # ADX + DI alignment
    if signals.adx_trending:
        if is_long and signals.plus_di > signals.minus_di:
            score += 2.0
        elif not is_long and signals.minus_di > signals.plus_di:
            score += 2.0
        elif is_long and signals.minus_di > signals.plus_di:
            score -= 1.5  # Against DI direction
        elif not is_long and signals.plus_di > signals.minus_di:
            score -= 1.5

    # VWAP alignment
    if is_long and signals.price_above_vwap:
        score += 1.5
    elif not is_long and signals.price_below_vwap:
        score += 1.5

    # Ichimoku alignment (high confluence value)
    if is_long and signals.ichimoku_above_cloud and signals.ichimoku_cloud_bullish:
        score += 3.0
    elif not is_long and signals.ichimoku_below_cloud and not signals.ichimoku_cloud_bullish:
        score += 3.0
    elif is_long and signals.ichimoku_below_cloud:
        score -= 2.0
    elif not is_long and signals.ichimoku_above_cloud:
        score -= 2.0

    # OBV alignment
    if is_long and signals.obv_trend_up:
        score += 1.5
    elif not is_long and signals.obv_trend_down:
        score += 1.5
    # OBV divergence is VERY high value
    if is_long and signals.obv_divergence_bull:
        score += 3.0
    elif not is_long and signals.obv_divergence_bear:
        score += 3.0

    # Reversal pattern alignment
    if is_long and (signals.bullish_engulfing or signals.morning_star or signals.bullish_pin_bar):
        score += 2.5
    elif not is_long and (signals.bearish_engulfing or signals.evening_star or signals.bearish_pin_bar):
        score += 2.5

    # EMA200 trend alignment
    if is_long and signals.price_vs_ema200 > 0.1:
        score += 1.0
    elif not is_long and signals.price_vs_ema200 < -0.1:
        score += 1.0

    return max(-8.0, min(25.0, score))


def _score_momentum_quality(signals: IndicatorSignals, direction: str) -> float:
    """Score the quality of immediate momentum.

    Strong momentum in the right direction = higher score.
    """
    if direction == "none":
        return 0.0

    score = 0.0
    is_long = direction == "long"

    # Price momentum strength
    pm = signals.price_momentum
    if is_long:
        if pm > 0.05:
            score += 4.0
        elif pm > 0.02:
            score += 2.0
        elif pm < -0.03:
            score -= 3.0
    else:
        if pm < -0.05:
            score += 4.0
        elif pm < -0.02:
            score += 2.0
        elif pm > 0.03:
            score -= 3.0

    # RSI momentum zone
    rsi = signals.rsi_value
    if is_long:
        if 55 <= rsi <= 70:
            score += 2.0
        elif rsi > 75:
            score -= 1.0
    else:
        if 30 <= rsi <= 45:
            score += 2.0
        elif rsi < 25:
            score -= 1.0

    # MACD histogram momentum
    hist = signals.macd_histogram
    if is_long and hist > 0:
        score += min(2.0, abs(hist) * 100)  # Scale to useful range
    elif not is_long and hist < 0:
        score += min(2.0, abs(hist) * 100)
    elif is_long and hist < 0:
        score -= 1.0
    elif not is_long and hist > 0:
        score -= 1.0

    # ADX strength boost
    if signals.adx_strong_trend:
        score += 1.5  # Strong trend = momentum confirmed

    # Ichimoku TK cross momentum
    if is_long and signals.ichimoku_tk_cross_bull:
        score += 2.0
    elif not is_long and signals.ichimoku_tk_cross_bear:
        score += 2.0

    # Williams %R extreme confirmation
    if is_long and signals.williams_oversold:
        score += 1.5
    elif not is_long and signals.williams_overbought:
        score += 1.5

    return max(-5.0, min(15.0, score))
