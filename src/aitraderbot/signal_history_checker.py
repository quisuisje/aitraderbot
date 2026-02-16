from __future__ import annotations

import csv
import logging
from datetime import datetime, timedelta, timezone

import pandas as pd

from .logger import TRADES_PATH

logger = logging.getLogger(__name__)


def is_signal_historically_successful(df: pd.DataFrame, signal_name: str) -> bool:
    signal_key = signal_name.strip().lower()
    if not signal_key:
        return True
    if not TRADES_PATH.exists():
        return True

    try:
        with TRADES_PATH.open("r", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error) as exc:
        logger.warning("Failed to read trade history: %s", exc)
        return True

    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    relevant = []
    for row in rows:
        timestamp = row.get("timestamp")
        if not timestamp:
            continue
        try:
            row_time = datetime.fromisoformat(timestamp)
        except ValueError:
            continue
        if row_time.tzinfo is None:
            row_time = row_time.replace(tzinfo=timezone.utc)
        if row_time < cutoff:
            continue
        signals = str(row.get("signals", "")).lower()
        if signal_key not in signals:
            continue
        result = str(row.get("tp_sl_result", "")).lower()
        if result not in {"tp", "sl"}:
            continue
        relevant.append(result)

    if not relevant:
        return True

    tp_count = sum(1 for result in relevant if result == "tp")
    total = len(relevant)
    success_rate = tp_count / total if total else 0.0
    success_pct = int(round(success_rate * 100))
    if success_rate < 0.55:
        logger.info(
            "Signal '%s' TP success rate: %s%% ❌ → skipped",
            signal_key,
            success_pct,
        )
        return False

    logger.info(
        "Signal '%s' TP success rate: %s%% ✅",
        signal_key,
        success_pct,
    )
    return True
