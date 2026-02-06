"""AI Risk Manager - Intelligent risk management controlled by AI.

Dynamically adjusts:
- Lot sizes based on confidence and market conditions
- TP/SL levels based on learned patterns
- Risk per trade based on account performance
- Position limits based on market regime
- Cooldown periods based on win/loss streaks
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from .ai_memory import AIMemory
from .ai_market_analyzer import MarketAnalysis

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AIRiskDecision:
    """Complete risk decision from AI."""
    lot_multiplier: float  # Multiplier on base lot size (0.3 - 2.0)
    tp_multiplier: float  # Multiplier on ATR for TP distance (0.5 - 2.0)
    sl_multiplier: float  # Multiplier on ATR for SL distance (0.5 - 1.5)
    rr_ratio: float  # Required risk/reward ratio (1.5 - 5.0)
    max_duration_minutes: int  # Max position hold time
    use_trailing_stop: bool  # Whether to use trailing stop
    trailing_stop_activation: float  # % of TP to activate trailing (0.3-0.7)
    risk_level: str  # "aggressive", "normal", "cautious", "defensive"
    reason: str


def calculate_ai_risk(
    analysis: MarketAnalysis,
    memory: AIMemory,
    base_lot: float,
    ai_confidence: float,
    streak_type: str,
    streak_count: int,
) -> AIRiskDecision:
    """Calculate comprehensive risk parameters using AI logic."""

    # Base risk level from market conditions
    risk_level = _determine_risk_level(analysis, memory, streak_type, streak_count)

    # Lot multiplier
    lot_mult = _calculate_lot_multiplier(
        risk_level, ai_confidence, analysis, memory
    )

    # TP/SL multipliers
    tp_mult, sl_mult = _calculate_tp_sl_multipliers(
        risk_level, analysis, memory
    )

    # RR ratio
    rr_ratio = _calculate_rr_ratio(risk_level, analysis, memory)

    # Duration
    max_duration = _calculate_max_duration(risk_level, analysis)

    # Trailing stop
    use_trailing, trailing_activation = _calculate_trailing_stop(
        risk_level, analysis
    )

    reasons = []
    reasons.append(f"Risk: {risk_level}")
    reasons.append(f"Vol: {analysis.volatility.volatility_regime}")
    reasons.append(f"Phase: {analysis.phase.phase}")
    if streak_count > 0:
        reasons.append(f"Streak: {streak_count}x {streak_type}")
    reasons.append(f"AI conf: {ai_confidence:.0f}")

    return AIRiskDecision(
        lot_multiplier=round(lot_mult, 2),
        tp_multiplier=round(tp_mult, 2),
        sl_multiplier=round(sl_mult, 2),
        rr_ratio=round(rr_ratio, 1),
        max_duration_minutes=max_duration,
        use_trailing_stop=use_trailing,
        trailing_stop_activation=round(trailing_activation, 2),
        risk_level=risk_level,
        reason=" | ".join(reasons),
    )


def _determine_risk_level(
    analysis: MarketAnalysis,
    memory: AIMemory,
    streak_type: str,
    streak_count: int,
) -> str:
    """Determine overall risk level based on all factors."""
    score = 50  # Start neutral

    # Market conditions
    if analysis.volatility.volatility_regime == "extreme":
        score -= 20
    elif analysis.volatility.volatility_regime == "high":
        score -= 10
    elif analysis.volatility.volatility_regime == "low":
        score += 5  # Low volatility = safer conditions, boost risk score

    if analysis.liquidity.spread_quality == "extreme":
        score -= 20
    elif analysis.liquidity.spread_quality == "wide":
        score -= 10

    if analysis.trade_quality >= 70:
        score += 15
    elif analysis.trade_quality >= 50:
        score += 5
    elif analysis.trade_quality < 30:
        score -= 15

    # Streak impact (capped to prevent permanent defensive lockout)
    if streak_type == "sl":
        score -= min(streak_count * 5, 20)  # Max -20 from streaks
    elif streak_type == "tp":
        score += min(streak_count * 5, 15)

    # Recent performance
    recent_wr = memory.get_recent_win_rate(20)
    if recent_wr >= 0.65:
        score += 10
    elif recent_wr < 0.35:
        score -= 15

    # Phase impact
    if analysis.phase.phase in ("accumulation", "distribution"):
        score -= 5  # Uncertain phases
    elif analysis.phase.phase in ("markup", "markdown"):
        if analysis.phase.confidence > 70:
            score += 10

    if score >= 65:
        return "aggressive"
    elif score >= 45:
        return "normal"
    elif score >= 25:
        return "cautious"
    else:
        return "defensive"


def _calculate_lot_multiplier(
    risk_level: str,
    ai_confidence: float,
    analysis: MarketAnalysis,
    memory: AIMemory,
) -> float:
    """Calculate lot size multiplier."""
    base_multipliers = {
        "aggressive": 1.5,
        "normal": 1.0,
        "cautious": 0.7,
        "defensive": 0.4,
    }
    mult = base_multipliers.get(risk_level, 1.0)

    # Confidence adjustment
    if ai_confidence >= 80:
        mult *= 1.2
    elif ai_confidence >= 60:
        mult *= 1.0
    elif ai_confidence >= 40:
        mult *= 0.8
    else:
        mult *= 0.5

    # Volatility adjustment
    if analysis.volatility.volatility_regime == "extreme":
        mult *= 0.5
    elif analysis.volatility.volatility_regime == "high":
        mult *= 0.7

    # Check regime-specific optimization
    regime_stats = memory.get_regime_stats(analysis.phase.phase)
    if regime_stats and regime_stats.get("total_trades", 0) >= 10:
        learned_mult = regime_stats.get("best_lot_multiplier", 1.0)
        mult = mult * 0.7 + learned_mult * 0.3  # Blend with learned

    return max(0.3, min(2.0, mult))


def _calculate_tp_sl_multipliers(
    risk_level: str,
    analysis: MarketAnalysis,
    memory: AIMemory,
) -> tuple[float, float]:
    """Calculate TP and SL distance multipliers on ATR."""
    # Base TP multiplier based on market phase
    if analysis.phase.phase == "markup" and analysis.trend.ema_alignment == "bullish":
        tp_mult = 1.5  # Let winners run in strong trends
    elif analysis.phase.phase == "markdown" and analysis.trend.ema_alignment == "bearish":
        tp_mult = 1.5
    elif analysis.volatility.squeeze_detected:
        tp_mult = 1.8  # Expect big move after squeeze
    elif analysis.phase.phase in ("accumulation", "distribution"):
        tp_mult = 0.8  # Tighter TP in ranges
    else:
        tp_mult = 1.0

    # SL multiplier
    if analysis.volatility.volatility_regime == "high":
        sl_mult = 1.2  # Wider SL in high vol
    elif analysis.volatility.volatility_regime == "extreme":
        sl_mult = 1.5
    elif analysis.volatility.volatility_regime == "low":
        sl_mult = 0.8  # Tighter SL in low vol
    else:
        sl_mult = 1.0

    # Risk level adjustment
    if risk_level == "aggressive":
        tp_mult *= 1.2
        sl_mult *= 0.9  # Tighter SL, wider TP
    elif risk_level == "defensive":
        tp_mult *= 0.8
        sl_mult *= 1.1  # Wider SL, tighter TP

    # Learned adjustment
    regime_stats = memory.get_regime_stats(analysis.phase.phase)
    if regime_stats and regime_stats.get("total_trades", 0) >= 10:
        learned_tp = regime_stats.get("best_tp_multiplier", 1.0)
        tp_mult = tp_mult * 0.6 + learned_tp * 0.4

    return max(0.5, min(2.5, tp_mult)), max(0.5, min(1.8, sl_mult))


def _calculate_rr_ratio(
    risk_level: str,
    analysis: MarketAnalysis,
    memory: AIMemory,
) -> float:
    """Calculate required risk/reward ratio."""
    base_rr = {
        "aggressive": 1.5,
        "normal": 2.0,
        "cautious": 2.5,
        "defensive": 3.0,
    }
    rr = base_rr.get(risk_level, 2.0)

    # In strong trends, accept lower RR because higher probability
    if analysis.trend.trend_strength > 70 and analysis.trend.trend_consistency > 65:
        rr = max(1.5, rr - 0.3)

    # In ranges, require higher RR
    if analysis.phase.phase in ("accumulation", "distribution"):
        rr = min(4.0, rr + 0.5)

    return max(1.5, min(5.0, rr))


def _calculate_max_duration(risk_level: str, analysis: MarketAnalysis) -> int:
    """Calculate max position duration in minutes."""
    base_duration = {
        "aggressive": 45,
        "normal": 30,
        "cautious": 20,
        "defensive": 15,
    }
    duration = base_duration.get(risk_level, 30)

    # In trends, allow longer holds
    if analysis.trend.trend_strength > 60:
        duration = int(duration * 1.5)

    # In high vol, shorter holds
    if analysis.volatility.volatility_regime in ("high", "extreme"):
        duration = int(duration * 0.7)

    return max(10, min(120, duration))


def _calculate_trailing_stop(
    risk_level: str,
    analysis: MarketAnalysis,
) -> tuple[bool, float]:
    """Determine trailing stop parameters."""
    # Use trailing in trends
    use_trailing = (
        analysis.trend.trend_strength > 50
        and analysis.phase.phase in ("markup", "markdown")
        and risk_level in ("aggressive", "normal")
    )

    # Activation level
    if analysis.trend.trend_strength > 70:
        activation = 0.3  # Activate early in strong trends
    elif analysis.trend.trend_strength > 50:
        activation = 0.5
    else:
        activation = 0.6

    return use_trailing, activation
