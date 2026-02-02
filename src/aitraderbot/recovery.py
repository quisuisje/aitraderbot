from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

RECOVERY_STATE_PATH = Path("recovery_state.json")
PERFORMANCE_PATH = Path("performance.json")
LOSS_WINDOW = 5
LOSS_THRESHOLD = 2
TP_RECOVERY_TARGET = 3


@dataclass
class RecoveryState:
    active: bool
    tp_recovery_count: int


def load_recovery_state() -> RecoveryState:
    if not RECOVERY_STATE_PATH.exists():
        return RecoveryState(active=False, tp_recovery_count=0)
    try:
        data = json.loads(RECOVERY_STATE_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return RecoveryState(active=False, tp_recovery_count=0)
    return RecoveryState(
        active=bool(data.get("active", False)),
        tp_recovery_count=int(data.get("tp_recovery_count", 0)),
    )


def save_recovery_state(state: RecoveryState) -> None:
    payload = {"active": state.active, "tp_recovery_count": state.tp_recovery_count}
    RECOVERY_STATE_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def refresh_recovery_state() -> RecoveryState:
    state = load_recovery_state()
    recent_results = _load_recent_results()
    losses = sum(1 for result in recent_results if result == "sl")
    if not state.active and losses >= LOSS_THRESHOLD:
        state.active = True
        state.tp_recovery_count = 0
        save_recovery_state(state)
    return state


def update_recovery_state(result: str) -> RecoveryState:
    state = load_recovery_state()
    if state.active:
        if result == "tp":
            state.tp_recovery_count += 1
        if state.tp_recovery_count >= TP_RECOVERY_TARGET:
            state.active = False
            state.tp_recovery_count = 0
    else:
        recent_results = _load_recent_results()
        losses = sum(1 for value in recent_results if value == "sl")
        if losses >= LOSS_THRESHOLD:
            state.active = True
            state.tp_recovery_count = 0
    save_recovery_state(state)
    return state


def recovery_score_threshold(base_threshold: float = 0.8, bump: float = 0.6) -> float:
    return base_threshold + bump


def recovery_lot_multiplier(multiplier: float = 0.4) -> float:
    return multiplier


def _load_recent_results() -> list[str]:
    if not PERFORMANCE_PATH.exists():
        return []
    try:
        data = json.loads(PERFORMANCE_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    trades = data.get("trades", []) if isinstance(data, dict) else []
    closed = [trade.get("result") for trade in trades if trade.get("result") in {"tp", "sl"}]
    return closed[-LOSS_WINDOW:]
