from __future__ import annotations

import pandas as pd


def is_tp_reachable(price: float, tp_target: float, atr, tick) -> bool:
    tp_distance = abs(tp_target - price)
    if tp_distance <= 0:
        return True

    avg_atr = 0.0
    if isinstance(atr, pd.Series):
        recent = atr.tail(5).dropna()
        if not recent.empty:
            avg_atr = float(recent.mean())
    else:
        try:
            avg_atr = float(atr)
        except (TypeError, ValueError):
            avg_atr = 0.0

    if avg_atr <= 0:
        return True

    return avg_atr >= tp_distance * 0.75
