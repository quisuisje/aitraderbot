from collections import deque

import pandas as pd

from .indicators import calculate_atr, calculate_bollinger
from .mt5_client import TickData

_SPREAD_HISTORY = deque(maxlen=5)


def micro_opportunity_detected(df: pd.DataFrame, tick: TickData) -> bool:
    if tick is None or df.empty:
        return False

    spread = tick.ask - tick.bid
    _SPREAD_HISTORY.append(spread)
    spread_narrowing = False
    if len(_SPREAD_HISTORY) >= 3:
        last_three = list(_SPREAD_HISTORY)[-3:]
        spread_narrowing = (
            last_three[2] <= last_three[1] <= last_three[0]
            and last_three[2] < last_three[0] * 0.85
        )

    atr_series = calculate_atr(df)
    atr_value = atr_series.iloc[-1]
    atr_mean = atr_series.tail(20).mean()
    atr_deviation = False
    if pd.notna(atr_value) and pd.notna(atr_mean) and atr_mean > 0:
        atr_deviation = atr_value > atr_mean * 1.3

    upper, lower = calculate_bollinger(df)
    last_close = df["close"].iloc[-1]
    prev_close = df["close"].iloc[-2] if len(df) > 1 else last_close
    price = (tick.ask + tick.bid) / 2
    band_touch = False
    if pd.notna(upper.iloc[-1]) and pd.notna(lower.iloc[-1]):
        band_upper = upper.iloc[-1]
        band_lower = lower.iloc[-1]
        inside_prev = band_lower <= prev_close <= band_upper
        touched = price >= band_upper or price <= band_lower
        touched |= last_close >= band_upper or last_close <= band_lower
        band_touch = touched and inside_prev

    triggers = [spread_narrowing, atr_deviation, band_touch]
    return any(triggers)
