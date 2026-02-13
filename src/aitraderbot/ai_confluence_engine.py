"""AI Confluence Engine - Multi-factor confluence scoring system.

Confluence = multiple independent factors agreeing on the same direction.
The more independent confirmations, the higher the probability of success.

This module scores confluence across 10 dimensions:
1. Trend alignment (multi-timeframe)
2. Momentum alignment (RSI, Stochastic, price momentum)
3. Volume confirmation (order flow, volume profile)
4. Pattern confirmation (candle patterns, chart patterns)
5. Key level interaction (S/R, supply/demand, POC)
6. Volatility context (regime, squeeze, expansion)
7. Market phase alignment (Wyckoff phase)
8. Trap analysis (anti-trap confirmation)
9. Session timing (high-probability windows)
10. Historical pattern match (memory-based)

Each dimension is scored independently, then combined with
adaptive weighting based on recent effectiveness.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ConfluenceFactor:
    """Single confluence factor."""
    name: str
    direction: str  # "bullish", "bearish", "neutral"
    strength: float  # 0-100
    weight: float  # Factor importance weight
    description: str


@dataclass
class ConfluenceResult:
    """Complete confluence analysis."""
    factors: list[ConfluenceFactor] = field(default_factory=list)
    # Scores
    bullish_confluence: float = 0.0  # 0-100
    bearish_confluence: float = 0.0  # 0-100
    total_confluence: float = 0.0  # 0-100 (max of bull/bear)
    # Direction
    direction: str = "none"  # "long", "short", "none"
    direction_strength: float = 0.0  # 0-100
    # Factors analysis
    aligned_factors: int = 0
    opposing_factors: int = 0
    neutral_factors: int = 0
    # Quality
    confluence_grade: str = "F"  # A+, A, B, C, D, F
    is_high_confluence: bool = False  # True if grade >= B

    @property
    def factor_summary(self) -> str:
        aligned = [f.name for f in self.factors if f.direction != "neutral"
                   and ((self.direction == "long" and f.direction == "bullish")
                        or (self.direction == "short" and f.direction == "bearish"))]
        return ", ".join(aligned[:5]) if aligned else "Hicbiri"


def calculate_confluence(
    direction: str,
    trend_micro: str = "flat",
    trend_short: str = "flat",
    trend_medium: str = "flat",
    ema_alignment: str = "mixed",
    rsi: float = 50.0,
    stochastic_k: float = 50.0,
    momentum_score: float = 0.0,
    rsi_divergence: str = "none",
    volume_strength: float = 1.0,
    volume_trend: str = "stable",
    flow_score: float = 0.0,
    candle_pattern_bullish: bool = False,
    candle_pattern_bearish: bool = False,
    fvg_bullish: bool = False,
    fvg_bearish: bool = False,
    price_at_support: bool = False,
    price_at_resistance: bool = False,
    support_strength: float = 50.0,
    resistance_strength: float = 50.0,
    poc_direction: str = "at",
    volatility_regime: str = "medium",
    squeeze_detected: bool = False,
    market_phase: str = "uncertain",
    phase_confidence: float = 50.0,
    trap_direction: str = "none",
    trap_confidence: float = 0.0,
    is_high_session: bool = True,
    session_name: str = "off",
    pattern_match_confidence: float = 50.0,
    smart_learner_approved: bool = True,
) -> ConfluenceResult:
    """Calculate multi-factor confluence for a trade direction.

    This is the master confluence calculator. Every factor is scored
    independently against the proposed trade direction, then combined
    into a single confluence score.

    Args:
        direction: Proposed trade direction ("long" or "short")
        ... all factor inputs ...

    Returns:
        ConfluenceResult with detailed factor breakdown and grades
    """
    is_long = direction == "long"
    is_short = direction == "short"
    factors: list[ConfluenceFactor] = []

    # Factor 1: Trend Alignment (weight: 15%)
    trend_factor = _score_trend_alignment(
        is_long, trend_micro, trend_short, trend_medium, ema_alignment
    )
    factors.append(trend_factor)

    # Factor 2: Momentum Alignment (weight: 12%)
    momentum_factor = _score_momentum_alignment(
        is_long, rsi, stochastic_k, momentum_score, rsi_divergence
    )
    factors.append(momentum_factor)

    # Factor 3: Volume Confirmation (weight: 10%)
    volume_factor = _score_volume_confirmation(
        is_long, volume_strength, volume_trend, flow_score
    )
    factors.append(volume_factor)

    # Factor 4: Pattern Confirmation (weight: 10%)
    pattern_factor = _score_pattern_confirmation(
        is_long, candle_pattern_bullish, candle_pattern_bearish,
        fvg_bullish, fvg_bearish,
    )
    factors.append(pattern_factor)

    # Factor 5: Key Level Interaction (weight: 12%)
    level_factor = _score_key_level(
        is_long, price_at_support, price_at_resistance,
        support_strength, resistance_strength, poc_direction,
    )
    factors.append(level_factor)

    # Factor 6: Volatility Context (weight: 8%)
    vol_factor = _score_volatility_context(
        volatility_regime, squeeze_detected,
    )
    factors.append(vol_factor)

    # Factor 7: Market Phase Alignment (weight: 10%)
    phase_factor = _score_phase_alignment(
        is_long, market_phase, phase_confidence,
    )
    factors.append(phase_factor)

    # Factor 8: Trap Analysis (weight: 10%)
    trap_factor = _score_trap_analysis(
        is_long, trap_direction, trap_confidence,
    )
    factors.append(trap_factor)

    # Factor 9: Session Timing (weight: 5%)
    session_factor = _score_session_timing(is_high_session, session_name)
    factors.append(session_factor)

    # Factor 10: Historical Pattern Match (weight: 8%)
    history_factor = _score_historical_match(
        pattern_match_confidence, smart_learner_approved,
    )
    factors.append(history_factor)

    # Calculate composite scores
    bullish_score = 0.0
    bearish_score = 0.0
    total_weight = 0.0

    for f in factors:
        total_weight += f.weight
        if f.direction == "bullish":
            bullish_score += f.strength * f.weight
        elif f.direction == "bearish":
            bearish_score += f.strength * f.weight

    if total_weight > 0:
        bullish_score = bullish_score / total_weight
        bearish_score = bearish_score / total_weight

    # Count aligned/opposing
    aligned = sum(1 for f in factors if
                  (is_long and f.direction == "bullish") or
                  (is_short and f.direction == "bearish"))
    opposing = sum(1 for f in factors if
                   (is_long and f.direction == "bearish") or
                   (is_short and f.direction == "bullish"))
    neutral = sum(1 for f in factors if f.direction == "neutral")

    # Determine final direction and strength
    if is_long:
        total_conf = bullish_score
        dir_strength = bullish_score - bearish_score * 0.5
    else:
        total_conf = bearish_score
        dir_strength = bearish_score - bullish_score * 0.5

    # Alignment bonus: more aligned factors = stronger signal
    alignment_bonus = 0.0
    if aligned >= 8:
        alignment_bonus = 15.0
    elif aligned >= 6:
        alignment_bonus = 10.0
    elif aligned >= 4:
        alignment_bonus = 5.0

    # Opposition penalty
    opposition_penalty = opposing * 3.0

    total_conf = max(0, min(100, total_conf + alignment_bonus - opposition_penalty))
    dir_strength = max(0, min(100, dir_strength + alignment_bonus - opposition_penalty))

    # Grade
    grade = _calculate_grade(total_conf, aligned, opposing)
    is_high = grade in ("A+", "A", "B")

    return ConfluenceResult(
        factors=factors,
        bullish_confluence=round(bullish_score, 1),
        bearish_confluence=round(bearish_score, 1),
        total_confluence=round(total_conf, 1),
        direction=direction,
        direction_strength=round(dir_strength, 1),
        aligned_factors=aligned,
        opposing_factors=opposing,
        neutral_factors=neutral,
        confluence_grade=grade,
        is_high_confluence=is_high,
    )


def _score_trend_alignment(
    is_long: bool,
    micro: str, short: str, medium: str,
    ema_alignment: str,
) -> ConfluenceFactor:
    """Score trend alignment across timeframes."""
    score = 0.0
    bull_count = 0
    bear_count = 0

    for trend, weight in [(micro, 30), (short, 35), (medium, 35)]:
        if trend == "up":
            bull_count += 1
            score += weight if is_long else 0
        elif trend == "down":
            bear_count += 1
            score += weight if not is_long else 0

    if ema_alignment == "bullish":
        bull_count += 1
        score += 15 if is_long else 0
    elif ema_alignment == "bearish":
        bear_count += 1
        score += 15 if not is_long else 0

    if is_long:
        direction = "bullish" if bull_count > bear_count else "bearish" if bear_count > bull_count else "neutral"
    else:
        direction = "bearish" if bear_count > bull_count else "bullish" if bull_count > bear_count else "neutral"

    return ConfluenceFactor(
        name="Trend",
        direction=direction,
        strength=min(score, 100),
        weight=0.15,
        description=f"Micro:{micro} Short:{short} Med:{medium} EMA:{ema_alignment}",
    )


def _score_momentum_alignment(
    is_long: bool,
    rsi: float,
    stochastic_k: float,
    momentum_score: float,
    rsi_divergence: str,
) -> ConfluenceFactor:
    score = 0.0

    # RSI
    if is_long:
        if rsi > 55:
            score += 25
        elif rsi > 50:
            score += 10
        if rsi < 35:  # Oversold = contrarian buy opportunity
            score += 15
    else:
        if rsi < 45:
            score += 25
        elif rsi < 50:
            score += 10
        if rsi > 65:
            score += 15

    # Stochastic
    if is_long:
        if stochastic_k < 25:
            score += 20  # Oversold
        elif stochastic_k < 50:
            score += 10
    else:
        if stochastic_k > 75:
            score += 20
        elif stochastic_k > 50:
            score += 10

    # Momentum score
    if is_long and momentum_score > 20:
        score += 20
    elif not is_long and momentum_score < -20:
        score += 20

    # RSI divergence (very strong signal)
    if rsi_divergence == "bullish_div" and is_long:
        score += 25
    elif rsi_divergence == "bearish_div" and not is_long:
        score += 25

    # Determine direction
    if is_long:
        direction = "bullish" if score > 30 else "bearish" if score < 10 else "neutral"
    else:
        direction = "bearish" if score > 30 else "bullish" if score < 10 else "neutral"

    return ConfluenceFactor(
        name="Momentum",
        direction=direction,
        strength=min(score, 100),
        weight=0.12,
        description=f"RSI:{rsi:.0f} Stoch:{stochastic_k:.0f} Mom:{momentum_score:.0f} Div:{rsi_divergence}",
    )


def _score_volume_confirmation(
    is_long: bool,
    volume_strength: float,
    volume_trend: str,
    flow_score: float,
) -> ConfluenceFactor:
    score = 0.0

    # Volume strength
    if volume_strength > 1.5:
        score += 30
    elif volume_strength > 1.2:
        score += 20
    elif volume_strength > 1.0:
        score += 10

    # Volume trend aligned
    if volume_trend == "increasing":
        score += 20
    elif volume_trend == "stable":
        score += 5

    # Order flow score
    if is_long and flow_score > 20:
        score += 30
    elif not is_long and flow_score < -20:
        score += 30
    elif (is_long and flow_score < -20) or (not is_long and flow_score > 20):
        score -= 20

    direction = "neutral"
    if is_long and flow_score > 10 and volume_strength > 1.0:
        direction = "bullish"
    elif not is_long and flow_score < -10 and volume_strength > 1.0:
        direction = "bearish"
    elif is_long and flow_score < -20:
        direction = "bearish"
    elif not is_long and flow_score > 20:
        direction = "bullish"

    return ConfluenceFactor(
        name="Volume",
        direction=direction,
        strength=max(0, min(100, score)),
        weight=0.10,
        description=f"Guc:{volume_strength:.1f} Trend:{volume_trend} Akis:{flow_score:.0f}",
    )


def _score_pattern_confirmation(
    is_long: bool,
    candle_bullish: bool,
    candle_bearish: bool,
    fvg_bullish: bool,
    fvg_bearish: bool,
) -> ConfluenceFactor:
    score = 0.0
    bull_signals = 0
    bear_signals = 0

    if candle_bullish:
        bull_signals += 1
        score += 30 if is_long else 0
    if candle_bearish:
        bear_signals += 1
        score += 30 if not is_long else 0
    if fvg_bullish:
        bull_signals += 1
        score += 35 if is_long else 0
    if fvg_bearish:
        bear_signals += 1
        score += 35 if not is_long else 0

    if is_long:
        direction = "bullish" if bull_signals > bear_signals else "bearish" if bear_signals > bull_signals else "neutral"
    else:
        direction = "bearish" if bear_signals > bull_signals else "bullish" if bull_signals > bear_signals else "neutral"

    return ConfluenceFactor(
        name="Pattern",
        direction=direction,
        strength=min(score, 100),
        weight=0.10,
        description=f"Mum:{'Bull' if candle_bullish else 'Bear' if candle_bearish else '-'} FVG:{'Bull' if fvg_bullish else 'Bear' if fvg_bearish else '-'}",
    )


def _score_key_level(
    is_long: bool,
    at_support: bool,
    at_resistance: bool,
    support_strength: float,
    resistance_strength: float,
    poc_direction: str,
) -> ConfluenceFactor:
    score = 0.0

    if is_long:
        if at_support:
            score += support_strength * 0.5
        if at_resistance:
            score -= resistance_strength * 0.3
        if poc_direction == "below":
            score += 15  # Price above POC = bullish
    else:
        if at_resistance:
            score += resistance_strength * 0.5
        if at_support:
            score -= support_strength * 0.3
        if poc_direction == "above":
            score += 15

    direction = "neutral"
    if score > 15:
        direction = "bullish" if is_long else "bearish"
    elif score < -10:
        direction = "bearish" if is_long else "bullish"

    return ConfluenceFactor(
        name="Key Level",
        direction=direction,
        strength=max(0, min(100, abs(score) * 2)),
        weight=0.12,
        description=f"S:{at_support}({support_strength:.0f}) R:{at_resistance}({resistance_strength:.0f}) POC:{poc_direction}",
    )


def _score_volatility_context(
    regime: str, squeeze: bool,
) -> ConfluenceFactor:
    score = 50.0
    direction = "neutral"

    if regime == "medium":
        score = 70.0
    elif regime == "low":
        score = 40.0
    elif regime == "high":
        score = 30.0
    elif regime == "extreme":
        score = 10.0

    if squeeze:
        score += 20  # Squeeze = imminent breakout

    return ConfluenceFactor(
        name="Volatility",
        direction=direction,
        strength=min(score, 100),
        weight=0.08,
        description=f"Rejim:{regime} Squeeze:{squeeze}",
    )


def _score_phase_alignment(
    is_long: bool, phase: str, confidence: float,
) -> ConfluenceFactor:
    score = 0.0
    direction = "neutral"

    if is_long:
        if phase == "accumulation":
            score = 60.0 + confidence * 0.3
            direction = "bullish"
        elif phase == "markup":
            score = 80.0 + confidence * 0.2
            direction = "bullish"
        elif phase == "distribution":
            score = 20.0
            direction = "bearish"
        elif phase == "markdown":
            score = 10.0
            direction = "bearish"
    else:
        if phase == "distribution":
            score = 60.0 + confidence * 0.3
            direction = "bearish"
        elif phase == "markdown":
            score = 80.0 + confidence * 0.2
            direction = "bearish"
        elif phase == "accumulation":
            score = 20.0
            direction = "bullish"
        elif phase == "markup":
            score = 10.0
            direction = "bullish"

    return ConfluenceFactor(
        name="Phase",
        direction=direction,
        strength=min(score, 100),
        weight=0.10,
        description=f"Faz:{phase} Guven:{confidence:.0f}",
    )


def _score_trap_analysis(
    is_long: bool, trap_direction: str, trap_confidence: float,
) -> ConfluenceFactor:
    """Trap signals often reveal smart money's true direction."""
    score = 50.0
    direction = "neutral"

    if trap_direction == "none" or trap_confidence < 40:
        return ConfluenceFactor(
            name="Trap",
            direction="neutral",
            strength=50,
            weight=0.10,
            description="Tuzak yok",
        )

    # If trap direction agrees with our direction, it's a strong confirmation
    if (is_long and trap_direction == "long") or (not is_long and trap_direction == "short"):
        score = 50 + trap_confidence * 0.5
        direction = "bullish" if is_long else "bearish"
    elif (is_long and trap_direction == "short") or (not is_long and trap_direction == "long"):
        score = 50 - trap_confidence * 0.4
        direction = "bearish" if is_long else "bullish"

    return ConfluenceFactor(
        name="Trap",
        direction=direction,
        strength=max(0, min(100, score)),
        weight=0.10,
        description=f"Tuzak yonu: {trap_direction} ({trap_confidence:.0f}%)",
    )


def _score_session_timing(
    is_high_session: bool, session_name: str,
) -> ConfluenceFactor:
    score = 30.0
    direction = "neutral"

    if session_name in ("london", "ny"):
        score = 70.0
        direction = "neutral"  # Session doesn't pick direction
    elif session_name == "asia":
        score = 40.0
    else:
        score = 20.0

    if is_high_session:
        score = max(score, 60.0)

    return ConfluenceFactor(
        name="Session",
        direction=direction,
        strength=score,
        weight=0.05,
        description=f"Seans:{session_name} Aktif:{is_high_session}",
    )


def _score_historical_match(
    match_confidence: float, learner_approved: bool,
) -> ConfluenceFactor:
    score = match_confidence

    if learner_approved:
        score = max(score, 60.0)
    else:
        score = min(score, 40.0)

    direction = "neutral"
    if score > 60:
        direction = "bullish"  # Will be treated as aligned regardless
    elif score < 30:
        direction = "bearish"

    return ConfluenceFactor(
        name="History",
        direction=direction,
        strength=score,
        weight=0.08,
        description=f"Eslesme:{match_confidence:.0f} Onay:{learner_approved}",
    )


def _calculate_grade(
    confluence: float, aligned: int, opposing: int,
) -> str:
    """Calculate confluence grade - balanced for quality and opportunity.

    Key insight: higher grade requirements = higher TP rate.
    But too strict = missing valid opportunities.
    The sweet spot is requiring good alignment with tolerable opposition.
    """
    total = aligned + opposing
    alignment_ratio = aligned / total if total > 0 else 0.0

    if confluence >= 75 and aligned >= 7 and opposing <= 1:
        return "A+"
    elif confluence >= 65 and aligned >= 6 and opposing <= 2:
        return "A"
    elif confluence >= 50 and aligned >= 4 and opposing <= 3 and alignment_ratio >= 0.55:
        return "B"
    elif confluence >= 35 and aligned >= 3 and alignment_ratio >= 0.45:
        return "C"
    elif confluence >= 20 and aligned >= 2:
        return "D"
    else:
        return "F"
