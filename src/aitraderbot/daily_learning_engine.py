from __future__ import annotations

import logging
import statistics
from collections import Counter
from typing import Any

logger = logging.getLogger(__name__)


def analyze_daily_performance(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Enhanced daily performance analysis.

    Now analyzes:
    - Signal success/failure patterns
    - Per-regime/session performance
    - TP miss patterns (trades that almost hit TP)
    - Optimal TP/SL multiplier recommendations
    - Direction-specific performance
    """
    success_patterns = extract_success_patterns(trades)
    failure_patterns = extract_failure_patterns(trades)
    regime_analysis = _analyze_regime_performance(trades)
    tp_miss_analysis = _analyze_tp_misses(trades)
    direction_analysis = _analyze_direction_performance(trades)
    parameter_suggestions = _suggest_parameter_adjustments(trades, tp_miss_analysis)

    return {
        "add_to_whitelist": success_patterns,
        "add_to_blacklist": failure_patterns,
        "regime_performance": regime_analysis,
        "tp_miss_analysis": tp_miss_analysis,
        "direction_performance": direction_analysis,
        "parameter_suggestions": parameter_suggestions,
    }


def apply_dynamic_adjustments(config: dict[str, Any], learnings: dict[str, Any]) -> dict[str, Any]:
    """Apply learned parameter adjustments from daily analysis.

    Now applies regime/session-specific adjustments and TP/SL tuning.
    """
    updated_config = config.copy()

    # Apply basic parameter updates
    for param, value in learnings.items():
        if param in ("add_to_whitelist", "add_to_blacklist",
                     "regime_performance", "tp_miss_analysis",
                     "direction_performance", "parameter_suggestions"):
            continue  # Skip analysis data, only apply actual params
        updated_config[param] = value

    # Apply parameter suggestions from analysis
    suggestions = learnings.get("parameter_suggestions", {})
    if suggestions:
        logger.info("Gunluk ogrenme: %d parametre onerisi uygulaniyor", len(suggestions))
        for param, value in suggestions.items():
            if param in updated_config:
                old_val = updated_config[param]
                updated_config[param] = value
                logger.info("  %s: %s -> %s", param, old_val, value)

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
    regime_perf = learnings.get("regime_performance", {})
    tp_miss = learnings.get("tp_miss_analysis", {})
    dir_perf = learnings.get("direction_performance", {})
    suggestions = learnings.get("parameter_suggestions", {})

    lines = ["GUNLUK OGRENME OZETI"]
    if whitelist:
        lines.append(f"Guclu setup'lar: {', '.join(whitelist)}")
    if blacklist:
        lines.append(f"Zayif setup'lar: {', '.join(blacklist)}")

    # Regime performance
    if regime_perf:
        lines.append("\nREJIM PERFORMANSI:")
        for key, data in regime_perf.items():
            wr = data.get("win_rate", 0)
            total = data.get("total", 0)
            if total >= 2:
                emoji = "+" if wr >= 0.5 else "-"
                lines.append(f"  {emoji} {key}: %{wr*100:.0f} ({total} islem)")

    # TP miss analysis
    miss_rate = tp_miss.get("overall_miss_rate", 0)
    if miss_rate > 0:
        lines.append(f"\nTP KACIRMA: %{miss_rate*100:.0f} (TP'ye yaklasip donenlerin orani)")
        avg_mfe = tp_miss.get("avg_miss_mfe", 0)
        if avg_mfe > 0:
            lines.append(f"  Ort. MFE (kaciranlar): %{avg_mfe*100:.0f}")

    # Direction performance
    if dir_perf:
        lines.append("\nYON PERFORMANSI:")
        for direction, data in dir_perf.items():
            wr = data.get("win_rate", 0)
            total = data.get("total", 0)
            avg_profit = data.get("avg_profit", 0)
            if total >= 1:
                lines.append(f"  {direction.upper()}: %{wr*100:.0f} ({total} islem, ort: {avg_profit:+.1f} pip)")

    # Parameter suggestions
    if suggestions:
        lines.append("\nPARAMETRE ONERILERI:")
        for param, value in suggestions.items():
            lines.append(f"  {param}: {value}")

    return "\n".join(lines)


def _analyze_regime_performance(trades: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Analyze performance per market regime + session combination."""
    regime_data: dict[str, dict[str, int]] = {}
    for trade in trades:
        result = _normalize_result(trade)
        if result not in ("tp", "sl"):
            continue
        regime = trade.get("regime", trade.get("market_regime", "unknown"))
        session = trade.get("session", "unknown")
        key = f"{regime}|{session}"
        stats = regime_data.setdefault(key, {"tp": 0, "sl": 0, "total": 0})
        stats["total"] += 1
        stats[result] += 1

    result = {}
    for key, stats in regime_data.items():
        total = stats["total"]
        if total < 1:
            continue
        result[key] = {
            "total": total,
            "tp": stats["tp"],
            "sl": stats["sl"],
            "win_rate": stats["tp"] / total,
        }
    return result


def _analyze_tp_misses(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Analyze trades that nearly hit TP but reversed (TP misses).

    This is the KEY insight for fixing "TP olacak islemleri kaciyor" problem.
    """
    completed = [t for t in trades if _normalize_result(t) in ("tp", "sl")]
    if not completed:
        return {"overall_miss_rate": 0, "avg_miss_mfe": 0, "miss_count": 0}

    sl_trades = [t for t in completed if _normalize_result(t) == "sl"]
    # TP miss = SL trade that reached >= 50% of TP distance
    misses = [
        t for t in sl_trades
        if t.get("max_favorable_excursion", t.get("peak_progress", 0)) >= 0.5
    ]
    severe_misses = [
        t for t in sl_trades
        if t.get("max_favorable_excursion", t.get("peak_progress", 0)) >= 0.75
    ]

    miss_rate = len(misses) / len(completed) if completed else 0
    miss_mfe_values = [
        t.get("max_favorable_excursion", t.get("peak_progress", 0))
        for t in misses if t.get("max_favorable_excursion", t.get("peak_progress", 0)) > 0
    ]
    avg_miss_mfe = statistics.mean(miss_mfe_values) if miss_mfe_values else 0

    return {
        "overall_miss_rate": round(miss_rate, 3),
        "avg_miss_mfe": round(avg_miss_mfe, 3),
        "miss_count": len(misses),
        "severe_miss_count": len(severe_misses),
        "total_trades": len(completed),
    }


def _analyze_direction_performance(trades: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Analyze performance per trade direction (long vs short)."""
    dir_data: dict[str, list[dict]] = {"long": [], "short": []}
    for trade in trades:
        result = _normalize_result(trade)
        if result not in ("tp", "sl"):
            continue
        direction = trade.get("direction", trade.get("trade_type", "")).lower()
        if direction in ("long", "short"):
            dir_data[direction].append(trade)

    result = {}
    for direction, dir_trades in dir_data.items():
        if not dir_trades:
            continue
        tp_count = sum(1 for t in dir_trades if _normalize_result(t) == "tp")
        total = len(dir_trades)
        profits = [
            t.get("profit_pips", t.get("pip_change", 0))
            for t in dir_trades
        ]
        avg_profit = statistics.mean(profits) if profits else 0

        result[direction] = {
            "total": total,
            "tp": tp_count,
            "sl": total - tp_count,
            "win_rate": tp_count / total if total > 0 else 0,
            "avg_profit": round(avg_profit, 1),
        }
    return result


def _suggest_parameter_adjustments(
    trades: list[dict[str, Any]],
    tp_miss_analysis: dict[str, Any],
) -> dict[str, Any]:
    """Generate specific parameter adjustment suggestions based on daily data.

    This is where the daily learning engine turns analysis into ACTION.
    """
    suggestions: dict[str, Any] = {}
    completed = [t for t in trades if _normalize_result(t) in ("tp", "sl")]
    if len(completed) < 3:
        return suggestions

    tp_count = sum(1 for t in completed if _normalize_result(t) == "tp")
    win_rate = tp_count / len(completed) if completed else 0.5

    # 1. Adjust confidence threshold based on daily win rate
    if win_rate >= 0.65 and len(completed) >= 5:
        suggestions["min_confidence_adjustment"] = -3  # Lower threshold (more trades)
    elif win_rate < 0.35 and len(completed) >= 5:
        suggestions["min_confidence_adjustment"] = +5  # Higher threshold (fewer, better trades)

    # 2. If TP miss rate is high, suggest trailing stop adjustments
    miss_rate = tp_miss_analysis.get("overall_miss_rate", 0)
    if miss_rate > 0.15:
        suggestions["trailing_activation_reduction"] = 0.05  # Trail 5% earlier
        suggestions["profit_lock_increase"] = 0.05  # Lock 5% more profit
        logger.info(
            "Gunluk ogrenme: TP kacirma orani %%.1f - trailing erken aktive edilecek",
            miss_rate * 100,
        )

    # 3. Analyze average duration of winning vs losing trades
    tp_durations = [
        t.get("duration_minutes", t.get("duration_min", 0))
        for t in completed if _normalize_result(t) == "tp" and t.get("duration_minutes", t.get("duration_min", 0)) > 0
    ]
    sl_durations = [
        t.get("duration_minutes", t.get("duration_min", 0))
        for t in completed if _normalize_result(t) == "sl" and t.get("duration_minutes", t.get("duration_min", 0)) > 0
    ]
    if tp_durations and sl_durations:
        avg_tp_dur = statistics.mean(tp_durations)
        avg_sl_dur = statistics.mean(sl_durations)
        if avg_sl_dur > avg_tp_dur * 1.5:
            # Losing trades take much longer than winning ones
            # Suggest shorter time limit to cut losers faster
            suggestions["time_limit_reduction_pct"] = 0.10  # Reduce 10%
            logger.info(
                "Gunluk ogrenme: SL islemleri (%.1f dk) TP'den (%.1f dk) daha uzun - sure siniri azaltilacak",
                avg_sl_dur, avg_tp_dur,
            )

    # 4. Analyze TP/SL multiplier effectiveness
    tp_trades = [t for t in completed if _normalize_result(t) == "tp"]
    if tp_trades:
        tp_mults = [t.get("ai_tp_multiplier", 1.0) for t in tp_trades if t.get("ai_tp_multiplier")]
        if tp_mults and len(tp_mults) >= 3:
            avg_winning_tp_mult = statistics.mean(tp_mults)
            if avg_winning_tp_mult != 1.0:
                suggestions["recommended_tp_multiplier"] = round(avg_winning_tp_mult, 2)

    return suggestions


def _build_signal_stats(trades: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    counts: dict[str, Counter[str]] = {}
    for trade in trades:
        result = _normalize_result(trade)
        if result not in {"tp", "sl"}:
            continue
        signals = _normalize_signals(trade.get("signals", trade.get("active_signals")))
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
