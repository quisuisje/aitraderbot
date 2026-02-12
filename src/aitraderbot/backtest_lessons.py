"""Backtest Lessons - Extract and save actionable lessons from backtest results.

Analyzes completed backtest trades to extract condition-specific lessons
(regime + session + direction) that the AI brain can use during live trading.

Lessons include:
- Optimal TP/SL multipliers for each condition
- Win rate per condition
- Average duration
- TP miss patterns
- Notes and recommendations
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

LESSONS_PATH = Path("backtest_lessons.json")


def extract_and_save_lessons(trades: list[Any]) -> dict[str, Any]:
    """Extract lessons from backtest trades and save to disk.

    Args:
        trades: List of BacktestTrade objects from backtest_report.

    Returns:
        Dict with extracted lessons per condition.
    """
    if not trades:
        logger.info("Backtest lessons: Islem yok, ders cikarilmadi")
        return {}

    # Group trades by condition (regime + session + direction)
    conditions: dict[str, list[dict]] = defaultdict(list)
    broad_conditions: dict[str, list[dict]] = defaultdict(list)

    for trade in trades:
        regime = getattr(trade, "market_regime", "neutral")
        session = _detect_session_from_time(getattr(trade, "bar_time", datetime.now(timezone.utc)))
        direction = getattr(trade, "direction", "long")
        result = getattr(trade, "result", "timeout")
        profit_pips = getattr(trade, "profit_pips", 0.0)
        duration = getattr(trade, "duration_min", 0.0)
        atr = getattr(trade, "atr", 0.0)
        tp_price = getattr(trade, "tp_price", 0.0)
        sl_price = getattr(trade, "sl_price", 0.0)
        entry_price = getattr(trade, "entry_price", 0.0)
        signals = getattr(trade, "signals", [])
        confidence = getattr(trade, "confidence", 0.0)

        trade_data = {
            "result": result,
            "profit_pips": profit_pips,
            "duration": duration,
            "atr": atr,
            "tp_distance": abs(tp_price - entry_price),
            "sl_distance": abs(entry_price - sl_price),
            "signals": signals,
            "confidence": confidence,
            "direction": direction,
        }

        condition_key = f"{regime}|{session}|{direction}"
        broad_key = f"{regime}|{session}"
        conditions[condition_key].append(trade_data)
        broad_conditions[broad_key].append(trade_data)

    # Extract lessons per condition
    lessons: dict[str, Any] = {
        "extracted_at": datetime.now(timezone.utc).isoformat(),
        "total_trades": len(trades),
        "conditions": {},
    }

    for key, trade_list in conditions.items():
        lesson = _analyze_condition(key, trade_list)
        if lesson:
            lessons["conditions"][key] = lesson

    # Also extract broader lessons (regime + session, ignoring direction)
    for key, trade_list in broad_conditions.items():
        if key not in lessons["conditions"]:
            lesson = _analyze_condition(key, trade_list)
            if lesson:
                lessons["conditions"][key] = lesson

    # Save to disk
    try:
        with LESSONS_PATH.open("w", encoding="utf-8") as f:
            json.dump(lessons, f, ensure_ascii=False, indent=2)
        logger.info(
            "Backtest lessons kaydedildi: %d kosula ait dersler (%s)",
            len(lessons["conditions"]),
            LESSONS_PATH,
        )
    except Exception as exc:
        logger.warning("Backtest lessons kayit hatasi: %s", exc)

    return lessons


def _analyze_condition(key: str, trades: list[dict]) -> dict[str, Any] | None:
    """Analyze trades for a specific condition and extract lessons."""
    if len(trades) < 2:
        return None

    tp_count = sum(1 for t in trades if t["result"] == "tp")
    sl_count = sum(1 for t in trades if t["result"] == "sl")
    total_completed = tp_count + sl_count

    if total_completed == 0:
        return None

    win_rate = tp_count / total_completed

    # Calculate averages
    avg_duration = sum(t["duration"] for t in trades) / len(trades)
    avg_profit = sum(t["profit_pips"] for t in trades) / len(trades)

    # TP/SL distance analysis
    tp_distances = [t["tp_distance"] for t in trades if t["tp_distance"] > 0]
    sl_distances = [t["sl_distance"] for t in trades if t["sl_distance"] > 0]

    # Winning trades analysis
    winning_trades = [t for t in trades if t["result"] == "tp"]
    losing_trades = [t for t in trades if t["result"] == "sl"]

    avg_win_profit = (
        sum(t["profit_pips"] for t in winning_trades) / len(winning_trades)
        if winning_trades else 0
    )
    avg_loss_profit = (
        sum(t["profit_pips"] for t in losing_trades) / len(losing_trades)
        if losing_trades else 0
    )

    # Signal effectiveness
    signal_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "sl": 0, "total": 0})
    for t in trades:
        for sig in t.get("signals", []):
            signal_stats[sig]["total"] += 1
            if t["result"] == "tp":
                signal_stats[sig]["tp"] += 1
            elif t["result"] == "sl":
                signal_stats[sig]["sl"] += 1

    best_signals = []
    worst_signals = []
    for sig, stats in signal_stats.items():
        if stats["total"] >= 3:
            sig_wr = stats["tp"] / (stats["tp"] + stats["sl"]) if (stats["tp"] + stats["sl"]) > 0 else 0.5
            if sig_wr >= 0.6:
                best_signals.append(sig)
            elif sig_wr < 0.35:
                worst_signals.append(sig)

    # Build notes/recommendations
    notes = []
    if win_rate >= 0.6:
        notes.append(f"Guclu kosul: %{win_rate*100:.0f} basari orani")
    elif win_rate < 0.4:
        notes.append(f"Zayif kosul: %{win_rate*100:.0f} basari orani - dikkatli ol")

    if avg_duration > 60:
        notes.append(f"Uzun sureli islemler (ort {avg_duration:.0f}dk)")
    elif avg_duration < 10:
        notes.append(f"Hizli islemler (ort {avg_duration:.0f}dk)")

    if best_signals:
        notes.append(f"En iyi sinyaller: {', '.join(best_signals)}")
    if worst_signals:
        notes.append(f"Kacinilmasi gereken sinyaller: {', '.join(worst_signals)}")

    # Recommended multipliers based on winning trade patterns
    recommended_tp_mult = 1.0
    recommended_sl_mult = 1.0
    if tp_distances:
        avg_tp_dist = sum(tp_distances) / len(tp_distances)
        avg_sl_dist = sum(sl_distances) / len(sl_distances) if sl_distances else avg_tp_dist
        if avg_tp_dist > 0 and avg_sl_dist > 0:
            # If many trades timeout, TP might be too far
            timeout_count = sum(1 for t in trades if t["result"] == "timeout")
            timeout_ratio = timeout_count / len(trades)
            if timeout_ratio > 0.4:
                recommended_tp_mult = 0.75
                notes.append(f"TP cok uzak (%{timeout_ratio*100:.0f} timeout) - %25 azaltma onerilir")
            elif timeout_ratio > 0.25:
                recommended_tp_mult = 0.85
                notes.append(f"TP uzak (%{timeout_ratio*100:.0f} timeout) - %15 azaltma onerilir")

            # If SL hits fast but TP eventually reachable, tighten SL
            if losing_trades:
                avg_loss_duration = sum(t["duration"] for t in losing_trades) / len(losing_trades)
                if winning_trades:
                    avg_win_duration = sum(t["duration"] for t in winning_trades) / len(winning_trades)
                    if avg_loss_duration < avg_win_duration * 0.3 and win_rate < 0.5:
                        recommended_sl_mult = 1.15
                        notes.append("SL cok yakin - %15 genisletme onerilir")

            # If win rate is very high, can be more aggressive with TP
            if win_rate >= 0.65 and total_completed >= 5:
                recommended_tp_mult = min(recommended_tp_mult * 1.1, 1.3)
                notes.append(f"Yuksek basari orani - TP genisletilebilir")

    return {
        "win_rate": round(win_rate, 3),
        "sample_count": len(trades),
        "tp_count": tp_count,
        "sl_count": sl_count,
        "avg_duration_minutes": round(avg_duration, 1),
        "avg_profit_pips": round(avg_profit, 2),
        "avg_win_profit": round(avg_win_profit, 2),
        "avg_loss_profit": round(avg_loss_profit, 2),
        "recommended_tp_mult": recommended_tp_mult,
        "recommended_sl_mult": recommended_sl_mult,
        "best_signals": best_signals,
        "worst_signals": worst_signals,
        "notes": notes,
    }


def _detect_session_from_time(timestamp: datetime) -> str:
    """Detect trading session from timestamp."""
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    hour = timestamp.astimezone(timezone.utc).hour
    if 7 <= hour < 13:
        return "london"
    elif 13 <= hour < 22:
        return "ny"
    elif 0 <= hour < 7:
        return "asia"
    return "off"


def load_lessons() -> dict[str, Any]:
    """Load previously extracted lessons from disk."""
    if not LESSONS_PATH.exists():
        return {}
    try:
        with LESSONS_PATH.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}
