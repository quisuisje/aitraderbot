from __future__ import annotations

from typing import Any


def get_dynamic_tp_sl(price: float, trend_strength: float, atr: float, config: Any) -> tuple[float, float]:
    risk = getattr(config, "risk", config)
    rr_ratio = float(getattr(risk, "rr_ratio", 2.0))
    min_tp_pips = float(getattr(risk, "min_tp_pips", 0.0))
    max_tp_pips = float(getattr(risk, "max_tp_pips", 0.0))
    pip_value = 0.01
    min_tp_distance = min_tp_pips * pip_value if min_tp_pips > 0 else 0.0
    max_tp_distance = max_tp_pips * pip_value if max_tp_pips > 0 else 0.0

    atr_value = max(float(atr), 0.0)
    if atr_value <= 0:
        atr_value = min_tp_distance or max_tp_distance

    low_atr_threshold = min_tp_distance or (price * 0.0005)
    base_sl_distance = atr_value * 1.2 if atr_value > 0 else 0.0

    sl_from_rr = True
    rr_divisor = rr_ratio

    if atr_value <= low_atr_threshold:
        tp_distance = atr_value * 1.2
        rr_divisor = rr_ratio
    elif trend_strength > 80:
        tp_distance = atr_value * 2.0
        rr_divisor = rr_ratio + 0.5
    elif trend_strength < 40:
        tp_distance = atr_value * 1.0
        sl_from_rr = False
        sl_distance = base_sl_distance
    else:
        tp_distance = atr_value * 1.5
        rr_divisor = rr_ratio

    if min_tp_distance > 0:
        tp_distance = max(tp_distance, min_tp_distance)
    if max_tp_distance > 0:
        tp_distance = min(tp_distance, max_tp_distance)

    if sl_from_rr:
        sl_distance = tp_distance / max(rr_divisor, 0.1)

    if sl_distance <= 0:
        sl_distance = tp_distance / max(rr_ratio, 0.1)

    direction = getattr(config, "trade_direction", "long")
    is_long = direction == "long"
    tp_price = price + tp_distance if is_long else price - tp_distance
    sl_price = price - sl_distance if is_long else price + sl_distance
    return tp_price, sl_price
