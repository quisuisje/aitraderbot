import json
import logging
import ssl
from urllib import request
from urllib.error import URLError

from .config import TelegramConfig

logger = logging.getLogger(__name__)

_ssl_context_cache: ssl.SSLContext | None = None


def _get_ssl_context() -> ssl.SSLContext:
    global _ssl_context_cache
    if _ssl_context_cache is None:
        _ssl_context_cache = _make_ssl_context()
    return _ssl_context_cache


def _make_ssl_context() -> ssl.SSLContext:
    """Create an SSL context with certifi fallback for corporate proxies."""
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
    logger.warning(
        "SSL certificate verification failed. Using unverified context. "
        "This may happen behind corporate proxies with SSL interception."
    )
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def send_trade_notification(
    config: TelegramConfig,
    symbol: str,
    action: str,
    signals: list[str],
    score: float,
    tp: float,
    sl: float,
) -> None:
    if not config.enabled:
        return
    if not config.token or not config.chat_id:
        logger.warning("Telegram config missing token or chat_id")
        return
    message = _build_message(symbol, action, signals, score, tp, sl)
    url = f"https://api.telegram.org/bot{config.token}/sendMessage"
    payload = json.dumps(
        {
            "chat_id": config.chat_id,
            "text": message,
        }
    ).encode("utf-8")
    req = request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        ctx = _get_ssl_context()
        with request.urlopen(req, timeout=10, context=ctx) as response:
            response.read()
    except URLError as exc:
        logger.warning("Failed to send Telegram message: %s", exc)


def _build_message(
    symbol: str,
    action: str,
    signals: list[str],
    score: float,
    tp: float,
    sl: float,
) -> str:
    signals_text = ", ".join(signals) if signals else "N/A"
    return (
        f"🚀 İşlem Açıldı - {symbol} {action}\n"
        f"Sinyaller: {signals_text}\n"
        f"Skor: {score:.2f}\n"
        f"TP: {tp:.2f} SL: {sl:.2f}"
    )
