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
MIN_SAMPLES_FOR_DECISION = 5    # Exact pattern: 5+ sample ile karar vermeye basla
MIN_SAMPLES_FOR_BROAD = 5       # Broader patterns: 5+ sample yeterli
MIN_SAMPLES_FOR_TREND_DIR = 12  # Broadest pattern: 12+ sample - genis pattern az ornekle engellemesin
MIN_WIN_RATE_FOR_TRADE = 0.38   # Allow trades with slight edge (38%+) to collect data
ADAPTIVE_THRESHOLD_WINDOW = 20
RECENCY_DECAY_FACTOR = 0.95     # Recent trades weighted more: 0.95^n decay per trade age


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
    """Get trade recommendation based on historical pattern matching.

    Enhanced with:
    - Fuzzy signal combo matching (partial overlap scoring)
    - Recency-weighted win rate (recent trades matter more)
    - Multi-level pattern aggregation for more reliable data
    """
    db = _load_db()
    patterns = db.get("patterns", {})
    recent_trades = db.get("recent_trades", [])

    # Try exact match first, then broader patterns
    exact = patterns.get(fingerprint.key)
    broad = patterns.get(fingerprint.broad_key)
    trend_dir = patterns.get(fingerprint.trend_direction_key)

    # NEW: Fuzzy signal combo matching - find patterns with overlapping signals
    fuzzy_match = _fuzzy_signal_match(fingerprint, patterns)

    # Pick best available pattern data (broader patterns need more samples)
    win_rate = None
    samples = 0
    pattern_level = "none"
    avg_tp_mult = 1.0
    avg_sl_mult = 1.0

    # Helper to check if a pattern is deeply unprofitable or has very low MFE
    def _is_toxic_pattern(pdata: dict) -> tuple[bool, str]:
        total = pdata.get("total", 0)
        if total < 3:
            return False, ""
        avg_mfe = pdata.get("avg_mfe", 1.0)
        total_pips = pdata.get("total_profit_pips", 0.0)
        tp_count = pdata.get("tp", 0)
        sl_count = pdata.get("sl", 0)
        # Block if avg MFE < 0.15 (price barely moves in trade direction)
        if avg_mfe < 0.15 and total >= 3:
            return True, f"Cok dusuk MFE ({avg_mfe:.2f}) - fiyat islem yonune hareket etmiyor"
        # Block if total profit deeply negative (losing pattern)
        if total_pips < -200 and total >= 3:
            return True, f"Zarar eden pattern (toplam {total_pips:.0f} pip kayip, {total} islem)"
        # Block if 0 TP hits with 3+ SL hits
        if tp_count == 0 and sl_count >= 3:
            return True, f"Hic TP yok, {sl_count} SL - tamamen basarisiz pattern"
        return False, ""

    if exact and exact.get("total", 0) >= MIN_SAMPLES_FOR_DECISION:
        # Check for toxic pattern before using it
        toxic, toxic_reason = _is_toxic_pattern(exact)
        if toxic:
            return TradeRecommendation(
                should_trade=False,
                confidence=5.0,
                reason=f"Toksik pattern (exact): {toxic_reason} - ENGELLENDI",
                pattern_win_rate=exact["tp"] / exact["total"] if exact["total"] > 0 else 0.0,
                pattern_samples=exact["total"],
                suggested_tp_multiplier=1.0,
                suggested_sl_multiplier=1.0,
            )
        win_rate = exact["tp"] / exact["total"]
        samples = exact["total"]
        pattern_level = "exact"
        avg_tp_mult = exact.get("avg_tp_mult", 1.0)
        avg_sl_mult = exact.get("avg_sl_mult", 1.0)
    elif fuzzy_match and fuzzy_match["samples"] >= MIN_SAMPLES_FOR_DECISION:
        # Fuzzy match: patterns with similar (overlapping) signal combos
        win_rate = fuzzy_match["win_rate"]
        samples = fuzzy_match["samples"]
        pattern_level = f"fuzzy({fuzzy_match['overlap_pct']:.0f}%)"
        avg_tp_mult = fuzzy_match.get("avg_tp_mult", 1.0)
        avg_sl_mult = fuzzy_match.get("avg_sl_mult", 1.0)
    elif broad and broad.get("total", 0) >= MIN_SAMPLES_FOR_BROAD:
        # Check broad pattern toxicity too
        toxic, toxic_reason = _is_toxic_pattern(broad)
        if toxic:
            return TradeRecommendation(
                should_trade=False,
                confidence=10.0,
                reason=f"Toksik pattern (broad): {toxic_reason} - ENGELLENDI",
                pattern_win_rate=broad["tp"] / broad["total"] if broad["total"] > 0 else 0.0,
                pattern_samples=broad["total"],
                suggested_tp_multiplier=1.0,
                suggested_sl_multiplier=1.0,
            )
        win_rate = broad["tp"] / broad["total"]
        samples = broad["total"]
        pattern_level = "broad"
        avg_tp_mult = broad.get("avg_tp_mult", 1.0)
        avg_sl_mult = broad.get("avg_sl_mult", 1.0)
    elif trend_dir and trend_dir.get("total", 0) >= MIN_SAMPLES_FOR_TREND_DIR:
        win_rate = trend_dir["tp"] / trend_dir["total"]
        samples = trend_dir["total"]
        pattern_level = "trend_dir"
        avg_tp_mult = trend_dir.get("avg_tp_mult", 1.0)
        avg_sl_mult = trend_dir.get("avg_sl_mult", 1.0)

    if win_rate is None:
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

    # NEW: Apply recency weighting to adjust win_rate
    # Recent outcomes matter more than old ones
    recency_wr = _recency_weighted_win_rate(fingerprint, recent_trades)
    if recency_wr is not None:
        # Blend: 60% recency-weighted, 40% raw pattern win rate
        win_rate = win_rate * 0.4 + recency_wr * 0.6

    # Decision logic
    if win_rate >= 0.60 and samples >= 3:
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
            confidence=win_rate * 85,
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
    max_favorable_excursion: float = 0.0,
    peak_profit_pips: float = 0.0,
) -> None:
    """Record trade outcome for pattern learning.

    Now also tracks MFE (how close trade got to TP) to learn exit patterns.
    """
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
            "avg_mfe": 0.0, "tp_miss_count": 0,
            "avg_peak_profit_pips": 0.0,
        })
        pattern["total"] += 1
        if result == "tp":
            pattern["tp"] += 1
        elif result == "sl":
            pattern["sl"] += 1
        else:
            pattern["timeout"] += 1
        pattern["total_profit_pips"] = pattern.get("total_profit_pips", 0.0) + profit_pips

        # Track MFE (Maximum Favorable Excursion) - running average
        if max_favorable_excursion > 0:
            n = pattern["total"]
            old_avg = pattern.get("avg_mfe", 0.0)
            pattern["avg_mfe"] = (old_avg * (n - 1) + max_favorable_excursion) / n

        # Track peak profit pips
        if peak_profit_pips > 0:
            n = pattern["total"]
            old_avg = pattern.get("avg_peak_profit_pips", 0.0)
            pattern["avg_peak_profit_pips"] = (old_avg * (n - 1) + peak_profit_pips) / n

        # Track "TP misses" at multiple levels for granular analysis
        # Level 1: got >= 50% to TP but ended as SL (moderate miss)
        if result == "sl" and max_favorable_excursion >= 0.5:
            pattern["tp_miss_count"] = pattern.get("tp_miss_count", 0) + 1
        # Level 2: got >= 75% to TP but ended as SL (severe miss - almost had it)
        if result == "sl" and max_favorable_excursion >= 0.75:
            pattern["severe_tp_miss_count"] = pattern.get("severe_tp_miss_count", 0) + 1
        # Track average MFE of losing trades specifically (key for exit intelligence)
        if result == "sl" and max_favorable_excursion > 0:
            sl_count = pattern.get("sl", 0)
            if sl_count > 0:
                old_sl_mfe = pattern.get("avg_sl_mfe", 0.0)
                pattern["avg_sl_mfe"] = (old_sl_mfe * (sl_count - 1) + max_favorable_excursion) / sl_count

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
        "mfe": max_favorable_excursion,
    })
    # Keep only recent window (200 trades for better recency analysis)
    _max_recent = max(200, ADAPTIVE_THRESHOLD_WINDOW * 3)
    if len(recent) > _max_recent:
        db["recent_trades"] = recent[-_max_recent:]

    # Prune old patterns if too many
    if len(patterns) > MAX_PATTERNS:
        _prune_patterns(patterns)

    _save_db(db)
    logger.info(
        "Smart learner: %s kaydedildi [%s] MFE=%.2f pattern=%s",
        result, fingerprint.key, max_favorable_excursion,
        patterns.get(fingerprint.key, {}),
    )


def get_exit_recommendation(fingerprint: MarketFingerprint) -> dict[str, Any]:
    """Get exit strategy recommendation based on historical MFE data for this pattern.

    Returns advice on how aggressively to protect profits for this specific pattern.
    """
    db = _load_db()
    patterns = db.get("patterns", {})

    # Try exact match, then broader
    for key, min_samples in [
        (fingerprint.key, MIN_SAMPLES_FOR_DECISION),
        (fingerprint.broad_key, MIN_SAMPLES_FOR_BROAD),
        (fingerprint.trend_direction_key, MIN_SAMPLES_FOR_TREND_DIR),
    ]:
        pattern = patterns.get(key)
        if pattern and pattern.get("total", 0) >= min_samples:
            avg_mfe = pattern.get("avg_mfe", 0.0)
            avg_sl_mfe = pattern.get("avg_sl_mfe", 0.0)
            tp_miss_count = pattern.get("tp_miss_count", 0)
            severe_miss_count = pattern.get("severe_tp_miss_count", 0)
            total = pattern.get("total", 1)
            tp_count = pattern.get("tp", 0)
            sl_count = pattern.get("sl", 0)
            win_rate = tp_count / (tp_count + sl_count) if (tp_count + sl_count) > 0 else 0.5
            tp_miss_rate = tp_miss_count / total if total > 0 else 0.0
            severe_miss_rate = severe_miss_count / total if total > 0 else 0.0

            # If this pattern has high TP miss rate, recommend aggressive protection
            # Lowered threshold: even 10% miss rate is significant
            aggressive = (
                tp_miss_rate > 0.10
                or severe_miss_rate > 0.05
                or (win_rate < 0.45 and avg_mfe > 0.35)
                or (avg_sl_mfe > 0.4)  # Losing trades get close to TP on average
            )

            # Dynamic trailing activation: trail earlier if trades tend to reverse
            # Use avg_sl_mfe (losing trade MFE) as key indicator
            if avg_sl_mfe > 0 and sl_count >= 2:
                # Trail at 70% of average losing-trade MFE to catch reversals earlier
                trail_activation = max(0.12, avg_sl_mfe * 0.5)
            elif avg_mfe > 0 and sl_count >= 2:
                trail_activation = max(0.15, avg_mfe * 0.5)
            else:
                trail_activation = 0.25

            # Profit lock % - higher for patterns that miss TP
            if severe_miss_rate > 0.05:
                profit_lock = 0.75  # Almost had TP, lock most of it
            elif aggressive:
                profit_lock = 0.65
            elif win_rate >= 0.6:
                profit_lock = 0.4
            else:
                profit_lock = 0.55

            return {
                "has_data": True,
                "avg_mfe": round(avg_mfe, 3),
                "avg_sl_mfe": round(avg_sl_mfe, 3),
                "tp_miss_rate": round(tp_miss_rate, 3),
                "severe_miss_rate": round(severe_miss_rate, 3),
                "recommended_trail_activation": round(min(trail_activation, 0.45), 3),
                "recommended_profit_lock": round(profit_lock, 2),
                "aggressive_protection": aggressive,
                "win_rate": round(win_rate, 3),
                "pattern_level": key,
                "samples": total,
            }

    return {
        "has_data": False,
        "avg_mfe": 0.0,
        "tp_miss_rate": 0.0,
        "recommended_trail_activation": 0.3,
        "recommended_profit_lock": 0.5,
        "aggressive_protection": False,
        "win_rate": 0.5,
        "pattern_level": "none",
        "samples": 0,
    }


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


def _fuzzy_signal_match(
    fingerprint: MarketFingerprint,
    patterns: dict[str, Any],
) -> dict[str, Any] | None:
    """Find patterns with overlapping signal combinations.

    Instead of requiring an exact signal combo match, find patterns that share
    the same trend/volatility/rsi_zone/session/direction but have overlapping
    (not identical) signal combos. Weight by overlap percentage.

    This solves the "too many unique patterns" problem where each exact combo
    gets too few samples.
    """
    target_signals = set(fingerprint.signal_combo.split("+")) if fingerprint.signal_combo != "none" else set()
    if not target_signals:
        return None

    # Build the prefix to match (everything except signal_combo)
    prefix = fingerprint.broad_key  # "trend|vol|rsi|session|direction"

    best_overlap = 0.0
    aggregated_tp = 0
    aggregated_total = 0
    aggregated_tp_mult = 0.0
    aggregated_sl_mult = 0.0
    tp_mult_count = 0

    for key, data in patterns.items():
        # Only match patterns at the exact level (6 parts = has signal combo)
        parts = key.split("|")
        if len(parts) != 6:
            continue
        pattern_prefix = "|".join(parts[:5])
        if pattern_prefix != prefix:
            continue

        pattern_signals = set(parts[5].split("+"))
        if not pattern_signals or pattern_signals == {"none"}:
            continue

        # Calculate signal overlap (Jaccard-like)
        intersection = target_signals & pattern_signals
        union = target_signals | pattern_signals
        if not union:
            continue
        overlap = len(intersection) / len(union)

        if overlap < 0.3:
            continue  # Skip patterns with <30% overlap

        total = data.get("total", 0)
        if total < 1:
            continue

        # Weight contribution by overlap percentage
        weight = overlap * total  # More overlap + more data = more contribution
        aggregated_tp += data.get("tp", 0) * overlap
        aggregated_total += total * overlap
        if data.get("tp", 0) > 0:
            aggregated_tp_mult += data.get("avg_tp_mult", 1.0) * weight
            aggregated_sl_mult += data.get("avg_sl_mult", 1.0) * weight
            tp_mult_count += weight
        best_overlap = max(best_overlap, overlap)

    if aggregated_total < MIN_SAMPLES_FOR_DECISION:
        return None

    effective_samples = int(aggregated_total)
    fuzzy_wr = aggregated_tp / aggregated_total if aggregated_total > 0 else 0.5

    return {
        "win_rate": round(fuzzy_wr, 3),
        "samples": effective_samples,
        "overlap_pct": best_overlap * 100,
        "avg_tp_mult": round(aggregated_tp_mult / tp_mult_count, 2) if tp_mult_count > 0 else 1.0,
        "avg_sl_mult": round(aggregated_sl_mult / tp_mult_count, 2) if tp_mult_count > 0 else 1.0,
    }


def _recency_weighted_win_rate(
    fingerprint: MarketFingerprint,
    recent_trades: list[dict[str, Any]],
) -> float | None:
    """Calculate a recency-weighted win rate for the fingerprint's broad pattern.

    Recent trades get exponentially higher weight. A trade from 5 trades ago
    weighs RECENCY_DECAY_FACTOR^5 = ~0.77x compared to the most recent one.

    This makes the AI adapt faster to changing market conditions.
    """
    # Match trades by broad key (trend|vol|rsi|session|direction)
    broad_key = fingerprint.broad_key
    relevant = [
        t for t in recent_trades
        if t.get("result") in ("tp", "sl")
        and t.get("fingerprint_key", "").startswith(broad_key)
    ]

    # If not enough exact broad matches, try matching just trend+direction
    if len(relevant) < 3:
        trend_dir_key = fingerprint.trend_direction_key
        relevant = [
            t for t in recent_trades
            if t.get("result") in ("tp", "sl")
            and t.get("fingerprint_key", "").split("|")[0] == fingerprint.trend
            and fingerprint.direction in t.get("fingerprint_key", "")
        ]

    if len(relevant) < 2:
        return None

    # Weight: most recent = highest weight
    weighted_tp = 0.0
    weighted_total = 0.0
    for i, trade in enumerate(reversed(relevant)):  # Most recent first
        weight = RECENCY_DECAY_FACTOR ** i
        weighted_total += weight
        if trade.get("result") == "tp":
            weighted_tp += weight

    if weighted_total < 1.0:
        return None

    return round(weighted_tp / weighted_total, 3)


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


def reset_backtest_state() -> None:
    """Reset smart learner state for a fresh backtest run.

    Clears all accumulated patterns and recent trades so that each
    backtest run starts from a clean slate instead of being progressively
    blocked by patterns recorded in previous runs.
    """
    empty = {"patterns": {}, "recent_trades": []}
    _save_db(empty)
    logger.info("Smart learner state reset for new backtest run")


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
