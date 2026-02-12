"""Telegram AI Chat Bot - Responds to questions in the Telegram group.

Polls for incoming messages using the Telegram getUpdates API.
When a user asks a question, the bot analyzes it and responds with
intelligent, data-driven answers using real-time market analysis.

Runs in a background thread so it doesn't block the main trading loop.
"""

from __future__ import annotations

import json
import logging
import re
import ssl
import threading
import time
from datetime import datetime, timezone
from typing import Any
from urllib import request
from urllib.error import URLError

from .nanoscalper import (
    toggle_nanoscalper,
    set_nanoscalper_mode,
    set_nanoscalper_lot,
    toggle_nanoscalper_timeframe,
    format_nanoscalper_status,
    is_nanoscalper_active,
)

logger = logging.getLogger(__name__)

_listener_thread: threading.Thread | None = None
_should_stop = threading.Event()
_market_state: dict[str, Any] = {}
_state_lock = threading.Lock()


def update_market_state(state: dict[str, Any]) -> None:
    """Update the shared market state from the main trading loop."""
    with _state_lock:
        _market_state.update(state)


def get_market_state() -> dict[str, Any]:
    """Get a copy of the current market state."""
    with _state_lock:
        return dict(_market_state)


def start_telegram_listener(token: str, chat_id: str, ssl_context: ssl.SSLContext | None = None) -> None:
    """Start the Telegram message listener in a background thread."""
    global _listener_thread
    if _listener_thread is not None and _listener_thread.is_alive():
        logger.info("Telegram listener already running.")
        return

    _should_stop.clear()
    _listener_thread = threading.Thread(
        target=_poll_loop,
        args=(token, chat_id, ssl_context),
        daemon=True,
        name="telegram-chat-listener",
    )
    _listener_thread.start()
    logger.info("Telegram AI chat listener started.")

    # Start periodic market report (5-minute interval)
    start_periodic_report(token, chat_id, ssl_context)


def stop_telegram_listener() -> None:
    """Stop the Telegram listener thread."""
    _should_stop.set()
    if _listener_thread is not None:
        _listener_thread.join(timeout=10)
    logger.info("Telegram AI chat listener stopped.")


def _get_ssl_context(ssl_context: ssl.SSLContext | None) -> ssl.SSLContext:
    if ssl_context is not None:
        return ssl_context
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except (ImportError, Exception):
        pass
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = True
        ctx.verify_mode = ssl.CERT_REQUIRED
        return ctx
    except Exception:
        pass
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _poll_loop(token: str, chat_id: str, ssl_context: ssl.SSLContext | None) -> None:
    """Long-polling loop to receive Telegram messages."""
    ctx = _get_ssl_context(ssl_context)
    offset = 0
    bot_username = _get_bot_username(token, ctx)
    logger.info("Telegram chat bot username: @%s", bot_username or "unknown")

    while not _should_stop.is_set():
        try:
            updates = _get_updates(token, offset, ctx)
            for update in updates:
                update_id = update.get("update_id", 0)
                if update_id >= offset:
                    offset = update_id + 1

                message = update.get("message")
                if not message:
                    continue

                msg_chat_id = str(message.get("chat", {}).get("id", ""))
                text = message.get("text", "")
                if not text:
                    continue

                # Only respond in the configured chat
                if msg_chat_id != str(chat_id):
                    continue

                # Handle /commands first (always visible in group chats)
                command_response = _handle_command(text, bot_username)
                if command_response:
                    _send_response(token, chat_id, command_response, message.get("message_id"), ctx)
                    continue

                # Check if the message is directed at the bot or is a question
                should_respond = _should_respond_to_message(text, bot_username)
                if should_respond:
                    response = _generate_ai_response(text)
                    _send_response(token, chat_id, response, message.get("message_id"), ctx)

        except Exception as exc:
            logger.warning("Telegram poll error: %s", exc)
            time.sleep(5)
            continue

        time.sleep(2)  # Poll every 2 seconds


def _get_bot_username(token: str, ctx: ssl.SSLContext) -> str | None:
    """Get the bot's username via getMe API."""
    try:
        url = f"https://api.telegram.org/bot{token}/getMe"
        req = request.Request(url)
        with request.urlopen(req, timeout=10, context=ctx) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("ok"):
                return data["result"].get("username", "")
    except Exception as exc:
        logger.warning("Failed to get bot username: %s", exc)
    return None


def _get_updates(token: str, offset: int, ctx: ssl.SSLContext) -> list[dict]:
    """Get new messages from Telegram."""
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    params = {
        "offset": offset,
        "timeout": 15,
        "allowed_updates": ["message"],
    }
    payload = json.dumps(params).encode("utf-8")
    req = request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with request.urlopen(req, timeout=30, context=ctx) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("ok"):
                return data.get("result", [])
    except URLError as exc:
        logger.debug("getUpdates error: %s", exc)
    except Exception as exc:
        logger.debug("getUpdates exception: %s", exc)
    return []


def _send_response(token: str, chat_id: str, text: str, reply_to: int | None, ctx: ssl.SSLContext) -> None:
    """Send a response message to the Telegram chat."""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload_data: dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "Markdown",
    }
    if reply_to:
        payload_data["reply_to_message_id"] = reply_to
    payload = json.dumps(payload_data).encode("utf-8")
    req = request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with request.urlopen(req, timeout=10, context=ctx) as resp:
            resp.read()
            logger.debug("Telegram response sent successfully (Markdown)")
    except Exception as exc:
        logger.debug("Markdown send failed: %s, retrying plain text", exc)
        # Retry without Markdown if parsing fails
        try:
            payload_data.pop("parse_mode", None)
            # Also try without reply_to in case the original message was deleted
            payload_data.pop("reply_to_message_id", None)
            payload = json.dumps(payload_data).encode("utf-8")
            req = request.Request(url, data=payload, headers={"Content-Type": "application/json"})
            with request.urlopen(req, timeout=10, context=ctx) as resp:
                resp.read()
                logger.debug("Telegram response sent successfully (plain text)")
        except Exception as exc2:
            logger.warning("Failed to send Telegram response: %s", exc2)


def _handle_command(text: str, bot_username: str | None) -> str | None:
    """Handle /commands. Returns response text or None if not a command.

    Commands always work in group chats regardless of privacy mode settings.
    This ensures the bot is responsive even when privacy mode is enabled.
    """
    text_stripped = text.strip()
    if not text_stripped.startswith("/"):
        return None

    # Strip bot username from command (e.g. /durum@mybotname -> /durum)
    cmd = text_stripped.split()[0].lower()
    if bot_username and f"@{bot_username.lower()}" in cmd:
        cmd = cmd.split("@")[0]

    state = get_market_state()

    # Extract arguments for commands that need them
    cmd_parts = text_stripped.split()
    cmd_args = cmd_parts[1:] if len(cmd_parts) > 1 else []

    command_map = {
        "/durum": lambda: _respond_market_status(state),
        "/status": lambda: _respond_market_status(state),
        "/yon": lambda: _respond_direction(state),
        "/direction": lambda: _respond_direction(state),
        "/performans": lambda: _respond_performance(state),
        "/performance": lambda: _respond_performance(state),
        "/sinyal": lambda: _respond_signals(state),
        "/signals": lambda: _respond_signals(state),
        "/risk": lambda: _respond_risk(state),
        "/fiyat": lambda: _respond_price(state),
        "/price": lambda: _respond_price(state),
        "/destek": lambda: _respond_support_resistance(state),
        "/sr": lambda: _respond_support_resistance(state),
        "/volatilite": lambda: _respond_volatility(state),
        "/vol": lambda: _respond_volatility(state),
        "/pozisyon": lambda: _respond_position(state),
        "/position": lambda: _respond_position(state),
        "/nanoscalper": lambda: _respond_nanoscalper(cmd_args),
        "/ns": lambda: _respond_nanoscalper(cmd_args),
        "/rapor": lambda: _generate_periodic_report(state),
        "/report": lambda: _generate_periodic_report(state),
        "/yardim": lambda: _respond_help(),
        "/help": lambda: _respond_help(),
        "/start": lambda: _respond_help(),
    }

    handler = command_map.get(cmd)
    if handler:
        return handler()

    # Unknown command - show help
    if cmd.startswith("/"):
        return _respond_help()

    return None


def _respond_help() -> str:
    """Return help text listing all available commands."""
    return (
        "🤖 *AI Trading Bot - Komutlar*\n"
        "\n"
        "/durum - Piyasa durumu ve analiz\n"
        "/yon - AI yon analizi (long/short)\n"
        "/performans - Bot performans raporu\n"
        "/sinyal - Aktif sinyaller\n"
        "/risk - Risk durumu\n"
        "/fiyat - Guncel fiyat bilgisi\n"
        "/destek - Destek & direnc seviyeleri\n"
        "/volatilite - Volatilite analizi\n"
        "/pozisyon - Acik pozisyon durumu\n"
        "/rapor - Detayli piyasa raporu (5dk otomatik)\n"
        "\n"
        "⚡ *Nanoscalper Komutlari:*\n"
        "/ns - Nanoscalper durumu\n"
        "/ns on - Nanoscalper ac\n"
        "/ns off - Nanoscalper kapat\n"
        "/ns m1 - M1 moduna gec\n"
        "/ns m5 - M5 moduna gec\n"
        "/ns m15 - M15 moduna gec\n"
        "/ns lot 0.10 - Lot ayarla\n"
        "/ns m1 on/off - M1 ac/kapat\n"
        "\n"
        "/yardim - Bu yardim mesaji\n"
        "\n"
        "Ayrica soru sorabilirsiniz:\n"
        "  Gold ne durumda?\n"
        "  Long mu short mu?\n"
        "  Win rate kac?"
    )


def _respond_nanoscalper(args: list[str]) -> str:
    """Handle /nanoscalper and /ns commands."""
    if not args:
        return format_nanoscalper_status()

    sub = args[0].lower()

    if sub == "on":
        new_state = toggle_nanoscalper(True)
        return f"⚡ Nanoscalper {'AKTIF' if new_state else 'KAPALI'}\n\n{format_nanoscalper_status()}"

    if sub == "off":
        new_state = toggle_nanoscalper(False)
        return f"⚡ Nanoscalper {'AKTIF' if new_state else 'KAPALI'}\n\n{format_nanoscalper_status()}"

    if sub in ("m1", "m5", "m15"):
        mode = sub.upper()
        # Check if on/off toggle for specific mode
        if len(args) >= 2 and args[1].lower() in ("on", "off"):
            enabled = args[1].lower() == "on"
            result = toggle_nanoscalper_timeframe(mode, enabled)
            return f"⚡ {mode}: {'AKTIF' if result else 'KAPALI'}\n\n{format_nanoscalper_status()}"
        # Otherwise switch active mode
        set_nanoscalper_mode(mode)
        return f"⚡ Nanoscalper mod degistirildi: {mode}\n\n{format_nanoscalper_status()}"

    if sub == "lot" and len(args) >= 2:
        try:
            lot_val = float(args[1])
            # Use a minimal config for validation
            from .config import NanoscalperConfig
            ns_cfg = NanoscalperConfig()
            actual_lot = set_nanoscalper_lot(lot_val, ns_cfg)
            return f"💰 Nanoscalper lot ayarlandi: {actual_lot:.2f}\n\n{format_nanoscalper_status()}"
        except (ValueError, TypeError):
            return "❌ Gecersiz lot degeri. Ornek: /ns lot 0.10"

    return (
        "⚡ Nanoscalper Komutlari:\n"
        "/ns - Durum\n"
        "/ns on/off - Ac/Kapat\n"
        "/ns m1/m5/m15 - Mod sec\n"
        "/ns lot 0.10 - Lot ayarla\n"
        "/ns m1 on/off - Mod ac/kapat"
    )


def _should_respond_to_message(text: str, bot_username: str | None) -> bool:
    """Determine if the bot should respond to this message."""
    text_lower = text.lower().strip()

    # Direct bot mention
    if bot_username and f"@{bot_username.lower()}" in text_lower:
        return True

    # Question marks
    if "?" in text:
        return True

    # Turkish question words and trading keywords
    question_patterns = [
        r"\b(ne|nedir|nasil|nasıl|neden|nereye|nereden|kaç|kac|kim)\b",
        r"\b(what|how|why|when|where|which|should|will|can|is)\b",
        r"\b(gold|altin|altın|xauusd|dolar|usd)\b",
        r"\b(long|short|buy|sell|al|sat|yön|yon|sinyal|signal)\b",
        r"\b(trend|analiz|analysis|piyasa|market|durum)\b",
        r"\b(tp|sl|take.?profit|stop.?loss|kar|zarar)\b",
        r"\b(bot|robot|yapay.?zeka|ai)\b",
        r"\b(performans|performance|kazanc|kazanç|kayip|kayıp)\b",
        r"\b(tahmin|prediction|forecast|beklenti)\b",
        r"\b(destek|direnç|support|resistance)\b",
        r"\b(volatilite|volatility|hacim|volume)\b",
        r"\b(rsi|stochastic|bollinger|momentum)\b",
    ]
    for pattern in question_patterns:
        if re.search(pattern, text_lower):
            return True

    return False


def _generate_ai_response(question: str) -> str:
    """Generate an intelligent response using current market data."""
    state = get_market_state()
    question_lower = question.lower().strip()

    # Remove bot mention from question
    question_clean = re.sub(r"@\w+", "", question_lower).strip()

    # Determine question category and respond
    if _is_direction_question(question_clean):
        return _respond_direction(state)
    elif _is_market_status_question(question_clean):
        return _respond_market_status(state)
    elif _is_performance_question(question_clean):
        return _respond_performance(state)
    elif _is_signal_question(question_clean):
        return _respond_signals(state)
    elif _is_risk_question(question_clean):
        return _respond_risk(state)
    elif _is_price_question(question_clean):
        return _respond_price(state)
    elif _is_support_resistance_question(question_clean):
        return _respond_support_resistance(state)
    elif _is_volatility_question(question_clean):
        return _respond_volatility(state)
    elif _is_position_question(question_clean):
        return _respond_position(state)
    elif _is_greeting(question_clean):
        return _respond_greeting(state)
    else:
        return _respond_general(question_clean, state)


def _is_direction_question(q: str) -> bool:
    return bool(re.search(
        r"(yön|yon|direction|long|short|buy|sell|al mı|sat mı|almalı|satmalı|"
        r"almali|satmali|yukari|yukarı|asagi|aşağı|up|down|nereye|trend yönü|"
        r"hangi yon|hangi yön|ne yapmalı|ne yapmali)",
        q
    ))


def _is_market_status_question(q: str) -> bool:
    return bool(re.search(
        r"(piyasa|market|durum|status|nasıl|nasil|ne durumda|gold|altin|altın|"
        r"xauusd|genel|özet|ozet|analiz|analysis)",
        q
    ))


def _is_performance_question(q: str) -> bool:
    return bool(re.search(
        r"(performans|performance|kazanc|kazanç|kayip|kayıp|kar|zarar|profit|loss|"
        r"win.?rate|başarı|basari|sonuç|sonuc|işlem|islem|trade|skor|score|"
        r"kaç.*kazandı|kac.*kazandi|bugün|bugun|today|günlük|gunluk)",
        q
    ))


def _is_signal_question(q: str) -> bool:
    return bool(re.search(
        r"(sinyal|signal|fvg|stochastic|bollinger|breakout|rsi|momentum|"
        r"indikatör|indikator|indicator|gösterge|gosterge)",
        q
    ))


def _is_risk_question(q: str) -> bool:
    return bool(re.search(
        r"(risk|lot|zarar|kayip|kayıp|drawdown|güven|guven|confidence|"
        r"spread|tehlike|danger|güvenli|guvenli|safe)",
        q
    ))


def _is_price_question(q: str) -> bool:
    return bool(re.search(r"(fiyat|price|kur|kaç|kac|değer|deger|seviye|level)", q))


def _is_support_resistance_question(q: str) -> bool:
    return bool(re.search(
        r"(destek|direnç|direnc|support|resistance|seviye|level|sr|s/r|pivot)",
        q
    ))


def _is_volatility_question(q: str) -> bool:
    return bool(re.search(
        r"(volatilite|volatility|dalgalanma|atr|hareketlilik|oynaklık|oynaklik|hacim|volume)",
        q
    ))


def _is_position_question(q: str) -> bool:
    return bool(re.search(
        r"(pozisyon|position|açık|acik|open|mevcut|current|trade|işlem|islem)",
        q
    ))


def _is_greeting(q: str) -> bool:
    return bool(re.search(
        r"^(merhaba|selam|hello|hi|hey|sa|slm|günaydın|gunaydin|"
        r"iyi\s*(akşam|aksam|gün|gun|gece))\b",
        q
    ))


# ============================================================================
# Response generators
# ============================================================================

def _respond_direction(state: dict) -> str:
    """Respond to direction/trade questions."""
    direction = state.get("ai_direction", state.get("trade_direction", "belirsiz"))
    confidence = state.get("ai_confidence", state.get("confidence_score", 0))
    price = state.get("current_price", 0)
    rsi = state.get("rsi_value", 50)
    momentum = state.get("momentum_score", 0)
    phase = state.get("market_phase", "belirsiz")
    micro_trend = state.get("micro_trend", "flat")
    short_trend = state.get("short_trend", "flat")
    medium_trend = state.get("medium_trend", "flat")

    dir_emoji = "📈" if direction == "long" else "📉" if direction == "short" else "⏸"
    dir_text = "YUKARI (LONG)" if direction == "long" else "ASAGI (SHORT)" if direction == "short" else "BELIRSIZ"

    lines = [
        f"🤖 *AI Yon Analizi*",
        f"",
        f"{dir_emoji} *Yon:* {dir_text}",
        f"🎯 *Guven:* %{confidence:.0f}",
        f"💰 *Fiyat:* {price:.2f}",
        f"",
        f"📊 *Trend Katmanlari:*",
        f"  Mikro (5 mum): {_trend_emoji(micro_trend)} {micro_trend.upper()}",
        f"  Kisa (20 mum): {_trend_emoji(short_trend)} {short_trend.upper()}",
        f"  Orta (50 mum): {_trend_emoji(medium_trend)} {medium_trend.upper()}",
        f"",
        f"📈 RSI: {rsi:.1f} | Momentum: {momentum:.1f}",
        f"🔄 Piyasa Fazi: {phase.upper()}",
    ]

    if confidence >= 70:
        lines.append(f"\n✅ Guclu sinyal - Yuksek guvenle {dir_text}")
    elif confidence >= 50:
        lines.append(f"\n⚠️ Orta sinyal - Dikkatli olun")
    else:
        lines.append(f"\n❌ Zayif sinyal - Islem icin uygun degil")

    return "\n".join(lines)


def _respond_market_status(state: dict) -> str:
    """Respond to market status questions."""
    price = state.get("current_price", 0)
    phase = state.get("market_phase", "belirsiz")
    vol_regime = state.get("volatility_regime", "medium")
    spread = state.get("spread_pips", 0)
    trend_strength = state.get("trend_strength", 0)
    trade_quality = state.get("trade_quality", 0)
    buy_score = state.get("buy_score", 50)
    sell_score = state.get("sell_score", 50)
    direction = state.get("ai_direction", "belirsiz")
    confidence = state.get("ai_confidence", 0)

    vol_text = {"low": "Dusuk", "medium": "Normal", "high": "Yuksek", "extreme": "Asiri"}.get(vol_regime, vol_regime)

    lines = [
        f"🏦 *GOLD/XAUUSD Piyasa Analizi*",
        f"",
        f"💰 *Fiyat:* {price:.2f}",
        f"📊 *Piyasa Fazi:* {phase.upper()}",
        f"🌊 *Volatilite:* {vol_text}",
        f"📉 *Spread:* {spread:.1f} pip",
        f"💪 *Trend Gucu:* {trend_strength:.0f}/100",
        f"⭐ *Islem Kalitesi:* {trade_quality:.0f}/100",
        f"",
        f"📈 *Alis Skoru:* {buy_score:.0f}/100",
        f"📉 *Satis Skoru:* {sell_score:.0f}/100",
        f"",
        f"🤖 *AI Karari:* {direction.upper()} (%{confidence:.0f} guven)",
    ]

    if trade_quality >= 60:
        lines.append("\n✅ Piyasa kosullari iyi - Islem yapilabilir")
    elif trade_quality >= 40:
        lines.append("\n⚠️ Piyasa kosullari orta - Dikkatli olun")
    else:
        lines.append("\n❌ Piyasa kosullari zayif - Bekleme modu")

    return "\n".join(lines)


def _respond_performance(state: dict) -> str:
    """Respond to performance questions."""
    total_trades = state.get("total_trades", 0)
    total_tp = state.get("total_tp", 0)
    total_sl = state.get("total_sl", 0)
    total_profit = state.get("total_profit_pips", 0)
    recent_wr = state.get("recent_win_rate", 0)
    best_streak = state.get("best_streak", 0)
    current_streak = state.get("current_streak", 0)
    streak_type = state.get("streak_type", "none")
    today_profit = state.get("today_profit_pips", 0)
    drawdown = state.get("drawdown_level", 0)

    wr = (total_tp / total_trades * 100) if total_trades > 0 else 0

    streak_emoji = "🔥" if streak_type == "win" else "❄️" if streak_type == "loss" else "➖"

    lines = [
        f"📊 *Bot Performans Raporu*",
        f"",
        f"📈 *Toplam Islem:* {total_trades}",
        f"✅ *TP (Kar):* {total_tp}",
        f"❌ *SL (Zarar):* {total_sl}",
        f"🎯 *Win Rate:* %{wr:.1f}",
        f"🔄 *Son 20 WR:* %{recent_wr:.1f}",
        f"",
        f"💰 *Toplam Kar:* {total_profit:+.1f} pip",
        f"📅 *Bugunki Kar:* {today_profit:+.1f} pip",
        f"📉 *Drawdown:* %{drawdown:.1f}",
        f"",
        f"{streak_emoji} *Mevcut Seri:* {current_streak} ({streak_type})",
        f"🏆 *En Iyi Seri:* {best_streak}",
    ]
    return "\n".join(lines)


def _respond_signals(state: dict) -> str:
    """Respond to signal questions."""
    active = state.get("active_signals", [])
    score = state.get("total_score", 0)
    rsi = state.get("rsi_value", 50)
    stoch_k = state.get("stochastic_k", 50)
    vol_strength = state.get("volume_strength", 1.0)
    fvg = state.get("fvg_active", False)
    breakout = state.get("breakout_active", False)

    signals_text = ", ".join(active) if active else "Yok"

    lines = [
        f"📡 *Aktif Sinyaller*",
        f"",
        f"🔔 *Aktif:* {signals_text}",
        f"⭐ *Toplam Skor:* {score:.2f}",
        f"",
        f"📊 *Indikatör Degerleri:*",
        f"  RSI: {rsi:.1f}",
        f"  Stochastic K: {stoch_k:.1f}",
        f"  Volume Gucu: {vol_strength:.2f}x",
        f"  FVG: {'Aktif ✅' if fvg else 'Pasif ❌'}",
        f"  Breakout: {'Aktif ✅' if breakout else 'Pasif ❌'}",
    ]

    if rsi > 70:
        lines.append("\n⚠️ RSI asiri alim bolgesinde (>70)")
    elif rsi < 30:
        lines.append("\n⚠️ RSI asiri satim bolgesinde (<30)")

    return "\n".join(lines)


def _respond_risk(state: dict) -> str:
    """Respond to risk questions."""
    risk_level = state.get("risk_level", "normal")
    lot_mult = state.get("lot_multiplier", 1.0)
    spread = state.get("spread_pips", 0)
    vol_regime = state.get("volatility_regime", "medium")
    confidence = state.get("ai_confidence", 0)
    drawdown = state.get("drawdown_level", 0)
    autonomous_mode = state.get("autonomous_mode", "normal")

    risk_emoji = {"aggressive": "🔴", "normal": "🟡", "cautious": "🟠", "defensive": "🔵"}.get(risk_level, "⚪")

    lines = [
        f"🛡 *Risk Durumu*",
        f"",
        f"{risk_emoji} *Risk Seviyesi:* {risk_level.upper()}",
        f"📊 *Lot Carpani:* {lot_mult:.2f}x",
        f"📉 *Spread:* {spread:.1f} pip",
        f"🌊 *Volatilite:* {vol_regime.upper()}",
        f"🎯 *AI Guven:* %{confidence:.0f}",
        f"📉 *Drawdown:* %{drawdown:.1f}",
        f"🤖 *Otonom Mod:* {autonomous_mode.upper()}",
    ]

    if vol_regime == "extreme":
        lines.append("\n⚠️ DIKKAT: Asiri volatilite! Risk yuksek.")
    if spread > 5:
        lines.append("\n⚠️ DIKKAT: Spread cok genis!")
    if drawdown > 10:
        lines.append("\n⚠️ DIKKAT: Drawdown yuksek, defansif mod.")

    return "\n".join(lines)


def _respond_price(state: dict) -> str:
    """Respond to price questions."""
    price = state.get("current_price", 0)
    support = state.get("nearest_support", 0)
    resistance = state.get("nearest_resistance", 0)
    direction = state.get("ai_direction", "belirsiz")

    lines = [
        f"💰 *GOLD Fiyat Bilgisi*",
        f"",
        f"💵 *Guncel Fiyat:* {price:.2f}",
        f"🟢 *Destek:* {support:.2f}",
        f"🔴 *Direnc:* {resistance:.2f}",
        f"🤖 *AI Yonu:* {direction.upper()}",
    ]
    return "\n".join(lines)


def _respond_support_resistance(state: dict) -> str:
    """Respond to support/resistance questions."""
    price = state.get("current_price", 0)
    support = state.get("nearest_support", 0)
    resistance = state.get("nearest_resistance", 0)
    support_str = state.get("support_strength", 0)
    resistance_str = state.get("resistance_strength", 0)
    price_pos = state.get("price_position", 0.5)

    lines = [
        f"📐 *Destek & Direnc Seviyeleri*",
        f"",
        f"💵 *Fiyat:* {price:.2f}",
        f"🟢 *Destek:* {support:.2f} (Guc: {support_str:.0f}/100)",
        f"🔴 *Direnc:* {resistance:.2f} (Guc: {resistance_str:.0f}/100)",
        f"📊 *Pozisyon:* %{price_pos * 100:.0f} (destek-direnc arasi)",
    ]

    if price_pos < 0.3:
        lines.append("\n✅ Fiyat destege yakin - Alis icin uygun bolge")
    elif price_pos > 0.7:
        lines.append("\n⚠️ Fiyat dirence yakin - Satis icin uygun bolge")
    else:
        lines.append("\n➖ Fiyat ortada - Net sinyal yok")

    return "\n".join(lines)


def _respond_volatility(state: dict) -> str:
    """Respond to volatility questions."""
    atr = state.get("current_atr", 0)
    atr_mean = state.get("atr_mean", 0)
    vol_regime = state.get("volatility_regime", "medium")
    vol_trend = state.get("volatility_trend", "stable")
    squeeze = state.get("squeeze_detected", False)
    vol_strength = state.get("volume_strength", 1.0)

    vol_text = {"low": "Dusuk", "medium": "Normal", "high": "Yuksek", "extreme": "Asiri"}.get(vol_regime, vol_regime)
    trend_text = {"expanding": "Artıyor", "contracting": "Azalıyor", "stable": "Stabil"}.get(vol_trend, vol_trend)

    lines = [
        f"🌊 *Volatilite Analizi*",
        f"",
        f"📊 *ATR:* {atr:.2f} (Ort: {atr_mean:.2f})",
        f"🔥 *Rejim:* {vol_text}",
        f"📈 *Trend:* {trend_text}",
        f"📦 *Hacim Gucu:* {vol_strength:.2f}x",
        f"🔄 *Squeeze:* {'EVET ⚠️' if squeeze else 'Hayir'}",
    ]

    if squeeze:
        lines.append("\n🚨 Bollinger Squeeze tespit edildi! Buyuk hareket bekleniyor.")
    if vol_regime == "extreme":
        lines.append("\n⚠️ Asiri volatilite - Dikkatli islem yapin!")

    return "\n".join(lines)


def _respond_position(state: dict) -> str:
    """Respond to open position questions."""
    has_position = state.get("has_open_position", False)

    if not has_position:
        return "📭 *Pozisyon Durumu*\n\nSu anda acik pozisyon bulunmuyor."

    pos_type = state.get("position_type", "")
    entry_price = state.get("position_entry_price", 0)
    current_price = state.get("current_price", 0)
    tp = state.get("position_tp", 0)
    sl = state.get("position_sl", 0)
    profit_pips = state.get("position_profit_pips", 0)
    elapsed = state.get("position_elapsed_minutes", 0)

    dir_emoji = "📈" if pos_type.lower() in ("long", "buy") else "📉"
    profit_emoji = "💚" if profit_pips > 0 else "❤️"

    lines = [
        f"📬 *Acik Pozisyon*",
        f"",
        f"{dir_emoji} *Yon:* {pos_type.upper()}",
        f"💵 *Giris:* {entry_price:.2f}",
        f"💰 *Guncel:* {current_price:.2f}",
        f"🎯 *TP:* {tp:.2f}",
        f"🛑 *SL:* {sl:.2f}",
        f"{profit_emoji} *Kar/Zarar:* {profit_pips:+.1f} pip",
        f"⏱ *Sure:* {elapsed:.0f} dk",
    ]
    return "\n".join(lines)


def _respond_greeting(state: dict) -> str:
    """Respond to greetings."""
    price = state.get("current_price", 0)
    direction = state.get("ai_direction", "belirsiz")
    confidence = state.get("ai_confidence", 0)

    return (
        f"👋 Merhaba! Ben AI Trading Bot.\n\n"
        f"💰 GOLD su an: {price:.2f}\n"
        f"🤖 AI Yonu: {direction.upper()} (%{confidence:.0f} guven)\n\n"
        f"Bana su sorulari sorabilirsiniz:\n"
        f"  - Yon ne? / Long mu Short mu?\n"
        f"  - Piyasa nasil?\n"
        f"  - Performans nasil?\n"
        f"  - Sinyaller ne?\n"
        f"  - Risk durumu?\n"
        f"  - Destek/direnc seviyeleri?\n"
        f"  - Volatilite nasil?\n"
        f"  - Acik pozisyon var mi?"
    )


def _respond_general(question: str, state: dict) -> str:
    """General response for unclassified questions."""
    price = state.get("current_price", 0)
    direction = state.get("ai_direction", state.get("trade_direction", "belirsiz"))
    confidence = state.get("ai_confidence", 0)
    phase = state.get("market_phase", "belirsiz")
    trade_quality = state.get("trade_quality", 0)
    rsi = state.get("rsi_value", 50)
    vol_regime = state.get("volatility_regime", "medium")

    return (
        f"🤖 *AI Trading Bot Ozeti*\n\n"
        f"💰 Fiyat: {price:.2f}\n"
        f"📊 Yon: {direction.upper()} (%{confidence:.0f} guven)\n"
        f"🔄 Faz: {phase.upper()}\n"
        f"📈 RSI: {rsi:.1f}\n"
        f"🌊 Volatilite: {vol_regime.upper()}\n"
        f"⭐ Kalite: {trade_quality:.0f}/100\n\n"
        f"Daha detayli bilgi icin sorunuzu belirtin:\n"
        f"yon, piyasa, performans, sinyal, risk, destek/direnc"
    )


def _trend_emoji(trend: str) -> str:
    if trend in ("up", "bullish"):
        return "🟢"
    elif trend in ("down", "bearish"):
        return "🔴"
    return "⚪"


# ============================================================================
# Periodic market report (5-minute interval)
# ============================================================================

_last_report_time: float = 0.0
_REPORT_INTERVAL_SECONDS = 300  # 5 minutes


def _generate_periodic_report(state: dict) -> str:
    """Generate a comprehensive Turkish market report with AI reasoning.

    This report is sent every 5 minutes automatically and can also
    be triggered manually via /rapor command. Includes:
    - Full market analysis in Turkish
    - AI reasoning and lessons from past trades
    - Support/resistance levels
    - Trade recommendations with confidence breakdown
    - Historical pattern insights
    """
    price = state.get("current_price", 0)
    direction = state.get("ai_direction", "belirsiz")
    confidence = state.get("ai_confidence", 0)
    phase = state.get("market_phase", "belirsiz")
    vol_regime = state.get("volatility_regime", "medium")
    trade_quality = state.get("trade_quality", 0)
    rsi = state.get("rsi_value", 50)
    momentum = state.get("momentum_score", 0)
    spread = state.get("spread_pips", 0)
    trend_strength = state.get("trend_strength", 0)
    micro_trend = state.get("micro_trend", "flat")
    short_trend = state.get("short_trend", "flat")
    medium_trend = state.get("medium_trend", "flat")
    buy_score = state.get("buy_score", 50)
    sell_score = state.get("sell_score", 50)

    # S/R levels
    support = state.get("nearest_support", 0)
    resistance = state.get("nearest_resistance", 0)
    support_str = state.get("support_strength", 0)
    resistance_str = state.get("resistance_strength", 0)
    price_pos = state.get("price_position", 0.5)

    # Volatility details
    current_atr = state.get("current_atr", 0)
    atr_mean = state.get("atr_mean", 0)
    squeeze = state.get("squeeze_detected", False)
    vol_trend = state.get("volatility_trend", "stable")

    # Performance
    total_trades = state.get("total_trades", 0)
    total_tp = state.get("total_tp", 0)
    total_sl = state.get("total_sl", 0)
    total_profit = state.get("total_profit_pips", 0)
    recent_wr = state.get("recent_win_rate", 0)
    today_profit = state.get("today_profit_pips", 0)
    drawdown = state.get("drawdown_level", 0)
    autonomous_mode = state.get("autonomous_mode", "normal")
    current_streak = state.get("current_streak", 0)
    streak_type = state.get("streak_type", "none")

    # Position
    has_position = state.get("has_open_position", False)
    pos_type = state.get("position_type", "")
    pos_profit = state.get("position_profit_pips", 0)
    pos_entry = state.get("position_entry_price", 0)
    pos_tp = state.get("position_tp", 0)
    pos_sl = state.get("position_sl", 0)
    pos_elapsed = state.get("position_elapsed_minutes", 0)

    # Active signals
    active_signals = state.get("active_signals", [])
    risk_level = state.get("risk_level", "normal")
    lot_multiplier = state.get("lot_multiplier", 1.0)

    wr = (total_tp / total_trades * 100) if total_trades > 0 else 0

    dir_emoji = "📈" if direction == "long" else "📉" if direction == "short" else "⏸"
    dir_text = "YUKARI (LONG)" if direction == "long" else "ASAGI (SHORT)" if direction == "short" else "BELIRSIZ"
    vol_text = {"low": "Dusuk", "medium": "Normal", "high": "Yuksek", "extreme": "Asiri"}.get(vol_regime, vol_regime)
    vol_trend_text = {"expanding": "Artiyor", "contracting": "Azaliyor", "stable": "Stabil"}.get(vol_trend, vol_trend)
    phase_text = {
        "markup": "YUKSELIS", "markdown": "DUSUS",
        "accumulation": "BIRIKIM", "distribution": "DAGITIM",
    }.get(phase, phase.upper())
    risk_text = {"aggressive": "AGRESIF", "normal": "NORMAL", "cautious": "DIKKATLI", "defensive": "DEFANSIF"}.get(risk_level, risk_level.upper())
    mode_text = {"aggressive": "AGRESIF", "normal": "NORMAL", "cautious": "DIKKATLI", "defensive": "DEFANSIF", "paused": "DURDURULDU"}.get(autonomous_mode, autonomous_mode.upper())

    now = datetime.now(timezone.utc)
    time_str = now.strftime("%H:%M UTC")

    # Determine trading session
    hour = now.hour
    if 7 <= hour < 13:
        session_text = "LONDRA"
    elif 13 <= hour < 22:
        session_text = "NEW YORK"
    elif 0 <= hour < 7:
        session_text = "ASYA"
    else:
        session_text = "KAPALI"

    lines = [
        f"🤖 *AI PIYASA RAPORU* ({time_str})",
        f"{'─' * 28}",
        f"",
        f"💰 *GOLD/XAUUSD:* {price:.2f}",
        f"📉 Spread: {spread:.1f} pip | Seans: {session_text}",
        f"",
        f"{'─' * 28}",
        f"📊 *TREND ANALIZI*",
        f"{'─' * 28}",
        f"  {_trend_emoji(micro_trend)} Mikro (5 mum): {micro_trend.upper()}",
        f"  {_trend_emoji(short_trend)} Kisa (20 mum): {short_trend.upper()}",
        f"  {_trend_emoji(medium_trend)} Orta (50 mum): {medium_trend.upper()}",
        f"  💪 Trend Gucu: {trend_strength:.0f}/100",
        f"",
    ]

    # Trend alignment analysis
    trends = [micro_trend, short_trend, medium_trend]
    up_count = sum(1 for t in trends if t in ("up", "bullish"))
    down_count = sum(1 for t in trends if t in ("down", "bearish"))
    if up_count == 3:
        lines.append(f"  ✅ Tum trendler YUKARI - Guclu boga sinyali")
    elif down_count == 3:
        lines.append(f"  ✅ Tum trendler ASAGI - Guclu ayi sinyali")
    elif up_count >= 2:
        lines.append(f"  ⚠️ Cogunluk YUKARI - Orta boga sinyali")
    elif down_count >= 2:
        lines.append(f"  ⚠️ Cogunluk ASAGI - Orta ayi sinyali")
    else:
        lines.append(f"  ❌ Trendler karisik - Net sinyal yok")

    lines.extend([
        f"",
        f"{'─' * 28}",
        f"📈 *INDIKATORLER*",
        f"{'─' * 28}",
        f"  RSI: {rsi:.1f}",
    ])
    if rsi > 70:
        lines.append(f"  ⚠️ RSI asiri alim bolgesinde - Duzeltme riski")
    elif rsi < 30:
        lines.append(f"  ⚠️ RSI asiri satim bolgesinde - Toparlanma olasi")
    elif rsi > 60:
        lines.append(f"  📈 RSI boga bolgesinde")
    elif rsi < 40:
        lines.append(f"  📉 RSI ayi bolgesinde")
    else:
        lines.append(f"  ➖ RSI notr bolgede")

    lines.extend([
        f"  Momentum: {momentum:.1f}",
        f"  Alis Skoru: {buy_score:.0f}/100 | Satis Skoru: {sell_score:.0f}/100",
    ])
    if active_signals:
        lines.append(f"  Aktif Sinyaller: {', '.join(active_signals)}")

    lines.extend([
        f"",
        f"{'─' * 28}",
        f"🌊 *VOLATILITE*",
        f"{'─' * 28}",
        f"  Rejim: {vol_text} | Trend: {vol_trend_text}",
    ])
    if current_atr > 0:
        lines.append(f"  ATR: {current_atr:.2f} (Ort: {atr_mean:.2f})")
        if atr_mean > 0:
            atr_ratio = current_atr / atr_mean
            if atr_ratio > 1.3:
                lines.append(f"  ⚠️ Volatilite ortalamanin %{(atr_ratio-1)*100:.0f} ustunde")
            elif atr_ratio < 0.7:
                lines.append(f"  📊 Volatilite ortalamanin %{(1-atr_ratio)*100:.0f} altinda")
    if squeeze:
        lines.append(f"  🚨 BOLLINGER SQUEEZE! Buyuk hareket bekleniyor")

    lines.extend([
        f"  Piyasa Fazi: {phase_text}",
        f"",
        f"{'─' * 28}",
        f"📐 *DESTEK & DIRENC*",
        f"{'─' * 28}",
    ])
    if support > 0:
        lines.append(f"  🟢 Destek: {support:.2f} (Guc: {support_str:.0f})")
    if resistance > 0:
        lines.append(f"  🔴 Direnc: {resistance:.2f} (Guc: {resistance_str:.0f})")
    if support > 0 and resistance > 0:
        range_size = resistance - support
        lines.append(f"  📏 Aralik: {range_size:.2f}")
        if price_pos < 0.3:
            lines.append(f"  ✅ Fiyat destege yakin - Alis bolgesinde")
        elif price_pos > 0.7:
            lines.append(f"  ⚠️ Fiyat dirence yakin - Satis bolgesinde")
        else:
            lines.append(f"  ➖ Fiyat orta bolgede (%{price_pos*100:.0f})")

    lines.extend([
        f"",
        f"{'─' * 28}",
        f"{dir_emoji} *AI KARAR*",
        f"{'─' * 28}",
        f"  Yon: {dir_text}",
        f"  Guven: %{confidence:.0f}",
        f"  Kalite: {trade_quality:.0f}/100",
        f"  Risk: {risk_text} | Lot: x{lot_multiplier:.2f}",
        f"  Otonom Mod: {mode_text}",
    ])

    # AI reasoning summary
    if confidence >= 70:
        lines.append(f"  ✅ GUCLU SINYAL - Yuksek guvenle {dir_text}")
    elif confidence >= 50:
        lines.append(f"  ⚠️ ORTA SINYAL - Dikkatli islem onerilir")
    elif confidence >= 30:
        lines.append(f"  ❌ ZAYIF SINYAL - Bekleme modu onerilir")
    else:
        lines.append(f"  🚫 COK ZAYIF - Islem yapilmamali")

    # Position info
    lines.extend([
        f"",
        f"{'─' * 28}",
    ])
    if has_position:
        pos_emoji = "💚" if pos_profit > 0 else "❤️"
        pos_dir = "LONG" if pos_type.lower() in ("long", "buy") else "SHORT"
        lines.extend([
            f"📬 *ACIK POZISYON*",
            f"{'─' * 28}",
            f"  {pos_dir} | Giris: {pos_entry:.2f}",
            f"  TP: {pos_tp:.2f} | SL: {pos_sl:.2f}",
            f"  {pos_emoji} Kar/Zarar: {pos_profit:+.1f} pip",
            f"  Sure: {pos_elapsed:.0f} dk",
        ])
        if pos_tp > 0 and pos_entry > 0:
            tp_dist = abs(pos_tp - pos_entry)
            if tp_dist > 0:
                if pos_type.lower() in ("long", "buy"):
                    prog = (price - pos_entry) / tp_dist
                else:
                    prog = (pos_entry - price) / tp_dist
                prog_pct = max(0, min(100, prog * 100))
                bar_len = 10
                filled = int(prog_pct / 100 * bar_len)
                bar = "█" * filled + "░" * (bar_len - filled)
                lines.append(f"  TP Ilerleme: [{bar}] %{prog_pct:.0f}")
    else:
        lines.append(f"📭 *Pozisyon:* Yok")

    # Performance summary
    streak_emoji = "🔥" if streak_type == "tp" else "❄️" if streak_type == "sl" else "➖"
    lines.extend([
        f"",
        f"{'─' * 28}",
        f"📊 *PERFORMANS*",
        f"{'─' * 28}",
        f"  Toplam: {total_trades} islem | WR: %{wr:.1f}",
        f"  TP: {total_tp} | SL: {total_sl}",
        f"  Son 20 WR: %{recent_wr:.1f}",
        f"  {streak_emoji} Seri: {current_streak} ({streak_type.upper() if streak_type != 'none' else '-'})",
        f"  Bugun: {today_profit:+.1f} pip",
        f"  Toplam: {total_profit:+.1f} pip",
    ])
    if drawdown > 0:
        lines.append(f"  📉 Drawdown: %{drawdown:.1f}")

    # AI learning insights
    lines.extend([
        f"",
        f"{'─' * 28}",
        f"🧠 *AI OGRENME DURUMU*",
        f"{'─' * 28}",
    ])
    if total_trades >= 5:
        if wr >= 60:
            lines.append(f"  ✅ AI iyi performans gosteriyor (%{wr:.0f} WR)")
            lines.append(f"  Strateji calisma modunda - parametreler optimize")
        elif wr >= 45:
            lines.append(f"  ⚠️ AI orta performans (%{wr:.0f} WR)")
            lines.append(f"  Parametreler ayarlaniyor - ogrenme devam ediyor")
        else:
            lines.append(f"  ❌ AI dusuk performans (%{wr:.0f} WR)")
            lines.append(f"  Agresif ogrenme modu - stratejiler guncelleniyor")
    else:
        lines.append(f"  📚 Veri toplama asamasinda ({total_trades} islem)")
        lines.append(f"  En az 5 islem sonrasi AI tamamen aktif olacak")

    # Trading recommendation
    lines.extend([
        f"",
        f"{'─' * 28}",
        f"💡 *ONERI*",
        f"{'─' * 28}",
    ])
    if has_position:
        if pos_profit > 0:
            lines.append(f"  Pozisyon karda - Trailing stop korumasi aktif")
        else:
            lines.append(f"  Pozisyon zararda - AI pozisyon yonetimi aktif")
    elif trade_quality >= 60 and confidence >= 60:
        lines.append(f"  ✅ Islem icin uygun kosullar mevcut")
        lines.append(f"  {dir_text} yonunde islem aranıyor")
    elif trade_quality >= 40 and confidence >= 40:
        lines.append(f"  ⚠️ Kosullar kabul edilebilir - Dikkatli islem")
    elif squeeze:
        lines.append(f"  🚨 Squeeze modu - Kirilma yonunu bekleyin")
    else:
        lines.append(f"  ❌ Bekleme modu - Kosullar yetersiz")
        if vol_regime == "extreme":
            lines.append(f"  Neden: Asiri volatilite")
        elif spread > 4:
            lines.append(f"  Neden: Yuksek spread ({spread:.1f})")
        elif confidence < 30:
            lines.append(f"  Neden: Dusuk AI guven (%{confidence:.0f})")

    return "\n".join(lines)


def start_periodic_report(token: str, chat_id: str, ssl_context: ssl.SSLContext | None = None) -> None:
    """Start the periodic market report sender in a background thread.

    Sends a market report every 5 minutes to keep the user informed.
    """
    def _report_loop() -> None:
        global _last_report_time
        ctx = _get_ssl_context(ssl_context)
        while not _should_stop.is_set():
            try:
                now = time.time()
                if now - _last_report_time >= _REPORT_INTERVAL_SECONDS:
                    state = get_market_state()
                    if state.get("current_price", 0) > 0:
                        report = _generate_periodic_report(state)
                        _send_response(token, chat_id, report, None, ctx)
                        _last_report_time = now
                        logger.debug("Periodic market report sent")
            except Exception as exc:
                logger.warning("Periodic report error: %s", exc)
            _should_stop.wait(30)  # Check every 30 seconds

    thread = threading.Thread(
        target=_report_loop,
        daemon=True,
        name="telegram-periodic-report",
    )
    thread.start()
    logger.info("Periodic market report thread started (every %d seconds)", _REPORT_INTERVAL_SECONDS)
