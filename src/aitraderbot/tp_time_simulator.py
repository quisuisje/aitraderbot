from __future__ import annotations

import pandas as pd


def estimate_tp_duration(df: pd.DataFrame, atr: float, tp_distance: float) -> float:
    if df.empty or len(df) < 3:
        return float("inf")
    distance = _resolve_distance(df, atr, tp_distance)
    if distance <= 0:
        return float("inf")
    durations = []
    last_index = len(df) - 1
    start_index = max(0, last_index - 11)
    for idx in range(start_index, last_index):
        entry_price = float(df["close"].iloc[idx])
        entry_time = df.index[idx]
        hit_time = _find_tp_hit_time(df, idx + 1, distance, entry_price)
        if hit_time is None:
            continue
        duration_minutes = (hit_time - entry_time).total_seconds() / 60
        durations.append(duration_minutes)
    if not durations:
        return float("inf")
    return sum(durations) / len(durations)


def _resolve_distance(df: pd.DataFrame, atr: float, tp_distance: float) -> float:
    if tp_distance > 0:
        return float(tp_distance)
    if atr > 0:
        return float(atr)
    recent_range = (df["high"] - df["low"]).tail(10).mean()
    return float(recent_range) if not pd.isna(recent_range) else 0.0


def _find_tp_hit_time(
    df: pd.DataFrame,
    start_index: int,
    distance: float,
    entry_price: float,
) -> pd.Timestamp | None:
    for idx in range(start_index, len(df)):
        bar = df.iloc[idx]
        if float(bar["high"]) - entry_price >= distance:
            return df.index[idx]
        if entry_price - float(bar["low"]) >= distance:
            return df.index[idx]
    return None
