from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from .indicators import IndicatorSignals


@dataclass(frozen=True)
class ConfidenceResult:
    score: float
    should_trade: bool


def calculate_confidence_score(
    signals: IndicatorSignals,
    atr_value: float,
    atr_mean: float | None,
    spread_pips: float | None,
    trade_direction: str,
    timestamp: datetime | None,
    min_confidence_score: int = 10,
) -> ConfidenceResult:
    score = 0.0
    active_signals = sum(
        1
        for active in (
            signals.fvg,
            signals.stochastic,
            signals.bollinger,
            signals.volume,
            signals.breakout,
        )
        if active
    )
    score += active_signals * 20
    if _is_atr_stable(atr_value, atr_mean):
        score += 15
    if _is_spread_low(spread_pips):
        score += 10
    if _is_trend_aligned(signals, trade_direction):
        score += 20
    if _is_high_liquidity_session(timestamp):
        score += 10

    score = min(score, 100.0)
    return ConfidenceResult(score=score, should_trade=score >= min_confidence_score)


def _is_atr_stable(atr_value: float, atr_mean: float | None) -> bool:
    if atr_mean is None or atr_mean <= 0 or atr_value <= 0:
        return False
    deviation = abs(atr_value - atr_mean) / atr_mean
    # GOLD ATR naturally fluctuates more than forex pairs.  Previous 25%
    # threshold was too strict and often denied the stability bonus.
    return deviation <= 0.50


def _is_spread_low(spread_pips: float | None) -> bool:
    if spread_pips is None:
        return False
    # GOLD/XAUUSD typical spread is 3-5 pips (pip=0.1), so threshold must
    # accommodate that.  Previous 1.5 threshold meant GOLD NEVER got the
    # spread bonus, unfairly penalising every trade.
    return spread_pips <= 5.0


def _is_trend_aligned(signals: IndicatorSignals, trade_direction: str) -> bool:
    """Check trend alignment using RSI and price momentum instead of EMA."""
    if trade_direction == "long":
        rsi_ok = signals.rsi_value > 48
        momentum_ok = signals.price_momentum > -0.01
        return rsi_ok and momentum_ok
    if trade_direction == "short":
        rsi_ok = signals.rsi_value < 52
        momentum_ok = signals.price_momentum < 0.01
        return rsi_ok and momentum_ok
    return False


def _is_high_liquidity_session(timestamp: datetime | None) -> bool:
    if timestamp is None:
        return False
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    hour = timestamp.astimezone(timezone.utc).hour
    london_session = 7 <= hour <= 16
    ny_session = 13 <= hour <= 22
    return london_session or ny_session
