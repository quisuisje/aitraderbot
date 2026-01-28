from __future__ import annotations

from itertools import combinations

import pandas as pd


def get_combination_score(signals: dict, history_df: pd.DataFrame) -> float:
    active = [name.strip().lower() for name, enabled in signals.items() if enabled]
    if len(active) < 2:
        return 100.0
    if history_df is None or history_df.empty:
        return 100.0
    combo_stats = _build_combo_stats(history_df)
    combo_key = "+".join(sorted(active))
    stats = combo_stats.get(combo_key)
    if not stats or stats["total"] == 0:
        return 100.0
    return max(0.0, min(100.0, stats["tp"] / stats["total"] * 100))


def calculate_combo_bonus(combo_score: float) -> float:
    combo_score = max(0.0, min(combo_score, 100.0))
    return min(30.0, combo_score * 0.33)


def _build_combo_stats(history_df: pd.DataFrame) -> dict[str, dict[str, int]]:
    stats: dict[str, dict[str, int]] = {}
    if "signals" not in history_df.columns or "result" not in history_df.columns:
        return stats
    for _, row in history_df.iterrows():
        result = str(row.get("result", "")).lower()
        if result not in {"tp", "sl"}:
            continue
        signals = _parse_signals(row.get("signals"))
        if len(signals) < 2:
            continue
        for combo in combinations(sorted(signals), 2):
            key = "+".join(combo)
            bucket = stats.setdefault(key, {"total": 0, "tp": 0, "sl": 0})
            bucket["total"] += 1
            bucket[result] += 1
    return stats


def _parse_signals(raw_signals) -> list[str]:
    if isinstance(raw_signals, (list, tuple)):
        return [str(signal).strip().lower() for signal in raw_signals if str(signal).strip()]
    if not raw_signals:
        return []
    return [signal.strip().lower() for signal in str(raw_signals).split(",") if signal.strip()]
