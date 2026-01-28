from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

TIME_QUALITY_PATH = Path("logs/time_quality.csv")
TIME_QUALITY_HEADERS = ["timestamp", "hour", "result"]


@dataclass(frozen=True)
class TimeQualityStats:
    hour: int
    success_rate: float
    samples: int


def log_time_quality(timestamp: datetime, result: str) -> None:
    if result.lower() not in {"tp", "sl"}:
        return
    TIME_QUALITY_PATH.parent.mkdir(parents=True, exist_ok=True)
    file_exists = TIME_QUALITY_PATH.exists()
    with TIME_QUALITY_PATH.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TIME_QUALITY_HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(
            {
                "timestamp": timestamp.isoformat(),
                "hour": timestamp.hour,
                "result": result.lower(),
            }
        )


def is_good_time_for_trade(current_hour: int) -> bool:
    stats = _load_stats(current_hour)
    if stats is None:
        return True
    if stats.samples < 5:
        return True
    return stats.success_rate >= 0.75


def _load_stats(current_hour: int) -> TimeQualityStats | None:
    if not TIME_QUALITY_PATH.exists():
        return None
    try:
        with TIME_QUALITY_PATH.open("r", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error):
        return None

    results = [row for row in rows if row.get("hour") == str(current_hour)]
    if not results:
        return None
    tp_count = sum(1 for row in results if row.get("result") == "tp")
    total = len(results)
    return TimeQualityStats(hour=current_hour, success_rate=tp_count / total, samples=total)
