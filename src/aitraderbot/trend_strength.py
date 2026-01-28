from __future__ import annotations

import pandas as pd

from .indicators import calculate_ema


def calculate_trend_strength(df: pd.DataFrame) -> float:
    if df.empty:
        return 0.0

    ema_20 = calculate_ema(df, span=20)
    ema_50 = calculate_ema(df, span=50)
    ema_distance = float(abs(ema_20.iloc[-1] - ema_50.iloc[-1]))
    price = float(df["close"].iloc[-1])
    ema_score = 0.0
    if price > 0:
        ema_score = min((ema_distance / price) * 10000, 35.0)

    closes = df["close"].iloc[-10:]
    if len(closes) < 2:
        directional_score = 0.0
    else:
        direction_up = (closes.diff().dropna() > 0).sum() / (len(closes) - 1)
        directional_score = direction_up * 35.0

    rsi_value = _calculate_rsi(df["close"], period=14)
    rsi_score = 0.0
    if rsi_value is not None:
        if rsi_value >= 60:
            rsi_score = 30.0
        elif rsi_value >= 50:
            rsi_score = 20.0
        elif rsi_value >= 40:
            rsi_score = 10.0

    return max(0.0, min(ema_score + directional_score + rsi_score, 100.0))


def _calculate_rsi(series: pd.Series, period: int = 14) -> float | None:
    if len(series) < period + 1:
        return None
    delta = series.diff().dropna()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    avg_gain = gain.rolling(window=period).mean().iloc[-1]
    avg_loss = loss.rolling(window=period).mean().iloc[-1]
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return float(100 - (100 / (1 + rs)))
