from __future__ import annotations

import json
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from functools import lru_cache
from urllib import request
from urllib.error import URLError

from .config import EmailConfig, TelegramConfig, load_config

logger = logging.getLogger(__name__)
_CONFIG_PATH: str | None = None
_TELEGRAM_MESSAGE_LIMIT = 4000


def _make_ssl_context() -> ssl.SSLContext:
    """Create an SSL context that works even behind corporate proxies.

    Tries certifi first, then system defaults, then falls back to
    unverified context if both fail (common behind SSL-intercepting
    proxies/firewalls).
    """
    # Try certifi CA bundle first
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
        return ctx
    except ImportError:
        pass
    except Exception:
        pass

    # Try system default SSL context
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = True
        ctx.verify_mode = ssl.CERT_REQUIRED
        # Quick test to see if system certs work for Telegram
        import urllib.request
        test_req = urllib.request.Request("https://api.telegram.org/", method="HEAD")
        try:
            urllib.request.urlopen(test_req, timeout=5, context=ctx)
        except Exception:
            raise ssl.SSLError("System SSL verification failed")
        return ctx
    except Exception:
        pass

    # Fallback: unverified context (for corporate proxies with self-signed certs)
    logger.warning(
        "SSL certificate verification failed. Using unverified context. "
        "This may happen behind corporate proxies with SSL interception."
    )
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def set_config_path(path: str) -> None:
    global _CONFIG_PATH
    _CONFIG_PATH = path
    _load_bot_config.cache_clear()


def _resolve_config_path() -> str:
    if _CONFIG_PATH:
        return _CONFIG_PATH
    return os.getenv("AITRADERBOT_CONFIG_PATH", "config.yaml")


@lru_cache(maxsize=4)
def _load_bot_config(path: str):
    try:
        return load_config(path)
    except (OSError, ValueError, KeyError) as exc:
        logger.warning("Failed to load config at %s: %s", path, exc)
        return None


def _get_telegram_config() -> TelegramConfig | None:
    config = _load_bot_config(_resolve_config_path())
    if not config:
        return None
    return config.telegram


def _split_message(text: str, limit: int = _TELEGRAM_MESSAGE_LIMIT) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks = []
    start = 0
    while start < len(text):
        chunks.append(text[start : start + limit])
        start += limit
    return chunks


def send_telegram_message(text: str) -> None:
    config = _get_telegram_config()
    if not config:
        return
    for chunk in _split_message(text):
        send_telegram(config, chunk)


_ssl_context_cache: ssl.SSLContext | None = None


def _get_ssl_context() -> ssl.SSLContext:
    global _ssl_context_cache
    if _ssl_context_cache is None:
        _ssl_context_cache = _make_ssl_context()
    return _ssl_context_cache


def send_telegram(config: TelegramConfig, message: str) -> None:
    if not config.enabled:
        return
    if not config.token or not config.chat_id:
        logger.warning("Telegram config missing token or chat_id")
        return
    url = f"https://api.telegram.org/bot{config.token}/sendMessage"
    payload = json.dumps({"chat_id": config.chat_id, "text": message}).encode("utf-8")
    req = request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        ctx = _get_ssl_context()
        with request.urlopen(req, timeout=10, context=ctx) as response:
            response.read()
    except (URLError, OSError) as exc:
        logger.warning("Failed to send Telegram message: %s", exc)
    except Exception as exc:
        logger.warning("Unexpected error sending Telegram message: %s", exc)


def send_email(config: EmailConfig, subject: str, body: str) -> None:
    if not config.enabled:
        return
    if not config.smtp_host or not config.to_address or not config.from_address:
        logger.warning("Email config missing required fields")
        return

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = config.from_address
    message["To"] = config.to_address
    message.set_content(body)

    try:
        with smtplib.SMTP(config.smtp_host, config.smtp_port) as server:
            if config.use_tls:
                server.starttls()
            if config.username and config.password:
                server.login(config.username, config.password)
            server.send_message(message)
    except OSError as exc:
        logger.warning("Failed to send email: %s", exc)


def notify_trade_open(
    symbol: str,
    direction: str,
    price: float,
    tp: float,
    sl: float,
    score: float,
    signals: list[str] | None = None,
    rr_ratio: float | None = None,
    ai_confidence: float | None = None,
) -> None:
    tp_distance = abs(tp - price)
    sl_distance = abs(price - sl)
    actual_rr = tp_distance / sl_distance if sl_distance > 0 else 0.0
    rr_display = rr_ratio if rr_ratio is not None else actual_rr
    signals_text = ", ".join(signals) if signals else "N/A"
    direction_emoji = "📈" if direction.lower() == "long" else "📉"

    lines = [
        f"🚀 Trade Opened: {symbol} {direction_emoji} {direction.upper()}",
        f"Price: {price:.2f}",
        f"TP: {tp:.2f} ({tp_distance:.2f}) | SL: {sl:.2f} ({sl_distance:.2f})",
        f"RR: {rr_display:.2f} | Score: {score:.0f}",
        f"Signals: {signals_text}",
    ]
    if ai_confidence is not None:
        lines.append(f"AI Confidence: {ai_confidence:.0f}")

    message = "\n".join(lines)
    send_telegram_message(message)


def notify_trade_close(symbol: str, result: str, profit_usd: float, duration_min: float = 0.0) -> None:
    normalized = result.upper()
    emoji = "✅" if normalized in {"TP", "PROFIT"} else "⏰" if normalized == "TIMEOUT" else "🤖" if normalized == "AI_CLOSE" else "❌"
    duration_text = f" | {duration_min:.1f} min" if duration_min > 0 else ""
    message = f"{emoji} Trade Closed ({normalized}): {symbol} {profit_usd:+.2f} USD{duration_text}"
    send_telegram_message(message)


def notify_skipped_trade(reason: str, score: float) -> None:
    message = f"⚠️ Trade Skipped – Reason: {reason} ({score:.0f})"
    send_telegram_message(message)


def notify_daily_report(text: str) -> None:
    message = f"📊 Günlük Strateji Raporu\n{text}"
    send_telegram_message(message)


def build_trade_message(
    symbol: str,
    action: str,
    signals: list[str],
    score: float,
    tp: float,
    sl: float,
    risk_score: float | None = None,
) -> str:
    signals_text = ", ".join(signals) if signals else "N/A"
    risk_text = f"\nRisk: {risk_score:.1f}/10" if risk_score is not None else ""
    return (
        f"📲 Trade {action} - {symbol}\n"
        f"Signals: {signals_text}\n"
        f"Score: {score:.2f}\n"
        f"TP: {tp:.2f} SL: {sl:.2f}"
        f"{risk_text}"
    )


def build_daily_report_message(report_text: str, risk_score: float | None = None) -> str:
    import math
    risk_line = ""
    if risk_score is not None and not math.isnan(risk_score):
        risk_line = f"\nRisk Score: {risk_score:.1f}/10"
    return f"📊 Gün Sonu Raporu\n{report_text}{risk_line}"
