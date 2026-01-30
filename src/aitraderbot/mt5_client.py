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


def get_symbol_volume_limits(symbol: str) -> tuple[float, float, float]:
    """Return (volume_min, volume_max, volume_step) for a symbol."""
    info = mt5.symbol_info(symbol)
    if info is None:
        return (0.01, 1.0, 0.01)
    return (info.volume_min, info.volume_max, info.volume_step)


def _clamp_volume(volume: float, vol_min: float, vol_max: float, vol_step: float) -> float:
    """Clamp volume to broker limits and round to nearest step."""
    import math
    if vol_step > 0:
        volume = math.floor(volume / vol_step) * vol_step
        volume = round(volume, 8)
    volume = max(vol_min, min(volume, vol_max))
    return volume


def send_order(request: dict) -> mt5.OrderSendResult | None:
    # Risk doğrulaması: zorunlu alanları kontrol et
    required_keys = {"action", "symbol", "volume", "type", "sl", "tp"}
    missing = required_keys - request.keys()
    if missing:
        logger.error("Order request missing required fields: %s", missing)
        return None

    symbol = request.get("symbol", "")
    vol_min, vol_max, vol_step = get_symbol_volume_limits(symbol)
    volume = request.get("volume", 0)
    if volume <= 0 or volume > vol_max:
        logger.error("Order volume out of safe range: %.4f (must be 0 < vol <= %.2f)", volume, vol_max)
        return None
    clamped = _clamp_volume(volume, vol_min, vol_max, vol_step)
    if clamped != volume:
        logger.info("Volume adjusted from %.4f to %.4f (min=%.4f, step=%.4f)", volume, clamped, vol_min, vol_step)
        request = {**request, "volume": clamped}

    sl = request.get("sl", 0)
    tp = request.get("tp", 0)
    price = request.get("price", 0)
    if sl == 0 or tp == 0:
        logger.error("Order rejected: SL and TP must be set (sl=%.5f, tp=%.5f)", sl, tp)
        return None

    logger.info("Sending LIVE order: %s", request)
    result = mt5.order_send(request)
    if result is None:
        logger.error("order_send returned None, last_error: %s", mt5.last_error())
        return None
    if result.retcode != mt5.TRADE_RETCODE_DONE:
        logger.error(
            "Order failed: retcode=%s, comment=%s, request=%s",
            result.retcode,
            result.comment,
            request,
        )
    else:
        logger.info(
            "Order executed: ticket=%s, volume=%.2f, price=%.5f",
            result.order,
            result.volume,
            result.price,
        )
    return result
