"""AI Position Manager - Intelligent position lifecycle management.

Controls:
- Dynamic trailing stop adjustments
- Partial close decisions
- Breakeven management
- Emergency exit decisions
- Position hold/close timing
- Trap-aware exits (stop hunts, fake breakouts)
- Order flow-based exit timing
- Supply/demand zone-aware trailing
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from .ai_market_analyzer import MarketAnalysis

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PositionAction:
    """AI decision about an open position."""
    action: str  # "hold", "close", "move_sl", "trail"
    new_sl: float | None  # New SL price if moving
    reason: str
    urgency: float  # 0-100, how urgent is this action


def evaluate_position(
    open_trade: dict,
    current_price: float,
    analysis: MarketAnalysis,
    elapsed_minutes: float,
    max_duration_minutes: int,
    use_trailing: bool,
    trailing_activation: float,
) -> PositionAction:
    """Evaluate an open position and decide what to do with it."""
    trade_type = open_trade.get("type", "long")
    open_price = open_trade.get("open_price", current_price)
    tp_price = open_trade.get("tp", current_price)
    sl_price = open_trade.get("sl", current_price)
    is_long = trade_type == "long"

    # Calculate progress
    tp_distance = abs(tp_price - open_price)
    sl_distance = abs(open_price - sl_price)
    if tp_distance <= 0:
        tp_distance = 0.001

    if is_long:
        current_profit_distance = current_price - open_price
    else:
        current_profit_distance = open_price - current_price

    progress = current_profit_distance / tp_distance  # 0 = entry, 1 = TP, negative = losing

    # Emergency exit: market regime changed dramatically
    if _should_emergency_exit(analysis, trade_type, progress):
        return PositionAction(
            action="close",
            new_sl=None,
            reason=f"Acil cikis: Piyasa rejimi degisti ({analysis.phase.phase})",
            urgency=90.0,
        )

    # === NEW: Trap-based emergency exit ===
    trap_exit = _check_trap_exit(analysis, trade_type, progress, current_price)
    if trap_exit is not None:
        return trap_exit

    # === NEW: Order flow reversal exit ===
    flow_exit = _check_flow_reversal_exit(analysis, trade_type, progress)
    if flow_exit is not None:
        return flow_exit

    # Time-based exit - close only if trade is losing or barely moving.
    time_ratio = elapsed_minutes / max_duration_minutes if max_duration_minutes > 0 else 1.0
    if time_ratio >= 1.5 and progress < 0.1:
        return PositionAction(
            action="close",
            new_sl=None,
            reason=f"Sure asimi ({elapsed_minutes:.0f}dk), yetersiz ilerleme ({progress*100:.0f}%)",
            urgency=85.0,
        )
    elif time_ratio >= 1.0 and progress < -0.1:
        return PositionAction(
            action="close",
            new_sl=None,
            reason=f"Sure doldu ({elapsed_minutes:.0f}dk), zararda ({progress*100:.0f}%)",
            urgency=80.0,
        )

    # === NEW: Supply/demand zone-aware trailing ===
    zone_trail = _check_zone_based_trailing(
        analysis, is_long, current_price, open_price, tp_price, sl_price, progress
    )
    if zone_trail is not None:
        return zone_trail

    # Trailing stop logic
    if use_trailing and progress >= trailing_activation:
        new_sl = _calculate_trailing_sl(
            is_long, open_price, current_price, tp_price, sl_price,
            progress, analysis
        )
        if new_sl is not None:
            return PositionAction(
                action="trail",
                new_sl=new_sl,
                reason=f"Trailing stop: ilerleme {progress*100:.0f}%, yeni SL: {new_sl:.5f}",
                urgency=60.0,
            )

    # Breakeven management
    if progress >= 0.4 and not _is_sl_at_breakeven(is_long, open_price, sl_price):
        buffer = tp_distance * 0.05
        new_sl = open_price + buffer if is_long else open_price - buffer
        return PositionAction(
            action="move_sl",
            new_sl=new_sl,
            reason=f"Breakeven: ilerleme {progress*100:.0f}%",
            urgency=50.0,
        )

    # Momentum reversal warning
    if progress > 0 and _momentum_reversing(analysis, trade_type):
        if progress >= 0.6:
            lock_level = open_price + current_profit_distance * 0.7
            new_sl = lock_level if is_long else open_price - abs(current_profit_distance) * 0.7
            return PositionAction(
                action="trail",
                new_sl=new_sl,
                reason=f"Momentum donuyor, kar kilitleniyor ({progress*100:.0f}%)",
                urgency=65.0,
            )

    # === NEW: Volume climax exit ===
    if progress > 0.3 and analysis.order_flow:
        flow = analysis.order_flow
        if is_long and flow.volume_climax == "buying_climax" and flow.climax_confidence > 60:
            lock_pct = 0.6 + progress * 0.2
            lock_sl = open_price + current_profit_distance * lock_pct
            if lock_sl > sl_price:
                return PositionAction(
                    action="trail",
                    new_sl=round(lock_sl, 5),
                    reason=f"Alim klimaksi: kar kilitleniyor ({progress*100:.0f}%)",
                    urgency=70.0,
                )
        elif not is_long and flow.volume_climax == "selling_climax" and flow.climax_confidence > 60:
            lock_pct = 0.6 + progress * 0.2
            lock_sl = open_price - abs(current_profit_distance) * lock_pct
            if lock_sl < sl_price:
                return PositionAction(
                    action="trail",
                    new_sl=round(lock_sl, 5),
                    reason=f"Satis klimaksi: kar kilitleniyor ({progress*100:.0f}%)",
                    urgency=70.0,
                )

    # Default: hold
    return PositionAction(
        action="hold",
        new_sl=None,
        reason=f"Pozisyon tutuluyor: ilerleme {progress*100:.0f}%, sure {elapsed_minutes:.0f}dk",
        urgency=0.0,
    )


def _check_trap_exit(
    analysis: MarketAnalysis, trade_type: str, progress: float, current_price: float
) -> PositionAction | None:
    """Check if detected traps require position exit or adjustment."""
    if not analysis.trap_analysis or not analysis.trap_analysis.has_traps:
        return None

    is_long = trade_type == "long"

    for trap in analysis.trap_analysis.traps_detected:
        if trap.confidence < 60:
            continue

        # Stop hunt against our position while in loss = immediate exit
        if trap.trap_type == "stop_hunt":
            if is_long and trap.direction == "bearish" and progress < -0.2:
                return PositionAction(
                    action="close",
                    new_sl=None,
                    reason=f"Stop hunt asagi tespit edildi, zararda - acil cikis",
                    urgency=85.0,
                )
            elif not is_long and trap.direction == "bullish" and progress < -0.2:
                return PositionAction(
                    action="close",
                    new_sl=None,
                    reason=f"Stop hunt yukari tespit edildi, zararda - acil cikis",
                    urgency=85.0,
                )

        # Whipsaw in any direction = tighten protection
        if trap.trap_type == "whipsaw" and progress > 0.3:
            return PositionAction(
                action="trail",
                new_sl=None,  # Will be calculated by caller
                reason=f"Whipsaw tespit edildi, kar korumasi",
                urgency=75.0,
            )

    return None


def _check_flow_reversal_exit(
    analysis: MarketAnalysis, trade_type: str, progress: float
) -> PositionAction | None:
    """Check if order flow reversal suggests exiting."""
    if not analysis.order_flow:
        return None

    flow = analysis.order_flow
    is_long = trade_type == "long"

    # Strong flow reversal against our position while in profit
    if progress > 0.3:
        if is_long and flow.flow_score < -40 and flow.institutional_bias == "bearish":
            if flow.institutional_confidence > 60:
                return PositionAction(
                    action="close",
                    new_sl=None,
                    reason=f"Kurumsallar satiyor (flow: {flow.flow_score:.0f}) - kar al",
                    urgency=75.0,
                )
        elif not is_long and flow.flow_score > 40 and flow.institutional_bias == "bullish":
            if flow.institutional_confidence > 60:
                return PositionAction(
                    action="close",
                    new_sl=None,
                    reason=f"Kurumsallar aliyor (flow: {flow.flow_score:.0f}) - kar al",
                    urgency=75.0,
                )

    # Delta divergence against us while in a loss
    if progress < -0.1:
        if is_long and flow.delta_trend == "bearish_divergence":
            return PositionAction(
                action="close",
                new_sl=None,
                reason="Ayilik delta ayrilmasi + zararda - kaybi kes",
                urgency=70.0,
            )
        elif not is_long and flow.delta_trend == "bullish_divergence":
            return PositionAction(
                action="close",
                new_sl=None,
                reason="Bogalik delta ayrilmasi + zararda - kaybi kes",
                urgency=70.0,
            )

    return None


def _check_zone_based_trailing(
    analysis: MarketAnalysis,
    is_long: bool,
    current_price: float,
    open_price: float,
    tp_price: float,
    sl_price: float,
    progress: float,
) -> PositionAction | None:
    """Tighten trailing when approaching supply/demand zones."""
    if not analysis.pattern_analysis or progress < 0.3:
        return None

    pat = analysis.pattern_analysis

    # Long position approaching supply zone
    if is_long and pat.nearest_supply:
        supply_dist = pat.nearest_supply.low - current_price
        tp_dist = tp_price - current_price
        if tp_dist > 0 and supply_dist > 0 and supply_dist < tp_dist * 0.3:
            # Supply zone is very close - lock profits
            if pat.nearest_supply.strength > 50:
                profit = current_price - open_price
                lock_sl = open_price + profit * 0.75
                if lock_sl > sl_price:
                    return PositionAction(
                        action="trail",
                        new_sl=round(lock_sl, 5),
                        reason=f"Supply zone yakin ({pat.nearest_supply.low:.2f}), kar kilitleniyor",
                        urgency=65.0,
                    )

    # Short position approaching demand zone
    if not is_long and pat.nearest_demand:
        demand_dist = current_price - pat.nearest_demand.high
        tp_dist = current_price - tp_price
        if tp_dist > 0 and demand_dist > 0 and demand_dist < tp_dist * 0.3:
            if pat.nearest_demand.strength > 50:
                profit = open_price - current_price
                lock_sl = open_price - profit * 0.75
                if lock_sl < sl_price:
                    return PositionAction(
                        action="trail",
                        new_sl=round(lock_sl, 5),
                        reason=f"Demand zone yakin ({pat.nearest_demand.high:.2f}), kar kilitleniyor",
                        urgency=65.0,
                    )

    return None


def _should_emergency_exit(analysis: MarketAnalysis, trade_type: str, progress: float) -> bool:
    """Check if we need an emergency exit."""
    if analysis.volatility.volatility_regime == "extreme" and progress < -0.3:
        return True

    is_long = trade_type == "long"
    if is_long:
        if (analysis.trend.micro_trend == "down"
                and analysis.trend.short_trend == "down"
                and analysis.momentum.momentum_score < -50):
            return True
    else:
        if (analysis.trend.micro_trend == "up"
                and analysis.trend.short_trend == "up"
                and analysis.momentum.momentum_score > 50):
            return True

    if analysis.liquidity.spread_quality == "extreme" and progress < 0:
        return True

    # NEW: Market structure break against position
    if analysis.pattern_analysis:
        structure = analysis.pattern_analysis.current_structure
        if is_long and structure == "bearish" and progress < -0.15:
            # Structure turned bearish while we're long and losing
            for sb in analysis.pattern_analysis.structure_breaks:
                if sb.break_type == "choch_bearish" and sb.candles_ago <= 3 and sb.confidence > 70:
                    return True
        elif not is_long and structure == "bullish" and progress < -0.15:
            for sb in analysis.pattern_analysis.structure_breaks:
                if sb.break_type == "choch_bullish" and sb.candles_ago <= 3 and sb.confidence > 70:
                    return True

    return False


def _calculate_trailing_sl(
    is_long: bool,
    open_price: float,
    current_price: float,
    tp_price: float,
    sl_price: float,
    progress: float,
    analysis: MarketAnalysis,
) -> float | None:
    """Calculate new trailing stop level."""
    tp_distance = abs(tp_price - open_price)
    if tp_distance <= 0:
        return None

    # Trail percentage based on progress and trend strength
    if analysis.trend.trend_strength > 70 and analysis.trend.trend_consistency > 65:
        trail_pct = 0.3 + progress * 0.2
    else:
        trail_pct = 0.4 + progress * 0.3

    # Institutional support = trail more loosely
    if analysis.order_flow:
        if is_long and analysis.order_flow.institutional_bias == "bullish":
            trail_pct = max(trail_pct - 0.1, 0.2)
        elif not is_long and analysis.order_flow.institutional_bias == "bearish":
            trail_pct = max(trail_pct - 0.1, 0.2)

    profit_distance = abs(current_price - open_price)
    lock_distance = profit_distance * trail_pct

    if is_long:
        new_sl = current_price - (profit_distance - lock_distance)
        if new_sl <= sl_price:
            return None
    else:
        new_sl = current_price + (profit_distance - lock_distance)
        if new_sl >= sl_price:
            return None

    return round(new_sl, 5)


def _is_sl_at_breakeven(is_long: bool, open_price: float, sl_price: float) -> bool:
    """Check if SL is already at or beyond breakeven."""
    if is_long:
        return sl_price >= open_price
    else:
        return sl_price <= open_price


def _momentum_reversing(analysis: MarketAnalysis, trade_type: str) -> bool:
    """Check if momentum is reversing against our position."""
    is_long = trade_type == "long"
    if is_long:
        return (analysis.momentum.acceleration < -0.1
                and analysis.momentum.momentum_score < 0)
    else:
        return (analysis.momentum.acceleration > 0.1
                and analysis.momentum.momentum_score > 0)
