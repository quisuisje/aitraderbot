"""AI Autonomous Controller - Master orchestrator for fully autonomous operation.

This is the top-level AI module that coordinates all other AI modules:
1. Orchestrates the AI Brain, Self-Healer, Strategy Evolver, and Wealth Manager
2. Makes meta-decisions (when to evolve, when to heal, when to pause)
3. Implements safety circuit breakers
4. Manages autonomous mode transitions
5. Generates comprehensive status reports
6. Ensures the bot runs 24/7 without human intervention
7. Applies evolved parameters to the AI brain
8. Coordinates between all AI subsystems
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

from .ai_self_healer import (
    run_self_healing_scan,
    record_error,
    get_healer_summary,
    get_signal_weight_adjustments,
    load_healer_state,
)
from .ai_strategy_evolver import (
    run_evolution,
    get_best_genome,
    get_evolver_summary,
    ParameterGenome,
)
from .ai_wealth_manager import (
    record_trade_result as wealth_record_trade,
    get_lot_multiplier as wealth_get_lot_multiplier,
    get_confidence_boost,
    should_allow_trade,
    get_session_recommendation,
    get_wealth_summary,
)

logger = logging.getLogger(__name__)

CONTROLLER_STATE_PATH = Path("ai_controller_state.json")

# How often to run each subsystem
HEAL_INTERVAL_SECONDS = 300     # 5 minutes
EVOLVE_INTERVAL_TRADES = 15     # Every 15 trades
EVOLVE_INTERVAL_SECONDS = 1800  # Or every 30 minutes at minimum
REPORT_INTERVAL_SECONDS = 900   # 15 minute status reports


@dataclass
class AutonomousMode:
    """Current autonomous operation mode."""
    mode: str  # "aggressive", "normal", "cautious", "defensive", "paused"
    reason: str
    since: str = ""
    auto_resume_at: str = ""  # When to auto-resume if paused


@dataclass
class ControllerState:
    """Persistent state for the autonomous controller."""
    mode: dict[str, Any] = field(default_factory=lambda: {
        "mode": "normal", "reason": "Baslangic", "since": "", "auto_resume_at": ""
    })
    last_heal_scan: str = ""
    last_evolution: str = ""
    last_report: str = ""
    trades_since_evolution: int = 0
    total_autonomous_hours: float = 0.0
    start_time: str = ""
    # Circuit breaker
    circuit_breaker_active: bool = False
    circuit_breaker_reason: str = ""
    circuit_breaker_until: str = ""
    # Meta stats
    mode_history: list[dict[str, str]] = field(default_factory=list)
    total_mode_changes: int = 0


def load_controller_state() -> ControllerState:
    if not CONTROLLER_STATE_PATH.exists():
        return ControllerState(start_time=datetime.now(timezone.utc).isoformat())
    try:
        data = json.loads(CONTROLLER_STATE_PATH.read_text(encoding="utf-8"))
        return ControllerState(**{k: v for k, v in data.items() if k in ControllerState.__dataclass_fields__})
    except (json.JSONDecodeError, OSError, TypeError):
        return ControllerState(start_time=datetime.now(timezone.utc).isoformat())


def save_controller_state(state: ControllerState) -> None:
    try:
        CONTROLLER_STATE_PATH.write_text(
            json.dumps(asdict(state), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.error("Controller state save failed: %s", exc)


def autonomous_tick(
    config: Any,
    memory: Any,
    open_trades: dict[str, dict],
    recent_results: list[str],
    session: str = "unknown",
) -> dict[str, Any]:
    """Main autonomous controller tick - called every loop iteration.

    Coordinates all AI subsystems and returns directives for the main loop.

    Returns dict with:
    - allow_trade: bool
    - lot_multiplier: float
    - confidence_boost: int
    - evolved_params: dict or None
    - mode: str
    - alerts: list[str]
    """
    state = load_controller_state()
    now = datetime.now(timezone.utc)
    directives: dict[str, Any] = {
        "allow_trade": True,
        "lot_multiplier": 1.0,
        "confidence_boost": 0,
        "evolved_params": None,
        "mode": "normal",
        "alerts": [],
        "signal_adjustments": {},
    }

    # Check circuit breaker
    if state.circuit_breaker_active:
        if state.circuit_breaker_until:
            try:
                resume_time = datetime.fromisoformat(state.circuit_breaker_until)
                if resume_time.tzinfo is None:
                    resume_time = resume_time.replace(tzinfo=timezone.utc)
                if now >= resume_time:
                    state.circuit_breaker_active = False
                    state.circuit_breaker_reason = ""
                    state.circuit_breaker_until = ""
                    logger.info("Controller: Circuit breaker kaldirildi")
                else:
                    directives["allow_trade"] = False
                    directives["mode"] = "paused"
                    directives["alerts"].append(
                        f"Circuit breaker aktif: {state.circuit_breaker_reason}"
                    )
                    save_controller_state(state)
                    return directives
            except (ValueError, TypeError):
                state.circuit_breaker_active = False

    # 1. Run self-healing scan periodically
    should_heal = False
    if state.last_heal_scan:
        try:
            last_heal = datetime.fromisoformat(state.last_heal_scan)
            if last_heal.tzinfo is None:
                last_heal = last_heal.replace(tzinfo=timezone.utc)
            should_heal = (now - last_heal).total_seconds() >= HEAL_INTERVAL_SECONDS
        except (ValueError, TypeError):
            should_heal = True
    else:
        should_heal = True

    heal_issues = []
    if should_heal:
        try:
            heal_issues = run_self_healing_scan(config, memory, open_trades, recent_results)
            state.last_heal_scan = now.isoformat()

            # Check for critical issues
            critical_count = sum(1 for i in heal_issues if i.severity == "critical")
            if critical_count >= 3:
                _activate_circuit_breaker(
                    state, "Coklu kritik sorun tespit edildi", minutes=30
                )
                directives["allow_trade"] = False
                directives["alerts"].append("3+ kritik sorun, 30dk durduruldu")
        except Exception as exc:
            logger.warning("Self-healing scan failed: %s", exc)
            record_error(str(exc))

    # 2. Get signal weight adjustments from healer
    try:
        directives["signal_adjustments"] = get_signal_weight_adjustments()
    except Exception:
        pass

    # 3. Run strategy evolution periodically
    should_evolve = False
    if state.trades_since_evolution >= EVOLVE_INTERVAL_TRADES:
        should_evolve = True
    elif state.last_evolution:
        try:
            last_ev = datetime.fromisoformat(state.last_evolution)
            if last_ev.tzinfo is None:
                last_ev = last_ev.replace(tzinfo=timezone.utc)
            should_evolve = (now - last_ev).total_seconds() >= EVOLVE_INTERVAL_SECONDS
        except (ValueError, TypeError):
            should_evolve = True
    else:
        should_evolve = state.trades_since_evolution >= 10  # First evolution after 10 trades

    if should_evolve:
        try:
            # Get current regime from memory
            recent_trades = memory.get_recent_trades(5)
            regime = "all"
            if recent_trades:
                last_regime = recent_trades[-1].get("regime", "all")
                if last_regime:
                    regime = last_regime

            best_genome = run_evolution(memory, regime=regime, session=session)
            state.last_evolution = now.isoformat()
            state.trades_since_evolution = 0

            if best_genome and best_genome.fitness > 30:
                directives["evolved_params"] = {
                    "min_confidence": best_genome.min_confidence,
                    "lot_multiplier": best_genome.lot_multiplier,
                    "tp_multiplier": best_genome.tp_multiplier,
                    "sl_multiplier": best_genome.sl_multiplier,
                    "rr_ratio": best_genome.rr_ratio,
                    "signal_weights": best_genome.signal_weights,
                    "max_duration_minutes": best_genome.max_duration_minutes,
                    "trailing_activation": best_genome.trailing_activation,
                    "fitness": best_genome.fitness,
                    "win_rate": best_genome.win_rate,
                }
                logger.info(
                    "Controller: Evolved params uygulanacak (fitness=%.1f, WR=%.0f%%)",
                    best_genome.fitness, best_genome.win_rate * 100,
                )
        except Exception as exc:
            logger.warning("Strategy evolution failed: %s", exc)

    # 4. Wealth management directives
    try:
        wealth_allowed, wealth_reason = should_allow_trade()
        if not wealth_allowed:
            directives["allow_trade"] = False
            directives["alerts"].append(f"Wealth Manager: {wealth_reason}")

        directives["lot_multiplier"] = wealth_get_lot_multiplier()
        directives["confidence_boost"] = get_confidence_boost()

        # Session recommendation
        session_rec = get_session_recommendation(session)
        if not session_rec.get("recommended", True):
            directives["lot_multiplier"] *= session_rec.get("lot_adjustment", 1.0)
            directives["alerts"].append(session_rec.get("reason", ""))
        else:
            directives["lot_multiplier"] *= session_rec.get("lot_adjustment", 1.0)
    except Exception as exc:
        logger.warning("Wealth management check failed: %s", exc)

    # 5. Determine overall mode
    mode = _determine_mode(state, heal_issues, directives)
    directives["mode"] = mode
    state.mode = {"mode": mode, "reason": "auto", "since": now.isoformat()}

    save_controller_state(state)
    return directives


def on_trade_completed(
    result: str,
    profit_pips: float,
    session: str = "unknown",
) -> None:
    """Called when a trade completes. Updates all subsystems."""
    state = load_controller_state()
    state.trades_since_evolution += 1
    save_controller_state(state)

    # Update wealth manager
    try:
        wealth_record_trade(result, profit_pips, session)
    except Exception as exc:
        logger.warning("Wealth record failed: %s", exc)


def on_error(error_msg: str) -> None:
    """Called when an error occurs."""
    record_error(error_msg)


def get_autonomous_status() -> dict[str, Any]:
    """Get comprehensive autonomous status for dashboard."""
    state = load_controller_state()

    # Calculate uptime
    uptime_hours = 0.0
    if state.start_time:
        try:
            start = datetime.fromisoformat(state.start_time)
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            uptime_hours = (datetime.now(timezone.utc) - start).total_seconds() / 3600
        except (ValueError, TypeError):
            pass

    status = {
        "mode": state.mode.get("mode", "normal"),
        "mode_reason": state.mode.get("reason", ""),
        "uptime_hours": round(uptime_hours, 1),
        "circuit_breaker": state.circuit_breaker_active,
        "circuit_breaker_reason": state.circuit_breaker_reason,
        "trades_until_evolution": max(0, EVOLVE_INTERVAL_TRADES - state.trades_since_evolution),
    }

    # Merge subsystem summaries
    try:
        status["healer"] = get_healer_summary()
    except Exception:
        status["healer"] = {}

    try:
        status["evolver"] = get_evolver_summary()
    except Exception:
        status["evolver"] = {}

    try:
        status["wealth"] = get_wealth_summary()
    except Exception:
        status["wealth"] = {}

    return status


def generate_status_report() -> str:
    """Generate a human-readable status report."""
    status = get_autonomous_status()
    wealth = status.get("wealth", {})
    healer = status.get("healer", {})
    evolver = status.get("evolver", {})

    lines = [
        "=== AI OTONOM DURUM RAPORU ===",
        f"Mod: {status['mode'].upper()}",
        f"Calisma suresi: {status['uptime_hours']:.1f} saat",
        "",
        "--- Servet Yonetimi ---",
        f"Toplam kar: {wealth.get('total_profit_pips', 0):.1f} pip",
        f"Bugun: {wealth.get('today_profit_pips', 0):.1f} pip ({wealth.get('today_trades', 0)} islem)",
        f"Hedef: %{wealth.get('daily_target_pct', 0):.0f}",
        f"Drawdown: Seviye {wealth.get('drawdown_level', 0)} ({wealth.get('drawdown_name', 'Normal')})",
        f"Compound: Seviye {wealth.get('compound_level', 0)}",
        f"Lot carpani: {wealth.get('lot_multiplier', 1.0):.2f}x",
        "",
        "--- Strateji Evrimi ---",
        f"Nesil: {evolver.get('generation', 0)}",
        f"En iyi fitness: {evolver.get('best_fitness', 0):.1f}",
        f"Populasyon sayisi: {evolver.get('populations', 0)}",
        "",
        "--- Kendini Iyilestirme ---",
        f"Toplam duzeltme: {healer.get('total_fixes', 0)}",
        f"Tespit edilen sorun: {healer.get('total_issues', 0)}",
        f"Sinyal duzeltmeleri: {healer.get('signal_fixes', 0)}",
        "",
        f"Sonraki evolusyona: {status.get('trades_until_evolution', 0)} islem",
    ]

    if status.get("circuit_breaker"):
        lines.insert(2, f"CIRCUIT BREAKER: {status['circuit_breaker_reason']}")

    return "\n".join(lines)


# ============================================================================
# Internal functions
# ============================================================================

def _activate_circuit_breaker(state: ControllerState, reason: str, minutes: int = 30) -> None:
    """Activate the circuit breaker to pause all trading."""
    state.circuit_breaker_active = True
    state.circuit_breaker_reason = reason
    resume_time = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    state.circuit_breaker_until = resume_time.isoformat()
    logger.warning(
        "CIRCUIT BREAKER AKTIF: %s | %d dk sonra kaldirilacak",
        reason, minutes,
    )


def _determine_mode(
    state: ControllerState,
    heal_issues: list,
    directives: dict,
) -> str:
    """Determine the overall autonomous mode."""
    if state.circuit_breaker_active:
        return "paused"

    if not directives.get("allow_trade", True):
        return "paused"

    # Count critical issues
    critical = sum(1 for i in heal_issues if hasattr(i, 'severity') and i.severity == "critical")
    warnings = sum(1 for i in heal_issues if hasattr(i, 'severity') and i.severity == "warning")

    if critical >= 2:
        return "defensive"
    elif critical >= 1 or warnings >= 3:
        return "cautious"

    # Check wealth manager's drawdown level
    try:
        wealth = get_wealth_summary()
        dd_level = wealth.get("drawdown_level", 0)
        if dd_level >= 3:
            return "defensive"
        elif dd_level >= 2:
            return "cautious"
        elif dd_level == 0 and wealth.get("compound_level", 0) >= 3:
            return "aggressive"
    except Exception:
        pass

    return "normal"
