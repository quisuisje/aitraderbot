import logging
from dataclasses import dataclass

import MetaTrader5 as mt5
import pandas as pd

from .config import AccountConfig

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TickData:
    bid: float
    ask: float


def initialize(account: AccountConfig) -> None:
    if not mt5.initialize():
        raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}")
    authorized = mt5.login(account.login, password=account.password, server=account.server)
    if not authorized:
        raise RuntimeError(f"MT5 login failed: {mt5.last_error()}")


def shutdown() -> None:
    mt5.shutdown()


def get_rates(symbol: str, timeframe: int, count: int = 200) -> list[dict]:
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, count)
    if rates is None:
        logger.warning("No rates returned for %s", symbol)
        return []
    return pd.DataFrame(rates).to_dict("records")


def get_tick(symbol: str) -> TickData | None:
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        logger.warning("No tick returned for %s", symbol)
        return None
    return TickData(bid=tick.bid, ask=tick.ask)


def ensure_symbol(symbol: str) -> None:
    info = mt5.symbol_info(symbol)
    if info is None:
        raise RuntimeError(f"Symbol {symbol} not found")
    if not info.visible:
        if not mt5.symbol_select(symbol, True):
            raise RuntimeError(f"Failed to select symbol {symbol}")


def get_open_positions_count(symbol: str) -> int:
    positions = mt5.positions_get(symbol=symbol)
    if positions is None:
        logger.warning("No positions data returned for %s", symbol)
        return 0
    return len(positions)


def get_open_positions_total() -> int:
    positions = mt5.positions_get()
    if positions is None:
        logger.warning("No positions data returned")
        return 0
    return len(positions)


def send_order(request: dict) -> mt5.OrderSendResult | None:
    # Gerçek işlem gönderimi kapalı: sadece loglanır.
    logger.info("Trade execution disabled. Request logged only: %s", request)
    return None
