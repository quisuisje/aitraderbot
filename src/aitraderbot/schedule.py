from __future__ import annotations

from dataclasses import replace
from datetime import datetime, time
from typing import Any

from .config import FeaturesConfig


def select_strategy_profile(
    profiles: dict[str, dict[str, Any]] | None,
    now: datetime | None = None,
) -> tuple[str | None, dict[str, Any]]:
    if not profiles:
        return None, {}
    now = now or datetime.now()
    current_time = now.time()
    for name, profile in profiles.items():
        start = _parse_time(profile.get("start"))
        end = _parse_time(profile.get("end"))
        if start is None or end is None:
            continue
        if _time_in_range(current_time, start, end):
            return name, profile
    return None, {}


def apply_profile(features: FeaturesConfig, profile: dict[str, Any]) -> FeaturesConfig:
    overrides = {}
    for key in (
        "use_fvg",
        "use_stochastic",
        "use_bollinger",
        "use_volume",
        "use_breakout",
    ):
        if key in profile:
            overrides[key] = bool(profile[key])
    if not overrides:
        return features
    return replace(features, **overrides)


def _parse_time(value: Any) -> time | None:
    if not value:
        return None
    try:
        hour, minute = str(value).split(":")
        return time(hour=int(hour), minute=int(minute))
    except ValueError:
        return None


def _time_in_range(current: time, start: time, end: time) -> bool:
    if start <= end:
        return start <= current <= end
    return current >= start or current <= end
