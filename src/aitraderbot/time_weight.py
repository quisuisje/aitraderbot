from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

TRADE_HISTORY_PATH = Path("trade_history.csv")


@dataclass(frozen=True)
class TimeWeightAdjustment:
    multiplier: float
    reason: str


def get_time_weight_adjustment(
    signals: dict,
    history_df: pd.DataFrame | None,
    timestamp: datetime | None,
) -> TimeWeightAdjustment:
    if history_df is None or history_df.empty or timestamp is None:
        return TimeWeightAdjustment(multiplier=1.0, reason="")
    hour = timestamp.hour
    active_signals = [name.lower() for name, enabled in signals.items() if enabled]
    if not active_signals:
        return TimeWeightAdjustment(multiplier=1.0, reason="")
    multiplier = 1.0
    reasons = []
    for signal in active_signals:
        signal_history = _filter_history(history_df, signal, hour)
        if signal_history.empty:
            continue
        tp_rate = _calculate_tp_rate(signal_history)
        if tp_rate >= 0.85:
            multiplier *= 1.15
            reasons.append(f"{signal} +15%")
        elif tp_rate <= 0.65:
            multiplier *= 0.9
            reasons.append(f"{signal} -10%")
    reason = "Time-weight: " + ", ".join(reasons) if reasons else ""
    return TimeWeightAdjustment(multiplier=multiplier, reason=reason)


def load_trade_history() -> pd.DataFrame:
    if not TRADE_HISTORY_PATH.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(TRADE_HISTORY_PATH)
    except (OSError, ValueError):
        return pd.DataFrame()


def _filter_history(history_df: pd.DataFrame, signal: str, hour: int) -> pd.DataFrame:
    history_df = history_df.copy()
    if "signals" not in history_df.columns or "result" not in history_df.columns:
        return pd.DataFrame()
    history_df["signals"] = history_df["signals"].fillna("")
    filtered = history_df[
        (history_df["signals"].str.lower().str.contains(signal))
        & (history_df["result"].str.lower().isin(["tp", "sl"]))
    ]
    if "hour" in history_df.columns:
        filtered = filtered[filtered["hour"] == hour]
    return filtered


def _calculate_tp_rate(history_df: pd.DataFrame) -> float:
    total = len(history_df)
    if total == 0:
        return 0.0
    tp_count = sum(history_df["result"].str.lower() == "tp")
    return tp_count / total
