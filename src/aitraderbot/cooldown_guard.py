from __future__ import annotations

from datetime import datetime, timedelta


COOLDOWN_MINUTES = 0.25


def is_cooldown_passed(last_trade_time: datetime | None, current_time: datetime) -> bool:
    if last_trade_time is None:
        return True
    return current_time - last_trade_time >= timedelta(minutes=COOLDOWN_MINUTES)
