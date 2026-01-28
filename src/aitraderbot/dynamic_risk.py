from __future__ import annotations


def adjust_tp_sl(price: float, atr: float, volatility_level: str | float) -> tuple[float, float]:
    """Return TP/SL distances adjusted by volatility.

    The return values are distances (not absolute prices).
    """
    if atr <= 0:
        return 0.0, 0.0

    level = volatility_level
    if isinstance(volatility_level, (int, float)):
        if volatility_level >= 1.25:
            level = "high"
        elif volatility_level <= 0.85:
            level = "low"
        else:
            level = "normal"

    tp_distance = atr
    sl_distance = atr

    if level == "high":
        sl_distance = atr * 1.5
        tp_distance = atr
    elif level == "low":
        tp_distance = atr * 0.8
        sl_distance = atr

    return tp_distance, sl_distance
