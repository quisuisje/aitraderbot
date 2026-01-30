from dataclasses import dataclass
from datetime import datetime

from rich.console import Console
from rich.columns import Columns
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.layout import Layout

from .strategy import StrategyDecision

_live: Live | None = None
_console = Console()


def get_live() -> Live:
    """Return a singleton Live display instance."""
    global _live
    if _live is None:
        _live = Live(
            console=_console,
            refresh_per_second=1,
            screen=True,
            vertical_overflow="crop",
            auto_refresh=False,
        )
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


_VOLUME_TREND_TR: dict[str, str] = {
    "Rising": "Yukari",
    "Falling": "Asagi",
    "Stable": "Sabit",
}


def _translate_volume_trend(trend: str | None) -> str:
    if trend is None:
        return "-"
    for eng, tr in _VOLUME_TREND_TR.items():
        if eng.lower() in trend.lower():
            return tr
    return trend


_GUARD_TRANSLATIONS: dict[str, str] = {
    "SL Guard Active": "SL Koruma Aktif",
    "Spread too high, skipping trade": "Spread cok yuksek",
    "Max daily loss reached": "Gunluk maks kayba ulasildi",
    "Max daily trades reached": "Gunluk maks islem sayisina ulasildi",
}


def _translate_guard(reason: str | None) -> str | None:
    if reason is None:
        return None
    result = reason
    for eng, tr in _GUARD_TRANSLATIONS.items():
        result = result.replace(eng, tr)
    return result


def _icon(val: bool) -> str:
    return "[green]OK[/]" if val else "[red]X[/]"


def _score_color(val: float, threshold: float) -> str:
    if val >= threshold:
        return "green"
    if val >= threshold * 0.6:
        return "yellow"
    return "red"


def render_dashboard(state: DashboardState) -> None:
    layout = Layout()

    # --- Header ---
    status_tr = {
        "Waiting": "Bekliyor",
        "In Position": "Pozisyonda",
        "Trading": "Islem Yapiliyor",
        "Backtest mode": "Backtest",
    }
    status_text = status_tr.get(state.trade_status, state.trade_status)
    decision_text = "[bold green]ISLEM YAP[/]" if state.decision.should_trade else "[bold yellow]BEKLE[/]"
    micro_text = " [bold magenta]| MIKRO FIRSAT[/]" if state.micro_opportunity else ""

    header_text = Text.from_markup(
        f"[bold white on blue] GOLD MICRO SCALPER [/]  "
        f"[bold]{state.symbol}[/] {state.timeframe}  "
        f"[bold cyan]{state.price:.2f}[/]  "
        f"{decision_text}{micro_text}  "
        f"[dim]{status_text}[/]  "
        f"[dim]{state.last_update.strftime('%H:%M:%S')} UTC[/]"
    )

    # --- Left Column: Signals & Scores ---
    left_table = Table(
        show_header=False,
        border_style="cyan",
        padding=(0, 1),
        expand=True,
        show_edge=False,
    )
    left_table.add_column("K", style="bold cyan", width=16, no_wrap=True)
    left_table.add_column("D", style="white", ratio=1)

    # Signals as compact row
    sig = state.decision.signals
    signals_parts = []
    for name, active in [("FVG", sig.fvg), ("STO", sig.stochastic), ("BOL", sig.bollinger), ("VOL", sig.volume), ("BRK", sig.breakout)]:
        color = "green" if active else "red"
        signals_parts.append(f"[{color}]{name}[/]")
    left_table.add_row("Sinyaller", " ".join(signals_parts))

    # Direction
    if state.decision.trade_direction == "none":
        dir_text = "[dim]-[/]"
    elif state.decision.trade_direction == "long":
        dir_text = "[bold green]YUKARI[/]"
    else:
        dir_text = "[bold red]ASAGI[/]"
    left_table.add_row("Yon", dir_text)

    # Scores
    conf_color = _score_color(state.decision.confidence_score, state.min_confidence_score)
    left_table.add_row("Guven", f"[{conf_color}]{state.decision.confidence_score:.0f}[/]/100 {_icon(state.decision.confidence_score >= state.min_confidence_score)}")

    if state.adaptive_signal_score is not None:
        sig_color = _score_color(state.adaptive_signal_score, state.min_signal_score)
        left_table.add_row("Sinyal Skor", f"[{sig_color}]{state.adaptive_signal_score:.0f}[/] {_icon(state.adaptive_signal_score >= state.min_signal_score)}")
    else:
        left_table.add_row("Sinyal Skor", "-")

    if state.tp_probability is not None:
        tp_color = _score_color(state.tp_probability, state.min_tp_score)
        left_table.add_row("TP Skor", f"[{tp_color}]{state.tp_probability:.1f}[/] {_icon(state.tp_passed)}")
    else:
        left_table.add_row("TP Skor", "-")

    if state.tp_confidence_score is not None:
        left_table.add_row("TP Guven", f"{state.tp_confidence_score:.0f} {_icon(state.tp_confidence_passed)}")
    else:
        left_table.add_row("TP Guven", "-")

    if state.tp_lock_score is not None:
        left_table.add_row("TP Kilit", f"{state.tp_lock_score:.0f} {_icon(bool(state.tp_lock_active))}")
    else:
        left_table.add_row("TP Kilit", "-")

    if state.dynamic_score is not None:
        dyn_color = _score_color(state.dynamic_score, 30)
        left_table.add_row("Toplam Skor", f"[{dyn_color}]{state.dynamic_score:.0f}[/]/100")
    else:
        left_table.add_row("Toplam Skor", "-")

    left_table.add_row("Guc", _render_trade_power_bar(state.decision.trade_power_index))
    left_table.add_row("En Iyi Sinyal", state.top_signal or "-")

    left_panel = Panel(left_table, title="[bold cyan]Skorlar & Sinyaller[/]", border_style="cyan", padding=(0, 0))

    # --- Right Column: Market & Risk ---
    right_table = Table(
        show_header=False,
        border_style="yellow",
        padding=(0, 1),
        expand=True,
        show_edge=False,
    )
    right_table.add_column("K", style="bold yellow", width=16, no_wrap=True)
    right_table.add_column("D", style="white", ratio=1)

    # TP/SL
    if state.tp_price is not None and state.sl_price is not None and state.rr_ratio is not None:
        right_table.add_row("TP", f"[green]{state.tp_price:.2f}[/]")
        right_table.add_row("SL", f"[red]{state.sl_price:.2f}[/]")
        right_table.add_row("RR", f"{state.rr_ratio:.1f}")
    else:
        right_table.add_row("TP / SL / RR", "-")

    right_table.add_row("ATR", f"{state.atr_value:.4f}")
    regime = state.decision.market_regime
    right_table.add_row("Rejim", f"{regime.name.title()}")

    if state.risk_score is not None:
        risk_color = "green" if state.risk_score <= 4 else ("yellow" if state.risk_score <= 7 else "red")
        right_table.add_row("Risk", f"[{risk_color}]{state.risk_score:.1f}[/]/10")
    else:
        right_table.add_row("Risk", "-")

    if state.spread_pips is not None:
        sp_color = "green" if state.spread_pips <= 2.0 else ("yellow" if state.spread_pips <= 4.0 else "red")
        right_table.add_row("Spread", f"[{sp_color}]{state.spread_pips:.2f}[/] pip")
    else:
        right_table.add_row("Spread", "-")

    right_table.add_row("Hacim", _translate_volume_trend(state.volume_trend))

    # Time analysis
    if state.tp_time_hour is not None and state.tp_time_success_rate is not None:
        right_table.add_row("Saat TP", f"{state.tp_time_hour:02d}:00 %{state.tp_time_success_rate:.0f} {_icon(bool(state.tp_time_optimal))}")
    else:
        right_table.add_row("Saat TP", "-")

    if state.tp_estimated_minutes is not None:
        t_icon = _icon(state.tp_estimated_minutes <= state.max_tp_minutes)
        right_table.add_row("TP Sure", f"{state.tp_estimated_minutes:.1f} dk {t_icon}")
    else:
        right_table.add_row("TP Sure", "-")

    # Guard
    guard_reason = _translate_guard(state.trade_guard_reason)
    if guard_reason is not None:
        right_table.add_row("Koruma", f"{_icon(bool(state.trade_guard_passed))} {guard_reason[:30]}")
    else:
        right_table.add_row("Koruma", "-")

    right_panel = Panel(right_table, title="[bold yellow]Piyasa & Risk[/]", border_style="yellow", padding=(0, 0))

    # --- Bottom: Position & Stats ---
    bottom_table = Table(
        show_header=False,
        border_style="bright_blue",
        padding=(0, 1),
        expand=True,
        show_edge=False,
    )
    bottom_table.add_column("K", style="bold bright_blue", width=16, no_wrap=True)
    bottom_table.add_column("D", style="white", width=20)
    bottom_table.add_column("K2", style="bold bright_blue", width=16, no_wrap=True)
    bottom_table.add_column("D2", style="white", ratio=1)

    # Row 1: Position duration + TP progress
    pos_dur = f"{state.position_duration_minutes:.1f} dk" if state.position_duration_minutes is not None else "-"
    tp_prog = _render_progress_bar(state.tp_sl_progress) if state.tp_sl_progress is not None else Text("-")
    bottom_table.add_row("Pozisyon Sure", pos_dur, "TP/SL Cubugu", tp_prog)

    # Row 2: TP remaining + SL remaining
    tp_rem = f"%{state.tp_remaining_pct:.1f}" if state.tp_remaining_pct is not None else "-"
    sl_rem = f"%{state.sl_remaining_pct:.1f}" if state.sl_remaining_pct is not None else "-"
    bottom_table.add_row("TP Kalan", tp_rem, "SL Kalan", sl_rem)

    # Row 3: Missed trades + Successful TPs
    bottom_table.add_row(
        "Kacirilan",
        str(state.missed_trades_today),
        "Basarili TP",
        f"{state.actually_tp_today}",
    )

    # Row 4: Candles remaining + Suggested TP score
    candles = f"{state.candles_remaining} bar" if state.candles_remaining is not None else "-"
    suggested = f"{state.suggested_min_tp_score:.1f}" if state.suggested_min_tp_score is not None else "-"
    bottom_table.add_row("Kalan Mum", candles, "Onerilen TP", suggested)

    bottom_panel = Panel(bottom_table, title="[bold bright_blue]Pozisyon & Istatistik[/]", border_style="bright_blue", padding=(0, 0))

    # --- Reason bar ---
    reason_text = state.decision.reason
    if len(reason_text) > 100:
        reason_text = reason_text[:97] + "..."

    # Build layout
    layout.split_column(
        Layout(Panel(header_text, style="bold", border_style="blue", padding=(0, 1)), size=3),
        Layout(name="body", size=14),
        Layout(Panel(bottom_table, title="[bold bright_blue]Pozisyon & Istatistik[/]", border_style="bright_blue", padding=(0, 0)), size=8),
        Layout(Panel(Text(reason_text, style="dim"), title="[dim]Sebep[/]", border_style="dim", padding=(0, 1)), size=3),
    )

    layout["body"].split_row(
        Layout(left_panel),
        Layout(right_panel),
    )

    live = get_live()
    live.update(layout)
    live.refresh()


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
    return Text(f"{bar} {normalized:.1f}", style=color)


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
    return Text(f"{bar} %{normalized * 100:.0f}", style=color)
