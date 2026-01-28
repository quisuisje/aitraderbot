from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

HEATMAP_STATE_PATH = Path("signal_heatmap_state.json")
HEATMAP_OUTPUT_PATH = Path("signal_heatmap.json")


@dataclass(frozen=True)
class HeatmapAdjustment:
    adjusted_score: float
    reason: str


def record_signal_outcome(signals: list[str], result: str, timestamp: datetime) -> None:
    if result not in {"tp", "sl"}:
        return
    normalized = [signal.lower() for signal in signals if signal]
    if not normalized:
        return

    state = _load_state()
    trade_date = timestamp.date()
    if state.get("date") and state["date"] != trade_date.isoformat():
        _finalize_heatmap(state)
        state = {"date": trade_date.isoformat(), "counts": {}}
    elif not state.get("date"):
        state["date"] = trade_date.isoformat()

    hour_key = timestamp.strftime("%H:00")
    hour_bucket = state.setdefault("counts", {}).setdefault(hour_key, {})

    for signal in normalized:
        stats = hour_bucket.setdefault(signal, {"tp": 0, "sl": 0})
        stats[result] += 1

    _save_state(state)


def adjust_score_with_heatmap(score: float, signals: list[str], timestamp: datetime | None = None) -> HeatmapAdjustment:
    if not signals:
        return HeatmapAdjustment(adjusted_score=score, reason="")
    heatmap = _load_heatmap()
    if not heatmap:
        return HeatmapAdjustment(adjusted_score=score, reason="")

    current = timestamp or datetime.now(timezone.utc)
    hour_key = current.strftime("%H:00")
    hour_bucket = heatmap.get(hour_key, {})
    if not hour_bucket:
        return HeatmapAdjustment(adjusted_score=score, reason="")

    win_rates = []
    for signal in signals:
        win_rate = hour_bucket.get(signal.lower())
        if isinstance(win_rate, (int, float)):
            win_rates.append(float(win_rate))
    if not win_rates:
        return HeatmapAdjustment(adjusted_score=score, reason="")

    avg_rate = sum(win_rates) / len(win_rates)
    multiplier = 0.5 + avg_rate
    adjusted = score * multiplier
    reason = f"Heatmap boost {multiplier:.2f}x"
    return HeatmapAdjustment(adjusted_score=adjusted, reason=reason)


def finalize_daily_heatmap(reference_date: date | None = None) -> None:
    state = _load_state()
    if not state.get("date"):
        return
    if reference_date and state["date"] != reference_date.isoformat():
        return
    _finalize_heatmap(state)
    _save_state({"date": None, "counts": {}})


def _finalize_heatmap(state: dict) -> None:
    counts = state.get("counts", {})
    heatmap: dict[str, dict[str, float]] = {}
    for hour, signals in counts.items():
        hour_stats = {}
        for signal, values in signals.items():
            tp = values.get("tp", 0)
            sl = values.get("sl", 0)
            total = tp + sl
            if total == 0:
                continue
            hour_stats[signal] = tp / total
        if hour_stats:
            heatmap[hour] = hour_stats
    HEATMAP_OUTPUT_PATH.write_text(json.dumps(heatmap, indent=2), encoding="utf-8")


def _load_state() -> dict:
    if not HEATMAP_STATE_PATH.exists():
        return {"date": None, "counts": {}}
    try:
        data = json.loads(HEATMAP_STATE_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"date": None, "counts": {}}
    if not isinstance(data, dict):
        return {"date": None, "counts": {}}
    data.setdefault("date", None)
    data.setdefault("counts", {})
    return data


def _save_state(state: dict) -> None:
    HEATMAP_STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _load_heatmap() -> dict:
    if not HEATMAP_OUTPUT_PATH.exists():
        return {}
    try:
        data = json.loads(HEATMAP_OUTPUT_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}
