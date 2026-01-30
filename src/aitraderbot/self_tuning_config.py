from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path("config.yaml")
DEFAULT_MISSED_TRADES_PATH = Path("missed_trades.csv")


@dataclass
class ConfigSnapshot:
    min_tp_score: float = 25.0
    min_signal_score: float = 25.0
    max_tp_minutes: int = 10
    rr_ratio: float = 2.0
    signal_weight_adjustment_rate: float = 0.1


def load_missed_trades(path: Path | str = DEFAULT_MISSED_TRADES_PATH) -> pd.DataFrame:
    file_path = Path(path)
    if not file_path.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(file_path)
    except (OSError, pd.errors.ParserError):
        return pd.DataFrame()


def optimize_config_from_performance(
    trade_history: pd.DataFrame | list[dict[str, Any]],
    missed_trades: pd.DataFrame | list[dict[str, Any]],
) -> dict[str, dict[str, float]]:
    current = _load_current_config(DEFAULT_CONFIG_PATH)
    history_df = _normalize_trade_history(trade_history)
    missed_df = _normalize_missed_trades(missed_trades)

    updated = ConfigSnapshot(**current.__dict__)

    updated.min_tp_score = _adjust_min_tp_score(updated.min_tp_score, missed_df)
    updated.min_signal_score = _adjust_min_signal_score(updated.min_signal_score, history_df)
    updated.max_tp_minutes = _adjust_max_tp_minutes(updated.max_tp_minutes, history_df)
    updated.rr_ratio = _adjust_rr_ratio(updated.rr_ratio, history_df)
    updated.signal_weight_adjustment_rate = _adjust_signal_weight_rate(
        updated.signal_weight_adjustment_rate,
        history_df,
    )

    return {
        "filters": {
            "min_tp_score": updated.min_tp_score,
            "min_signal_score": updated.min_signal_score,
            "max_tp_minutes": updated.max_tp_minutes,
        },
        "risk": {
            "rr_ratio": updated.rr_ratio,
        },
        "learning": {
            "signal_weight_adjustment_rate": updated.signal_weight_adjustment_rate,
        },
    }


def apply_config_updates(new_config: dict[str, dict[str, float]], config_path: str = "config.yaml") -> str:
    path = Path(config_path)
    if not path.exists():
        logger.warning("Config file not found: %s", path)
        return ""

    data = _read_yaml(path)
    backup_path = path.with_name(f"config_{datetime.now(timezone.utc).strftime('%Y%m%d')}.yaml")
    try:
        shutil.copy2(path, backup_path)
    except OSError as exc:
        logger.warning("Failed to create config backup: %s", exc)

    changes = []
    for section, updates in new_config.items():
        if not isinstance(updates, dict):
            continue
        section_data = data.get(section, {}) or {}
        for key, value in updates.items():
            if value is None:
                continue
            previous = section_data.get(key)
            if _values_equal(previous, value):
                continue
            section_data[key] = value
            changes.append((section, key, previous, value))
        data[section] = section_data

    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    message = _format_changes(changes)
    if message:
        logger.info("\n%s", message)
    return message


def _load_current_config(path: Path) -> ConfigSnapshot:
    if not path.exists():
        return ConfigSnapshot()
    data = _read_yaml(path)
    filters = data.get("filters", {}) or {}
    risk = data.get("risk", {}) or {}
    learning = data.get("learning", {}) or {}
    return ConfigSnapshot(
        min_tp_score=_coerce_float(filters.get("min_tp_score"), 85.0),
        min_signal_score=int(_coerce_float(filters.get("min_signal_score"), 85.0)),
        max_tp_minutes=int(_coerce_float(filters.get("max_tp_minutes"), 10.0)),
        rr_ratio=_coerce_float(risk.get("rr_ratio"), 2.0),
        signal_weight_adjustment_rate=_coerce_float(
            learning.get("signal_weight_adjustment_rate"),
            0.1,
        ),
    )


def _adjust_min_tp_score(current: float, missed_df: pd.DataFrame) -> float:
    if missed_df.empty:
        return current
    tp_scores = pd.to_numeric(missed_df.get("tp_score"), errors="coerce")
    if tp_scores is None:
        return current
    passed = tp_scores[tp_scores >= current]
    if len(passed) >= 5 and len(passed) >= 0.4 * len(missed_df):
        return max(15.0, current - 2.0)
    return current


def _adjust_min_signal_score(current: float, history_df: pd.DataFrame) -> float:
    if history_df.empty:
        return current
    sl_trades = history_df[history_df["result"] == "sl"]
    if sl_trades.empty:
        return current
    signal_scores = sl_trades["confidence_score"]
    low_scores = signal_scores[signal_scores < current]
    if len(low_scores) >= 3 and len(low_scores) >= 0.6 * len(sl_trades):
        return min(95.0, current + 2.0)
    return current


def _adjust_max_tp_minutes(current: int, history_df: pd.DataFrame) -> int:
    if history_df.empty or "tp_minutes" not in history_df.columns:
        return current
    tp_trades = history_df[history_df["result"] == "tp"]
    if tp_trades.empty:
        return current
    avg_tp_minutes = tp_trades["tp_minutes"].mean()
    if pd.isna(avg_tp_minutes):
        return current
    if float(avg_tp_minutes) > float(current):
        return max(5, current - 1)
    return current


def _adjust_rr_ratio(current: float, history_df: pd.DataFrame) -> float:
    if history_df.empty:
        return current
    recent = history_df.tail(10)
    if recent.empty:
        return current
    tp_count = int((recent["result"] == "tp").sum())
    sl_count = int((recent["result"] == "sl").sum())
    total = tp_count + sl_count
    if total == 0:
        return current
    if tp_count == 0:
        return max(1.0, round(current - 0.1, 2))
    sl_ratio = sl_count / total
    if sl_ratio >= 0.7:
        return min(3.0, round(current + 0.1, 2))
    return current


def _adjust_signal_weight_rate(current: float, history_df: pd.DataFrame) -> float:
    if history_df.empty:
        return current
    recent = history_df.tail(20)
    if len(recent) < 10:
        return current
    recent_window = recent.tail(10)
    previous_window = recent.head(10)
    recent_rate = _tp_rate(recent_window)
    previous_rate = _tp_rate(previous_window)
    if recent_rate - previous_rate >= 0.1:
        return min(0.5, round(current + 0.02, 3))
    return current


def _tp_rate(window: pd.DataFrame) -> float:
    if window.empty:
        return 0.0
    results = window["result"]
    total = int(results.isin(["tp", "sl"]).sum())
    if total == 0:
        return 0.0
    tp_count = int((results == "tp").sum())
    return tp_count / total


def _normalize_trade_history(trade_history: pd.DataFrame | list[dict[str, Any]]) -> pd.DataFrame:
    if isinstance(trade_history, pd.DataFrame):
        df = trade_history.copy()
    else:
        df = pd.DataFrame(trade_history)
    if df.empty:
        return pd.DataFrame(columns=["result", "tp_minutes", "confidence_score"])
    df = df.copy()
    result_col = _find_column(df, ["result", "tp_sl_result"])
    if result_col:
        df["result"] = df[result_col].str.lower()
    else:
        df["result"] = ""
    score_col = _find_column(df, ["confidence_score", "signal_score"])
    if score_col:
        df["confidence_score"] = pd.to_numeric(df[score_col], errors="coerce")
    else:
        df["confidence_score"] = pd.NA
    if "tp_minutes" in df.columns:
        df["tp_minutes"] = pd.to_numeric(df["tp_minutes"], errors="coerce")
    else:
        df["tp_minutes"] = pd.NA
    timestamp_col = _find_column(df, ["timestamp", "time", "datetime"])
    if timestamp_col:
        df["timestamp"] = pd.to_datetime(df[timestamp_col], errors="coerce", utc=True)
        df = df.sort_values("timestamp")
    return df


def _normalize_missed_trades(missed_trades: pd.DataFrame | list[dict[str, Any]]) -> pd.DataFrame:
    if isinstance(missed_trades, pd.DataFrame):
        df = missed_trades.copy()
    else:
        df = pd.DataFrame(missed_trades)
    if df.empty:
        return pd.DataFrame()
    if "tp_score" in df.columns:
        df["tp_score"] = pd.to_numeric(df["tp_score"], errors="coerce")
    return df


def _find_column(df: pd.DataFrame, candidates: list[str]) -> str | None:
    available = {col.lower(): col for col in df.columns}
    for name in candidates:
        column = available.get(name.lower())
        if column:
            return column
    return None


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return yaml.safe_load(handle) or {}
    except (OSError, yaml.YAMLError):
        return {}


def _coerce_float(value: Any, fallback: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _values_equal(previous: Any, new_value: float) -> bool:
    try:
        return float(previous) == float(new_value)
    except (TypeError, ValueError):
        return False


def _format_changes(changes: list[tuple[str, str, Any, Any]]) -> str:
    if not changes:
        return ""
    lines = ["🧠 Config Optimized:"]
    for section, key, old, new in changes:
        emoji = _change_emoji(key)
        old_text = "N/A" if old is None else str(old)
        lines.append(f"{key}: {old_text} → {new} {emoji}")
    return "\n".join(lines)


def _change_emoji(key: str) -> str:
    return {
        "min_tp_score": "✅",
        "min_signal_score": "✅",
        "max_tp_minutes": "⏱️",
        "rr_ratio": "🔁",
        "signal_weight_adjustment_rate": "⚙️",
    }.get(key, "✅")
