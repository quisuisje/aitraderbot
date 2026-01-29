from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .indicators import IndicatorSignals

TRADE_HISTORY_PATH = Path("trade_history.csv")
PERFORMANCE_PATH = Path("performance.json")
WEIGHTS_PATH = Path("signal_weights.json")

SIGNAL_KEYS = ("fvg", "stochastic", "bollinger", "volume", "breakout")
BASE_WEIGHTS = {
    "fvg": 1.0,
    "stochastic": 1.0,
    "bollinger": 1.0,
    "volume": 1.0,
    "breakout": 1.0,
}
MIN_WEIGHT = 0.2
MAX_WEIGHT = 2.0
MAX_HISTORY = 100


def calculate_signal_weights(history: list[dict[str, Any]]) -> dict[str, float]:
    recent = history[-MAX_HISTORY:]
    weights = BASE_WEIGHTS.copy()
    for signal_name, base_weight in BASE_WEIGHTS.items():
        relevant = [
            trade
            for trade in recent
            if trade.get("signals", {}).get(signal_name)
            and trade.get("tp_result") in {"tp", "sl"}
        ]
        if not relevant:
            continue
        success_count = sum(1 for trade in relevant if trade.get("tp_result") == "tp")
        success_rate = success_count / len(relevant)
        new_weight = base_weight * (0.5 + success_rate)
        weights[signal_name] = _clamp_weight(new_weight)
    return weights


def score_signals(signals: IndicatorSignals | dict[str, bool], weights: dict[str, float]) -> float:
    normalized = _normalize_signals(signals)
    total_possible = sum(weights.get(signal, BASE_WEIGHTS[signal]) for signal in SIGNAL_KEYS)
    if total_possible <= 0:
        return 0.0
    active_score = sum(
        weights.get(signal, BASE_WEIGHTS[signal]) for signal in SIGNAL_KEYS if normalized.get(signal, False)
    )
    score = (active_score / total_possible) * 100
    return max(0.0, min(score, 100.0))


def load_weights() -> dict[str, float]:
    if not WEIGHTS_PATH.exists():
        return BASE_WEIGHTS.copy()
    try:
        with WEIGHTS_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return BASE_WEIGHTS.copy()
    if isinstance(data, dict):
        raw_weights = data.get("weights", data)
        if isinstance(raw_weights, dict):
            weights = BASE_WEIGHTS.copy()
            for key in SIGNAL_KEYS:
                value = raw_weights.get(key)
                if isinstance(value, (int, float)):
                    weights[key] = _clamp_weight(float(value))
            return weights
    return BASE_WEIGHTS.copy()


def update_weights_periodically() -> dict[str, float]:
    history = _load_history()
    weights = calculate_signal_weights(history)
    payload = {
        "weights": weights,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "source": "adaptive_signal_scorer",
    }
    WEIGHTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with WEIGHTS_PATH.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    return weights


def get_top_signal(weights: dict[str, float]) -> tuple[str, float]:
    ordered = sorted(
        ((signal, weights.get(signal, BASE_WEIGHTS[signal])) for signal in SIGNAL_KEYS),
        key=lambda item: (-item[1], item[0]),
    )
    if not ordered:
        return "N/A", 0.0
    return ordered[0]


def _clamp_weight(value: float) -> float:
    return max(MIN_WEIGHT, min(value, MAX_WEIGHT))


def _normalize_signals(signals: IndicatorSignals | dict[str, bool]) -> dict[str, bool]:
    if isinstance(signals, IndicatorSignals):
        return {
            "fvg": bool(signals.fvg),
            "stochastic": bool(signals.stochastic),
            "bollinger": bool(signals.bollinger),
            "volume": bool(signals.volume),
            "breakout": bool(getattr(signals, "breakout", False)),
        }
    return {key: bool(signals.get(key, False)) for key in SIGNAL_KEYS}


def _load_history() -> list[dict[str, Any]]:
    if PERFORMANCE_PATH.exists():
        performance = _load_performance()
        trades = performance.get("trades", [])
        if isinstance(trades, list):
            return [_normalize_trade_entry(trade) for trade in trades]
    if TRADE_HISTORY_PATH.exists():
        return _load_trade_history()
    return []


def _load_performance() -> dict[str, Any]:
    try:
        with PERFORMANCE_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return {}
    if isinstance(data, list):
        return {"trades": data}
    if isinstance(data, dict):
        return data
    return {}


def _load_trade_history() -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    try:
        with TRADE_HISTORY_PATH.open("r", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                records.append(_normalize_trade_entry(row))
    except OSError:
        return []
    return records


def _normalize_trade_entry(entry: dict[str, Any]) -> dict[str, Any]:
    signals = _extract_signals(entry)
    tp_result = _extract_result(entry)
    return {
        "timestamp": entry.get("timestamp") or entry.get("time"),
        "signals": signals,
        "tp_result": tp_result,
        "tp_score": entry.get("tp_score"),
        "duration_min": entry.get("duration_min") or entry.get("tp_minutes"),
    }


def _extract_signals(entry: dict[str, Any]) -> dict[str, bool]:
    signals: dict[str, bool] = {key: False for key in SIGNAL_KEYS}
    raw_signals = entry.get("signals")
    if isinstance(raw_signals, dict):
        for key in SIGNAL_KEYS:
            signals[key] = bool(raw_signals.get(key))
        return signals
    if isinstance(raw_signals, str):
        normalized = {item.strip().lower() for item in raw_signals.split(",") if item.strip()}
        for key in SIGNAL_KEYS:
            signals[key] = key in normalized
    for key in SIGNAL_KEYS:
        if key in entry:
            signals[key] = _parse_bool(entry.get(key))
    return signals


def _extract_result(entry: dict[str, Any]) -> str | None:
    raw = entry.get("tp_result") or entry.get("result")
    if raw is None:
        return None
    value = str(raw).strip().lower()
    if value in {"tp", "sl"}:
        return value
    return None


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    value_str = str(value).strip().lower()
    return value_str in {"1", "true", "yes", "y", "t"}
