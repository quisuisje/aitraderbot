from __future__ import annotations

import logging
from typing import Any, Optional

import pandas as pd

logger = logging.getLogger(__name__)

_SIGNAL_COLUMNS = ("signal_active", "signal", "should_trade", "trade_signal")
_TRADE_OPEN_COLUMNS = ("trade_opened", "opened_trade", "position_opened", "trade_executed")
_DIRECTION_COLUMNS = ("direction", "trade_direction", "signal_direction")


def check_missed_signals(
    df: pd.DataFrame,
    current_index: int,
    max_lookback: int = 3,
) -> Optional[dict[str, Any]]:
    if df.empty:
        return None
    if current_index <= 0 or current_index >= len(df):
        return None

    signal_column = _find_first_column(df, _SIGNAL_COLUMNS)
    if signal_column is None:
        logger.debug("Missed signal check skipped: no signal column found.")
        return None

    trade_open_column = _find_first_column(df, _TRADE_OPEN_COLUMNS)
    lookback = max(1, int(max_lookback))
    start_index = max(0, current_index - lookback)

    current_signal_active = _resolve_signal_value(df, current_index, signal_column)
    if not current_signal_active:
        return None

    for idx in range(current_index - 1, start_index - 1, -1):
        if not _resolve_signal_value(df, idx, signal_column):
            continue
        if trade_open_column and _resolve_trade_opened(df, idx, trade_open_column):
            continue
        direction = _extract_direction(df, idx)
        return {
            "missed_index": int(idx),
            "current_index": int(current_index),
            "signal_column": signal_column,
            "trade_opened_column": trade_open_column,
            "signal_active": True,
            "direction": direction,
            "signal_row": df.loc[idx].to_dict(),
            "current_row": df.loc[current_index].to_dict(),
        }

    return None


def _find_first_column(df: pd.DataFrame, candidates: tuple[str, ...]) -> str | None:
    for name in candidates:
        if name in df.columns:
            return name
    return None


def _resolve_signal_value(df: pd.DataFrame, index: int, column: str) -> bool:
    value = df.at[index, column]
    if pd.isna(value):
        return False
    return bool(value)


def _resolve_trade_opened(df: pd.DataFrame, index: int, column: str) -> bool:
    value = df.at[index, column]
    if pd.isna(value):
        return False
    return bool(value)


def _extract_direction(df: pd.DataFrame, index: int) -> str | None:
    for column in _DIRECTION_COLUMNS:
        if column in df.columns:
            value = df.at[index, column]
            if pd.isna(value):
                return None
            return str(value)
    return None
