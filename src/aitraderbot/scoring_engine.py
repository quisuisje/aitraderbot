from __future__ import annotations

from dataclasses import dataclass

from .indicators import IndicatorSignals


@dataclass(frozen=True)
class ScoreBreakdown:
    total: float
    signal_score: float
    time_score: float
    trend_score: float
    candle_score: float
    spread_score: float
    volume_score: float
    tp_score: float


def calculate_total_score(
    signals: IndicatorSignals,
    tp_score: float,
    trend_strength: float,
    time_quality_ok: bool,
    candle_ok: bool,
    spread_pips: float | None,
    volume_strength: float,
) -> ScoreBreakdown:
    signal_score = _score_signals(signals)
    time_score = 10.0 if time_quality_ok else 0.0
    _safe_trend = trend_strength if trend_strength == trend_strength else 50.0  # NaN guard
    trend_score = min(_safe_trend, 100.0) * 0.2
    candle_score = 10.0 if candle_ok else 0.0
    spread_score = _score_spread(spread_pips)
    volume_score = _score_volume(volume_strength)
    tp_component = min(tp_score, 100.0) * 0.25

    total = signal_score + time_score + trend_score + candle_score + spread_score + volume_score + tp_component
    total = max(0.0, min(total, 100.0))

    return ScoreBreakdown(
        total=total,
        signal_score=signal_score,
        time_score=time_score,
        trend_score=trend_score,
        candle_score=candle_score,
        spread_score=spread_score,
        volume_score=volume_score,
        tp_score=tp_component,
    )


def _score_signals(signals: IndicatorSignals) -> float:
    active = sum(
        [signals.fvg, signals.stochastic, signals.bollinger, signals.volume, signals.breakout]
    )
    if active >= 4:
        return 25.0
    if active == 3:
        return 20.0
    if active == 2:
        return 12.0
    if active == 1:
        return 6.0
    return 0.0


def _score_spread(spread_pips: float | None) -> float:
    if spread_pips is None:
        return 0.0
    # GOLD/XAUUSD uses pip_value=0.1 so typical spread = 3-5 pips.
    # Previous thresholds (<=1.0/<=1.8) meant GOLD always scored 0.
    if spread_pips <= 3.0:
        return 10.0
    if spread_pips <= 5.0:
        return 6.0
    if spread_pips <= 8.0:
        return 3.0
    return 0.0


def _score_volume(volume_strength: float) -> float:
    if volume_strength >= 1.5:
        return 10.0
    if volume_strength >= 1.2:
        return 6.0
    if volume_strength >= 1.0:
        return 3.0
    return 0.0
