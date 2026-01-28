from dataclasses import dataclass
from datetime import datetime

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .strategy import StrategyDecision


@dataclass(frozen=True)
class DashboardState:
    symbol: str
    timeframe: str
    price: float
    decision: StrategyDecision
    atr_value: float
    trade_status: str
    micro_opportunity: bool
    position_duration_minutes: float | None
    last_update: datetime


def render_dashboard(state: DashboardState) -> None:
    console = Console()
    table = Table(title="AI Trader Bot Live")
    table.add_column("Field", style="bold cyan")
    table.add_column("Value", style="white")

    table.add_row("Symbol", state.symbol)
    table.add_row("Timeframe", state.timeframe)
    table.add_row("Price", f"{state.price:.2f}")
    table.add_row("Decision", "Trade" if state.decision.should_trade else "Hold")
    table.add_row("Reason", state.decision.reason)
    table.add_row("Total Signal Score", f"{state.decision.score:.2f}")
    table.add_row("Trade Power Index", _render_trade_power_bar(state.decision.trade_power_index))
    table.add_row("ATR", f"{state.atr_value:.5f}")
    table.add_row("Status", state.trade_status)
    table.add_row(
        "Micro Signal",
        "🎯 Mikro Fırsat Algılandı" if state.micro_opportunity else "-",
    )
    if state.position_duration_minutes is not None:
        table.add_row("Position Duration", f"{state.position_duration_minutes:.1f} min")
    else:
        table.add_row("Position Duration", "-")
    table.add_row("FVG", str(state.decision.signals.fvg))
    table.add_row("Stochastic", str(state.decision.signals.stochastic))
    table.add_row("Bollinger", str(state.decision.signals.bollinger))
    table.add_row("Volume", str(state.decision.signals.volume))
    table.add_row("Breakout", str(state.decision.signals.breakout))
    table.add_row("Trend", "Long" if state.decision.trade_direction == "long" else "Short")
    table.add_row("Updated", state.last_update.strftime("%Y-%m-%d %H:%M:%S"))

    console.clear()
    console.print(Panel.fit(table))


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
