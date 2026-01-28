from __future__ import annotations

from dataclasses import dataclass
import logging

import pandas as pd

from .learning import record_breakout_event

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BreakoutStatus:
    breakout: bool
    false_breakout: bool
    direction: str
    level: float | None
    volume_strength: float


def evaluate_breakout(
    df: pd.DataFrame,
    lookback: int = 50,
    volume_multiplier: float = 1.5,
) -> BreakoutStatus:
    if len(df) < lookback + 2:
        return BreakoutStatus(False, False, "none", None, 0.0)

    recent = df.iloc[-(lookback + 1) : -1]
    recent_high = float(recent["high"].max())
    recent_low = float(recent["low"].min())
    last = df.iloc[-1]
    volume_avg = recent["tick_volume"].mean()
    volume_strength = float(last["tick_volume"] / volume_avg) if volume_avg else 0.0

    breakout = False
    false_breakout = False
    direction = "none"
    level = None

    if last["high"] > recent_high:
        direction = "long"
        level = recent_high
        if last["close"] > recent_high and volume_strength >= volume_multiplier:
            breakout = True
        elif last["close"] < recent_high:
            false_breakout = True
    elif last["low"] < recent_low:
        direction = "short"
        level = recent_low
        if last["close"] < recent_low and volume_strength >= volume_multiplier:
            breakout = True
        elif last["close"] > recent_low:
            false_breakout = True

    if false_breakout:
        logger.info(
            "False breakout detected (%s): level %.5f, close %.5f",
            direction,
            level or 0.0,
            last["close"],
        )
        record_breakout_event(
            {
                "timestamp": df.index[-1].isoformat(),
                "direction": direction,
                "level": level,
                "close": float(last["close"]),
                "volume_strength": volume_strength,
                "result": "false_breakout",
            }
        )
    elif breakout:
        record_breakout_event(
            {
                "timestamp": df.index[-1].isoformat(),
                "direction": direction,
                "level": level,
                "close": float(last["close"]),
                "volume_strength": volume_strength,
                "result": "breakout",
            }
        )

    return BreakoutStatus(breakout, false_breakout, direction, level, volume_strength)
