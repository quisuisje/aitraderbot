from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .indicators import IndicatorSignals

PERFORMANCE_PATH = Path("performance.json")
SIGNAL_COMBOS_PATH = Path("signal_combos.json")
BREAKOUT_EVENTS_PATH = Path("breakout_events.json")
BASE_WEIGHTS = {
    "fvg": 1.0,
    "stochastic": 0.8,
    "bollinger": 0.7,
    "volume": 0.5,
    "breakout": 0.9,
}
MIN_WEIGHT = 0.1
MAX_TRADES = 100


def record_trade_result(
    signals: IndicatorSignals | dict[str, bool],
    score: float,
    result: str,
    duration_min: float,
    timestamp: datetime | None = None,
    open_time: datetime | None = None,
) -> None:
    opened_at = open_time or timestamp or datetime.now(timezone.utc)
    entry = {
        "open_time": opened_at.isoformat(),
        "timestamp": (timestamp or datetime.now(timezone.utc)).isoformat(),
        "signals": _normalize_signals(signals),
        "score": float(score),
        "result": result,
        "duration_min": float(duration_min),
    }
    data = _load_performance()
    trades = data.setdefault("trades", [])
    trades.append(entry)
    _save_performance(data)
    if result in {"tp", "sl"}:
        record_signal_combo(signals, result)


def update_signal_weights() -> dict[str, float]:
    data = _load_performance()
    trades = data.get("trades", [])
    recent_trades = _filter_recent_trades(trades)
    weights = BASE_WEIGHTS.copy()

    for signal_name, base_weight in BASE_WEIGHTS.items():
        relevant = [
            trade
            for trade in recent_trades
            if trade.get("signals", {}).get(signal_name)
            and trade.get("result") not in {"open"}
        ]
        if not relevant:
            continue
        success_count = sum(1 for trade in relevant if trade.get("result") == "tp")
        success_rate = success_count / len(relevant)
        new_weight = base_weight + (success_rate - 0.5)
        weights[signal_name] = max(new_weight, MIN_WEIGHT)

    data["weights"] = weights
    data["weights_updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_performance(data)
    return weights


def get_dynamic_weights() -> dict[str, float]:
    data = _load_performance()
    stored_weights = data.get("weights")
    if isinstance(stored_weights, dict):
        merged = BASE_WEIGHTS.copy()
        for key, value in stored_weights.items():
            if key in merged and isinstance(value, (int, float)):
                merged[key] = max(float(value), MIN_WEIGHT)
        return merged
    return BASE_WEIGHTS.copy()


def _normalize_signals(signals: IndicatorSignals | dict[str, bool]) -> dict[str, bool]:
    from .indicators import IndicatorSignals

    if isinstance(signals, IndicatorSignals):
        payload = asdict(signals)
        for non_bool_key in ("atr", "ema_20", "ema_50", "volume_strength",
                             "trend_direction", "rsi_value", "price_momentum"):
            payload.pop(non_bool_key, None)
        return {key: bool(value) for key, value in payload.items()}
    return {key: bool(value) for key, value in signals.items()}


def record_breakout_event(event: dict[str, Any]) -> None:
    data = _load_breakout_events()
    data.append(event)
    _save_breakout_events(data)


def record_signal_combo(signals: IndicatorSignals | dict[str, bool], result: str) -> None:
    if result not in {"tp", "sl"}:
        return
    normalized = _normalize_signals(signals)
    active = [name for name, active in normalized.items() if active]
    if len(active) < 2:
        return
    combos = _build_signal_pairs(active)
    data = _load_signal_combos()
    combos_data = data.setdefault("combos", {})
    for combo in combos:
        stats = combos_data.setdefault(
            combo,
            {"total": 0, "tp": 0, "sl": 0, "win_rate": 0.0},
        )
        stats["total"] += 1
        stats[result] += 1
        stats["win_rate"] = stats["tp"] / stats["total"] if stats["total"] else 0.0
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    _save_signal_combos(data)


def get_top_signal_combos(max_count: int = 3, min_samples: int = 5) -> list[dict[str, Any]]:
    data = _load_signal_combos()
    combos_data = data.get("combos", {})
    if not isinstance(combos_data, dict):
        return []
    candidates = []
    for combo, stats in combos_data.items():
        if not isinstance(stats, dict):
            continue
        total = stats.get("total", 0)
        if total < min_samples:
            continue
        win_rate = float(stats.get("win_rate", 0.0))
        candidates.append(
            {
                "combo": combo,
                "win_rate": win_rate,
                "total": total,
            }
        )
    return sorted(candidates, key=lambda item: item["win_rate"], reverse=True)[:max_count]


def _build_signal_pairs(active_signals: list[str]) -> list[str]:
    normalized = sorted({signal.lower() for signal in active_signals})
    pairs = []
    for index, signal in enumerate(normalized):
        for next_signal in normalized[index + 1 :]:
            pairs.append(f"{signal}+{next_signal}")
    return pairs


def _filter_recent_trades(trades: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(trades) <= MAX_TRADES:
        return trades
    return trades[-MAX_TRADES:]


def _load_performance() -> dict[str, Any]:
    if not PERFORMANCE_PATH.exists():
        return {"trades": [], "weights": BASE_WEIGHTS.copy()}
    try:
        with PERFORMANCE_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return {"trades": [], "weights": BASE_WEIGHTS.copy()}
    if isinstance(data, list):
        return {"trades": data, "weights": BASE_WEIGHTS.copy()}
    if isinstance(data, dict):
        data.setdefault("trades", [])
        data.setdefault("weights", BASE_WEIGHTS.copy())
        return data
    return {"trades": [], "weights": BASE_WEIGHTS.copy()}


def _save_performance(data: dict[str, Any]) -> None:
    with PERFORMANCE_PATH.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)


def _load_signal_combos() -> dict[str, Any]:
    if not SIGNAL_COMBOS_PATH.exists():
        return {"combos": {}}
    try:
        with SIGNAL_COMBOS_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return {"combos": {}}
    if isinstance(data, dict):
        data.setdefault("combos", {})
        return data
    return {"combos": {}}


def _save_signal_combos(data: dict[str, Any]) -> None:
    with SIGNAL_COMBOS_PATH.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)


def _load_breakout_events() -> list[dict[str, Any]]:
    if not BREAKOUT_EVENTS_PATH.exists():
        return []
    try:
        with BREAKOUT_EVENTS_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError):
        return []
    if isinstance(data, list):
        return data
    return []


def _save_breakout_events(data: list[dict[str, Any]]) -> None:
    with BREAKOUT_EVENTS_PATH.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
