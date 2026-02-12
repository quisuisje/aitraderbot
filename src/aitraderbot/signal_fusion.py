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
    # Increased bonus for high-quality combinations
    if combo_score >= 80:
        return min(35.0, combo_score * 0.40)  # High WR combos get extra bonus
    return min(30.0, combo_score * 0.33)


# Power combos: specific signal combinations that are statistically very strong
# These get an extra bonus when detected, regardless of historical data
POWER_COMBOS = {
    # Trend + momentum + confirmation combos
    frozenset({"macd cross", "adx trend", "ema align"}): 5.0,
    frozenset({"ichimoku", "macd cross", "volume"}): 6.0,
    frozenset({"obv div", "reversal pattern", "bollinger"}): 7.0,
    frozenset({"ichimoku", "ema align", "adx trend"}): 5.0,
    frozenset({"fvg", "macd cross", "volume"}): 5.0,
    frozenset({"tk cross", "macd cross"}): 5.0,
    frozenset({"obv div", "williams", "stochastic"}): 6.0,
    frozenset({"reversal pattern", "stochastic", "bollinger"}): 5.0,
    frozenset({"ichimoku", "obv div"}): 5.0,
}


def get_power_combo_bonus(active_signals: list[str]) -> float:
    """Check if active signals form a power combo and return bonus."""
    if len(active_signals) < 2:
        return 0.0
    active_lower = {s.lower() for s in active_signals}
    best_bonus = 0.0
    for combo_set, bonus in POWER_COMBOS.items():
        if combo_set.issubset(active_lower):
            best_bonus = max(best_bonus, bonus)
    return best_bonus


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
