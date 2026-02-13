from __future__ import annotations

from .config import RiskConfig


def calculate_dynamic_lot(atr: float, spread_pips: float, risk: RiskConfig) -> float | None:
    """Calculate lot size with spread and ATR filters.

    Args:
        atr: Current ATR value (price distance).
        spread_pips: Current spread in pips (same unit as risk.spread_max).
        risk: Risk configuration.
    """
    if risk.spread_max and spread_pips > risk.spread_max:
        return None
    lot = risk.lot_size
    if risk.atr_high_threshold and atr > risk.atr_high_threshold:
        lot *= risk.atr_lot_reduction
    return lot


def adjust_trailing_stop(open_trade: dict, current_price: float) -> float | None:
    trade_type = open_trade.get("type")
    open_price = open_trade.get("open_price")
    tp = open_trade.get("tp")
    sl = open_trade.get("sl")
    if trade_type not in {"long", "short"}:
        return None
    if not all(isinstance(value, (int, float)) for value in (open_price, tp, sl, current_price)):
        return None

    is_long = trade_type == "long"
    tp_distance = tp - open_price if is_long else open_price - tp
    if tp_distance <= 0:
        return None

    progress = (current_price - open_price) / tp_distance if is_long else (open_price - current_price) / tp_distance

    # Check for profit decay using peak_progress tracking
    peak_progress = open_trade.get("peak_progress", progress)
    decay = peak_progress - progress

    target_sl = None

    # Profit decay protection: if we lost >10% from peak and peak was significant
    if peak_progress >= 0.3 and decay >= 0.10 and progress > 0:
        # Lock most of remaining profit immediately
        current_profit = tp_distance * progress
        target_sl = open_price + current_profit * 0.75 if is_long else open_price - current_profit * 0.75

    # Progressive trailing stops - micro-level locking for maximum TP capture
    elif progress >= 0.95:
        # Lock 93% - virtually at TP
        target_sl = open_price + tp_distance * 0.93 if is_long else open_price - tp_distance * 0.93
    elif progress >= 0.9:
        # Lock 88% of TP profit - almost at TP
        target_sl = open_price + tp_distance * 0.88 if is_long else open_price - tp_distance * 0.88
    elif progress >= 0.85:
        # Lock 82%
        target_sl = open_price + tp_distance * 0.82 if is_long else open_price - tp_distance * 0.82
    elif progress >= 0.75:
        # Lock 70% of TP profit
        target_sl = open_price + tp_distance * 0.70 if is_long else open_price - tp_distance * 0.70
    elif progress >= 0.65:
        # Lock 58%
        target_sl = open_price + tp_distance * 0.58 if is_long else open_price - tp_distance * 0.58
    elif progress >= 0.55:
        # Lock 45%
        target_sl = open_price + tp_distance * 0.45 if is_long else open_price - tp_distance * 0.45
    elif progress >= 0.45:
        # Lock 35% of TP profit
        target_sl = open_price + tp_distance * 0.35 if is_long else open_price - tp_distance * 0.35
    elif progress >= 0.35:
        # Lock 22%
        target_sl = open_price + tp_distance * 0.22 if is_long else open_price - tp_distance * 0.22
    elif progress >= 0.25:
        # Lock 12%
        target_sl = open_price + tp_distance * 0.12 if is_long else open_price - tp_distance * 0.12
    elif progress >= 0.15:
        # Move SL to breakeven (+ small buffer for spread)
        buffer = tp_distance * 0.03
        target_sl = open_price + buffer if is_long else open_price - buffer

    if target_sl is None:
        return None

    should_update = target_sl > sl if is_long else target_sl < sl
    if not should_update:
        return None

    open_trade["sl"] = target_sl
    return target_sl
