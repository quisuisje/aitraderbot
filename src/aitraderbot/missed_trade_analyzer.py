from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

DEFAULT_MISSED_TRADES_PATH = Path("missed_trades.csv")
DEFAULT_HISTORICAL_PRICE_PATH = Path("historical_price.csv")


@dataclass(frozen=True)
class MissedTradeAnalysis:
    total_missed: int
    actually_tp_total: int
    missed_today: int
    actually_tp_today: int
    actually_tp_by_reason: dict[str, int]
    average_shortfall_by_reason: dict[str, float]
    most_blocking_filter: str | None


def analyze_missed_trades(
    missed_path: Path | str = DEFAULT_MISSED_TRADES_PATH,
    historical_path: Path | str = DEFAULT_HISTORICAL_PRICE_PATH,
    lookahead_minutes: int = 10,
    min_tp_score: float = 85.0,
    min_signal_score: float = 85.0,
) -> dict[str, Any]:
    missed_df = _load_csv(Path(missed_path))
    history_df = _load_csv(Path(historical_path))

    if missed_df.empty or history_df.empty:
        analysis = MissedTradeAnalysis(
            total_missed=0,
            actually_tp_total=0,
            missed_today=0,
            actually_tp_today=0,
            actually_tp_by_reason={},
            average_shortfall_by_reason={},
            most_blocking_filter=None,
        )
        return analysis.__dict__

    missed_df = _normalize_missed_trades(missed_df)
    history_df = _normalize_history_prices(history_df)
    if missed_df.empty or history_df.empty:
        return MissedTradeAnalysis(
            total_missed=0,
            actually_tp_total=0,
            missed_today=0,
            actually_tp_today=0,
            actually_tp_by_reason={},
            average_shortfall_by_reason={},
            most_blocking_filter=None,
        ).__dict__

    history_times = history_df["timestamp"].tolist()
    history_prices = history_df["price"].tolist()
    lookahead = timedelta(minutes=lookahead_minutes)

    now_date = datetime.now(timezone.utc).date()
    actually_tp_by_reason: dict[str, int] = {}
    shortfalls: dict[str, list[float]] = {}
    actually_tp_total = 0
    actually_tp_today = 0
    missed_today = 0

    for _, row in missed_df.iterrows():
        timestamp = row["timestamp"]
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        if timestamp.date() == now_date:
            missed_today += 1

        entry_price = row.get("price")
        if entry_price is None or pd.isna(entry_price):
            continue

        tp_price = _resolve_tp_price(row, entry_price)
        if tp_price is None or pd.isna(tp_price):
            continue

        direction = _resolve_trade_direction(row, entry_price, tp_price)
        if direction is None:
            continue

        start_time = timestamp
        end_time = timestamp + lookahead
        window_prices = _slice_window_prices(history_times, history_prices, start_time, end_time)
        if not window_prices:
            continue

        actually_tp = _did_reach_tp(direction, tp_price, window_prices)
        if not actually_tp:
            continue

        actually_tp_total += 1
        if timestamp.date() == now_date:
            actually_tp_today += 1

        reason = str(row.get("why_skipped") or "unknown")
        actually_tp_by_reason[reason] = actually_tp_by_reason.get(reason, 0) + 1

        if reason == "low_tp_score":
            tp_score = _coerce_float(row.get("tp_score"))
            if tp_score is not None:
                shortfalls.setdefault(reason, []).append(max(0.0, min_tp_score - tp_score))
        elif reason == "low_signal_score":
            signal_score = _coerce_float(row.get("signal_score"))
            if signal_score is not None:
                shortfalls.setdefault(reason, []).append(max(0.0, min_signal_score - signal_score))

    average_shortfall_by_reason = {
        reason: float(sum(values) / len(values)) if values else 0.0
        for reason, values in shortfalls.items()
    }
    most_blocking_filter = None
    if actually_tp_by_reason:
        most_blocking_filter = max(actually_tp_by_reason, key=actually_tp_by_reason.get)

    analysis = MissedTradeAnalysis(
        total_missed=int(len(missed_df)),
        actually_tp_total=actually_tp_total,
        missed_today=missed_today,
        actually_tp_today=actually_tp_today,
        actually_tp_by_reason=actually_tp_by_reason,
        average_shortfall_by_reason=average_shortfall_by_reason,
        most_blocking_filter=most_blocking_filter,
    )
    return analysis.__dict__


def suggest_threshold_adjustments(
    missed_stats: dict[str, Any] | None = None,
    current_thresholds: dict[str, float] | None = None,
) -> dict[str, float]:
    if missed_stats is None:
        missed_stats = analyze_missed_trades()

    if current_thresholds is None:
        current_thresholds = {
            "min_tp_score": 85.0,
            "min_signal_score": 85.0,
        }

    shortfalls = missed_stats.get("average_shortfall_by_reason", {})
    tp_shortfall = float(shortfalls.get("low_tp_score", 0.0) or 0.0)
    signal_shortfall = float(shortfalls.get("low_signal_score", 0.0) or 0.0)

    return {
        "min_tp_score": _adjust_threshold(current_thresholds.get("min_tp_score", 85.0), tp_shortfall),
        "min_signal_score": _adjust_threshold(
            current_thresholds.get("min_signal_score", 85.0),
            signal_shortfall,
        ),
    }


def update_config_thresholds(config_path: Path | str, new_thresholds: dict[str, float]) -> dict[str, float]:
    path = Path(config_path)
    if not path.exists():
        return {}

    data = _read_yaml(path)
    filters = data.get("filters", {}) or {}
    updated: dict[str, float] = {}
    for key, value in new_thresholds.items():
        if value is None:
            continue
        current_value = _coerce_float(filters.get(key))
        if current_value is None:
            current_value = float(value)
        if float(value) < float(current_value):
            filters[key] = float(value)
            updated[key] = float(value)
        else:
            updated[key] = float(current_value)

    data["filters"] = filters
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return updated


def _load_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except (OSError, pd.errors.ParserError):
        return pd.DataFrame()


def _normalize_missed_trades(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    timestamp_col = _find_column(df, ["timestamp", "time", "datetime"])
    if not timestamp_col:
        return pd.DataFrame()
    df = df.copy()
    df["timestamp"] = pd.to_datetime(df[timestamp_col], errors="coerce", utc=True)
    df = df.dropna(subset=["timestamp"])
    price_col = _find_column(df, ["price", "entry_price", "open_price"])
    if price_col:
        df["price"] = pd.to_numeric(df[price_col], errors="coerce")
    else:
        df["price"] = pd.NA
    return df


def _normalize_history_prices(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    timestamp_col = _find_column(df, ["timestamp", "time", "datetime"])
    price_col = _find_column(df, ["price", "close", "bid", "ask"])
    if not timestamp_col or not price_col:
        return pd.DataFrame()
    df = df.copy()
    df["timestamp"] = pd.to_datetime(df[timestamp_col], errors="coerce", utc=True)
    df["price"] = pd.to_numeric(df[price_col], errors="coerce")
    df = df.dropna(subset=["timestamp", "price"])
    df = df.sort_values("timestamp")
    return df[["timestamp", "price"]]


def _find_column(df: pd.DataFrame, candidates: list[str]) -> str | None:
    lower_map = {col.lower(): col for col in df.columns}
    for candidate in candidates:
        if candidate.lower() in lower_map:
            return lower_map[candidate.lower()]
    return None


def _resolve_tp_price(row: pd.Series, entry_price: float) -> float | None:
    tp_col = _find_column(row.to_frame().T, ["tp_price", "tp_target", "tp", "take_profit", "tp_level"])
    if tp_col:
        tp_value = _coerce_float(row.get(tp_col))
        if tp_value is not None:
            return tp_value
    tp_distance_col = _find_column(row.to_frame().T, ["tp_distance", "tp_pips", "tp_points"])
    tp_distance = _coerce_float(row.get(tp_distance_col)) if tp_distance_col else None
    if tp_distance is None:
        return None
    direction = _resolve_trade_direction(row, entry_price, None)
    if direction == "long":
        return entry_price + tp_distance
    if direction == "short":
        return entry_price - tp_distance
    return None


def _resolve_trade_direction(row: pd.Series, entry_price: float, tp_price: float | None) -> str | None:
    direction_col = _find_column(row.to_frame().T, ["direction", "side", "trade_direction", "position"])
    if direction_col:
        direction = str(row.get(direction_col, "")).strip().lower()
        if direction in {"long", "buy"}:
            return "long"
        if direction in {"short", "sell"}:
            return "short"
    if tp_price is None:
        return None
    return "long" if tp_price >= entry_price else "short"


def _slice_window_prices(
    times: list[pd.Timestamp],
    prices: list[float],
    start: datetime,
    end: datetime,
) -> list[float]:
    return [price for time, price in zip(times, prices) if start <= time.to_pydatetime() <= end]


def _did_reach_tp(direction: str, tp_price: float, window_prices: list[float]) -> bool:
    if not window_prices:
        return False
    if direction == "long":
        return max(window_prices) >= tp_price
    return min(window_prices) <= tp_price


def _adjust_threshold(current: float, average_shortfall: float) -> float:
    if average_shortfall <= 0:
        return float(current)
    max_delta = 3.0
    min_floor = 70.0
    delta = min(average_shortfall * 0.5, max_delta)
    return max(min_floor, float(current) - delta)


def _coerce_float(value: Any) -> float | None:
    try:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}
