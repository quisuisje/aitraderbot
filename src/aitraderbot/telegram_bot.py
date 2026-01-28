import json
import logging
from urllib import request
from urllib.error import URLError

from .config import TelegramConfig

logger = logging.getLogger(__name__)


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
        with request.urlopen(req, timeout=10) as response:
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
