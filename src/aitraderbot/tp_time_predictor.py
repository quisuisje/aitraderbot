from __future__ import annotations

import pandas as pd

from .indicators import calculate_atr


def estimate_tp_duration(df: pd.DataFrame, tp_distance: float, atr: float) -> float:
    if df.empty or tp_distance <= 0:
        return float("inf")
    atr_series = calculate_atr(df).tail(20)
    avg_atr = float(atr_series.mean()) if not atr_series.empty else 0.0
    if pd.isna(avg_atr) or avg_atr <= 0:
        avg_atr = atr if atr > 0 else 0.0
    if avg_atr <= 0:
        return float("inf")
    return (tp_distance / avg_atr) * 5


def is_fast_tp_possible(df: pd.DataFrame, tp_distance: float, atr: float, config) -> bool:
    estimated_minutes = estimate_tp_duration(df, tp_distance, atr)
    return estimated_minutes <= config.filters.max_tp_minutes
