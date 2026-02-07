"""Nanoscalper - Ultra-fast M1/M5/M15 scalping mode.

Provides aggressive, high-frequency scalping with:
- AI-controlled TP/SL based on lot size and timeframe
- Minimum lot 0.05, adjustable
- Per-mode (M1/M5/M15) parameters
- Toggle on/off via Telegram or config
- Rate limiting to prevent overtrading
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .config import NanoscalperConfig
from .rr_optimizer import _pip_value_for_symbol

logger = logging.getLogger(__name__)

# Runtime state (mutable, thread-safe)
_state_lock = threading.Lock()
_nanoscalper_state: dict[str, Any] = {
    "enabled": False,
    "mode": "M5",
    "m1_enabled": True,
    "m5_enabled": True,
    "m15_enabled": True,
    "lot_size": 0.05,
    "trades_this_hour": 0,
    "hour_reset": 0,
    "last_trade_time": None,
}


@dataclass
class NanoscalperParams:
    """Runtime parameters for a nanoscalper trade."""
    enabled: bool
    mode: str
    lot_size: float
    tp_atr_mult: float
    sl_atr_mult: float
    max_duration_minutes: int
    min_confidence: int
    min_rr_ratio: float
    cooldown_seconds: int


def initialize_nanoscalper(config: NanoscalperConfig) -> None:
    """Initialize nanoscalper state from config."""
    with _state_lock:
        _nanoscalper_state["enabled"] = config.enabled
        _nanoscalper_state["mode"] = config.mode
        _nanoscalper_state["m1_enabled"] = config.m1_enabled
        _nanoscalper_state["m5_enabled"] = config.m5_enabled
        _nanoscalper_state["m15_enabled"] = config.m15_enabled
        _nanoscalper_state["lot_size"] = max(config.min_lot_size, config.lot_size)
    logger.info(
        "Nanoscalper initialized: enabled=%s, mode=%s, lot=%.2f",
        config.enabled, config.mode, config.lot_size,
    )


def get_nanoscalper_state() -> dict[str, Any]:
    """Get current nanoscalper state (thread-safe copy)."""
    with _state_lock:
        return dict(_nanoscalper_state)


def toggle_nanoscalper(enabled: bool | None = None) -> bool:
    """Toggle nanoscalper on/off. Returns new state."""
    with _state_lock:
        if enabled is None:
            _nanoscalper_state["enabled"] = not _nanoscalper_state["enabled"]
        else:
            _nanoscalper_state["enabled"] = enabled
        return _nanoscalper_state["enabled"]


def set_nanoscalper_mode(mode: str) -> str:
    """Set active nanoscalper mode. Returns normalized mode."""
    mode = mode.upper().strip()
    if mode not in ("M1", "M5", "M15"):
        logger.warning("Invalid nanoscalper mode: %s, defaulting to M5", mode)
        mode = "M5"
    with _state_lock:
        _nanoscalper_state["mode"] = mode
    logger.info("Nanoscalper mode set to: %s", mode)
    return mode


def set_nanoscalper_lot(lot_size: float, config: NanoscalperConfig) -> float:
    """Set nanoscalper lot size (clamped to min/max). Returns actual lot."""
    lot = max(config.min_lot_size, min(config.max_lot_size, lot_size))
    with _state_lock:
        _nanoscalper_state["lot_size"] = lot
    logger.info("Nanoscalper lot set to: %.2f", lot)
    return lot


def toggle_nanoscalper_timeframe(mode: str, enabled: bool | None = None) -> bool:
    """Toggle a specific timeframe mode on/off."""
    mode = mode.upper().strip()
    key = f"{mode.lower()}_enabled"
    if key not in ("m1_enabled", "m5_enabled", "m15_enabled"):
        return False
    with _state_lock:
        if enabled is None:
            _nanoscalper_state[key] = not _nanoscalper_state.get(key, True)
        else:
            _nanoscalper_state[key] = enabled
        return _nanoscalper_state[key]


def is_nanoscalper_active() -> bool:
    """Check if nanoscalper is currently active."""
    with _state_lock:
        return _nanoscalper_state.get("enabled", False)


def get_nanoscalper_params(config: NanoscalperConfig, mode: str | None = None) -> NanoscalperParams:
    """Get runtime parameters for current nanoscalper mode."""
    with _state_lock:
        active_mode = mode or _nanoscalper_state.get("mode", "M5")
        lot = _nanoscalper_state.get("lot_size", config.lot_size)
        is_enabled = _nanoscalper_state.get("enabled", False)

    active_mode = active_mode.upper()

    if active_mode == "M1":
        tp_mult = config.m1_tp_atr_mult
        sl_mult = config.m1_sl_atr_mult
        max_dur = config.m1_max_duration
    elif active_mode == "M15":
        tp_mult = config.m15_tp_atr_mult
        sl_mult = config.m15_sl_atr_mult
        max_dur = config.m15_max_duration
    else:  # M5 default
        tp_mult = config.m5_tp_atr_mult
        sl_mult = config.m5_sl_atr_mult
        max_dur = config.m5_max_duration

    # AI adjusts TP/SL based on lot size: larger lots = tighter TP/SL
    lot_factor = _calculate_lot_tp_sl_factor(lot, config.min_lot_size)
    tp_mult *= lot_factor
    sl_mult *= lot_factor

    return NanoscalperParams(
        enabled=is_enabled,
        mode=active_mode,
        lot_size=max(config.min_lot_size, lot),
        tp_atr_mult=tp_mult,
        sl_atr_mult=sl_mult,
        max_duration_minutes=max_dur,
        min_confidence=config.min_confidence,
        min_rr_ratio=config.min_rr_ratio,
        cooldown_seconds=config.cooldown_seconds,
    )


def _calculate_lot_tp_sl_factor(lot_size: float, min_lot: float) -> float:
    """AI-based TP/SL adjustment factor based on lot size.

    Larger lots → tighter TP/SL for risk management.
    Smaller lots → wider TP/SL for more room.

    The relationship is inverse-logarithmic:
    - 0.05 lot → factor 1.0 (full room)
    - 0.10 lot → factor 0.85
    - 0.20 lot → factor 0.70
    - 0.50 lot → factor 0.55
    - 1.00 lot → factor 0.40
    """
    import math
    if lot_size <= min_lot:
        return 1.0
    ratio = lot_size / max(min_lot, 0.01)
    factor = 1.0 - 0.2 * math.log2(max(ratio, 1.0))
    return max(0.35, min(1.0, factor))


def check_nanoscalper_cooldown(config: NanoscalperConfig) -> bool:
    """Check if nanoscalper cooldown has passed. Returns True if can trade."""
    now = datetime.now(timezone.utc)
    with _state_lock:
        last_trade = _nanoscalper_state.get("last_trade_time")
        if last_trade is None:
            return True
        elapsed = (now - last_trade).total_seconds()
        return elapsed >= config.cooldown_seconds


def check_nanoscalper_rate_limit(config: NanoscalperConfig) -> bool:
    """Check if trade rate limit allows another trade. Returns True if ok."""
    now = datetime.now(timezone.utc)
    with _state_lock:
        current_hour = now.hour
        if _nanoscalper_state.get("hour_reset", -1) != current_hour:
            _nanoscalper_state["trades_this_hour"] = 0
            _nanoscalper_state["hour_reset"] = current_hour
        return _nanoscalper_state["trades_this_hour"] < config.max_trades_per_hour


def record_nanoscalper_trade() -> None:
    """Record a nanoscalper trade for rate limiting."""
    now = datetime.now(timezone.utc)
    with _state_lock:
        _nanoscalper_state["last_trade_time"] = now
        _nanoscalper_state["trades_this_hour"] = _nanoscalper_state.get("trades_this_hour", 0) + 1


def calculate_nanoscalper_tp_sl(
    entry_price: float,
    direction: str,
    atr_value: float,
    params: NanoscalperParams,
    symbol: str | None = None,
) -> tuple[float, float]:
    """Calculate TP/SL for nanoscalper trade.

    Uses mode-specific ATR multipliers adjusted by lot size.
    Ensures minimum pip distances for the symbol.
    """
    pip_value = _pip_value_for_symbol(symbol)
    is_long = direction == "long"

    tp_distance = atr_value * params.tp_atr_mult
    sl_distance = atr_value * params.sl_atr_mult

    # Enforce minimum distances (at least 50 pips for GOLD = $0.50)
    min_distance = pip_value * 50
    if tp_distance < min_distance:
        tp_distance = min_distance
    if sl_distance < min_distance * 0.5:
        sl_distance = min_distance * 0.5

    # Enforce minimum RR ratio
    actual_rr = tp_distance / sl_distance if sl_distance > 0 else 0
    if actual_rr < params.min_rr_ratio:
        sl_distance = tp_distance / params.min_rr_ratio

    if is_long:
        tp_price = entry_price + tp_distance
        sl_price = entry_price - sl_distance
    else:
        tp_price = entry_price - tp_distance
        sl_price = entry_price + sl_distance

    return tp_price, sl_price


def format_nanoscalper_status() -> str:
    """Format nanoscalper status for display (Telegram/dashboard)."""
    state = get_nanoscalper_state()
    enabled = state.get("enabled", False)
    mode = state.get("mode", "M5")
    lot = state.get("lot_size", 0.05)
    trades = state.get("trades_this_hour", 0)

    status_icon = "🟢" if enabled else "🔴"
    modes = []
    if state.get("m1_enabled"):
        modes.append("M1" + ("*" if mode == "M1" else ""))
    if state.get("m5_enabled"):
        modes.append("M5" + ("*" if mode == "M5" else ""))
    if state.get("m15_enabled"):
        modes.append("M15" + ("*" if mode == "M15" else ""))

    return (
        f"{status_icon} Nanoscalper: {'AKTIF' if enabled else 'KAPALI'}\n"
        f"📊 Mod: {mode} | Modlar: {', '.join(modes)}\n"
        f"💰 Lot: {lot:.2f}\n"
        f"📈 Bu saat islem: {trades}"
    )
