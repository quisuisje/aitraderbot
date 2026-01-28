from __future__ import annotations

import pandas as pd

from .indicators import IndicatorSignals, calculate_atr


SIGNAL_WEIGHTS = {
    "fvg": 14.0,
    "stochastic": 12.0,
    "bollinger": 12.0,
    "volume": 10.0,
    "breakout": 14.0,
}


def estimate_tp_probability(
    df: pd.DataFrame,
    signals: IndicatorSignals,
    atr: float,
    trend_strength: float,
) -> float:
    score = 0.0

    score += _score_active_signals(signals)
    score += _score_atr_stability(df, atr)
    score += _score_trend_alignment(signals)
    score += _score_spread(df)
    score += _score_recent_tp_hits(df, atr, signals)
    score += _score_volume_momentum(df)
    score += _score_trend_strength(trend_strength)

    return max(0.0, min(score, 100.0))


def _score_active_signals(signals: IndicatorSignals) -> float:
    score = 0.0
    if signals.fvg:
        score += SIGNAL_WEIGHTS["fvg"]
    if signals.stochastic:
        score += SIGNAL_WEIGHTS["stochastic"]
    if signals.bollinger:
        score += SIGNAL_WEIGHTS["bollinger"]
    if signals.volume:
        score += SIGNAL_WEIGHTS["volume"]
    if signals.breakout:
        score += SIGNAL_WEIGHTS["breakout"]

    active_count = sum(
        [signals.fvg, signals.stochastic, signals.bollinger, signals.volume, signals.breakout]
    )
    if active_count >= 4:
        score += 8.0
    elif active_count >= 2:
        score += 4.0
    return score


def _score_atr_stability(df: pd.DataFrame, atr: float) -> float:
    atr_series = calculate_atr(df)
    recent_atr = atr_series.tail(20).dropna()
    if recent_atr.empty:
        return 5.0
    mean_atr = float(recent_atr.mean())
    if mean_atr <= 0:
        return 0.0
    deviation = float(recent_atr.std()) / mean_atr
    stability = max(0.0, min(1.0, 1.0 - deviation))
    score = stability * 12.0
    if atr > mean_atr * 1.4:
        score -= 2.0
    return max(0.0, score)


def _score_trend_alignment(signals: IndicatorSignals) -> float:
    if signals.ema_20 > signals.ema_50:
        return 12.0
    if signals.ema_20 < signals.ema_50:
        return 8.0
    return 0.0


def _score_spread(df: pd.DataFrame) -> float:
    if "spread_pips" not in df.columns:
        return 0.0
    spread = float(df["spread_pips"].iloc[-1])
    if spread <= 1.0:
        return 8.0
    if spread <= 2.0:
        return 4.0
    return 0.0


def _score_recent_tp_hits(df: pd.DataFrame, atr: float, signals: IndicatorSignals) -> float:
    lookback = min(10, len(df))
    if lookback <= 1:
        return 0.0
    tp_distance = atr
    if tp_distance <= 0:
        recent_range = (df["high"] - df["low"]).tail(lookback).mean()
        tp_distance = float(recent_range) if not pd.isna(recent_range) else 0.0
    if tp_distance <= 0:
        return 0.0

    direction_long = signals.ema_20 >= signals.ema_50
    successes = 0
    recent = df.tail(lookback)
    for _, row in recent.iterrows():
        entry = float(row["close"])
        if direction_long:
            if float(row["high"]) - entry >= tp_distance:
                successes += 1
        else:
            if entry - float(row["low"]) >= tp_distance:
                successes += 1
    return (successes / lookback) * 18.0


def _score_volume_momentum(df: pd.DataFrame) -> float:
    if len(df) < 6:
        return 0.0
    recent_close = df["close"].iloc[-6:]
    start_price = float(recent_close.iloc[0])
    end_price = float(recent_close.iloc[-1])
    if start_price == 0:
        return 0.0
    momentum = abs(end_price - start_price) / abs(start_price)

    volume_recent = df["tick_volume"].iloc[-6:]
    volume_avg = df["tick_volume"].rolling(window=20).mean().iloc[-1]
    volume_strength = float(volume_recent.mean() / volume_avg) if volume_avg else 0.0

    score = 0.0
    if momentum >= 0.004:
        score += 8.0
    elif momentum >= 0.002:
        score += 5.0
    if volume_strength >= 1.3:
        score += 6.0
    elif volume_strength >= 1.1:
        score += 3.0
    return score


def _score_trend_strength(trend_strength: float) -> float:
    if trend_strength >= 80:
        return 10.0
    if trend_strength >= 60:
        return 6.0
    if trend_strength >= 45:
        return 3.0
    return 0.0
