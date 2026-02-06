from __future__ import annotations

import csv
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .indicators import IndicatorSignals

logger = logging.getLogger(__name__)

TP_COMBO_STATS_PATH = Path("signal_combination_stats.json")
TP_DECISION_LOG_PATH = Path("tp_decision_log.csv")
TP_DECISION_HEADERS = [
    "timestamp",
    "symbol",
    "score",
    "passed",
    "reasons",
    "signals",
    "combo_success_rate",
    "spread_pips",
]


@dataclass(frozen=True)
class TpLockResult:
    score: float
    passed: bool
    reasons: list[str]
    active_signals: list[str]
    combo_success_rate: float | None
    spread_pips: float | None


def should_open_tp_locked_trade(
    df: pd.DataFrame,
    signals: IndicatorSignals,
    atr: float,
    tick,
    config,
) -> bool:
    result = evaluate_tp_lock(df, signals, atr, tick, config)
    return result.passed


def evaluate_tp_lock(
    df: pd.DataFrame,
    signals: IndicatorSignals,
    atr: float,
    tick,
    config,
) -> TpLockResult:
    score = 0.0
    reasons: list[str] = []
    active_signals = _active_signal_names(signals)

    signal_count = len(active_signals)
    if signal_count >= 3:
        score += 25.0
        reasons.append("3+ signals (+25)")
    elif signal_count == 2:
        score += 15.0
        reasons.append("2 signals (+15)")

    combo_success_rate = _get_combo_success_rate(active_signals)
    if combo_success_rate is not None and combo_success_rate >= 65.0:
        score += 20.0
        reasons.append(f"Combo success {combo_success_rate:.0f}% (+20)")

    # EMA alignment: meaningful separation between EMA20 and EMA50 indicates
    # a clear trend, making TP more likely.  Require > 0.01% separation to
    # filter out noise (flat/choppy markets where EMAs converge).
    if signals.ema_50 > 0:
        ema_separation = abs(signals.ema_20 - signals.ema_50) / signals.ema_50
        if ema_separation > 0.0001:
            score += 10.0
            reasons.append("EMA aligned (+10)")

    if _is_atr_within_tp_range(atr, config):
        score += 10.0
        reasons.append("ATR within TP range (+10)")

    if _is_optimal_tp_hour():
        score += 10.0
        reasons.append("Optimal UTC hour (+10)")

    if _has_marubozu_or_engulfing(df):
        score += 10.0
        reasons.append("Candle pattern (+10)")

    spread_pips = _get_spread_pips(df)
    if spread_pips is not None and spread_pips < 5.0:
        score += 5.0
        reasons.append("Low spread (+5)")

    score = max(0.0, min(score, 100.0))
    min_score = float(config.filters.min_tp_score)
    passed = score >= min_score
    return TpLockResult(
        score=score,
        passed=passed,
        reasons=reasons,
        active_signals=active_signals,
        combo_success_rate=combo_success_rate,
        spread_pips=spread_pips,
    )


def log_tp_lock_decision(symbol: str, result: TpLockResult, timestamp: datetime | None = None) -> None:
    TP_DECISION_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    file_exists = TP_DECISION_LOG_PATH.exists()
    with TP_DECISION_LOG_PATH.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TP_DECISION_HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(
            {
                "timestamp": (timestamp or datetime.now(timezone.utc)).isoformat(),
                "symbol": symbol,
                "score": f"{result.score:.1f}",
                "passed": str(result.passed),
                "reasons": "; ".join(result.reasons),
                "signals": ", ".join(result.active_signals),
                "combo_success_rate": ""
                if result.combo_success_rate is None
                else f"{result.combo_success_rate:.1f}",
                "spread_pips": "" if result.spread_pips is None else f"{result.spread_pips:.2f}",
            }
        )


def _active_signal_names(signals: IndicatorSignals) -> list[str]:
    return [
        name
        for name, active in {
            "fvg": signals.fvg,
            "stochastic": signals.stochastic,
            "bollinger": signals.bollinger,
            "volume": signals.volume,
            "breakout": signals.breakout,
        }.items()
        if active
    ]


def _get_combo_success_rate(active_signals: list[str]) -> float | None:
    if len(active_signals) < 2:
        return None
    stats = _load_combo_stats()
    combo_key = "+".join(sorted(active_signals))
    combo_stats = stats.get("combos", {}).get(combo_key)
    if not isinstance(combo_stats, dict):
        return None
    return _extract_combo_rate(combo_stats)


def _load_combo_stats() -> dict:
    if not TP_COMBO_STATS_PATH.exists():
        return {"combos": {}}
    try:
        data = json.loads(TP_COMBO_STATS_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        logger.warning("Invalid combo stats JSON, resetting.")
        return {"combos": {}}
    if not isinstance(data, dict):
        return {"combos": {}}
    data.setdefault("combos", {})
    return data


def _extract_combo_rate(combo_stats: dict) -> float | None:
    for key in ("tp_success_rate", "success_rate", "win_rate"):
        value = combo_stats.get(key)
        if value is None:
            continue
        try:
            rate = float(value)
        except (TypeError, ValueError):
            continue
        if rate <= 1.0:
            rate *= 100.0
        return max(0.0, min(rate, 100.0))
    return None


def _is_atr_within_tp_range(atr: float, config) -> bool:
    if atr <= 0:
        return False
    if config.risk.use_atr:
        tp_target = atr * config.risk.atr_multiplier
    else:
        tp_target = config.risk.take_profit_points * 0.01
    if tp_target <= 0:
        return False
    return tp_target * 0.5 <= atr <= tp_target * 1.5


def _is_optimal_tp_hour(timestamp: datetime | None = None) -> bool:
    current = timestamp or datetime.now(timezone.utc)
    return 7 <= current.hour <= 20


def _get_spread_pips(df: pd.DataFrame) -> float | None:
    if "spread_pips" not in df.columns:
        return None
    try:
        return float(df["spread_pips"].iloc[-1])
    except (TypeError, ValueError):
        return None


def _has_marubozu_or_engulfing(df: pd.DataFrame) -> bool:
    if len(df) < 2:
        return False
    last = df.iloc[-1]
    prev = df.iloc[-2]
    if last.isnull().any() or prev.isnull().any():
        return False
    return _is_marubozu(last) or _is_engulfing(prev, last)


def _is_engulfing(prev: pd.Series, curr: pd.Series) -> bool:
    prev_body = abs(float(prev["close"]) - float(prev["open"]))
    curr_body = abs(float(curr["close"]) - float(curr["open"]))
    if curr_body <= prev_body:
        return False
    prev_high = max(float(prev["open"]), float(prev["close"]))
    prev_low = min(float(prev["open"]), float(prev["close"]))
    curr_high = max(float(curr["open"]), float(curr["close"]))
    curr_low = min(float(curr["open"]), float(curr["close"]))
    return curr_high >= prev_high and curr_low <= prev_low


def _is_marubozu(row: pd.Series) -> bool:
    body = abs(float(row["close"]) - float(row["open"]))
    total = float(row["high"]) - float(row["low"])
    if total <= 0:
        return False
    body_ratio = body / total
    upper_wick = float(row["high"]) - max(float(row["open"]), float(row["close"]))
    lower_wick = min(float(row["open"]), float(row["close"])) - float(row["low"])
    wick_ratio = (upper_wick + lower_wick) / total
    return body_ratio >= 0.8 and wick_ratio <= 0.1
