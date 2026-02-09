"""AI Wealth Manager - Drawdown protection and compounding growth engine.

This module focuses on growing the account:
1. Dynamic drawdown protection with multiple defense levels
2. Intelligent compounding - increases size after proven streaks
3. Daily/weekly/monthly P&L tracking with targets
4. Equity curve smoothing - reduces volatility of returns
5. Maximum drawdown limits with automatic trading pause
6. Progressive position sizing based on account growth
7. Session-aware money management (trade more in profitable sessions)
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone, date, timedelta
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

WEALTH_STATE_PATH = Path("ai_wealth_state.json")


@dataclass
class DailyPnL:
    """Track daily profit/loss."""
    date: str
    trades: int = 0
    tp_count: int = 0
    sl_count: int = 0
    total_profit_pips: float = 0.0
    peak_profit_pips: float = 0.0
    max_drawdown_pips: float = 0.0
    lot_multiplier_used: float = 1.0


@dataclass
class DrawdownLevel:
    """Defensive levels triggered by drawdown."""
    level: int  # 0-4 (0=normal, 4=emergency)
    name: str
    lot_multiplier: float
    max_trades_per_session: int
    min_confidence_boost: int  # Added to normal minimum
    description: str


DRAWDOWN_LEVELS = [
    DrawdownLevel(0, "Normal", 1.0, 999, 0, "Normal islem modu"),
    DrawdownLevel(1, "Dikkatli", 0.7, 5, 5, "Kucuk drawdown, daha dikkatli"),
    DrawdownLevel(2, "Defansif", 0.5, 3, 10, "Orta drawdown, defansif mod"),
    DrawdownLevel(3, "Koruma", 0.3, 2, 20, "Buyuk drawdown, koruma modu"),
    DrawdownLevel(4, "Acil", 0.1, 1, 30, "Kritik drawdown, acil durdurma"),
]


@dataclass
class WealthState:
    """Persistent wealth management state."""
    # Compounding
    base_lot: float = 0.01
    current_lot_multiplier: float = 1.0
    compound_level: int = 0  # 0-10, increased after consistent profits

    # Drawdown tracking
    peak_balance_pips: float = 0.0
    current_balance_pips: float = 0.0
    current_drawdown_pips: float = 0.0
    max_drawdown_pips: float = 0.0
    drawdown_level: int = 0  # Index into DRAWDOWN_LEVELS

    # Daily tracking
    daily_pnl: list[dict[str, Any]] = field(default_factory=list)
    today_trades: int = 0
    today_profit_pips: float = 0.0
    today_peak_profit: float = 0.0
    today_date: str = ""

    # Session tracking
    session_stats: dict[str, dict[str, float]] = field(default_factory=dict)

    # Targets
    daily_target_pips: float = 50.0
    daily_loss_limit_pips: float = -100.0
    weekly_target_pips: float = 300.0

    # Streak compounding
    consecutive_profitable_days: int = 0
    consecutive_losing_days: int = 0

    # Total lifetime stats
    total_profit_pips: float = 0.0
    total_trades: int = 0
    best_day_pips: float = 0.0
    worst_day_pips: float = 0.0


def load_wealth_state() -> WealthState:
    if not WEALTH_STATE_PATH.exists():
        return WealthState()
    try:
        data = json.loads(WEALTH_STATE_PATH.read_text(encoding="utf-8"))
        return WealthState(**{k: v for k, v in data.items() if k in WealthState.__dataclass_fields__})
    except (json.JSONDecodeError, OSError, TypeError):
        return WealthState()


def save_wealth_state(state: WealthState) -> None:
    try:
        WEALTH_STATE_PATH.write_text(
            json.dumps(asdict(state), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.error("Wealth state save failed: %s", exc)


def record_trade_result(
    result: str,
    profit_pips: float,
    session: str = "unknown",
) -> None:
    """Record a trade result for wealth management."""
    state = load_wealth_state()
    today = date.today().isoformat()

    # Reset daily stats if new day
    if state.today_date != today:
        _finalize_day(state)
        state.today_date = today
        state.today_trades = 0
        state.today_profit_pips = 0.0
        state.today_peak_profit = 0.0

    # Update daily
    state.today_trades += 1
    state.today_profit_pips = round(state.today_profit_pips + profit_pips, 2)
    state.today_peak_profit = max(state.today_peak_profit, state.today_profit_pips)

    # Update total
    state.total_profit_pips = round(state.total_profit_pips + profit_pips, 2)
    state.total_trades += 1
    state.current_balance_pips = round(state.current_balance_pips + profit_pips, 2)

    # Update peak and drawdown
    if state.current_balance_pips > state.peak_balance_pips:
        state.peak_balance_pips = state.current_balance_pips
    state.current_drawdown_pips = state.peak_balance_pips - state.current_balance_pips
    state.max_drawdown_pips = max(state.max_drawdown_pips, state.current_drawdown_pips)

    # Update drawdown level
    state.drawdown_level = _calculate_drawdown_level(state)

    # Update session stats
    ss = state.session_stats.setdefault(session, {"trades": 0, "profit": 0.0, "win_rate": 0.0, "tp": 0})
    ss["trades"] = ss.get("trades", 0) + 1
    ss["profit"] = ss.get("profit", 0.0) + profit_pips
    if result == "tp":
        ss["tp"] = ss.get("tp", 0) + 1
    if ss["trades"] > 0:
        ss["win_rate"] = ss["tp"] / ss["trades"]

    # Update compound level
    _update_compound_level(state)

    save_wealth_state(state)


def _ensure_daily_reset(state: WealthState) -> bool:
    """Reset daily counters if a new day started. Returns True if reset happened."""
    today = date.today().isoformat()
    if state.today_date and state.today_date != today:
        _finalize_day(state)
        state.today_date = today
        state.today_trades = 0
        state.today_profit_pips = 0.0
        state.today_peak_profit = 0.0
        save_wealth_state(state)
        logger.info("Wealth: Yeni gun tespit edildi, gunluk sayaclar sifirlandi")
        return True
    return False


def get_lot_multiplier() -> float:
    """Get the current lot multiplier from wealth management."""
    state = load_wealth_state()
    _ensure_daily_reset(state)
    dd_level = DRAWDOWN_LEVELS[min(state.drawdown_level, len(DRAWDOWN_LEVELS) - 1)]

    # Base from drawdown protection
    dd_mult = dd_level.lot_multiplier

    # Compound bonus
    compound_mult = 1.0 + (state.compound_level * 0.1)  # +10% per compound level

    # Daily target reached? Reduce to protect profits
    if state.today_profit_pips >= state.daily_target_pips:
        dd_mult *= 0.5  # Half size after target reached

    # Daily loss limit approaching? Reduce lot size progressively - DEVRE DISI (gecici olarak kaldirildi)
    # if state.daily_loss_limit_pips < 0 and state.today_profit_pips < 0:
    #     loss_ratio = state.today_profit_pips / state.daily_loss_limit_pips  # 0..1+
    #     if loss_ratio >= 0.7:
    #         dd_mult *= 0.5
    #         logger.info("Wealth: Gunluk kayip limiti yaklasiyor (%.0f pip, %%%d) - lot yariya indirildi",
    #                     state.today_profit_pips, loss_ratio * 100)

    return round(dd_mult * compound_mult, 3)


def get_confidence_boost() -> int:
    """Get additional confidence requirement from wealth management."""
    state = load_wealth_state()
    dd_level = DRAWDOWN_LEVELS[min(state.drawdown_level, len(DRAWDOWN_LEVELS) - 1)]
    return dd_level.min_confidence_boost


def should_allow_trade() -> tuple[bool, str]:
    """Check if wealth manager allows a new trade."""
    state = load_wealth_state()
    _ensure_daily_reset(state)

    # Daily loss limit enforcement - DEVRE DISI (gecici olarak kaldirildi)
    # if state.today_profit_pips <= state.daily_loss_limit_pips:
    #     reason = (
    #         f"Gunluk kayip limiti asildi: {state.today_profit_pips:.2f} pip "
    #         f"(limit: {state.daily_loss_limit_pips:.2f})"
    #     )
    #     logger.warning("Wealth Manager: %s - ISLEM ENGELLENDI", reason)
    #     return False, reason

    # Emergency drawdown
    if state.drawdown_level >= 4:
        return False, f"Acil drawdown korumasi (seviye {state.drawdown_level})"

    # Max trades per session
    dd_level = DRAWDOWN_LEVELS[min(state.drawdown_level, len(DRAWDOWN_LEVELS) - 1)]
    if state.today_trades >= dd_level.max_trades_per_session:
        return False, f"Gunluk islem limiti ({state.today_trades}/{dd_level.max_trades_per_session})"

    return True, "OK"


def get_session_recommendation(session: str) -> dict[str, Any]:
    """Get session-specific recommendations based on historical performance."""
    state = load_wealth_state()
    ss = state.session_stats.get(session, {})

    if not ss or ss.get("trades", 0) < 5:
        return {"recommended": True, "lot_adjustment": 1.0, "reason": "Yeterli veri yok"}

    wr = ss.get("win_rate", 0.5)
    avg_profit = ss.get("profit", 0) / ss["trades"] if ss["trades"] > 0 else 0

    if wr >= 0.6 and avg_profit > 0:
        return {
            "recommended": True,
            "lot_adjustment": 1.2,
            "reason": f"{session} iyi performans (WR: {wr*100:.0f}%)",
        }
    elif wr < 0.35:
        return {
            "recommended": False,
            "lot_adjustment": 0.5,
            "reason": f"{session} kotu performans (WR: {wr*100:.0f}%)",
        }
    else:
        return {
            "recommended": True,
            "lot_adjustment": 1.0,
            "reason": f"{session} normal performans (WR: {wr*100:.0f}%)",
        }


def get_wealth_summary() -> dict[str, Any]:
    """Get wealth management summary for dashboard."""
    state = load_wealth_state()
    dd_level = DRAWDOWN_LEVELS[min(state.drawdown_level, len(DRAWDOWN_LEVELS) - 1)]

    return {
        "total_profit_pips": round(state.total_profit_pips, 1),
        "total_trades": state.total_trades,
        "today_profit_pips": round(state.today_profit_pips, 1),
        "today_trades": state.today_trades,
        "daily_target": state.daily_target_pips,
        "daily_target_pct": round(state.today_profit_pips / state.daily_target_pips * 100, 1) if state.daily_target_pips > 0 else 0,
        "drawdown_level": state.drawdown_level,
        "drawdown_name": dd_level.name,
        "current_drawdown_pips": round(state.current_drawdown_pips, 1),
        "max_drawdown_pips": round(state.max_drawdown_pips, 1),
        "compound_level": state.compound_level,
        "lot_multiplier": get_lot_multiplier(),
        "consecutive_profitable_days": state.consecutive_profitable_days,
        "best_day": round(state.best_day_pips, 1),
        "worst_day": round(state.worst_day_pips, 1),
    }


# ============================================================================
# Internal functions
# ============================================================================

def _calculate_drawdown_level(state: WealthState) -> int:
    """Calculate drawdown defense level."""
    if state.peak_balance_pips <= 0:
        return 0

    dd_pct = (state.current_drawdown_pips / max(state.peak_balance_pips, 1)) * 100

    if dd_pct < 5:
        return 0  # Normal
    elif dd_pct < 10:
        return 1  # Careful
    elif dd_pct < 20:
        return 2  # Defensive
    elif dd_pct < 35:
        return 3  # Protection
    else:
        return 4  # Emergency


def _update_compound_level(state: WealthState) -> None:
    """Update compounding level based on performance."""
    # Increase compound level after consistent profits
    if state.consecutive_profitable_days >= 3 and state.compound_level < 10:
        # Only compound if drawdown is low
        if state.drawdown_level <= 1:
            state.compound_level = min(10, state.compound_level + 1)
            logger.info("Wealth: Compound level artirildi -> %d", state.compound_level)

    # Decrease on losing streaks
    if state.consecutive_losing_days >= 2 and state.compound_level > 0:
        state.compound_level = max(0, state.compound_level - 2)
        logger.info("Wealth: Compound level azaltildi -> %d", state.compound_level)


def _finalize_day(state: WealthState) -> None:
    """Finalize the previous day's P&L."""
    if not state.today_date:
        return

    day_record = {
        "date": state.today_date,
        "trades": state.today_trades,
        "profit_pips": round(state.today_profit_pips, 2),
        "peak_profit": round(state.today_peak_profit, 2),
    }
    state.daily_pnl.append(day_record)
    if len(state.daily_pnl) > 365:
        state.daily_pnl = state.daily_pnl[-365:]

    # Update best/worst
    if state.today_profit_pips > state.best_day_pips:
        state.best_day_pips = state.today_profit_pips
    if state.today_profit_pips < state.worst_day_pips:
        state.worst_day_pips = state.today_profit_pips

    # Update streaks
    if state.today_profit_pips > 0:
        state.consecutive_profitable_days += 1
        state.consecutive_losing_days = 0
    elif state.today_profit_pips < 0:
        state.consecutive_losing_days += 1
        state.consecutive_profitable_days = 0

    logger.info(
        "Wealth: Gun sonu | Tarih: %s | Islem: %d | Kar: %.1f pip | Seri: %d karlı gun",
        state.today_date, state.today_trades, state.today_profit_pips,
        state.consecutive_profitable_days,
    )
