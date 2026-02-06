"""AI Position Manager - Intelligent position lifecycle management.

Controls:
- Dynamic trailing stop adjustments
- Partial close decisions
- Breakeven management
- Emergency exit decisions
- Position hold/close timing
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

    # Time-based exit - close only if trade is losing or barely moving.
    # If the trade is in profit (progress > 0), give it more time to reach TP.
    time_ratio = elapsed_minutes / max_duration_minutes if max_duration_minutes > 0 else 1.0
    if time_ratio >= 1.5 and progress < 0.1:
        # Way overtime and barely any profit -> close
        return PositionAction(
            action="close",
            new_sl=None,
            reason=f"Sure asimi ({elapsed_minutes:.0f}dk), yetersiz ilerleme ({progress*100:.0f}%)",
            urgency=85.0,
        )
    elif time_ratio >= 1.0 and progress < -0.1:
        # Time expired and in a loss -> close to prevent further damage
        return PositionAction(
            action="close",
            new_sl=None,
            reason=f"Sure doldu ({elapsed_minutes:.0f}dk), zararda ({progress*100:.0f}%)",
            urgency=80.0,
        )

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
        # Move SL to breakeven + small buffer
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
            # Lock profit with tight trailing
            lock_level = open_price + current_profit_distance * 0.7
            new_sl = lock_level if is_long else open_price - abs(current_profit_distance) * 0.7
            return PositionAction(
                action="trail",
                new_sl=new_sl,
                reason=f"Momentum donuyor, kar kilitleniyor ({progress*100:.0f}%)",
                urgency=65.0,
            )

    # Default: hold
    return PositionAction(
        action="hold",
        new_sl=None,
        reason=f"Pozisyon tutuluyor: ilerleme {progress*100:.0f}%, sure {elapsed_minutes:.0f}dk",
        urgency=0.0,
    )


def _should_emergency_exit(analysis: MarketAnalysis, trade_type: str, progress: float) -> bool:
    """Check if we need an emergency exit."""
    # Exit if extreme volatility spike while in loss
    if analysis.volatility.volatility_regime == "extreme" and progress < -0.3:
        return True

    # Exit if strong trend reversal detected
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

    # Exit if spread became extreme
    if analysis.liquidity.spread_quality == "extreme" and progress < 0:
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
        # Strong trend: trail loosely to let it run
        trail_pct = 0.3 + progress * 0.2  # Lock 30-50% of profit
    else:
        # Normal: trail tighter
        trail_pct = 0.4 + progress * 0.3  # Lock 40-70% of profit

    profit_distance = abs(current_price - open_price)
    lock_distance = profit_distance * trail_pct

    if is_long:
        new_sl = current_price - (profit_distance - lock_distance)
        # Only move SL up, never down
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
