from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from .indicators import calculate_atr, calculate_ema


@dataclass(frozen=True)
class MarketRegime:
    name: str
    is_trending: bool
    is_range: bool
    ema_distance: float
    atr_value: float
    atr_mean: float
    reason: str


def detect_market_regime(df: pd.DataFrame) -> MarketRegime:
    if df.empty:
        return MarketRegime(
            name="neutral",
            is_trending=False,
            is_range=False,
            ema_distance=0.0,
            atr_value=0.0,
            atr_mean=0.0,
            reason="No data",
        )

    ema_20 = calculate_ema(df, span=20)
    ema_50 = calculate_ema(df, span=50)
    atr_series = calculate_atr(df)

    ema_20_value = float(ema_20.iloc[-1]) if not pd.isna(ema_20.iloc[-1]) else 0.0
    ema_50_value = float(ema_50.iloc[-1]) if not pd.isna(ema_50.iloc[-1]) else 0.0
    atr_value = float(atr_series.iloc[-1]) if not pd.isna(atr_series.iloc[-1]) else 0.0

    atr_mean_series = atr_series.rolling(window=50).mean()
    atr_mean = float(atr_mean_series.iloc[-1]) if not pd.isna(atr_mean_series.iloc[-1]) else atr_value

    ema_20_prev = float(ema_20.iloc[-2]) if len(df) > 1 and not pd.isna(ema_20.iloc[-2]) else ema_20_value
    ema_50_prev = float(ema_50.iloc[-2]) if len(df) > 1 and not pd.isna(ema_50.iloc[-2]) else ema_50_value

    price = float(df["close"].iloc[-1]) if not df.empty else 1.0
    ema_distance = abs(ema_20_value - ema_50_value) / price if price else 0.0

    cross_up = ema_20_prev <= ema_50_prev and ema_20_value > ema_50_value
    cross_down = ema_20_prev >= ema_50_prev and ema_20_value < ema_50_value
    atr_high = atr_value > atr_mean

    is_trending = (cross_up or cross_down) and atr_high

    ema_close_threshold = 0.001
    atr_low = atr_value <= atr_mean
    is_range = ema_distance <= ema_close_threshold and atr_low

    if is_trending:
        reason = "EMA crossover + ATR above average"
        name = "trend"
    elif is_range:
        reason = "EMA convergence + ATR below average"
        name = "range"
    else:
        reason = "Neutral conditions"
        name = "neutral"

    return MarketRegime(
        name=name,
        is_trending=is_trending,
        is_range=is_range,
        ema_distance=ema_distance,
        atr_value=atr_value,
        atr_mean=atr_mean,
        reason=reason,
    )
