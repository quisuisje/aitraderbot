from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class RiskHeatScore:
    score: float
    mode: str


def calculate_risk_score(
    atr_value: float,
    atr_mean: float,
    spread_pips: float,
    tick_volume: float,
    volume_mean: float,
    news_expected: bool,
    timestamp: datetime | None = None,
) -> RiskHeatScore:
    volatility_score = _score_volatility(atr_value, atr_mean)
    spread_score = _score_spread(spread_pips)
    liquidity_score = _score_liquidity(tick_volume, volume_mean)
    news_score = 2.0 if news_expected else 0.0
    time_score = _score_time(timestamp)

    total = volatility_score + spread_score + liquidity_score + news_score + time_score
    total = max(0.0, min(total, 10.0))

    if total > 7:
        mode = "block"
    elif total < 4:
        mode = "safe"
    else:
        mode = "normal"

    return RiskHeatScore(score=total, mode=mode)


def adjust_lot_for_risk(base_lot: float, risk_score: RiskHeatScore, safe_multiplier: float = 1.2) -> float:
    if risk_score.mode == "safe":
        return base_lot * safe_multiplier
    return base_lot


def _score_volatility(atr_value: float, atr_mean: float) -> float:
    if atr_mean <= 0:
        return 1.0
    ratio = atr_value / atr_mean
    if ratio >= 1.3:
        return 2.0
    if ratio >= 1.0:
        return 1.5
    return 0.8


def _score_spread(spread_pips: float) -> float:
    if spread_pips >= 2.0:
        return 2.0
    if spread_pips >= 1.0:
        return 1.3
    return 0.6


def _score_liquidity(tick_volume: float, volume_mean: float) -> float:
    if volume_mean <= 0:
        return 1.0
    ratio = tick_volume / volume_mean
    if ratio < 0.6:
        return 2.0
    if ratio < 0.9:
        return 1.3
    return 0.6


def _score_time(timestamp: datetime | None) -> float:
    current = timestamp or datetime.now(timezone.utc)
    hour = current.hour
    if hour in {21, 22, 23, 0, 1, 2}:
        return 1.5
    return 0.5
