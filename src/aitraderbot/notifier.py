from __future__ import annotations

import json
import logging
import smtplib
from email.message import EmailMessage
from urllib import request
from urllib.error import URLError

from .config import EmailConfig, TelegramConfig

logger = logging.getLogger(__name__)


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
        with request.urlopen(req, timeout=10) as response:
            response.read()
    except URLError as exc:
        logger.warning("Failed to send Telegram message: %s", exc)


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
    risk_line = f"\nRisk Score: {risk_score:.1f}/10" if risk_score is not None else ""
    return f"📊 Gün Sonu Raporu\n{report_text}{risk_line}"
