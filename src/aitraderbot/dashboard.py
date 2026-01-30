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
        _live = Live(
            console=_console,
            refresh_per_second=2,
            screen=True,
            vertical_overflow="visible",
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


# ---------------------------------------------------------------------------
# Volume trend labels – keep originals mapped to Turkish
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# Trade guard reason – partial translation helpers
# ---------------------------------------------------------------------------
_GUARD_TRANSLATIONS: dict[str, str] = {
    "SL Guard Active": "SL Koruma Aktif",
    "Spread too high, skipping trade": "Spread cok yuksek, islem atlanıyor",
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


def render_dashboard(state: DashboardState) -> None:
    table = Table(
        title="AI Trader Bot",
        title_style="bold white",
        border_style="bright_blue",
        padding=(0, 1),
        min_width=60,
    )
    table.add_column("Alan", style="bold cyan", min_width=24)
    table.add_column("Deger", style="white", min_width=40)

    # --- Temel Bilgiler ---
    table.add_row("Sembol", state.symbol)
    table.add_row("Zaman Dilimi", state.timeframe)
    table.add_row("Fiyat", f"{state.price:.2f}")

    if state.tp_price is not None and state.sl_price is not None and state.rr_ratio is not None:
        table.add_row(
            "TP / SL / RR",
            f"TP: {state.tp_price:.2f} | SL: {state.sl_price:.2f} | RR: {state.rr_ratio:.1f}",
        )
    else:
        table.add_row("TP / SL / RR", "-")

    table.add_row("Karar", "Islem Yap" if state.decision.should_trade else "Bekle")
    table.add_row("Sebep", state.decision.reason)

    # --- Sinyal Skorlari ---
    table.add_row("", "")  # separator
    table.add_row("Toplam Sinyal Skoru", f"{state.decision.score:.2f}")

    if state.adaptive_signal_score is not None:
        signal_icon = "✅" if state.adaptive_signal_score >= state.min_signal_score else "❌"
        table.add_row(
            "Adaptif Sinyal Skoru",
            f"{state.adaptive_signal_score:.0f} {signal_icon}",
        )
    else:
        table.add_row("Adaptif Sinyal Skoru", "-")

    table.add_row("En Guclu Sinyal", state.top_signal or "-")

    confidence_icon = "✅" if state.decision.confidence_score >= state.min_confidence_score else "❌"
    table.add_row(
        "Guven Skoru",
        f"{state.decision.confidence_score:.0f}/100 {confidence_icon}",
    )

    if state.tp_probability is not None:
        tp_icon = "✅" if state.tp_passed else "❌"
        tp_suffix = "" if state.tp_passed else " (Atlandı)"
        table.add_row(
            "TP Skoru",
            f"{state.tp_probability:.1f} {tp_icon}{tp_suffix}",
        )
    else:
        table.add_row("TP Skoru", "-")

    if state.tp_confidence_score is not None:
        tp_confidence_icon = "✅" if state.tp_confidence_passed else "❌"
        table.add_row(
            "TP Guven Skoru",
            f"{state.tp_confidence_score:.0f} {tp_confidence_icon}",
        )
    else:
        table.add_row("TP Guven Skoru", "-")

    if state.tp_lock_score is not None:
        tp_lock_icon = "✅" if state.tp_lock_active else "❌"
        table.add_row("TP Kilit Skoru", f"{state.tp_lock_score:.0f} {tp_lock_icon}")
        table.add_row("TP Kilit Aktif", "Evet" if state.tp_lock_active else "Hayır")
    else:
        table.add_row("TP Kilit Skoru", "-")
        table.add_row("TP Kilit Aktif", "-")

    if state.dynamic_score is not None:
        dynamic_icon = "✅" if state.dynamic_score >= 85 else "❌"
        table.add_row(
            "Dinamik Skor",
            f"{state.dynamic_score:.0f}/100 {dynamic_icon}",
        )
    else:
        table.add_row("Dinamik Skor", "-")

    table.add_row("Islem Guc Endeksi", _render_trade_power_bar(state.decision.trade_power_index))

    # --- Piyasa Bilgileri ---
    table.add_row("", "")  # separator
    table.add_row("ATR", f"{state.atr_value:.5f}")
    table.add_row(
        "Piyasa Rejimi",
        f"{state.decision.market_regime.name.title()} ({state.decision.market_regime.reason})",
    )

    if state.risk_score is not None:
        table.add_row("Risk Skoru", f"{state.risk_score:.1f}/10")
    else:
        table.add_row("Risk Skoru", "-")

    if state.spread_pips is not None:
        table.add_row("Spread", f"{state.spread_pips:.2f} pip")
    else:
        table.add_row("Spread", "-")

    # --- Zaman Analizi ---
    if state.tp_time_hour is not None and state.tp_time_success_rate is not None:
        time_icon = "✅" if state.tp_time_optimal else "❌"
        table.add_row(
            "TP Zaman Basarisi",
            f"{state.tp_time_hour:02d}:00 UTC → %{state.tp_time_success_rate:.0f} {time_icon}",
        )
    else:
        table.add_row("TP Zaman Basarisi", "-")

    if state.tp_estimated_minutes is not None:
        time_icon = "✅" if state.tp_estimated_minutes <= state.max_tp_minutes else "❌"
        table.add_row(
            "Tahmini TP Suresi",
            f"{state.tp_estimated_minutes:.1f} dk {time_icon}",
        )
    else:
        table.add_row("Tahmini TP Suresi", "-")

    # --- Gunluk Istatistikler ---
    table.add_row("", "")  # separator
    table.add_row("Kacirulan Islemler", str(state.missed_trades_today))
    table.add_row("Basarili TP", f"{state.actually_tp_today} ✅")

    if state.suggested_min_tp_score is not None:
        table.add_row("Onerilen min_tp_score", f"{state.suggested_min_tp_score:.1f}")
    else:
        table.add_row("Onerilen min_tp_score", "-")

    # --- Koruma & Durum ---
    table.add_row("", "")  # separator
    guard_reason = _translate_guard(state.trade_guard_reason)
    if guard_reason is not None:
        guard_icon = "✅" if state.trade_guard_passed else "❌"
        table.add_row("Islem Korumasi", f"{guard_reason} {guard_icon}")
    else:
        table.add_row("Islem Korumasi", "-")

    status_tr = {
        "Waiting": "Bekliyor",
        "In Position": "Pozisyonda",
        "Trading": "Islem Yapiliyor",
    }
    table.add_row("Durum", status_tr.get(state.trade_status, state.trade_status))

    table.add_row(
        "Mikro Sinyal",
        "Mikro Firsat Algilandi" if state.micro_opportunity else "-",
    )

    # --- Pozisyon Detaylari ---
    if state.position_duration_minutes is not None:
        table.add_row("Pozisyon Suresi", f"{state.position_duration_minutes:.1f} dk")
    else:
        table.add_row("Pozisyon Suresi", "-")

    if state.tp_remaining_pct is not None:
        table.add_row("TP Kalan", f"%{state.tp_remaining_pct:.1f}")
    else:
        table.add_row("TP Kalan", "-")

    if state.sl_remaining_pct is not None:
        table.add_row("SL Kalan", f"%{state.sl_remaining_pct:.1f}")
    else:
        table.add_row("SL Kalan", "-")

    if state.tp_sl_progress is not None:
        table.add_row("TP/SL Cubugu", _render_progress_bar(state.tp_sl_progress))
    else:
        table.add_row("TP/SL Cubugu", "-")

    table.add_row("Hacim Trendi", _translate_volume_trend(state.volume_trend))

    if state.candles_remaining is not None:
        table.add_row("Kalan Mum", f"{state.candles_remaining} bar")
    else:
        table.add_row("Kalan Mum", "-")

    # --- Sinyaller ---
    table.add_row("", "")  # separator
    table.add_row("FVG", "Evet" if state.decision.signals.fvg else "Hayir")
    table.add_row("Stochastic", "Evet" if state.decision.signals.stochastic else "Hayir")
    table.add_row("Bollinger", "Evet" if state.decision.signals.bollinger else "Hayir")
    table.add_row("Hacim", "Evet" if state.decision.signals.volume else "Hayir")
    table.add_row("Kirilim", "Evet" if state.decision.signals.breakout else "Hayir")

    if state.decision.trade_direction == "none":
        table.add_row("Trend", "-")
    else:
        table.add_row("Trend", "Yukari" if state.decision.trade_direction == "long" else "Asagi")

    table.add_row("Guncelleme", state.last_update.strftime("%Y-%m-%d %H:%M:%S"))

    live = get_live()
    live.update(Panel(table, border_style="bright_blue", padding=(0, 1)))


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
    return Text(f"{bar} {normalized:.1f}/10", style=color)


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
