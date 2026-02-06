"""Smart Learner - Adaptive AI that learns from every trade to improve decisions.

Tracks market condition fingerprints (trend, volatility, RSI zone, session, signals)
and maps them to outcomes. Uses this memory to:
1. Approve/reject trade setups based on historical pattern win rates
2. Adapt confidence thresholds dynamically
3. Suggest optimal TP/SL multipliers per market condition
4. Provide a "trade quality" score independent of static filters
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

LEARNER_DB_PATH = Path("smart_learner.json")
MAX_PATTERNS = 500
MIN_SAMPLES_FOR_DECISION = 3
MIN_SAMPLES_FOR_BROAD = 5       # Broader patterns need more samples to be trusted
MIN_SAMPLES_FOR_TREND_DIR = 10  # Broadest pattern needs even more evidence
MIN_WIN_RATE_FOR_TRADE = 0.40
ADAPTIVE_THRESHOLD_WINDOW = 20


@dataclass
class MarketFingerprint:
    trend: str  # "up", "down", "neutral"
    volatility: str  # "low", "medium", "high"
    rsi_zone: str  # "oversold", "neutral", "overbought"
    session: str  # "london", "ny", "asia", "off"
    direction: str  # "long", "short"
    signal_combo: str  # sorted active signals e.g. "bollinger+fvg+stochastic"

    @property
    def key(self) -> str:
        return f"{self.trend}|{self.volatility}|{self.rsi_zone}|{self.session}|{self.direction}|{self.signal_combo}"

    @property
    def broad_key(self) -> str:
        """Broader pattern key without signal combo for more samples."""
        return f"{self.trend}|{self.volatility}|{self.rsi_zone}|{self.session}|{self.direction}"

    @property
    def trend_direction_key(self) -> str:
        """Simplest pattern: just trend + direction."""
        return f"{self.trend}|{self.direction}"


@dataclass
class TradeRecommendation:
    should_trade: bool
    confidence: float  # 0-100
    reason: str
    pattern_win_rate: float | None
    pattern_samples: int
    suggested_tp_multiplier: float
    suggested_sl_multiplier: float


def build_fingerprint(
    trend_strength: float,
    atr_value: float,
    atr_mean: float,
    rsi_value: float,
    trade_direction: str,
    active_signals: list[str],
    timestamp: datetime | None = None,
) -> MarketFingerprint:
    """Build a market condition fingerprint from current data."""
    # Trend classification
    if trend_strength > 65:
        trend = "up"
    elif trend_strength < 35:
        trend = "down"
    else:
        trend = "neutral"

    # Volatility classification based on ATR vs mean
    if atr_mean > 0:
        vol_ratio = atr_value / atr_mean
        if vol_ratio > 1.3:
            volatility = "high"
        elif vol_ratio < 0.7:
            volatility = "low"
        else:
            volatility = "medium"
    else:
        volatility = "medium"

    # RSI zone
    if rsi_value < 35:
        rsi_zone = "oversold"
    elif rsi_value > 65:
        rsi_zone = "overbought"
    else:
        rsi_zone = "neutral"

    # Session
    session = _detect_session(timestamp)

    # Signal combo
    normalized = sorted(s.lower() for s in active_signals if s.lower() not in ("ema trend",))
    signal_combo = "+".join(normalized) if normalized else "none"

    return MarketFingerprint(
        trend=trend,
        volatility=volatility,
        rsi_zone=rsi_zone,
        session=session,
        direction=trade_direction,
        signal_combo=signal_combo,
    )


def get_recommendation(fingerprint: MarketFingerprint) -> TradeRecommendation:
    """Get trade recommendation based on historical pattern matching."""
    db = _load_db()
    patterns = db.get("patterns", {})

    # Try exact match first, then broader patterns
    exact = patterns.get(fingerprint.key)
    broad = patterns.get(fingerprint.broad_key)
    trend_dir = patterns.get(fingerprint.trend_direction_key)

    # Pick best available pattern data (broader patterns need more samples)
    if exact and exact.get("total", 0) >= MIN_SAMPLES_FOR_DECISION:
        win_rate = exact["tp"] / exact["total"]
        samples = exact["total"]
        pattern_level = "exact"
    elif broad and broad.get("total", 0) >= MIN_SAMPLES_FOR_BROAD:
        win_rate = broad["tp"] / broad["total"]
        samples = broad["total"]
        pattern_level = "broad"
    elif trend_dir and trend_dir.get("total", 0) >= MIN_SAMPLES_FOR_TREND_DIR:
        win_rate = trend_dir["tp"] / trend_dir["total"]
        samples = trend_dir["total"]
        pattern_level = "trend_dir"
    else:
        # Not enough data yet - allow the trade to collect data
        return TradeRecommendation(
            should_trade=True,
            confidence=50.0,
            reason="Yeterli veri yok, ogrenmek icin islem onaylandi",
            pattern_win_rate=None,
            pattern_samples=0,
            suggested_tp_multiplier=1.0,
            suggested_sl_multiplier=1.0,
        )

    # Adaptive TP/SL multipliers based on pattern stats
    avg_tp_mult = exact.get("avg_tp_mult", 1.0) if exact else broad.get("avg_tp_mult", 1.0) if broad else 1.0
    avg_sl_mult = exact.get("avg_sl_mult", 1.0) if exact else broad.get("avg_sl_mult", 1.0) if broad else 1.0

    # Decision logic
    if win_rate >= 0.65 and samples >= 5:
        return TradeRecommendation(
            should_trade=True,
            confidence=min(win_rate * 100, 95.0),
            reason=f"Guclu pattern ({pattern_level}): %{win_rate*100:.0f} basari, {samples} ornek",
            pattern_win_rate=win_rate,
            pattern_samples=samples,
            suggested_tp_multiplier=avg_tp_mult,
            suggested_sl_multiplier=avg_sl_mult,
        )
    elif win_rate >= MIN_WIN_RATE_FOR_TRADE:
        return TradeRecommendation(
            should_trade=True,
            confidence=win_rate * 80,
            reason=f"Kabul edilebilir pattern ({pattern_level}): %{win_rate*100:.0f} basari, {samples} ornek",
            pattern_win_rate=win_rate,
            pattern_samples=samples,
            suggested_tp_multiplier=avg_tp_mult,
            suggested_sl_multiplier=avg_sl_mult,
        )
    else:
        return TradeRecommendation(
            should_trade=False,
            confidence=win_rate * 50,
            reason=f"Zayif pattern ({pattern_level}): %{win_rate*100:.0f} basari, {samples} ornek - ENGELLENDI",
            pattern_win_rate=win_rate,
            pattern_samples=samples,
            suggested_tp_multiplier=avg_tp_mult,
            suggested_sl_multiplier=avg_sl_mult,
        )


def record_outcome(
    fingerprint: MarketFingerprint,
    result: str,
    tp_multiplier: float = 1.0,
    sl_multiplier: float = 1.0,
    profit_pips: float = 0.0,
) -> None:
    """Record trade outcome for pattern learning."""
    if result not in ("tp", "sl", "timeout"):
        return

    db = _load_db()
    patterns = db.setdefault("patterns", {})

    # Record at all granularity levels
    for key in (fingerprint.key, fingerprint.broad_key, fingerprint.trend_direction_key):
        pattern = patterns.setdefault(key, {
            "total": 0, "tp": 0, "sl": 0, "timeout": 0,
            "avg_tp_mult": 1.0, "avg_sl_mult": 1.0,
            "total_profit_pips": 0.0,
        })
        pattern["total"] += 1
        if result == "tp":
            pattern["tp"] += 1
        elif result == "sl":
            pattern["sl"] += 1
        else:
            pattern["timeout"] += 1
        pattern["total_profit_pips"] = pattern.get("total_profit_pips", 0.0) + profit_pips

        # Update running average of multipliers for winning trades
        if result == "tp" and pattern["tp"] > 0:
            n = pattern["tp"]
            pattern["avg_tp_mult"] = (pattern.get("avg_tp_mult", 1.0) * (n - 1) + tp_multiplier) / n
            pattern["avg_sl_mult"] = (pattern.get("avg_sl_mult", 1.0) * (n - 1) + sl_multiplier) / n

    # Record to recent trades for adaptive threshold
    recent = db.setdefault("recent_trades", [])
    recent.append({
        "time": datetime.now(timezone.utc).isoformat(),
        "fingerprint_key": fingerprint.key,
        "result": result,
        "profit_pips": profit_pips,
    })
    # Keep only recent window
    if len(recent) > ADAPTIVE_THRESHOLD_WINDOW * 3:
        db["recent_trades"] = recent[-ADAPTIVE_THRESHOLD_WINDOW * 3:]

    # Prune old patterns if too many
    if len(patterns) > MAX_PATTERNS:
        _prune_patterns(patterns)

    _save_db(db)
    logger.info(
        "Smart learner: %s kaydedildi [%s] pattern=%s",
        result, fingerprint.key, patterns.get(fingerprint.key, {}),
    )


def get_adaptive_confidence_threshold() -> int:
    """Return a dynamic confidence threshold based on recent win rate.

    If recent trades are mostly winning, lower the threshold to take more trades.
    If recent trades are losing, raise the threshold to be more selective.
    """
    db = _load_db()
    recent = db.get("recent_trades", [])
    if len(recent) < 5:
        return 20  # Default: moderate threshold

    last_n = recent[-ADAPTIVE_THRESHOLD_WINDOW:]
    tp_count = sum(1 for t in last_n if t.get("result") == "tp")
    total = len([t for t in last_n if t.get("result") in ("tp", "sl")])

    if total == 0:
        return 20

    win_rate = tp_count / total

    if win_rate >= 0.7:
        return 15  # Winning streak: be more aggressive
    elif win_rate >= 0.5:
        return 20  # Normal: moderate
    elif win_rate >= 0.3:
        return 30  # Losing: be more cautious
    else:
        return 40  # Heavy losses: very selective


def get_adaptive_score_threshold() -> float:
    """Return dynamic strategy score threshold based on recent performance."""
    db = _load_db()
    recent = db.get("recent_trades", [])
    if len(recent) < 5:
        return 0.8

    last_n = recent[-ADAPTIVE_THRESHOLD_WINDOW:]
    tp_count = sum(1 for t in last_n if t.get("result") == "tp")
    total = len([t for t in last_n if t.get("result") in ("tp", "sl")])

    if total == 0:
        return 0.8

    win_rate = tp_count / total

    if win_rate >= 0.7:
        return 0.6  # Winning: lower threshold
    elif win_rate >= 0.5:
        return 0.8  # Normal
    elif win_rate >= 0.3:
        return 1.0  # Cautious
    else:
        return 1.2  # Very selective


def get_learner_stats() -> dict[str, Any]:
    """Return summary stats for dashboard display."""
    db = _load_db()
    patterns = db.get("patterns", {})
    recent = db.get("recent_trades", [])

    total_patterns = len(patterns)

    last_n = recent[-ADAPTIVE_THRESHOLD_WINDOW:] if recent else []
    recent_tp = sum(1 for t in last_n if t.get("result") == "tp")
    recent_sl = sum(1 for t in last_n if t.get("result") == "sl")
    recent_total = recent_tp + recent_sl

    return {
        "total_patterns": total_patterns,
        "recent_win_rate": (recent_tp / recent_total * 100) if recent_total > 0 else 0.0,
        "recent_tp": recent_tp,
        "recent_sl": recent_sl,
        "adaptive_confidence": get_adaptive_confidence_threshold(),
        "adaptive_score": get_adaptive_score_threshold(),
    }


def _detect_session(timestamp: datetime | None) -> str:
    if timestamp is None:
        timestamp = datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    hour = timestamp.astimezone(timezone.utc).hour

    if 7 <= hour < 13:
        return "london"
    elif 13 <= hour < 22:
        return "ny"
    elif 0 <= hour < 7:
        return "asia"
    else:
        return "off"


def _prune_patterns(patterns: dict[str, Any]) -> None:
    """Remove patterns with fewest samples to stay under MAX_PATTERNS."""
    sorted_keys = sorted(patterns.keys(), key=lambda k: patterns[k].get("total", 0))
    remove_count = len(patterns) - MAX_PATTERNS + 50  # Remove 50 extra for headroom
    for key in sorted_keys[:remove_count]:
        del patterns[key]


def _load_db() -> dict[str, Any]:
    if not LEARNER_DB_PATH.exists():
        return {"patterns": {}, "recent_trades": []}
    try:
        with LEARNER_DB_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return {"patterns": {}, "recent_trades": []}
    if not isinstance(data, dict):
        return {"patterns": {}, "recent_trades": []}
    data.setdefault("patterns", {})
    data.setdefault("recent_trades", [])
    return data


def _save_db(data: dict[str, Any]) -> None:
    with LEARNER_DB_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
