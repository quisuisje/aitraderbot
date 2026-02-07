"""Telegram notification helpers for backtest mode.

Sends detailed virtual trade signals and final reports to Telegram
so the user can monitor backtest progress in real time.
Messages are formatted to feel like live trading notifications.
"""

from __future__ import annotations

import logging
from datetime import datetime

from .config import TelegramConfig
from .notifier import send_telegram

logger = logging.getLogger(__name__)


def send_backtest_start(
    config: TelegramConfig,
    symbols: list[str],
    start_date: str,
    end_date: str,
    timeframes: list[str],
    initial_balance: float,
    nanoscalper_mode: str | None = None,
) -> None:
    lines = [
        "=" * 35,
        "📊 BACKTEST MODU BAŞLADI",
        "=" * 35,
        f"Semboller: {', '.join(symbols)}",
        f"Tarih Aralığı: {start_date} → {end_date}",
        f"Zaman Dilimleri: {', '.join(timeframes)}",
        f"Başlangıç Bakiye: ${initial_balance:,.2f}",
    ]
    if nanoscalper_mode:
        lines.append(f"⚡ Nanoscalper: {nanoscalper_mode} AKTIF")
    lines.extend([
        "",
        "⏳ Test başlıyor, sinyaller gelecek...",
    ])
    send_telegram(config, "\n".join(lines))


def send_backtest_signal(
    config: TelegramConfig,
    *,
    symbol: str,
    direction: str,
    entry_price: float,
    tp_price: float,
    sl_price: float,
    score: float,
    confidence: float,
    signals: list[str],
    timeframe: str,
    bar_time: datetime,
    atr: float,
    trend_strength: float,
    market_regime: str,
    rr_ratio: float,
    tp_distance: float,
    sl_distance: float,
    lot_size: float = 0.01,
    nanoscalper: bool = False,
    ai_confidence: float | None = None,
) -> None:
    direction_emoji = "📈" if direction == "long" else "📉"
    mode_tag = "⚡NS" if nanoscalper else "🧪BT"

    lines = [
        f"🚀 [{mode_tag}] İŞLEM AÇILDI - {symbol}",
        f"{direction_emoji} {direction.upper()} @ {entry_price:.2f}",
        f"⏱ {bar_time.strftime('%Y-%m-%d %H:%M')} | TF: {timeframe}",
        "",
        f"🎯 TP: {tp_price:.2f} (+{tp_distance:.2f})",
        f"🛑 SL: {sl_price:.2f} (-{sl_distance:.2f})",
        f"📐 R:R = {rr_ratio:.2f}",
        f"💰 Lot: {lot_size:.2f}",
        "",
        f"📊 Skor: {score:.2f} | Güven: {confidence:.0f}/100",
    ]
    if ai_confidence is not None:
        lines.append(f"🧠 AI Güven: {ai_confidence:.0f}/100")
    lines.extend([
        f"📡 Sinyaller: {', '.join(signals) if signals else 'N/A'}",
        f"📈 Trend: {trend_strength:.1f}% | Rejim: {market_regime}",
        f"📏 ATR: {atr:.4f}",
    ])
    send_telegram(config, "\n".join(lines))


def send_backtest_trade_result(
    config: TelegramConfig,
    *,
    symbol: str,
    direction: str,
    entry_price: float,
    exit_price: float,
    result: str,
    profit_pips: float,
    profit_usd: float,
    duration_min: float,
    bar_time: datetime,
    signals: list[str],
    running_balance: float,
    lot_size: float = 0.01,
    nanoscalper: bool = False,
    tp_price: float | None = None,
    sl_price: float | None = None,
) -> None:
    if result == "tp":
        emoji = "✅"
        result_text = "TP İSABET - KAR!"
        result_detail = "Hedef fiyata ulaşıldı"
    elif result == "sl":
        emoji = "❌"
        result_text = "SL İSABET - ZARAR"
        result_detail = "Stop loss tetiklendi"
    else:
        emoji = "⏰"
        result_text = "ZAMAN AŞIMI"
        result_detail = "Süre doldu, pozisyon kapatıldı"

    mode_tag = "⚡NS" if nanoscalper else "🧪BT"
    profit_icon = "💰" if profit_usd > 0 else "💸"

    lines = [
        f"{emoji} [{mode_tag}] İŞLEM KAPANDI - {result_text}",
        f"{'📈' if direction == 'long' else '📉'} {symbol} {direction.upper()}",
        f"⏱ {bar_time.strftime('%Y-%m-%d %H:%M')} | Süre: {duration_min:.0f}dk",
        "",
        f"📍 Giriş: {entry_price:.2f}",
        f"📍 Çıkış: {exit_price:.2f}",
    ]
    if tp_price is not None:
        lines.append(f"🎯 TP: {tp_price:.2f}")
    if sl_price is not None:
        lines.append(f"🛑 SL: {sl_price:.2f}")
    lines.extend([
        "",
        f"{profit_icon} Kar/Zarar: {profit_pips:+.1f} pip (${profit_usd:+.2f})",
        f"💰 Lot: {lot_size:.2f}",
        f"📡 Sinyaller: {', '.join(signals) if signals else 'N/A'}",
        f"ℹ️ {result_detail}",
        "",
        f"💼 Güncel Bakiye: ${running_balance:,.2f}",
    ])
    send_telegram(config, "\n".join(lines))


def send_backtest_report(config: TelegramConfig, report_text: str) -> None:
    header = "=" * 35 + "\n📊 BACKTEST RAPORU\n" + "=" * 35
    full_message = f"{header}\n\n{report_text}"
    # Telegram has 4096 char limit; split if needed
    max_len = 4000
    if len(full_message) <= max_len:
        send_telegram(config, full_message)
    else:
        # Split into chunks
        parts = []
        while full_message:
            if len(full_message) <= max_len:
                parts.append(full_message)
                break
            split_at = full_message.rfind("\n", 0, max_len)
            if split_at <= 0:
                split_at = max_len
            parts.append(full_message[:split_at])
            full_message = full_message[split_at:].lstrip("\n")
        for i, part in enumerate(parts):
            prefix = f"[{i+1}/{len(parts)}] " if len(parts) > 1 else ""
            send_telegram(config, prefix + part)


def send_backtest_complete(config: TelegramConfig, summary: str) -> None:
    lines = [
        "=" * 35,
        "✅ BACKTEST TAMAMLANDI",
        "=" * 35,
        "",
        summary,
        "",
        "📁 Detaylı rapor dosyası oluşturuldu.",
    ]
    send_telegram(config, "\n".join(lines))


def send_nanoscalper_backtest_summary(
    config: TelegramConfig,
    mode: str,
    total_trades: int,
    tp_count: int,
    sl_count: int,
    total_profit_usd: float,
    win_rate: float,
    lot_size: float,
) -> None:
    """Send a summary of nanoscalper backtest results."""
    emoji = "🟢" if total_profit_usd > 0 else "🔴"
    lines = [
        f"⚡ NANOSCALPER {mode} SONUÇLARI",
        "=" * 30,
        f"📊 Toplam İşlem: {total_trades}",
        f"✅ TP: {tp_count} | ❌ SL: {sl_count}",
        f"📈 Kazanma Oranı: {win_rate:.1f}%",
        f"{emoji} Net Kar: ${total_profit_usd:+.2f}",
        f"💰 Lot Büyüklüğü: {lot_size:.2f}",
    ]
    send_telegram(config, "\n".join(lines))
