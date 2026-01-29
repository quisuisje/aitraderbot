from __future__ import annotations

from collections import Counter
from typing import Any


def analyze_daily_performance(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """
    - TP olan işlemlerde hangi setup'lar başarılıydı?
    - SL olanlarda ortak hatalar neydi?
    - Bu çıkarımlara göre strateji ayarları güncellenir.
    """
    success_patterns = extract_success_patterns(trades)
    failure_patterns = extract_failure_patterns(trades)
    return {
        "add_to_whitelist": success_patterns,
        "add_to_blacklist": failure_patterns,
    }


def apply_dynamic_adjustments(config: dict[str, Any], learnings: dict[str, Any]) -> dict[str, Any]:
    """
    Gün sonunda öğrenilenlere göre:
    - RSI eşiği
    - MACD eğimi
    - Min TP pips
    - Aktif göstergeler
    gibi parametreleri günceller.
    """
    updated_config = config.copy()
    for param, value in learnings.items():
        updated_config[param] = value
    return updated_config


def extract_success_patterns(trades: list[dict[str, Any]]) -> list[str]:
    stats = _build_signal_stats(trades)
    return [
        signal
        for signal, data in stats.items()
        if data["total"] >= 2 and data["tp_rate"] >= 0.6
    ]


def extract_failure_patterns(trades: list[dict[str, Any]]) -> list[str]:
    stats = _build_signal_stats(trades)
    return [
        signal
        for signal, data in stats.items()
        if data["total"] >= 2 and data["tp_rate"] <= 0.4
    ]


def build_learning_summary(learnings: dict[str, Any]) -> str:
    whitelist = learnings.get("add_to_whitelist", [])
    blacklist = learnings.get("add_to_blacklist", [])
    lines = ["📊 Günlük Öğrenme Özeti"]
    if whitelist:
        lines.append(f"✅ Güçlü setup'lar: {', '.join(whitelist)}")
    if blacklist:
        lines.append(f"⚠️ Zayıf setup'lar: {', '.join(blacklist)}")
    return "\n".join(lines)


def _build_signal_stats(trades: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    counts: dict[str, Counter[str]] = {}
    for trade in trades:
        result = _normalize_result(trade)
        if result not in {"tp", "sl"}:
            continue
        signals = _normalize_signals(trade.get("signals"))
        for signal in signals:
            stats = counts.setdefault(signal, Counter())
            stats["total"] += 1
            stats[result] += 1

    stats_payload: dict[str, dict[str, float]] = {}
    for signal, stat in counts.items():
        total = float(stat.get("total", 0))
        tp_count = float(stat.get("tp", 0))
        tp_rate = tp_count / total if total else 0.0
        stats_payload[signal] = {"total": total, "tp_rate": tp_rate}
    return stats_payload


def _normalize_result(trade: dict[str, Any]) -> str:
    for key in ("result", "tp_sl_result", "outcome"):
        value = trade.get(key)
        if value is None:
            continue
        return str(value).strip().lower()
    return ""


def _normalize_signals(raw_signals: Any) -> list[str]:
    if raw_signals is None:
        return []
    if isinstance(raw_signals, dict):
        return [name for name, active in raw_signals.items() if active]
    if isinstance(raw_signals, (list, tuple, set)):
        return [str(signal).strip() for signal in raw_signals if str(signal).strip()]
    if isinstance(raw_signals, str):
        prepared = raw_signals.replace("|", ",").replace("+", ",")
        return [signal.strip() for signal in prepared.split(",") if signal.strip()]
    return [str(raw_signals).strip()] if str(raw_signals).strip() else []
