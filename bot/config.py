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



def _to_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}



def load_config() -> BotConfig:
    load_dotenv()

    return BotConfig(
        mt5_terminal_path=os.getenv("MT5_TERMINAL_PATH", ""),
        mt5_login=int(os.getenv("MT5_LOGIN", "0")),
        mt5_password=os.getenv("MT5_PASSWORD", ""),
        mt5_server=os.getenv("MT5_SERVER", ""),
        symbol=os.getenv("BOT_SYMBOL", "EURUSD"),
        timeframe=os.getenv("BOT_TIMEFRAME", "M1"),
        magic_number=int(os.getenv("BOT_MAGIC_NUMBER", "20260414")),
        loop_seconds=int(os.getenv("BOT_LOOP_SECONDS", "5")),
        dry_run=_to_bool(os.getenv("BOT_DRY_RUN", "true")),
        max_spread_points=int(os.getenv("RISK_MAX_SPREAD_POINTS", "30")),
        max_open_trades=int(os.getenv("RISK_MAX_OPEN_TRADES", "1")),
        max_daily_loss=float(os.getenv("RISK_MAX_DAILY_LOSS", "0")),
    )
