from __future__ import annotations

import pandas as pd


def is_candle_pattern_matching(signals: dict, df: pd.DataFrame) -> bool:
    active_signals = [name for name, enabled in signals.items() if enabled]
    if not active_signals:
        return False
    if len(df) < 2:
        return False
    last = df.iloc[-1]
    prev = df.iloc[-2]
    if last.isnull().any() or prev.isnull().any():
        return False
    return any(
        [
            _is_pin_bar(last),
            _is_engulfing(prev, last),
            _is_marubozu(last),
        ]
    )


def _is_pin_bar(row: pd.Series) -> bool:
    body = abs(float(row["close"]) - float(row["open"]))
    high = float(row["high"])
    low = float(row["low"])
    total = high - low
    if total <= 0:
        return False
    upper_wick = high - max(float(row["open"]), float(row["close"]))
    lower_wick = min(float(row["open"]), float(row["close"])) - low
    wick_ratio = max(upper_wick, lower_wick) / total
    body_ratio = body / total if total else 0.0
    return wick_ratio >= 0.55 and body_ratio <= 0.3


def _is_engulfing(prev: pd.Series, curr: pd.Series) -> bool:
    prev_body = abs(float(prev["close"]) - float(prev["open"]))
    curr_body = abs(float(curr["close"]) - float(curr["open"]))
    if curr_body <= prev_body:
        return False
    prev_high = max(float(prev["open"]), float(prev["close"]))
    prev_low = min(float(prev["open"]), float(prev["close"]))
    curr_high = max(float(curr["open"]), float(curr["close"]))
    curr_low = min(float(curr["open"]), float(curr["close"]))
    return curr_high >= prev_high and curr_low <= prev_low


def _is_marubozu(row: pd.Series) -> bool:
    body = abs(float(row["close"]) - float(row["open"]))
    total = float(row["high"]) - float(row["low"])
    if total <= 0:
        return False
    body_ratio = body / total
    upper_wick = float(row["high"]) - max(float(row["open"]), float(row["close"]))
    lower_wick = min(float(row["open"]), float(row["close"])) - float(row["low"])
    wick_ratio = (upper_wick + lower_wick) / total
    return body_ratio >= 0.8 and wick_ratio <= 0.1
