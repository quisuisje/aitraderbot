from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(slots=True)
class BotConfig:
    mt5_terminal_path: str
    mt5_login: int
    mt5_password: str
    mt5_server: str
    symbol: str
    timeframe: str
    magic_number: int
    loop_seconds: int
    dry_run: bool
    max_spread_points: int
    max_open_trades: int
    max_daily_loss: float
    volume_timeframes: list[str]
    ema_period: int
    ema_timeframe: str
    structure_lookback: int
    structure_timeframe: str
    lot_atr_period: int
    lot_atr_timeframe: str
    lot_risk_fraction: float
    timed_max_minutes: int
    timed_tp_ratio: float
    web_host: str
    web_port: int
    web_public_url: str


def _to_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _to_timeframe_list(value: str) -> list[str]:
    return [item.strip().upper() for item in value.split(",") if item.strip()]


def load_config() -> BotConfig:
    load_dotenv()

    return BotConfig(
        mt5_terminal_path=os.getenv("MT5_TERMINAL_PATH", ""),
        mt5_login=int(os.getenv("MT5_LOGIN", "0")),
        mt5_password=os.getenv("MT5_PASSWORD", ""),
        mt5_server=os.getenv("MT5_SERVER", ""),
        symbol=os.getenv("BOT_SYMBOL", "GOLD"),
        timeframe=os.getenv("BOT_TIMEFRAME", "M15"),
        magic_number=int(os.getenv("BOT_MAGIC_NUMBER", "20260414")),
        loop_seconds=int(os.getenv("BOT_LOOP_SECONDS", "5")),
        dry_run=_to_bool(os.getenv("BOT_DRY_RUN", "true")),
        max_spread_points=int(os.getenv("RISK_MAX_SPREAD_POINTS", "30")),
        max_open_trades=int(os.getenv("RISK_MAX_OPEN_TRADES", "1")),
        max_daily_loss=float(os.getenv("RISK_MAX_DAILY_LOSS", "0")),
        volume_timeframes=_to_timeframe_list(os.getenv("IND_VOLUME_TIMEFRAMES", "M1,M5,M15")),
        ema_period=int(os.getenv("IND_EMA_PERIOD", "50")),
        ema_timeframe=os.getenv("IND_EMA_TIMEFRAME", "M15").strip().upper(),
        structure_lookback=int(os.getenv("IND_STRUCTURE_LOOKBACK", "20")),
        structure_timeframe=os.getenv("IND_STRUCTURE_TIMEFRAME", "M5").strip().upper(),
        lot_atr_period=int(os.getenv("LOT_ATR_PERIOD", "14")),
        lot_atr_timeframe=os.getenv("LOT_ATR_TIMEFRAME", "M15").strip().upper(),
        lot_risk_fraction=float(os.getenv("LOT_RISK_FRACTION", "0.003")),
        timed_max_minutes=int(os.getenv("TIMED_MAX_MINUTES", "5")),
        timed_tp_ratio=float(os.getenv("TIMED_TP_RATIO", "0.10")),
        web_host=os.getenv("WEB_HOST", "0.0.0.0"),
        web_port=int(os.getenv("WEB_PORT", "8085")),
        web_public_url=os.getenv("WEB_PUBLIC_URL", "http://91.124.63.205:8085"),
    )
