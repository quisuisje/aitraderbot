"""AI Memory - Persistent learning database for the AI brain.

Stores and retrieves:
- Trade history with full context (market state, decisions, outcomes)
- Market regime performance statistics
- Signal effectiveness per market condition
- Optimized parameter sets discovered through experience
- Session/time performance patterns
- Drawdown/recovery patterns
"""

from __future__ import annotations

import json
import logging
import statistics
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

AI_MEMORY_PATH = Path("ai_memory.json")
MAX_TRADE_HISTORY = 1000
MAX_REGIME_ENTRIES = 200


@dataclass
class TradeRecord:
    timestamp: str
    symbol: str
    direction: str
    entry_price: float
    tp_price: float
    sl_price: float
    lot_size: float
    result: str  # "tp", "sl", "timeout"
    profit_pips: float
    duration_minutes: float
    # Market context at entry
    trend_strength: float
    atr_value: float
    atr_mean: float
    rsi_value: float
    volume_strength: float
    spread_pips: float
    regime: str  # "trending", "range", "neutral"
    session: str  # "london", "ny", "asia", "off"
    active_signals: list[str] = field(default_factory=list)
    confidence_score: float = 0.0
    total_score: float = 0.0
    tp_score: float = 0.0
    # AI decision context
    ai_confidence: float = 0.0
    ai_lot_multiplier: float = 1.0
    ai_tp_multiplier: float = 1.0
    ai_sl_multiplier: float = 1.0
    # Trade lifecycle tracking (MFE/MAE)
    max_favorable_excursion: float = 0.0  # Peak progress toward TP (0.0-1.0+)
    max_adverse_excursion: float = 0.0  # Worst drawdown from entry (0.0-1.0+)
    peak_profit_pips: float = 0.0  # Maximum profit in pips during trade


@dataclass
class RegimeStats:
    regime: str
    total_trades: int = 0
    tp_count: int = 0
    sl_count: int = 0
    timeout_count: int = 0
    avg_profit_pips: float = 0.0
    avg_duration: float = 0.0
    best_signals: dict[str, float] = field(default_factory=dict)
    best_rr_ratio: float = 2.0
    best_tp_multiplier: float = 1.0
    best_lot_multiplier: float = 1.0

    @property
    def win_rate(self) -> float:
        total = self.tp_count + self.sl_count
        return self.tp_count / total if total > 0 else 0.0


@dataclass
class SessionStats:
    session: str
    hour: int
    total_trades: int = 0
    tp_count: int = 0
    sl_count: int = 0
    avg_profit_pips: float = 0.0

    @property
    def win_rate(self) -> float:
        total = self.tp_count + self.sl_count
        return self.tp_count / total if total > 0 else 0.0


@dataclass
class SignalEffectiveness:
    signal_name: str
    regime: str
    session: str
    total_used: int = 0
    tp_when_active: int = 0
    sl_when_active: int = 0
    avg_score_when_tp: float = 0.0
    avg_score_when_sl: float = 0.0

    @property
    def win_rate(self) -> float:
        total = self.tp_when_active + self.sl_when_active
        return self.tp_when_active / total if total > 0 else 0.5


@dataclass
class OptimizedParams:
    """AI-discovered optimal parameter set for a specific condition."""
    condition_key: str  # e.g. "trending|london" or "range|ny"
    min_confidence: int = 20
    min_tp_score: float = 8.0
    rr_ratio: float = 2.0
    tp_multiplier: float = 1.0
    sl_multiplier: float = 1.0
    lot_multiplier: float = 1.0
    max_spread: float = 5.0
    cooldown_minutes: int = 3
    features_enabled: dict[str, bool] = field(default_factory=lambda: {
        "fvg": True, "stochastic": True, "bollinger": True,
        "volume": True, "breakout": True, "micro_scalping": True,
    })
    signal_weights: dict[str, float] = field(default_factory=lambda: {
        "fvg": 1.0, "stochastic": 0.8, "bollinger": 0.7,
        "volume": 0.5, "breakout": 0.9,
    })
    sample_count: int = 0
    last_updated: str = ""


class AIMemory:
    """Persistent AI memory that learns and remembers across sessions."""

    def __init__(self, path: Path = AI_MEMORY_PATH):
        self._path = path
        self._data = self._load()

    def _load(self) -> dict[str, Any]:
        if not self._path.exists():
            return self._empty_db()
        try:
            with self._path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return self._empty_db()
            # Ensure all keys exist
            for key in self._empty_db():
                data.setdefault(key, self._empty_db()[key])
            return data
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("AI memory load failed: %s", exc)
            return self._empty_db()

    def _empty_db(self) -> dict[str, Any]:
        return {
            "trades": [],
            "regime_stats": {},
            "session_stats": {},
            "signal_effectiveness": {},
            "optimized_params": {},
            "performance_summary": {
                "total_trades": 0,
                "total_tp": 0,
                "total_sl": 0,
                "total_profit_pips": 0.0,
                "best_streak": 0,
                "worst_streak": 0,
                "current_streak": 0,
                "streak_type": "none",
            },
            "ai_version": 1,
            "last_optimization": "",
        }

    def reset(self) -> None:
        """Reset AI memory to empty state for a fresh backtest run."""
        self._data = self._empty_db()
        self.save()
        logger.info("AI memory reset for new backtest run")

    def save(self) -> None:
        try:
            with self._path.open("w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
        except OSError as exc:
            logger.error("AI memory save failed: %s", exc)

    def record_trade(self, trade: TradeRecord) -> None:
        """Record a completed trade with full context."""
        self._data["trades"].append(asdict(trade))
        if len(self._data["trades"]) > MAX_TRADE_HISTORY:
            self._data["trades"] = self._data["trades"][-MAX_TRADE_HISTORY:]

        # Update performance summary
        perf = self._data["performance_summary"]
        perf["total_trades"] += 1
        perf["total_profit_pips"] += trade.profit_pips

        if trade.result == "tp":
            perf["total_tp"] += 1
            if perf["streak_type"] == "tp":
                perf["current_streak"] += 1
            else:
                perf["current_streak"] = 1
                perf["streak_type"] = "tp"
            perf["best_streak"] = max(perf["best_streak"], perf["current_streak"])
        elif trade.result == "sl":
            perf["total_sl"] += 1
            if perf["streak_type"] == "sl":
                perf["current_streak"] += 1
            else:
                perf["current_streak"] = 1
                perf["streak_type"] = "sl"
            perf["worst_streak"] = max(perf["worst_streak"], perf["current_streak"])

        # Update regime stats
        self._update_regime_stats(trade)
        # Update session stats
        self._update_session_stats(trade)
        # Update signal effectiveness
        self._update_signal_effectiveness(trade)

        self.save()

    def _update_regime_stats(self, trade: TradeRecord) -> None:
        regime_key = trade.regime
        stats = self._data["regime_stats"].setdefault(regime_key, {
            "regime": regime_key, "total_trades": 0, "tp_count": 0,
            "sl_count": 0, "timeout_count": 0, "avg_profit_pips": 0.0,
            "avg_duration": 0.0, "best_signals": {}, "best_rr_ratio": 2.0,
            "best_tp_multiplier": 1.0, "best_lot_multiplier": 1.0,
        })
        stats["total_trades"] += 1
        if trade.result == "tp":
            stats["tp_count"] += 1
        elif trade.result == "sl":
            stats["sl_count"] += 1
        else:
            stats["timeout_count"] += 1

        n = stats["total_trades"]
        stats["avg_profit_pips"] = (stats["avg_profit_pips"] * (n - 1) + trade.profit_pips) / n
        stats["avg_duration"] = (stats["avg_duration"] * (n - 1) + trade.duration_minutes) / n

        # Track signal effectiveness per regime
        for sig in trade.active_signals:
            sig_key = sig.lower()
            current = stats["best_signals"].get(sig_key, {"tp": 0, "total": 0})
            if isinstance(current, (int, float)):
                current = {"tp": 0, "total": 0}
            current["total"] = current.get("total", 0) + 1
            if trade.result == "tp":
                current["tp"] = current.get("tp", 0) + 1
            stats["best_signals"][sig_key] = current

        # Track best parameters from winning trades
        if trade.result == "tp":
            stats["best_tp_multiplier"] = (
                stats["best_tp_multiplier"] * 0.9 + trade.ai_tp_multiplier * 0.1
            )
            stats["best_lot_multiplier"] = (
                stats["best_lot_multiplier"] * 0.9 + trade.ai_lot_multiplier * 0.1
            )

    def _update_session_stats(self, trade: TradeRecord) -> None:
        try:
            ts = datetime.fromisoformat(trade.timestamp)
            hour = ts.hour
        except (ValueError, TypeError):
            hour = 12
        session_key = f"{trade.session}_{hour}"
        stats = self._data["session_stats"].setdefault(session_key, {
            "session": trade.session, "hour": hour,
            "total_trades": 0, "tp_count": 0, "sl_count": 0,
            "avg_profit_pips": 0.0,
        })
        stats["total_trades"] += 1
        if trade.result == "tp":
            stats["tp_count"] += 1
        elif trade.result == "sl":
            stats["sl_count"] += 1
        n = stats["total_trades"]
        stats["avg_profit_pips"] = (stats["avg_profit_pips"] * (n - 1) + trade.profit_pips) / n

    def _update_signal_effectiveness(self, trade: TradeRecord) -> None:
        for sig in trade.active_signals:
            eff_key = f"{sig.lower()}|{trade.regime}|{trade.session}"
            eff = self._data["signal_effectiveness"].setdefault(eff_key, {
                "signal_name": sig.lower(), "regime": trade.regime,
                "session": trade.session, "total_used": 0,
                "tp_when_active": 0, "sl_when_active": 0,
                "avg_score_when_tp": 0.0, "avg_score_when_sl": 0.0,
            })
            eff["total_used"] += 1
            if trade.result == "tp":
                n = eff["tp_when_active"] + 1
                eff["tp_when_active"] = n
                eff["avg_score_when_tp"] = (
                    eff["avg_score_when_tp"] * (n - 1) + trade.total_score
                ) / n
            elif trade.result == "sl":
                n = eff["sl_when_active"] + 1
                eff["sl_when_active"] = n
                eff["avg_score_when_sl"] = (
                    eff["avg_score_when_sl"] * (n - 1) + trade.total_score
                ) / n

    def get_regime_stats(self, regime: str) -> dict[str, Any]:
        return self._data["regime_stats"].get(regime, {})

    def get_session_stats(self, session: str, hour: int) -> dict[str, Any]:
        return self._data["session_stats"].get(f"{session}_{hour}", {})

    def get_signal_effectiveness(self, signal: str, regime: str, session: str) -> dict[str, Any]:
        return self._data["signal_effectiveness"].get(f"{signal}|{regime}|{session}", {})

    def get_optimized_params(self, condition_key: str) -> dict[str, Any] | None:
        return self._data["optimized_params"].get(condition_key)

    def save_optimized_params(self, params: OptimizedParams) -> None:
        self._data["optimized_params"][params.condition_key] = asdict(params)
        self.save()

    def get_performance_summary(self) -> dict[str, Any]:
        return self._data["performance_summary"]

    def get_recent_trades(self, count: int = 50) -> list[dict[str, Any]]:
        return self._data["trades"][-count:]

    def get_recent_win_rate(self, count: int = 20) -> float:
        recent = self._data["trades"][-count:]
        completed = [t for t in recent if t.get("result") in ("tp", "sl")]
        if not completed:
            return 0.5
        tp = sum(1 for t in completed if t["result"] == "tp")
        return tp / len(completed)

    def get_best_signals_for_condition(self, regime: str, session: str) -> dict[str, float]:
        """Return signal win rates for given market condition.

        Lowered sample requirement to 2 for faster learning.
        Also falls back to regime-only data if regime+session has insufficient samples.
        """
        result = {}
        all_signals = ["fvg", "stochastic", "bollinger", "volume", "breakout"]
        for sig in all_signals:
            eff = self.get_signal_effectiveness(sig, regime, session)
            if eff:
                total = eff.get("tp_when_active", 0) + eff.get("sl_when_active", 0)
                if total >= 2:  # Lowered from 3
                    result[sig] = eff["tp_when_active"] / total
                else:
                    # Fallback: aggregate across all sessions for this regime
                    _fallback_tp = 0
                    _fallback_sl = 0
                    for _sess in ("london", "ny", "asia", "off"):
                        _fb_eff = self.get_signal_effectiveness(sig, regime, _sess)
                        if _fb_eff:
                            _fallback_tp += _fb_eff.get("tp_when_active", 0)
                            _fallback_sl += _fb_eff.get("sl_when_active", 0)
                    _fallback_total = _fallback_tp + _fallback_sl
                    if _fallback_total >= 3:
                        result[sig] = _fallback_tp / _fallback_total
                    else:
                        result[sig] = 0.5
            else:
                result[sig] = 0.5
        return result

    def get_avg_profit_by_direction(self, direction: str, count: int = 50) -> float:
        recent = [t for t in self._data["trades"][-count:] if t.get("direction") == direction]
        if not recent:
            return 0.0
        return statistics.mean(t.get("profit_pips", 0.0) for t in recent)

    def get_mfe_stats_for_condition(self, regime: str, session: str) -> dict[str, float]:
        """Analyze MFE (Maximum Favorable Excursion) for a market condition.

        Returns stats about typical peak progress achieved before trade closes.
        This tells us: "in this condition, trades typically reach X% of TP before closing."

        Used to set dynamic trailing activation and early exit thresholds.
        """
        trades = [
            t for t in self._data["trades"]
            if t.get("regime") == regime and t.get("session") == session
            and t.get("max_favorable_excursion", 0) > 0
        ]
        if len(trades) < 2:
            return {
                "avg_mfe": 0.0, "median_mfe": 0.0, "min_mfe": 0.0,
                "sl_trades_avg_mfe": 0.0, "sample_count": 0,
                "optimal_trail_activation": 0.3,
                "tp_miss_rate": 0.0,
            }

        all_mfe = [t.get("max_favorable_excursion", 0.0) for t in trades]
        sl_trades = [t for t in trades if t.get("result") == "sl"]
        sl_mfe = [t.get("max_favorable_excursion", 0.0) for t in sl_trades]

        # "TP miss" = trades that got >= 70% to TP but ended as SL
        tp_misses = [t for t in sl_trades if t.get("max_favorable_excursion", 0) >= 0.7]
        tp_miss_rate = len(tp_misses) / len(trades) if trades else 0.0

        avg_mfe = statistics.mean(all_mfe) if all_mfe else 0.0
        median_mfe = statistics.median(all_mfe) if all_mfe else 0.0
        sl_avg_mfe = statistics.mean(sl_mfe) if sl_mfe else 0.0

        # Optimal trailing activation = slightly below median MFE of losing trades
        # This catches trades just before they typically reverse
        if sl_mfe and len(sl_mfe) >= 3:
            sorted_sl_mfe = sorted(sl_mfe)
            # Use 25th percentile of losing trade MFE as activation point
            p25_idx = max(0, len(sorted_sl_mfe) // 4)
            optimal_activation = max(0.15, sorted_sl_mfe[p25_idx] - 0.1)
        else:
            optimal_activation = 0.3

        return {
            "avg_mfe": round(avg_mfe, 3),
            "median_mfe": round(median_mfe, 3),
            "min_mfe": round(min(all_mfe) if all_mfe else 0.0, 3),
            "sl_trades_avg_mfe": round(sl_avg_mfe, 3),
            "sample_count": len(trades),
            "optimal_trail_activation": round(min(optimal_activation, 0.5), 3),
            "tp_miss_rate": round(tp_miss_rate, 3),
        }

    def get_pattern_exit_intelligence(self, regime: str, session: str, direction: str) -> dict[str, Any]:
        """Get intelligent exit recommendations based on historical trades.

        Analyzes past trades to determine:
        - When trades in this condition typically peak in profit
        - How many trades nearly hit TP but reversed (TP misses)
        - Optimal moment to tighten trailing stop
        - Whether early partial exit is recommended
        """
        trades = [
            t for t in self._data["trades"]
            if t.get("regime") == regime
            and t.get("session") == session
            and t.get("direction") == direction
        ]

        if len(trades) < 3:
            return {
                "has_data": False,
                "early_exit_recommended": False,
                "recommended_trail_activation": 0.3,
                "recommended_profit_lock_pct": 0.5,
                "avg_winning_duration": 15.0,
                "avg_losing_duration": 10.0,
                "tp_miss_rate": 0.0,
                "aggressive_protection": False,
            }

        tp_trades = [t for t in trades if t.get("result") == "tp"]
        sl_trades = [t for t in trades if t.get("result") == "sl"]
        win_rate = len(tp_trades) / len(trades) if trades else 0.5

        # Analyze MFE of losing trades - how close did they get to TP?
        sl_mfe_values = [t.get("max_favorable_excursion", 0.0) for t in sl_trades if t.get("max_favorable_excursion", 0) > 0]
        tp_misses = [m for m in sl_mfe_values if m >= 0.5]  # Got 50%+ to TP but lost (lowered from 60%)
        severe_misses = [m for m in sl_mfe_values if m >= 0.75]  # Got 75%+ to TP but lost
        tp_miss_rate = len(tp_misses) / len(trades) if trades else 0.0

        # Average durations
        avg_win_dur = statistics.mean(t.get("duration_minutes", 15) for t in tp_trades) if tp_trades else 15.0
        avg_lose_dur = statistics.mean(t.get("duration_minutes", 10) for t in sl_trades) if sl_trades else 10.0

        # Determine if we need aggressive protection
        # Lowered thresholds: even 10% miss rate is a pattern worth acting on
        avg_sl_mfe = statistics.mean(sl_mfe_values) if sl_mfe_values else 0.0
        aggressive = (
            tp_miss_rate > 0.10  # Lowered from 0.15
            or len(severe_misses) >= 2  # Any severe misses = aggressive
            or (win_rate < 0.45 and avg_sl_mfe > 0.35)  # Lowered MFE threshold
        )

        # Early exit recommended if trades frequently almost hit TP but reverse
        early_exit = (
            tp_miss_rate > 0.15  # Lowered from 0.2
            or len(severe_misses) >= 2
            or (win_rate < 0.4 and len(sl_mfe_values) >= 3)
        )

        # Dynamic trailing activation
        if sl_mfe_values and len(sl_mfe_values) >= 3:
            sorted_mfe = sorted(sl_mfe_values)
            p25 = sorted_mfe[len(sorted_mfe) // 4]
            trail_activation = max(0.15, min(0.45, p25 - 0.05))
        else:
            trail_activation = 0.3

        # Profit lock percentage - higher if more trades miss TP
        if aggressive:
            lock_pct = 0.65
        elif win_rate >= 0.6:
            lock_pct = 0.4  # Winning condition: let profits run
        else:
            lock_pct = 0.5

        return {
            "has_data": True,
            "early_exit_recommended": early_exit,
            "recommended_trail_activation": round(trail_activation, 3),
            "recommended_profit_lock_pct": round(lock_pct, 2),
            "avg_winning_duration": round(avg_win_dur, 1),
            "avg_losing_duration": round(avg_lose_dur, 1),
            "tp_miss_rate": round(tp_miss_rate, 3),
            "aggressive_protection": aggressive,
            "win_rate": round(win_rate, 3),
            "sample_count": len(trades),
        }

    def optimize_params_for_condition(self, regime: str, session: str) -> OptimizedParams:
        """Analyze trade history and generate optimized parameters for condition."""
        condition_key = f"{regime}|{session}"
        trades = [
            t for t in self._data["trades"]
            if t.get("regime") == regime and t.get("session") == session
        ]

        if len(trades) < 3:
            # Not enough data, return defaults
            existing = self.get_optimized_params(condition_key)
            if existing:
                return OptimizedParams(**existing)
            return OptimizedParams(condition_key=condition_key)

        tp_trades = [t for t in trades if t.get("result") == "tp"]
        sl_trades = [t for t in trades if t.get("result") == "sl"]

        # Calculate optimal confidence threshold
        if tp_trades:
            avg_tp_confidence = statistics.mean(t.get("confidence_score", 50) for t in tp_trades)
            min_tp_confidence = min(t.get("confidence_score", 50) for t in tp_trades)
        else:
            avg_tp_confidence = 30
            min_tp_confidence = 20

        # Optimal confidence = midpoint between worst TP confidence and avg SL confidence
        if sl_trades:
            avg_sl_confidence = statistics.mean(t.get("confidence_score", 50) for t in sl_trades)
            optimal_confidence = int((min_tp_confidence + avg_sl_confidence) / 2)
        else:
            optimal_confidence = max(15, int(min_tp_confidence * 0.8))

        # Calculate optimal TP multiplier
        if tp_trades:
            avg_tp_mult = statistics.mean(t.get("ai_tp_multiplier", 1.0) for t in tp_trades)
        else:
            avg_tp_mult = 1.0

        # Calculate optimal lot multiplier based on win rate
        win_rate = len(tp_trades) / len(trades) if trades else 0.5
        if win_rate >= 0.65:
            lot_mult = 1.3
        elif win_rate >= 0.50:
            lot_mult = 1.0
        elif win_rate >= 0.40:
            lot_mult = 0.7
        else:
            lot_mult = 0.5

        # Calculate best signal weights
        signal_win_rates = self.get_best_signals_for_condition(regime, session)
        signal_weights = {}
        for sig, wr in signal_win_rates.items():
            if wr >= 0.6:
                signal_weights[sig] = 1.2 + (wr - 0.6) * 2.0
            elif wr >= 0.4:
                signal_weights[sig] = 0.8
            else:
                signal_weights[sig] = 0.3

        # Determine which features to enable
        features = {}
        for sig in ["fvg", "stochastic", "bollinger", "volume", "breakout"]:
            eff = self.get_signal_effectiveness(sig, regime, session)
            total = eff.get("total_used", 0) if eff else 0
            if total >= 5:
                wr = signal_win_rates.get(sig, 0.5)
                features[f"use_{sig}" if sig != "breakout" else "use_breakout"] = wr >= 0.35
            else:
                features[f"use_{sig}" if sig != "breakout" else "use_breakout"] = True
        features["micro_scalping"] = win_rate >= 0.5

        # TP score threshold
        if tp_trades:
            avg_tp_score = statistics.mean(t.get("tp_score", 8.0) for t in tp_trades)
            min_tp_score = max(3.0, avg_tp_score * 0.6)
        else:
            min_tp_score = 8.0

        params = OptimizedParams(
            condition_key=condition_key,
            min_confidence=max(10, min(50, optimal_confidence)),
            min_tp_score=round(min_tp_score, 1),
            rr_ratio=2.0 if win_rate >= 0.5 else 2.5,
            tp_multiplier=round(avg_tp_mult, 2),
            sl_multiplier=1.0,
            lot_multiplier=round(lot_mult, 2),
            max_spread=5.0,
            cooldown_minutes=2 if win_rate >= 0.6 else 3,
            features_enabled=features,
            signal_weights=signal_weights,
            sample_count=len(trades),
            last_updated=datetime.now(timezone.utc).isoformat(),
        )
        self.save_optimized_params(params)
        return params
