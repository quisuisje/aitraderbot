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
    target_sl = None
    if progress >= 0.9:
        # Lock 75% of TP profit
        target_sl = open_price + tp_distance * 0.75 if is_long else open_price - tp_distance * 0.75
    elif progress >= 0.7:
        # Lock 50% of TP profit
        target_sl = open_price + tp_distance * 0.50 if is_long else open_price - tp_distance * 0.50
    elif progress >= 0.5:
        # Move SL to breakeven (+ small buffer for spread)
        buffer = tp_distance * 0.05
        target_sl = open_price + buffer if is_long else open_price - buffer

    if target_sl is None:
        return None

    should_update = target_sl > sl if is_long else target_sl < sl
    if not should_update:
        return None

    open_trade["sl"] = target_sl
    return target_sl
