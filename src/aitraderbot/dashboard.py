from dataclasses import dataclass
from datetime import datetime

from rich.console import Console
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .strategy import StrategyDecision

_live: Live | None = None
_console = Console()


def get_live() -> Live:
    """Return a singleton Live display instance."""
    global _live
    if _live is None:
        _live = Live(console=_console, refresh_per_second=4, screen=True)
    return _live


@dataclass(frozen=True)
class DashboardState:
    symbol: str
    timeframe: str
    price: float
    tp_price: float | None
    sl_price: float | None
    rr_ratio: float | None
    decision: StrategyDecision
    min_confidence_score: int
    min_signal_score: int
    min_tp_score: float
    adaptive_signal_score: float | None
    top_signal: str | None
    tp_probability: float | None
    tp_passed: bool
    tp_confidence_score: float | None
    tp_confidence_passed: bool
    tp_lock_score: float | None
    tp_lock_active: bool | None
    dynamic_score: float | None
    atr_value: float
    trade_status: str
    micro_opportunity: bool
    position_duration_minutes: float | None
    tp_remaining_pct: float | None
    sl_remaining_pct: float | None
    tp_sl_progress: float | None
    volume_trend: str | None
    candles_remaining: int | None
    risk_score: float | None
    spread_pips: float | None
    tp_time_hour: int | None
    tp_time_success_rate: float | None
    tp_time_optimal: bool | None
    tp_estimated_minutes: float | None
    max_tp_minutes: int
    missed_trades_today: int
    actually_tp_today: int
    suggested_min_tp_score: float | None
    trade_guard_reason: str | None
    trade_guard_passed: bool | None
    last_update: datetime


def render_dashboard(state: DashboardState) -> None:
    table = Table(title="AI Trader Bot Live")
    table.add_column("Field", style="bold cyan")
    table.add_column("Value", style="white")

    table.add_row("Symbol", state.symbol)
    table.add_row("Timeframe", state.timeframe)
    table.add_row("Price", f"{state.price:.2f}")
    if state.tp_price is not None and state.sl_price is not None and state.rr_ratio is not None:
        table.add_row(
            "TP/SL/RR",
            f"TP: {state.tp_price:.2f} | SL: {state.sl_price:.2f} | RR: {state.rr_ratio:.1f} ✅",
        )
    else:
        table.add_row("TP/SL/RR", "-")
    table.add_row("Decision", "Trade" if state.decision.should_trade else "Hold")
    table.add_row("Reason", state.decision.reason)
    table.add_row("Total Signal Score", f"{state.decision.score:.2f}")
    if state.adaptive_signal_score is not None:
        signal_icon = "✅" if state.adaptive_signal_score >= state.min_signal_score else "❌"
        table.add_row(
            "Adaptive Signal Score",
            f"{state.adaptive_signal_score:.0f} {signal_icon}",
        )
    else:
        table.add_row("Adaptive Signal Score", "-")
    table.add_row("Top Signal", state.top_signal or "-")
    confidence_icon = "✅" if state.decision.confidence_score >= state.min_confidence_score else "❌"
    table.add_row(
        "Confidence Score",
        f"{state.decision.confidence_score:.0f}/100 {confidence_icon}",
    )
    if state.tp_probability is not None:
        tp_icon = "✅" if state.tp_passed else "❌"
        tp_suffix = "" if state.tp_passed else " (Skipped)"
        table.add_row(
            "TP Score",
            f"{state.tp_probability:.1f} {tp_icon}{tp_suffix}",
        )
    else:
        table.add_row("TP Score", "-")
    if state.tp_confidence_score is not None:
        tp_confidence_icon = "✅" if state.tp_confidence_passed else "❌"
        table.add_row(
            "TP Confidence",
            f"{state.tp_confidence_score:.0f} {tp_confidence_icon}",
        )
    else:
        table.add_row("TP Confidence", "-")
    if state.tp_lock_score is not None:
        tp_lock_icon = "✅" if state.tp_lock_active else "❌"
        table.add_row(
            "TP Lock Score",
            f"{state.tp_lock_score:.0f} {tp_lock_icon}",
        )
        table.add_row(
            "TP Lock Active",
            "True" if state.tp_lock_active else "False",
        )
    else:
        table.add_row("TP Lock Score", "-")
        table.add_row("TP Lock Active", "-")
    if state.dynamic_score is not None:
        dynamic_icon = "✅" if state.dynamic_score >= 85 else "❌"
        table.add_row(
            "Dynamic Score",
            f"{state.dynamic_score:.0f}/100 {dynamic_icon}",
        )
    else:
        table.add_row("Dynamic Score", "-")
    table.add_row("Trade Power Index", _render_trade_power_bar(state.decision.trade_power_index))
    table.add_row("ATR", f"{state.atr_value:.5f}")
    table.add_row("Market Regime", f"{state.decision.market_regime.name.title()} ({state.decision.market_regime.reason})")
    if state.risk_score is not None:
        table.add_row("Risk Score", f"🔥{state.risk_score:.1f}/10")
    else:
        table.add_row("Risk Score", "-")
    if state.spread_pips is not None:
        table.add_row("Spread", f"{state.spread_pips:.2f} pip")
    else:
        table.add_row("Spread", "-")
    if state.tp_time_hour is not None and state.tp_time_success_rate is not None:
        time_icon = "✅" if state.tp_time_optimal else "❌"
        table.add_row(
            "TP Time Success",
            f"{state.tp_time_hour:02d}:00 UTC → {state.tp_time_success_rate:.0f}% {time_icon}",
        )
    else:
        table.add_row("TP Time Success", "-")
    if state.tp_estimated_minutes is not None:
        time_icon = "✅" if state.tp_estimated_minutes <= state.max_tp_minutes else "❌"
        table.add_row(
            "Estimated TP Time",
            f"{state.tp_estimated_minutes:.1f} min {time_icon}",
        )
    else:
        table.add_row("Estimated TP Time", "-")
    table.add_row("Missed Trades Today", str(state.missed_trades_today))
    table.add_row("Actually TP’d", f"{state.actually_tp_today} ✅")
    if state.suggested_min_tp_score is not None:
        table.add_row(
            "Suggested min_tp_score",
            f"{state.suggested_min_tp_score:.1f} ↓",
        )
    else:
        table.add_row("Suggested min_tp_score", "-")
    if state.trade_guard_reason is not None:
        guard_icon = "✅" if state.trade_guard_passed else "❌"
        table.add_row("Trade Guard", f"{state.trade_guard_reason} {guard_icon}")
    else:
        table.add_row("Trade Guard", "-")
    table.add_row("Status", state.trade_status)
    table.add_row(
        "Micro Signal",
        "🎯 Mikro Fırsat Algılandı" if state.micro_opportunity else "-",
    )
    if state.position_duration_minutes is not None:
        table.add_row("Position Duration", f"{state.position_duration_minutes:.1f} min")
    else:
        table.add_row("Position Duration", "-")
    if state.tp_remaining_pct is not None:
        table.add_row("TP Remaining", f"{state.tp_remaining_pct:.1f}%")
    else:
        table.add_row("TP Remaining", "-")
    if state.sl_remaining_pct is not None:
        table.add_row("SL Remaining", f"{state.sl_remaining_pct:.1f}%")
    else:
        table.add_row("SL Remaining", "-")
    if state.tp_sl_progress is not None:
        table.add_row("TP/SL Bar", _render_progress_bar(state.tp_sl_progress))
    else:
        table.add_row("TP/SL Bar", "-")
    if state.volume_trend is not None:
        table.add_row("Volume Trend", state.volume_trend)
    else:
        table.add_row("Volume Trend", "-")
    if state.candles_remaining is not None:
        table.add_row("Candles Remaining", f"{state.candles_remaining} bars")
    else:
        table.add_row("Candles Remaining", "-")
    table.add_row("FVG", str(state.decision.signals.fvg))
    table.add_row("Stochastic", str(state.decision.signals.stochastic))
    table.add_row("Bollinger", str(state.decision.signals.bollinger))
    table.add_row("Volume", str(state.decision.signals.volume))
    table.add_row("Breakout", str(state.decision.signals.breakout))
    if state.decision.trade_direction == "none":
        table.add_row("Trend", "-")
    else:
        table.add_row("Trend", "Long" if state.decision.trade_direction == "long" else "Short")
    table.add_row("Updated", state.last_update.strftime("%Y-%m-%d %H:%M:%S"))

    live = get_live()
    live.update(Panel.fit(table))


def _render_trade_power_bar(power: float) -> Text:
    normalized = max(0.0, min(power, 10.0))
    filled = int(round(normalized))
    empty = 10 - filled
    if normalized >= 7:
        color = "green"
    elif normalized >= 4:
        color = "yellow"
    else:
        color = "red"
    bar = "█" * filled + "░" * empty
    text = Text(f"{bar} {normalized:.1f}/10", style=color)
    return text


def _render_progress_bar(progress: float) -> Text:
    normalized = max(0.0, min(progress, 1.0))
    filled = int(round(normalized * 10))
    empty = 10 - filled
    if normalized >= 0.7:
        color = "green"
    elif normalized >= 0.4:
        color = "yellow"
    else:
        color = "red"
    bar = "█" * filled + "░" * empty
    return Text(f"{bar} {normalized * 100:.0f}%", style=color)
