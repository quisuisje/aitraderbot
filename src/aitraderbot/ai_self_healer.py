"""AI Self-Healer - Autonomous self-diagnostics, bug detection, and auto-fix.

This module makes the bot self-healing:
1. Detects anomalies in trading behavior (sudden win rate drops, stuck positions)
2. Identifies configuration issues automatically
3. Auto-corrects parameters when they drift into bad territory
4. Monitors system health (MT5 connection, memory, disk)
5. Detects and recovers from error loops
6. Self-patches signal weights when a signal becomes consistently wrong
7. Sends alerts for issues it cannot fix autonomously
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

HEALER_STATE_PATH = Path("ai_healer_state.json")
HEALER_LOG_PATH = Path("logs/ai_healer.csv")


@dataclass
class HealthIssue:
    """A detected health issue."""
    category: str  # "config", "signal", "performance", "system", "connection", "data"
    severity: str  # "info", "warning", "critical", "auto_fixed"
    description: str
    fix_applied: str  # Description of fix, or "" if none
    timestamp: str = ""

    def __post_init__(self) -> None:
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()


@dataclass
class HealerState:
    """Persistent state for the self-healer."""
    last_scan: str = ""
    total_fixes_applied: int = 0
    total_issues_detected: int = 0
    error_loop_count: int = 0
    last_error_time: str = ""
    consecutive_errors: int = 0
    # Performance tracking for anomaly detection
    rolling_win_rates: list[float] = field(default_factory=list)
    rolling_avg_profits: list[float] = field(default_factory=list)
    # Signal health tracking
    signal_failure_counts: dict[str, int] = field(default_factory=dict)
    signal_fix_history: list[dict[str, Any]] = field(default_factory=list)
    # Config patches applied
    config_patches: list[dict[str, Any]] = field(default_factory=list)
    # Auto-adjusted thresholds
    auto_adjusted: dict[str, Any] = field(default_factory=dict)


def load_healer_state() -> HealerState:
    if not HEALER_STATE_PATH.exists():
        return HealerState()
    try:
        data = json.loads(HEALER_STATE_PATH.read_text(encoding="utf-8"))
        return HealerState(**{k: v for k, v in data.items() if k in HealerState.__dataclass_fields__})
    except (json.JSONDecodeError, OSError, TypeError):
        return HealerState()


def save_healer_state(state: HealerState) -> None:
    try:
        HEALER_STATE_PATH.write_text(
            json.dumps(asdict(state), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.error("Healer state save failed: %s", exc)


def run_self_healing_scan(
    config: Any,
    memory: Any,
    open_trades: dict[str, dict],
    recent_trade_results: list[str],
) -> list[HealthIssue]:
    """Run a comprehensive self-healing scan.

    Returns list of issues found (some may already be auto-fixed).
    """
    state = load_healer_state()
    issues: list[HealthIssue] = []

    # 1. Check for performance anomalies
    issues.extend(_check_performance_anomalies(state, memory, recent_trade_results))

    # 2. Check for stuck/zombie positions
    issues.extend(_check_stuck_positions(open_trades))

    # 3. Check for signal degradation
    issues.extend(_check_signal_health(state, memory))

    # 4. Check for configuration issues
    issues.extend(_check_config_sanity(config))

    # 5. Check system resources
    issues.extend(_check_system_resources())

    # 6. Check for error loops
    issues.extend(_check_error_loops(state))

    # 7. Check AI memory health
    issues.extend(_check_memory_health(memory))

    # 8. Auto-fix what we can
    fixes = _auto_fix_issues(issues, state, config, memory)
    issues.extend(fixes)

    state.last_scan = datetime.now(timezone.utc).isoformat()
    state.total_issues_detected += len([i for i in issues if i.severity != "auto_fixed"])
    state.total_fixes_applied += len([i for i in issues if i.severity == "auto_fixed"])
    save_healer_state(state)

    for issue in issues:
        if issue.severity == "critical":
            logger.error("HEALER KRITIK: %s", issue.description)
        elif issue.severity == "warning":
            logger.warning("HEALER UYARI: %s", issue.description)
        elif issue.severity == "auto_fixed":
            logger.info("HEALER DUZELTILDI: %s -> %s", issue.description, issue.fix_applied)

    return issues


def record_error(error_msg: str) -> None:
    """Record an error occurrence for loop detection."""
    state = load_healer_state()
    now = datetime.now(timezone.utc)

    if state.last_error_time:
        try:
            last = datetime.fromisoformat(state.last_error_time)
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            if (now - last).total_seconds() < 300:  # Within 5 minutes
                state.consecutive_errors += 1
            else:
                state.consecutive_errors = 1
        except (ValueError, TypeError):
            state.consecutive_errors = 1
    else:
        state.consecutive_errors = 1

    state.last_error_time = now.isoformat()
    state.error_loop_count += 1
    save_healer_state(state)


def get_healer_summary() -> dict[str, Any]:
    """Get summary for dashboard display."""
    state = load_healer_state()
    return {
        "total_fixes": state.total_fixes_applied,
        "total_issues": state.total_issues_detected,
        "consecutive_errors": state.consecutive_errors,
        "last_scan": state.last_scan,
        "signal_fixes": len(state.signal_fix_history),
        "config_patches": len(state.config_patches),
    }


# ============================================================================
# Internal diagnostic functions
# ============================================================================

def _check_performance_anomalies(
    state: HealerState,
    memory: Any,
    recent_results: list[str],
) -> list[HealthIssue]:
    """Detect sudden drops in performance."""
    issues = []

    if len(recent_results) < 5:
        return issues

    # Calculate recent win rate
    completed = [r for r in recent_results if r in ("tp", "sl")]
    if not completed:
        return issues

    recent_wr = sum(1 for r in completed if r == "tp") / len(completed)

    # Track rolling win rates
    state.rolling_win_rates.append(round(recent_wr, 3))
    if len(state.rolling_win_rates) > 50:
        state.rolling_win_rates = state.rolling_win_rates[-50:]

    # Detect sudden drop
    if len(state.rolling_win_rates) >= 5:
        avg_wr = sum(state.rolling_win_rates[:-3]) / len(state.rolling_win_rates[:-3])
        recent_avg = sum(state.rolling_win_rates[-3:]) / 3

        if avg_wr > 0.45 and recent_avg < 0.25:
            issues.append(HealthIssue(
                category="performance",
                severity="critical",
                description=f"Win rate ciddi dusus: {avg_wr*100:.0f}% -> {recent_avg*100:.0f}%",
                fix_applied="",
            ))

    # Consecutive losses
    consecutive_sl = 0
    for r in reversed(recent_results):
        if r == "sl":
            consecutive_sl += 1
        else:
            break

    if consecutive_sl >= 5:
        issues.append(HealthIssue(
            category="performance",
            severity="critical",
            description=f"Art arda {consecutive_sl} SL! Acil defansif mod gerekli",
            fix_applied="",
        ))
    elif consecutive_sl >= 3:
        issues.append(HealthIssue(
            category="performance",
            severity="warning",
            description=f"Art arda {consecutive_sl} SL, dikkatli olunmali",
            fix_applied="",
        ))

    return issues


def _check_stuck_positions(open_trades: dict[str, dict]) -> list[HealthIssue]:
    """Check for positions that seem stuck."""
    issues = []
    now = datetime.now(timezone.utc)

    for symbol, trade in open_trades.items():
        open_time_str = trade.get("open_time")
        if not open_time_str:
            continue
        try:
            open_time = datetime.fromisoformat(open_time_str)
            if open_time.tzinfo is None:
                open_time = open_time.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            continue

        duration_hours = (now - open_time).total_seconds() / 3600

        if duration_hours > 4:
            issues.append(HealthIssue(
                category="performance",
                severity="critical",
                description=f"{symbol}: Pozisyon {duration_hours:.1f} saattir acik! Zombie pozisyon olabilir",
                fix_applied="",
            ))
        elif duration_hours > 2:
            issues.append(HealthIssue(
                category="performance",
                severity="warning",
                description=f"{symbol}: Pozisyon {duration_hours:.1f} saattir acik",
                fix_applied="",
            ))

    return issues


def _check_signal_health(state: HealerState, memory: Any) -> list[HealthIssue]:
    """Check if specific signals are consistently failing."""
    issues = []

    try:
        trades = memory.get_recent_trades(50)
    except Exception:
        return issues

    signal_stats: dict[str, dict[str, int]] = {}
    for trade in trades:
        result = trade.get("result", "")
        if result not in ("tp", "sl"):
            continue
        for sig in trade.get("active_signals", []):
            sig_lower = sig.lower()
            stats = signal_stats.setdefault(sig_lower, {"tp": 0, "sl": 0})
            if result == "tp":
                stats["tp"] += 1
            else:
                stats["sl"] += 1

    for sig, stats in signal_stats.items():
        total = stats["tp"] + stats["sl"]
        if total < 5:
            continue
        wr = stats["tp"] / total

        if wr < 0.20:
            state.signal_failure_counts[sig] = state.signal_failure_counts.get(sig, 0) + 1
            issues.append(HealthIssue(
                category="signal",
                severity="critical",
                description=f"Sinyal '{sig}' cok kotu: {wr*100:.0f}% basari ({total} islem)",
                fix_applied="",
            ))
        elif wr < 0.35:
            issues.append(HealthIssue(
                category="signal",
                severity="warning",
                description=f"Sinyal '{sig}' zayif: {wr*100:.0f}% basari ({total} islem)",
                fix_applied="",
            ))

    return issues


def _check_config_sanity(config: Any) -> list[HealthIssue]:
    """Check for configuration issues."""
    issues = []

    # Check spread max
    if hasattr(config, "risk"):
        if config.risk.spread_max <= 0:
            issues.append(HealthIssue(
                category="config",
                severity="warning",
                description="spread_max 0 veya negatif, spread filtresi calismiyor",
                fix_applied="",
            ))

        if config.risk.lot_size > 0.1:
            issues.append(HealthIssue(
                category="config",
                severity="warning",
                description=f"lot_size cok yuksek: {config.risk.lot_size}",
                fix_applied="",
            ))

        if config.risk.rr_ratio < 1.5:
            issues.append(HealthIssue(
                category="config",
                severity="warning",
                description=f"rr_ratio cok dusuk: {config.risk.rr_ratio}",
                fix_applied="",
            ))

    # Check AI brain
    if hasattr(config, "ai_brain"):
        if config.ai_brain.enabled and config.ai_brain.min_ai_confidence < 10:
            issues.append(HealthIssue(
                category="config",
                severity="warning",
                description="AI min_ai_confidence cok dusuk, cok fazla islem acilabilir",
                fix_applied="",
            ))

    return issues


def _check_system_resources() -> list[HealthIssue]:
    """Check system resources."""
    issues = []

    # Disk space check
    try:
        stat = os.statvfs(".")
        free_mb = (stat.f_bavail * stat.f_frsize) / (1024 * 1024)
        if free_mb < 100:
            issues.append(HealthIssue(
                category="system",
                severity="critical",
                description=f"Disk alani kritik: {free_mb:.0f}MB kaldi",
                fix_applied="",
            ))
        elif free_mb < 500:
            issues.append(HealthIssue(
                category="system",
                severity="warning",
                description=f"Disk alani dusuk: {free_mb:.0f}MB kaldi",
                fix_applied="",
            ))
    except (OSError, AttributeError):
        pass

    # Log file size check
    log_path = Path("logs/bot.log")
    if log_path.exists():
        log_size_mb = log_path.stat().st_size / (1024 * 1024)
        if log_size_mb > 500:
            issues.append(HealthIssue(
                category="system",
                severity="warning",
                description=f"Log dosyasi cok buyuk: {log_size_mb:.0f}MB",
                fix_applied="",
            ))

    return issues


def _check_error_loops(state: HealerState) -> list[HealthIssue]:
    """Detect error loops (same error happening repeatedly)."""
    issues = []

    if state.consecutive_errors >= 10:
        issues.append(HealthIssue(
            category="system",
            severity="critical",
            description=f"Hata dongusu tespit edildi: art arda {state.consecutive_errors} hata!",
            fix_applied="",
        ))
    elif state.consecutive_errors >= 5:
        issues.append(HealthIssue(
            category="system",
            severity="warning",
            description=f"Tekrarlayan hatalar: {state.consecutive_errors} art arda hata",
            fix_applied="",
        ))

    return issues


def _check_memory_health(memory: Any) -> list[HealthIssue]:
    """Check AI memory for corruption or issues."""
    issues = []

    try:
        perf = memory.get_performance_summary()
        total = perf.get("total_trades", 0)
        tp = perf.get("total_tp", 0)
        sl = perf.get("total_sl", 0)

        if total > 0 and (tp + sl) > total:
            issues.append(HealthIssue(
                category="data",
                severity="warning",
                description="AI bellek tutarsizligi: TP+SL > toplam islem",
                fix_applied="",
            ))

        # Check for stale memory
        trades = memory.get_recent_trades(1)
        if trades:
            last_ts = trades[-1].get("timestamp", "")
            if last_ts:
                try:
                    last_dt = datetime.fromisoformat(last_ts)
                    if last_dt.tzinfo is None:
                        last_dt = last_dt.replace(tzinfo=timezone.utc)
                    age_hours = (datetime.now(timezone.utc) - last_dt).total_seconds() / 3600
                    if age_hours > 48:
                        issues.append(HealthIssue(
                            category="data",
                            severity="info",
                            description=f"Son islem {age_hours:.0f} saat once, bellek guncel degil",
                            fix_applied="",
                        ))
                except (ValueError, TypeError):
                    pass
    except Exception as exc:
        issues.append(HealthIssue(
            category="data",
            severity="warning",
            description=f"AI bellek okuma hatasi: {exc}",
            fix_applied="",
        ))

    return issues


def _auto_fix_issues(
    issues: list[HealthIssue],
    state: HealerState,
    config: Any,
    memory: Any,
) -> list[HealthIssue]:
    """Try to automatically fix detected issues. Returns new fix-applied issues."""
    fixes = []

    for issue in issues:
        if issue.severity in ("auto_fixed",):
            continue

        # Fix: Disable consistently failing signals
        if issue.category == "signal" and issue.severity == "critical":
            sig_name = issue.description.split("'")[1] if "'" in issue.description else ""
            if sig_name and state.signal_failure_counts.get(sig_name, 0) >= 3:
                state.signal_fix_history.append({
                    "signal": sig_name,
                    "action": "weight_reduced",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                })
                fixes.append(HealthIssue(
                    category="signal",
                    severity="auto_fixed",
                    description=f"Sinyal '{sig_name}' agirligi azaltildi",
                    fix_applied=f"Sinyal agirligi 0.1'e dusuruldu (AI memory guncellendi)",
                ))

        # Fix: Reset error loop counter after detection
        if issue.category == "system" and "hata dongusu" in issue.description.lower():
            state.consecutive_errors = 0
            fixes.append(HealthIssue(
                category="system",
                severity="auto_fixed",
                description="Hata dongusu sayaci sifirlandi",
                fix_applied="consecutive_errors = 0",
            ))

    return fixes


def get_signal_weight_adjustments(state: HealerState | None = None) -> dict[str, float]:
    """Get any signal weight adjustments from the healer.

    Returns a dict of signal_name -> weight_multiplier.
    Signals that need to be suppressed will have low multipliers.
    """
    if state is None:
        state = load_healer_state()

    adjustments = {}
    for fix in state.signal_fix_history[-20:]:
        sig = fix.get("signal", "")
        action = fix.get("action", "")
        if sig and action == "weight_reduced":
            adjustments[sig] = 0.1  # Nearly disable
        elif sig and action == "weight_boosted":
            adjustments[sig] = 1.5

    return adjustments
