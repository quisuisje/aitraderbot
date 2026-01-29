from __future__ import annotations

import pandas as pd

from .mt5_client import TickData


def is_momentum_spike(df: pd.DataFrame, tick: TickData) -> bool:
    if tick is None or df.empty or len(df) < 3:
        return False
    last_close = float(df["close"].iloc[-1])
    if last_close <= 0:
        return False
    current_price = (tick.bid + tick.ask) / 2
    movement_pct = abs(current_price - last_close) / last_close * 100
    if movement_pct < 0.15:
        return False
    volume_ok = _is_volume_spike(df)
    body_ok = _has_large_body(df.iloc[-1]) or _has_large_body(df.iloc[-2])
    return volume_ok and body_ok


def _is_volume_spike(df: pd.DataFrame) -> bool:
    volume_mean = df["tick_volume"].rolling(window=20).mean()
    recent_mean = float(volume_mean.iloc[-1]) if not volume_mean.empty else 0.0
    if recent_mean <= 0:
        return False
    last_volume = float(df["tick_volume"].iloc[-1])
    return last_volume >= recent_mean * 1.5


def _has_large_body(row: pd.Series) -> bool:
    body = abs(float(row["close"]) - float(row["open"]))
    total = float(row["high"]) - float(row["low"])
    if total <= 0:
        return False
    return (body / total) >= 0.6
