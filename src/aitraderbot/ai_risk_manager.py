"""AI Risk Manager - Intelligent risk management controlled by AI.

Dynamically adjusts:
- Lot sizes based on confidence and market conditions
- TP/SL levels based on learned patterns
- Risk per trade based on account performance
- Position limits based on market regime
- Cooldown periods based on win/loss streaks
- Kelly Criterion for optimal position sizing
- Trap-aware risk adjustment
- Order flow-informed risk parameters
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


def _calculate_kelly_fraction(memory: AIMemory, min_trades: int = 20) -> float:
    """Calculate Kelly Criterion fraction for optimal position sizing.

    Kelly formula: f* = (bp - q) / b
    where:
        f* = fraction of capital to bet
        b  = odds (average win / average loss)
        p  = probability of winning
        q  = probability of losing (1 - p)

    We use a half-Kelly approach for safety (f*/2), which provides
    ~75% of optimal growth with much lower variance.
    """
    perf = memory.get_performance_summary()
    total = perf.get("total_trades", 0)
    if total < min_trades:
        return 1.0  # Not enough data, return neutral

    tp_count = perf.get("total_tp", 0)
    sl_count = perf.get("total_sl", 0)
    total_decided = tp_count + sl_count
    if total_decided == 0:
        return 1.0

    win_rate = tp_count / total_decided
    loss_rate = 1 - win_rate

    # Calculate average win/loss ratio from recent trades
    recent = memory.get_recent_trades(50)
    wins = [t.get("profit_pips", 0) for t in recent if t.get("result") == "tp" and t.get("profit_pips", 0) > 0]
    losses = [abs(t.get("profit_pips", 0)) for t in recent if t.get("result") == "sl" and t.get("profit_pips", 0) < 0]

    avg_win = sum(wins) / len(wins) if wins else 1.0
    avg_loss = sum(losses) / len(losses) if losses else 1.0
    if avg_loss == 0:
        avg_loss = 1.0

    odds = avg_win / avg_loss  # b = win/loss ratio

    # Kelly formula
    kelly = (odds * win_rate - loss_rate) / odds

    # Half-Kelly for safety
    half_kelly = kelly / 2

    # Clamp to reasonable range
    # Negative Kelly = don't bet (edge is against us)
    if half_kelly <= 0:
        return 0.5  # Minimum sizing

    # Convert Kelly fraction to lot multiplier (0.5 - 2.0 range)
    return max(0.5, min(2.0, 0.5 + half_kelly * 3.0))


def _calculate_lot_multiplier(
    risk_level: str,
    ai_confidence: float,
    analysis: MarketAnalysis,
    memory: AIMemory,
) -> float:
    """Calculate lot size multiplier using Kelly Criterion + multi-factor adjustment."""
    # Start with Kelly-based sizing
    kelly_mult = _calculate_kelly_fraction(memory)

    base_multipliers = {
        "aggressive": 1.5,
        "normal": 1.0,
        "cautious": 0.8,
        "defensive": 0.6,  # Was 0.4 - combined with confidence penalty created micro-trades
    }
    risk_mult = base_multipliers.get(risk_level, 1.0)

    # Blend Kelly with risk level (Kelly has 40% weight when enough data)
    perf = memory.get_performance_summary()
    has_enough_data = perf.get("total_trades", 0) >= 20
    if has_enough_data:
        mult = kelly_mult * 0.4 + risk_mult * 0.6
    else:
        mult = risk_mult

    # Confidence adjustment (softened to avoid micro-positions)
    if ai_confidence >= 80:
        mult *= 1.3
    elif ai_confidence >= 60:
        mult *= 1.1
    elif ai_confidence >= 40:
        mult *= 0.9
    else:
        mult *= 0.7  # Was 0.5 - too aggressive, created $5 trades

    # Volatility adjustment
    if analysis.volatility.volatility_regime == "extreme":
        mult *= 0.5
    elif analysis.volatility.volatility_regime == "high":
        mult *= 0.7

    # Trap risk adjustment (NEW)
    if analysis.trap_analysis:
        if analysis.trap_analysis.trap_risk_score > 60:
            mult *= 0.6  # High trap risk = reduce size significantly
        elif analysis.trap_analysis.trap_risk_score > 30:
            mult *= 0.85

    # Order flow confirmation bonus (NEW)
    if analysis.order_flow and analysis.order_flow.institutional_confidence > 70:
        mult *= 1.1  # Institutional backing = slightly larger position

    # Check regime-specific optimization
    regime_stats = memory.get_regime_stats(analysis.phase.phase)
    if regime_stats and regime_stats.get("total_trades", 0) >= 10:
        learned_mult = regime_stats.get("best_lot_multiplier", 1.0)
        mult = mult * 0.7 + learned_mult * 0.3

    return max(0.5, min(2.0, mult))


def _calculate_tp_sl_multipliers(
    risk_level: str,
    analysis: MarketAnalysis,
    memory: AIMemory,
) -> tuple[float, float]:
    """Calculate TP and SL distance multipliers on ATR."""
    # Base TP multiplier based on market phase and trend strength
    # KEY INSIGHT: TP should be ACHIEVABLE, not aspirational
    # Tighter TP = higher hit rate = compounding profits
    # Trailing stop handles extended moves beyond TP
    trend_str = analysis.trend.trend_strength
    trend_cons = analysis.trend.trend_consistency

    if analysis.volatility.squeeze_detected:
        tp_mult = 2.0  # Big move expected after squeeze - wider TP justified
    elif analysis.phase.phase == "markup" and analysis.trend.ema_alignment == "bullish":
        if trend_str > 75 and trend_cons > 70:
            tp_mult = 1.8  # Very strong trend = can afford wider TP
        else:
            tp_mult = 1.4  # Moderate trend = achievable TP
    elif analysis.phase.phase == "markdown" and analysis.trend.ema_alignment == "bearish":
        if trend_str > 75 and trend_cons > 70:
            tp_mult = 1.8
        else:
            tp_mult = 1.4
    elif analysis.phase.phase in ("accumulation", "distribution"):
        tp_mult = 1.0  # Range-bound = tight TP, quick in-out
    else:
        tp_mult = 1.2  # Default = moderately achievable TP

    # SL multiplier
    if analysis.volatility.volatility_regime == "high":
        sl_mult = 1.2  # Wider SL in high vol
    elif analysis.volatility.volatility_regime == "extreme":
        sl_mult = 1.5
    elif analysis.volatility.volatility_regime == "low":
        sl_mult = 0.8  # Tighter SL in low vol
    else:
        sl_mult = 1.0

    # Risk level adjustment - balanced TP sizing
    # Aggressive doesn't mean wider TP - it means more confidence in setup
    if risk_level == "aggressive":
        tp_mult *= 1.15  # Slightly wider - trailing handles the rest
        sl_mult *= 0.9
    elif risk_level == "normal":
        tp_mult *= 1.0  # Keep as-is in normal mode
    elif risk_level == "cautious":
        tp_mult *= 0.9  # Tighter for faster hits
        sl_mult *= 1.05
    elif risk_level == "defensive":
        tp_mult *= 0.8  # Conservative - quick profit taking
        sl_mult *= 1.1

    # Supply/demand zone awareness (NEW)
    if analysis.pattern_analysis:
        pat = analysis.pattern_analysis
        # If nearest supply zone is close, cap TP below it
        if pat.nearest_supply and pat.nearest_supply.strength > 60:
            tp_mult = min(tp_mult, 1.2)  # Don't target through strong supply
        if pat.nearest_demand and pat.nearest_demand.strength > 60:
            tp_mult = min(tp_mult, 1.2)

    # Trap-aware SL (NEW): if stop hunts detected, widen SL slightly
    if analysis.trap_analysis:
        stop_hunts = [t for t in analysis.trap_analysis.traps_detected if t.trap_type == "stop_hunt"]
        if stop_hunts:
            sl_mult *= 1.15  # Widen SL to survive stop hunts

    # Order flow conviction (NEW): if strong institutional flow, extend TP
    if analysis.order_flow and analysis.order_flow.institutional_confidence > 70:
        tp_mult *= 1.15  # Let it run with institutional support

    # Learned adjustment
    regime_stats = memory.get_regime_stats(analysis.phase.phase)
    if regime_stats and regime_stats.get("total_trades", 0) >= 10:
        learned_tp = regime_stats.get("best_tp_multiplier", 1.0)
        tp_mult = tp_mult * 0.6 + learned_tp * 0.4

    return max(0.8, min(3.0, tp_mult)), max(0.5, min(1.8, sl_mult))


def _calculate_rr_ratio(
    risk_level: str,
    analysis: MarketAnalysis,
    memory: AIMemory,
) -> float:
    """Calculate required risk/reward ratio."""
    base_rr = {
        "aggressive": 1.5,
        "normal": 1.8,
        "cautious": 2.2,
        "defensive": 2.5,
    }
    rr = base_rr.get(risk_level, 1.8)

    # In strong trends, accept lower RR because higher probability
    if analysis.trend.trend_strength > 70 and analysis.trend.trend_consistency > 65:
        rr = max(1.3, rr - 0.3)
    elif analysis.trend.trend_strength > 50:
        rr = max(1.5, rr - 0.2)

    # In ranges, require higher RR
    if analysis.phase.phase in ("accumulation", "distribution"):
        rr = min(3.5, rr + 0.3)

    return max(1.3, min(5.0, rr))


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
    # Always use trailing stop for profit protection
    use_trailing = (
        analysis.trend.trend_strength > 30
        or analysis.phase.phase in ("markup", "markdown")
        or risk_level in ("aggressive", "normal")
    )

    # Activation level - activate as early as possible for maximum profit protection
    if analysis.trend.trend_strength > 70:
        activation = 0.15  # Very early activation in strong trends
    elif analysis.trend.trend_strength > 50:
        activation = 0.20  # Early activation
    elif analysis.trend.trend_strength > 30:
        activation = 0.30
    else:
        activation = 0.35  # Even in weak trends, activate reasonably early

    return use_trailing, activation
