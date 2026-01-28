from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

TP_LOG_PATH = Path("trade_history.csv")
TP_LOG_HEADERS = [
    "timestamp",
    "hour",
    "signals",
    "atr",
    "tp_minutes",
    "tp_score",
    "confidence_score",
    "result",
]


def log_tp_history(
    timestamp: datetime,
    signals: list[str],
    atr: float,
    tp_minutes: float | None,
    tp_score: float,
    confidence_score: float,
    result: str | None,
) -> None:
    TP_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    file_exists = TP_LOG_PATH.exists()
    with TP_LOG_PATH.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TP_LOG_HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(
            {
                "timestamp": timestamp.isoformat(),
                "hour": timestamp.hour,
                "signals": ", ".join(signals),
                "atr": f"{atr:.5f}",
                "tp_minutes": "" if tp_minutes is None else f"{tp_minutes:.1f}",
                "tp_score": f"{tp_score:.1f}",
                "confidence_score": f"{confidence_score:.0f}",
                "result": (result or "").lower(),
            }
        )
