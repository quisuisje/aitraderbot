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
    exit_intelligence: dict | None = None,
) -> PositionAction:
    """Evaluate an open position and decide what to do with it.

    Args:
        exit_intelligence: Historical pattern data from AI memory/smart learner.
            Contains recommended_trail_activation, aggressive_protection,
            recommended_profit_lock_pct, tp_miss_rate, etc.
    """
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

    # Read peak profit from trade (tracked by main loop)
    peak_progress = open_trade.get("peak_progress", max(progress, 0.0))

    # Apply historical exit intelligence to override defaults
    ei = exit_intelligence or {}
    if ei.get("has_data"):
        # Use pattern-learned trailing activation instead of static value
        trailing_activation = min(trailing_activation, ei.get("recommended_trail_activation", trailing_activation))
        aggressive_mode = ei.get("aggressive_protection", False)
        profit_lock_pct = ei.get("recommended_profit_lock_pct", 0.5)
        tp_miss_rate = ei.get("tp_miss_rate", 0.0)
    else:
        # When no historical data: use moderate protection (not aggressive)
        # Aggressive defaults caused premature exits, missing valid TP hits.
        # Let trades run toward TP and collect data for smarter future exits.
        aggressive_mode = False
        profit_lock_pct = 0.50
        tp_miss_rate = 0.0      # No assumed miss rate - let data drive this
        trailing_activation = min(trailing_activation, 0.35)  # Moderate trail activation

    # ====================================================================
    # PRIORITY 1: Emergency exits (highest urgency)
    # ====================================================================

    # Emergency exit: market regime changed dramatically
    if _should_emergency_exit(analysis, trade_type, progress):
        return PositionAction(
            action="close",
            new_sl=None,
            reason=f"Acil cikis: Piyasa rejimi degisti ({analysis.phase.phase})",
            urgency=90.0,
        )

    # Trap-based emergency exit
    trap_exit = _check_trap_exit(analysis, trade_type, progress, current_price)
    if trap_exit is not None:
        return trap_exit

    # Order flow reversal exit
    flow_exit = _check_flow_reversal_exit(analysis, trade_type, progress)
    if flow_exit is not None:
        return flow_exit

    # ====================================================================
    # PRIORITY 2: Profit decay detection (NEW - critical fix)
    # If trade reached a high profit and is now falling back, lock profits
    # ====================================================================
    profit_decay = _check_profit_decay(
        is_long, open_price, current_price, tp_price, sl_price,
        progress, peak_progress, profit_lock_pct, aggressive_mode,
    )
    if profit_decay is not None:
        return profit_decay

    # ====================================================================
    # PRIORITY 3: Time-based exits
    # ====================================================================
    time_ratio = elapsed_minutes / max_duration_minutes if max_duration_minutes > 0 else 1.0

    # Time expired + profitable = close with profit (don't risk SL)
    if time_ratio >= 1.0 and progress > 0.15:
        return PositionAction(
            action="close",
            new_sl=None,
            reason=f"Sure doldu ({elapsed_minutes:.0f}dk), karda kapat ({progress*100:.0f}%)",
            urgency=75.0,
        )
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

    # ====================================================================
    # PRIORITY 4: Smart early exit based on historical patterns
    # Only close early if we have STRONG evidence of TP misses (data-driven)
    # Thresholds raised: let trades run closer to TP before closing
    # ====================================================================
    if aggressive_mode and tp_miss_rate > 0.20 and progress >= 0.65:
        # High miss rate (>20%) + aggressive mode + 65% progress -> close
        return PositionAction(
            action="close",
            new_sl=None,
            reason=(
                f"Akilli erken cikis: Bu patternde TP kacirma orani %{tp_miss_rate*100:.0f}, "
                f"ilerleme {progress*100:.0f}% - karda kapat"
            ),
            urgency=78.0,
        )
    elif tp_miss_rate > 0.25 and progress >= 0.70:
        # Very high miss rate (>25%) + 70% progress -> close regardless of mode
        return PositionAction(
            action="close",
            new_sl=None,
            reason=(
                f"Erken kar al: TP kacirma orani %{tp_miss_rate*100:.0f}, "
                f"ilerleme {progress*100:.0f}% - gecmis veriden ogrenildi"
            ),
            urgency=76.0,
        )
    elif aggressive_mode and tp_miss_rate > 0.15 and progress >= 0.75:
        # Aggressive mode with moderate miss rate -> only close at 75%
        return PositionAction(
            action="close",
            new_sl=None,
            reason=(
                f"Agresif kar alma: ilerleme {progress*100:.0f}%, "
                f"TP kacirma orani %{tp_miss_rate*100:.0f} - karda kapat"
            ),
            urgency=74.0,
        )

    # ====================================================================
    # PRIORITY 5: Supply/demand zone-aware trailing
    # ====================================================================
    zone_trail = _check_zone_based_trailing(
        analysis, is_long, current_price, open_price, tp_price, sl_price, progress
    )
    if zone_trail is not None:
        return zone_trail

    # ====================================================================
    # PRIORITY 6: Trailing stop logic (improved with lower activation)
    # ====================================================================
    if use_trailing and progress >= trailing_activation:
        new_sl = _calculate_trailing_sl(
            is_long, open_price, current_price, tp_price, sl_price,
            progress, analysis, profit_lock_pct,
        )
        if new_sl is not None:
            return PositionAction(
                action="trail",
                new_sl=new_sl,
                reason=f"Trailing stop: ilerleme {progress*100:.0f}%, yeni SL: {new_sl:.5f}",
                urgency=60.0,
            )

    # ====================================================================
    # PRIORITY 7: Earlier breakeven (lowered further)
    # ====================================================================
    be_threshold = 0.25 if aggressive_mode else 0.30
    if progress >= be_threshold and not _is_sl_at_breakeven(is_long, open_price, sl_price):
        buffer = tp_distance * 0.03
        new_sl = open_price + buffer if is_long else open_price - buffer
        return PositionAction(
            action="move_sl",
            new_sl=new_sl,
            reason=f"Breakeven: ilerleme {progress*100:.0f}%",
            urgency=50.0,
        )

    # ====================================================================
    # PRIORITY 8: Momentum reversal (lowered threshold from 60% to 35%)
    # ====================================================================
    if progress > 0 and _momentum_reversing(analysis, trade_type):
        if progress >= 0.50:
            lock_ratio = 0.6 if aggressive_mode else 0.5
            lock_level = open_price + current_profit_distance * lock_ratio
            new_sl = lock_level if is_long else open_price - abs(current_profit_distance) * lock_ratio
            return PositionAction(
                action="trail",
                new_sl=new_sl,
                reason=f"Momentum donuyor, kar kilitleniyor ({progress*100:.0f}%)",
                urgency=65.0,
            )
        elif progress >= 0.25 and not _is_sl_at_breakeven(is_long, open_price, sl_price):
            # Moderate profit + momentum reversal, move to breakeven
            buffer = tp_distance * 0.02
            new_sl = open_price + buffer if is_long else open_price - buffer
            return PositionAction(
                action="move_sl",
                new_sl=new_sl,
                reason=f"Momentum donuyor, breakeven ({progress*100:.0f}%)",
                urgency=55.0,
            )

    # ====================================================================
    # PRIORITY 9: Volume climax exit (lowered threshold)
    # ====================================================================
    if progress > 0.2 and analysis.order_flow:
        flow = analysis.order_flow
        if is_long and flow.volume_climax == "buying_climax" and flow.climax_confidence > 55:
            lock_pct = 0.55 + progress * 0.25
            lock_sl = open_price + current_profit_distance * lock_pct
            if lock_sl > sl_price:
                return PositionAction(
                    action="trail",
                    new_sl=round(lock_sl, 5),
                    reason=f"Alim klimaksi: kar kilitleniyor ({progress*100:.0f}%)",
                    urgency=70.0,
                )
        elif not is_long and flow.volume_climax == "selling_climax" and flow.climax_confidence > 55:
            lock_pct = 0.55 + progress * 0.25
            lock_sl = open_price - abs(current_profit_distance) * lock_pct
            if lock_sl < sl_price:
                return PositionAction(
                    action="trail",
                    new_sl=round(lock_sl, 5),
                    reason=f"Satis klimaksi: kar kilitleniyor ({progress*100:.0f}%)",
                    urgency=70.0,
                )

    # ====================================================================
    # PRIORITY 10: Multi-level progressive profit locking (ENHANCED)
    # Lock increasing percentages of profit as trade progresses
    # This prevents giving back large gains from TP-vicinity trades
    # ====================================================================
    if progress >= 0.30 and not _is_sl_at_breakeven(is_long, open_price, sl_price):
        # At 30%+ progress, at minimum move to breakeven
        buffer = tp_distance * 0.02
        new_sl = open_price + buffer if is_long else open_price - buffer
        return PositionAction(
            action="move_sl",
            new_sl=new_sl,
            reason=f"Progresif kilit Lv1: ilerleme {progress*100:.0f}% - breakeven",
            urgency=48.0,
        )

    if progress >= 0.45 and current_profit_distance > 0:
        # At 45%+ progress, lock 35% of profit
        lock_ratio = 0.35
        if is_long:
            lock_sl = open_price + current_profit_distance * lock_ratio
            if lock_sl > sl_price:
                return PositionAction(
                    action="trail",
                    new_sl=round(lock_sl, 5),
                    reason=f"Progresif kilit Lv2: ilerleme {progress*100:.0f}%, %{lock_ratio*100:.0f} kilit",
                    urgency=52.0,
                )
        else:
            lock_sl = open_price - abs(current_profit_distance) * lock_ratio
            if lock_sl < sl_price:
                return PositionAction(
                    action="trail",
                    new_sl=round(lock_sl, 5),
                    reason=f"Progresif kilit Lv2: ilerleme {progress*100:.0f}%, %{lock_ratio*100:.0f} kilit",
                    urgency=52.0,
                )

    # ====================================================================
    # PRIORITY 11: Stagnation detection (ENHANCED)
    # ====================================================================
    if time_ratio >= 0.6 and abs(progress) < 0.15:
        if progress > 0:
            buffer = tp_distance * 0.02
            new_sl = open_price + buffer if is_long else open_price - buffer
            if not _is_sl_at_breakeven(is_long, open_price, sl_price):
                return PositionAction(
                    action="move_sl",
                    new_sl=new_sl,
                    reason=f"Stagnasyon: %{time_ratio*100:.0f} sure gecti, ilerleme yok - breakeven",
                    urgency=45.0,
                )
        elif time_ratio >= 0.8 and progress <= 0:
            return PositionAction(
                action="close",
                new_sl=None,
                reason=f"Stagnasyon: %{time_ratio*100:.0f} sure gecti, ilerleme yok, zararda - kapat",
                urgency=55.0,
            )

    # ====================================================================
    # PRIORITY 12: Early reversal detection with OBV/momentum divergence
    # If we detect divergence against our position while in profit, protect it
    # ====================================================================
    if progress > 0.20 and analysis.momentum.rsi_divergence != "none":
        is_against = (
            (is_long and analysis.momentum.rsi_divergence == "bearish_div")
            or (not is_long and analysis.momentum.rsi_divergence == "bullish_div")
        )
        if is_against and current_profit_distance > 0:
            lock_ratio = max(0.50, profit_lock_pct)
            if is_long:
                div_sl = open_price + current_profit_distance * lock_ratio
                if div_sl > sl_price:
                    return PositionAction(
                        action="trail",
                        new_sl=round(div_sl, 5),
                        reason=f"RSI sapma tespit edildi: kar koruma ({progress*100:.0f}%)",
                        urgency=62.0,
                    )
            else:
                div_sl = open_price - abs(current_profit_distance) * lock_ratio
                if div_sl < sl_price:
                    return PositionAction(
                        action="trail",
                        new_sl=round(div_sl, 5),
                        reason=f"RSI sapma tespit edildi: kar koruma ({progress*100:.0f}%)",
                        urgency=62.0,
                    )

    # ====================================================================
    # PRIORITY 13: Momentum exhaustion detection
    # When momentum is losing steam at high profit, lock profits aggressively
    # ====================================================================
    if progress >= 0.55 and current_profit_distance > 0:
        accel = getattr(analysis.momentum, 'acceleration', 0.0)
        mom_score = getattr(analysis.momentum, 'momentum_score', 0.0)
        # Check for momentum exhaustion: acceleration turning against us
        _exhaustion = False
        if is_long and accel < -0.03 and mom_score < 5:
            _exhaustion = True
        elif not is_long and accel > 0.03 and mom_score > -5:
            _exhaustion = True

        if _exhaustion:
            lock_ratio = 0.60 + (progress - 0.55) * 0.5  # 60-82.5% lock
            lock_ratio = min(lock_ratio, 0.85)
            if is_long:
                exhaust_sl = open_price + current_profit_distance * lock_ratio
                if exhaust_sl > sl_price:
                    return PositionAction(
                        action="trail",
                        new_sl=round(exhaust_sl, 5),
                        reason=f"Momentum tukenme: ivme azaliyor, %{lock_ratio*100:.0f} kar kilidi ({progress*100:.0f}%)",
                        urgency=63.0,
                    )
            else:
                exhaust_sl = open_price - abs(current_profit_distance) * lock_ratio
                if exhaust_sl < sl_price:
                    return PositionAction(
                        action="trail",
                        new_sl=round(exhaust_sl, 5),
                        reason=f"Momentum tukenme: ivme azaliyor, %{lock_ratio*100:.0f} kar kilidi ({progress*100:.0f}%)",
                        urgency=63.0,
                    )

    # Default: hold
    return PositionAction(
        action="hold",
        new_sl=None,
        reason=f"Pozisyon tutuluyor: ilerleme {progress*100:.0f}%, zirve {peak_progress*100:.0f}%, sure {elapsed_minutes:.0f}dk",
        urgency=0.0,
    )


def _check_profit_decay(
    is_long: bool,
    open_price: float,
    current_price: float,
    tp_price: float,
    sl_price: float,
    progress: float,
    peak_progress: float,
    profit_lock_pct: float,
    aggressive_mode: bool,
) -> PositionAction | None:
    """Detect profit decay: trade was profitable but profit is shrinking.

    This is the KEY fix for "TP olacak islemleri kaciyor" problem.
    If price got close to TP (high peak_progress) but is now falling back,
    we need to either lock profit aggressively or close the position.

    Thresholds have been tightened significantly to catch reversals earlier.
    """
    if peak_progress <= 0.15:
        return None  # Need at least 15% progress before profit decay logic kicks in

    tp_distance = abs(tp_price - open_price)
    if tp_distance <= 0:
        return None

    current_profit_distance = (current_price - open_price) if is_long else (open_price - current_price)
    decay = peak_progress - progress  # How much progress we've lost from peak

    # CASE -1: Extremely close to TP (>=92%) - almost no tolerance for decay
    # This is the MOST CRITICAL case: price was virtually at TP
    if peak_progress >= 0.92 and decay >= 0.05:
        if progress > 0:
            lock_ratio = max(profit_lock_pct, 0.90)
            if is_long:
                new_sl = open_price + current_profit_distance * lock_ratio
                if new_sl <= sl_price:
                    return None
            else:
                new_sl = open_price - abs(current_profit_distance) * lock_ratio
                if new_sl >= sl_price:
                    return None
            return PositionAction(
                action="trail",
                new_sl=round(new_sl, 5),
                reason=(
                    f"TP NEREDEYSE ALINDI: Zirve %{peak_progress*100:.0f} -> %{progress*100:.0f}, "
                    f"SL %{lock_ratio*100:.0f} kilit - minimum kayip toleransi"
                ),
                urgency=95.0,
            )
        else:
            return PositionAction(
                action="close",
                new_sl=None,
                reason=(
                    f"TP KACTI (zirve %{peak_progress*100:.0f}): "
                    f"simdi zararda - hemen kapat"
                ),
                urgency=95.0,
            )

    # CASE 0: Very close to TP (>=85%) - lock almost everything
    # This is the most critical case: we were ALMOST at TP
    if peak_progress >= 0.85 and decay >= 0.12:
        if progress > 0:
            # Lock at least 80% of current profit
            lock_ratio = max(profit_lock_pct, 0.80)
            if is_long:
                new_sl = open_price + current_profit_distance * lock_ratio
                if new_sl <= sl_price:
                    new_sl = sl_price  # At minimum don't worsen SL
                    return None
            else:
                new_sl = open_price - abs(current_profit_distance) * lock_ratio
                if new_sl >= sl_price:
                    new_sl = sl_price
                    return None
            return PositionAction(
                action="trail",
                new_sl=round(new_sl, 5),
                reason=(
                    f"TP YAKIN KORUMA: Zirve %{peak_progress*100:.0f} -> %{progress*100:.0f}, "
                    f"SL %{lock_ratio*100:.0f} kilit - TP kacirma riski"
                ),
                urgency=88.0,
            )
        else:
            # Was 80%+ to TP, now in loss - close immediately
            return PositionAction(
                action="close",
                new_sl=None,
                reason=(
                    f"TP KACTI: Zirve %{peak_progress*100:.0f} -> simdi zararda "
                    f"- zarar minimize et"
                ),
                urgency=90.0,
            )

    # CASE 1: Had significant profit (>=55% to TP) and lost more than 20% of peak
    # Only close with confirmed significant reversal, not small fluctuations
    if peak_progress >= 0.55 and decay >= 0.20:
        if progress > 0:
            return PositionAction(
                action="close",
                new_sl=None,
                reason=(
                    f"Kar erimesi: Zirve %{peak_progress*100:.0f} -> simdi %{progress*100:.0f} "
                    f"(-%{decay*100:.0f} kayip) - karda kapat"
                ),
                urgency=82.0,
            )
        else:
            return PositionAction(
                action="close",
                new_sl=None,
                reason=(
                    f"Kar erimesi: Zirve %{peak_progress*100:.0f} -> simdi zararda "
                    f"- zarar minimize et"
                ),
                urgency=85.0,
            )

    # CASE 2: Had good profit (>=40% to TP) and losing momentum
    # Lock the remaining profit but don't close too early
    if peak_progress >= 0.40 and decay >= 0.15 and progress > 0:
        lock_ratio = max(profit_lock_pct, 0.65) if aggressive_mode else max(profit_lock_pct, 0.55)
        if is_long:
            new_sl = open_price + current_profit_distance * lock_ratio
            if new_sl <= sl_price:
                return None
        else:
            new_sl = open_price - abs(current_profit_distance) * lock_ratio
            if new_sl >= sl_price:
                return None

        return PositionAction(
            action="trail",
            new_sl=round(new_sl, 5),
            reason=(
                f"Kar koruma: Zirve %{peak_progress*100:.0f} -> %{progress*100:.0f}, "
                f"SL %{lock_ratio*100:.0f} kar kilit"
            ),
            urgency=72.0,
        )

    # CASE 3: Any profit with decay - tighten SL to breakeven
    if peak_progress >= 0.25 and decay >= 0.12 and progress > 0:
        if not _is_sl_at_breakeven(is_long, open_price, sl_price):
            buffer = tp_distance * 0.02
            new_sl = open_price + buffer if is_long else open_price - buffer
            return PositionAction(
                action="move_sl",
                new_sl=new_sl,
                reason=(
                    f"Kar azaliyor: Zirve %{peak_progress*100:.0f} -> %{progress*100:.0f} "
                    f"- breakeven koruma"
                ),
                urgency=58.0,
            )

    return None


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
    profit_lock_pct: float = 0.5,
) -> float | None:
    """Calculate new trailing stop level.

    Uses pattern-learned profit_lock_pct when available for smarter trailing.
    """
    tp_distance = abs(tp_price - open_price)
    if tp_distance <= 0:
        return None

    # Base trail percentage - more aggressive locking at higher progress
    if analysis.trend.trend_strength > 70 and analysis.trend.trend_consistency > 65:
        # Strong trend: let it run more but still protect
        trail_pct = max(0.3 + progress * 0.3, profit_lock_pct * 0.8)
    else:
        # Weak/medium trend: lock aggressively
        trail_pct = max(0.4 + progress * 0.35, profit_lock_pct)

    # Progressive profit locking - CRITICAL for TP rate
    # Micro-level trailing at high progress prevents giving back gains
    if progress >= 0.95:
        trail_pct = max(trail_pct, 0.93)  # Lock 93% - almost at TP
    elif progress >= 0.90:
        trail_pct = max(trail_pct, 0.88)  # Lock 88% very near TP
    elif progress >= 0.85:
        trail_pct = max(trail_pct, 0.83)  # Lock 83% - TP vicinity
    elif progress >= 0.80:
        trail_pct = max(trail_pct, 0.78)  # Lock 78% near TP
    elif progress >= 0.70:
        trail_pct = max(trail_pct, 0.68)  # Lock 68% at 70%+
    elif progress >= 0.60:
        trail_pct = max(trail_pct, 0.58)  # Lock 58% at 60%+
    elif progress >= 0.50:
        trail_pct = max(trail_pct, 0.48)  # Lock 48% at 50%+
    elif progress >= 0.40:
        trail_pct = max(trail_pct, 0.38)  # Lock 38% at 40%+

    # Institutional support = trail more loosely
    if analysis.order_flow:
        if is_long and analysis.order_flow.institutional_bias == "bullish":
            trail_pct = max(trail_pct - 0.1, 0.25)
        elif not is_long and analysis.order_flow.institutional_bias == "bearish":
            trail_pct = max(trail_pct - 0.1, 0.25)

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
    """Check if momentum is reversing against our position.

    Lowered thresholds to catch momentum shifts earlier, before they become
    full reversals that eat our profit.
    """
    is_long = trade_type == "long"
    if is_long:
        # Micro trend turned against us + negative acceleration
        micro_against = analysis.trend.micro_trend == "down"
        accel_against = analysis.momentum.acceleration < -0.05
        momentum_against = analysis.momentum.momentum_score < -10
        return (accel_against and momentum_against) or (micro_against and accel_against)
    else:
        micro_against = analysis.trend.micro_trend == "up"
        accel_against = analysis.momentum.acceleration > 0.05
        momentum_against = analysis.momentum.momentum_score > 10
        return (accel_against and momentum_against) or (micro_against and accel_against)
