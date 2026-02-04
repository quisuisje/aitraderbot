from __future__ import annotations

import pandas as pd

from .indicators import calculate_atr, calculate_bollinger, calculate_ema, calculate_stochastic, detect_fvg


def is_signal_backtested(df: pd.DataFrame, signal_type: str) -> bool:
    signal_type = signal_type.lower()
    if df.empty or signal_type == "none":
        return True

    signal_mask = _build_signal_mask(df, signal_type)
    if signal_mask is None or signal_mask.sum() == 0:
        return True

    indices = list(signal_mask[signal_mask].index)
    last_indices = indices[-20:]
    if len(last_indices) < 5:
        return True

    atr_series = calculate_atr(df)
    ema_20 = calculate_ema(df, span=20)
    ema_50 = calculate_ema(df, span=50)
    successes = 0
    for idx in last_indices:
        if idx not in df.index:
            continue
        position = df.index.get_loc(idx)
        if position >= len(df) - 2:
            continue
        atr_value = float(atr_series.iloc[position]) if not pd.isna(atr_series.iloc[position]) else 0.0
        tp_distance = atr_value if atr_value > 0 else float((df["high"] - df["low"]).iloc[position])
        if tp_distance <= 0:
            continue
        direction_long = float(ema_20.iloc[position]) >= float(ema_50.iloc[position])
        if _hit_tp(df, position, direction_long, tp_distance):
            successes += 1

    success_rate = successes / len(last_indices)
    return success_rate >= 0.75


def _build_signal_mask(df: pd.DataFrame, signal_type: str) -> pd.Series | None:
    if signal_type == "fvg":
        bullish, bearish = detect_fvg(df)
        return bullish | bearish
    if signal_type == "stochastic":
        k_percent, d_percent = calculate_stochastic(df)
        return (k_percent < 20) & (d_percent < 20)
    if signal_type == "bollinger":
        _, lower = calculate_bollinger(df)
        return df["close"] < lower
    if signal_type == "volume":
        volume_avg = df["tick_volume"].rolling(window=20).mean()
        return df["tick_volume"] > volume_avg
    if signal_type == "breakout":
        recent_high = df["high"].rolling(window=50).max().shift(1)
        recent_low = df["low"].rolling(window=50).min().shift(1)
        return (df["close"] > recent_high) | (df["close"] < recent_low)
    return None


def _hit_tp(df: pd.DataFrame, position: int, direction_long: bool, tp_distance: float) -> bool:
    lookahead = min(10, len(df) - position - 1)
    entry = float(df["close"].iloc[position])
    for offset in range(1, lookahead + 1):
        bar = df.iloc[position + offset]
        if direction_long and float(bar["high"]) - entry >= tp_distance:
            return True
        if not direction_long and entry - float(bar["low"]) >= tp_distance:
            return True
    return False
