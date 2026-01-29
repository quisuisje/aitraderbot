from __future__ import annotations

import csv
import logging
from datetime import date, datetime, timezone
from pathlib import Path

from .commentary import generate_trade_comment
from .tp_lock import TP_DECISION_LOG_PATH

logger = logging.getLogger(__name__)

TRADES_PATH = Path("trades.csv")
DAILY_REPORT_PATH = Path("daily_report.txt")
TRADE_HEADERS = [
    "timestamp",
    "symbol",
    "trade_type",
    "price",
    "tp_sl_result",
    "duration_minutes",
    "signals",
    "score",
    "confidence_score",
    "atr",
    "tp_score",
    "tp_distance",
    "pip_change",
    "commentary",
]


def log_trade(trade_data: dict) -> str:
    trade_payload = trade_data.copy()
    trade_payload.setdefault("timestamp", datetime.now(timezone.utc).isoformat())
    trade_payload["signals"] = _format_signals(trade_payload.get("signals"))
    trade_payload["commentary"] = generate_trade_comment(trade_payload)

    TRADES_PATH.parent.mkdir(parents=True, exist_ok=True)
    file_exists = TRADES_PATH.exists()
    with TRADES_PATH.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TRADE_HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerow({key: trade_payload.get(key, "") for key in TRADE_HEADERS})

    report_date = _extract_trade_date(trade_payload)
    if report_date:
        update_daily_report(report_date)
    return trade_payload["commentary"]


def update_daily_report(report_date: date) -> None:
    trades = _load_trades_for_date(report_date)
    total = len(trades)
    tp_count = sum(1 for trade in trades if str(trade.get("tp_sl_result")).lower() == "tp")
    sl_count = sum(1 for trade in trades if str(trade.get("tp_sl_result")).lower() == "sl")
    tp_sl_ratio = _format_tp_sl_ratio(tp_count, sl_count)
    avg_gain = _average_pip_gain(trades)
    strongest_signal = _find_strongest_signal(trades)
    last_tp_confidence = _find_last_tp_confidence_score(trades)
    tp_lock_decisions = _load_tp_lock_decisions(report_date)
    avg_tp_lock_score = _average_tp_lock_score(tp_lock_decisions)
    tp_lock_skip_summary = _format_tp_lock_skips(tp_lock_decisions)

    report_lines = [
        f"Tarih: {report_date.isoformat()}",
        f"Toplam işlem: {total}",
        f"TP/SL oranı: {tp_sl_ratio}",
        f"Ortalama kazanç: {avg_gain:.2f} pip",
        f"En güçlü sinyal: {strongest_signal}",
        f"Son TP confidence skoru: {last_tp_confidence}",
        f"TP Lock ortalama skoru: {avg_tp_lock_score}",
        f"TP Lock açılmayan işlemler: {tp_lock_skip_summary}",
    ]
    DAILY_REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")


def _format_signals(signals) -> str:
    if isinstance(signals, dict):
        return ", ".join(name for name, active in signals.items() if active)
    if isinstance(signals, (list, tuple)):
        return ", ".join(str(signal) for signal in signals if str(signal).strip())
    return str(signals) if signals is not None else ""


def _extract_trade_date(trade_payload: dict) -> date | None:
    timestamp = trade_payload.get("timestamp")
    if not timestamp:
        return None
    try:
        return datetime.fromisoformat(timestamp).date()
    except ValueError:
        logger.warning("Invalid timestamp format for trade log: %s", timestamp)
        return None


def _load_trades_for_date(report_date: date) -> list[dict]:
    if not TRADES_PATH.exists():
        return []
    try:
        with TRADES_PATH.open("r", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error) as exc:
        logger.warning("Failed to read trades file: %s", exc)
        return []
    filtered = []
    for row in rows:
        timestamp = row.get("timestamp")
        if not timestamp:
            continue
        try:
            row_date = datetime.fromisoformat(timestamp).date()
        except ValueError:
            continue
        if row_date == report_date:
            filtered.append(row)
    return filtered


def _format_tp_sl_ratio(tp_count: int, sl_count: int) -> str:
    if tp_count + sl_count == 0:
        return "N/A"
    if sl_count == 0:
        return f"{tp_count} TP / 0 SL"
    ratio = tp_count / sl_count
    return f"{ratio:.2f} (TP: {tp_count} / SL: {sl_count})"


def _average_pip_gain(trades: list[dict]) -> float:
    values = []
    for trade in trades:
        try:
            values.append(float(trade.get("pip_change", 0)))
        except (TypeError, ValueError):
            continue
    if not values:
        return 0.0
    return sum(values) / len(values)


def _find_strongest_signal(trades: list[dict]) -> str:
    counts: dict[str, int] = {}
    for trade in trades:
        signals = trade.get("signals", "")
        if not signals:
            continue
        for signal in str(signals).split(","):
            name = signal.strip()
            if not name:
                continue
            counts[name] = counts.get(name, 0) + 1
    if not counts:
        return "N/A"
    return max(counts.items(), key=lambda item: item[1])[0]


def _find_last_tp_confidence_score(trades: list[dict]) -> str:
    tp_trades = [
        trade
        for trade in trades
        if str(trade.get("tp_sl_result")).lower() == "tp"
    ]
    if not tp_trades:
        return "N/A"
    tp_trades.sort(key=lambda trade: trade.get("timestamp") or "")
    last_trade = tp_trades[-1]
    try:
        score = float(last_trade.get("confidence_score", 0))
    except (TypeError, ValueError):
        return "N/A"
    return f"{score:.0f}/100"


def _load_tp_lock_decisions(report_date: date) -> list[dict]:
    if not TP_DECISION_LOG_PATH.exists():
        return []
    try:
        with TP_DECISION_LOG_PATH.open("r", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error) as exc:
        logger.warning("Failed to read TP lock decisions file: %s", exc)
        return []
    filtered = []
    for row in rows:
        timestamp = row.get("timestamp")
        if not timestamp:
            continue
        try:
            row_date = datetime.fromisoformat(timestamp).date()
        except ValueError:
            continue
        if row_date == report_date:
            filtered.append(row)
    return filtered


def _average_tp_lock_score(decisions: list[dict]) -> str:
    if not decisions:
        return "N/A"
    scores: list[float] = []
    for decision in decisions:
        try:
            scores.append(float(decision.get("score", 0)))
        except (TypeError, ValueError):
            continue
    if not scores:
        return "N/A"
    return f"{sum(scores) / len(scores):.1f}/100"


def _format_tp_lock_skips(decisions: list[dict]) -> str:
    skipped = []
    for decision in decisions:
        passed = str(decision.get("passed", "")).lower()
        if passed == "true":
            continue
        skipped.append(decision)
    if not skipped:
        return "0"
    formatted = []
    for decision in skipped:
        timestamp = decision.get("timestamp", "")
        symbol = decision.get("symbol", "")
        score = decision.get("score", "")
        reason = decision.get("reasons", "")
        time_label = timestamp
        if timestamp:
            try:
                time_label = datetime.fromisoformat(timestamp).strftime("%H:%M")
            except ValueError:
                time_label = timestamp
        formatted.append(f"{time_label} {symbol} ({score}) {reason}".strip())
    return "; ".join(formatted)
