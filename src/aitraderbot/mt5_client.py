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


def get_positions_for_symbol(symbol: str) -> list[dict]:
    """Return open positions for a specific symbol with full details."""
    positions = mt5.positions_get(symbol=symbol)
    if positions is None:
        return []
    result = []
    for pos in positions:
        result.append({
            "ticket": pos.ticket,
            "symbol": pos.symbol,
            "type": "long" if pos.type == mt5.ORDER_TYPE_BUY else "short",
            "volume": pos.volume,
            "open_price": pos.price_open,
            "current_price": pos.price_current,
            "sl": pos.sl,
            "tp": pos.tp,
            "profit": pos.profit,
            "swap": pos.swap,
            "comment": pos.comment,
            "time": pos.time,
        })
    return result


def get_closed_deals_since(since_timestamp: int, symbol: str | None = None) -> list[dict]:
    """Return deals (closed trades) since a given timestamp.

    This checks the deal history to find trades closed by TP, SL, or manually.
    """
    from datetime import datetime, timezone, timedelta
    # Fetch deals from the given timestamp to now
    now = datetime.now(timezone.utc)
    since_dt = datetime.fromtimestamp(since_timestamp, tz=timezone.utc)
    # Add some buffer
    since_dt = since_dt - timedelta(minutes=5)

    deals = mt5.history_deals_get(since_dt, now)
    if deals is None:
        return []

    result = []
    for deal in deals:
        # Only interested in deals that close positions (DEAL_ENTRY_OUT)
        if deal.entry != mt5.DEAL_ENTRY_OUT:
            continue
        if symbol and deal.symbol != symbol:
            continue
        deal_type = "long" if deal.type == mt5.DEAL_TYPE_SELL else "short"  # Closing a buy = sell deal
        result.append({
            "ticket": deal.ticket,
            "order": deal.order,
            "position_id": deal.position_id,
            "symbol": deal.symbol,
            "type": deal_type,
            "volume": deal.volume,
            "price": deal.price,
            "profit": deal.profit,
            "swap": deal.swap,
            "commission": deal.commission,
            "comment": deal.comment,
            "time": deal.time,
            "reason": deal.reason,
        })
    return result


def close_position(symbol: str, ticket: int | None = None, comment: str = "ai-traderbot-close") -> bool:
    """Close an open position by symbol (or specific ticket).

    Finds the open position for the given symbol, then sends a market order
    in the opposite direction to close it.  Returns True on success.
    """
    positions = mt5.positions_get(symbol=symbol)
    if positions is None or len(positions) == 0:
        logger.warning("close_position: no open positions for %s", symbol)
        return False

    closed_any = False
    for pos in positions:
        if ticket is not None and pos.ticket != ticket:
            continue
        # Determine close direction: closing a BUY = SELL, closing a SELL = BUY
        close_type = mt5.ORDER_TYPE_SELL if pos.type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_BUY
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            logger.error("close_position: cannot get tick for %s", symbol)
            continue
        close_price = tick.bid if pos.type == mt5.ORDER_TYPE_BUY else tick.ask

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": pos.volume,
            "type": close_type,
            "position": pos.ticket,
            "price": close_price,
            "deviation": 20,
            "comment": comment,
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
        logger.info("Closing position ticket=%s for %s: %s", pos.ticket, symbol, request)
        result = mt5.order_send(request)
        if result is None:
            logger.error("close_position order_send returned None: %s", mt5.last_error())
            continue
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            logger.error(
                "close_position failed: retcode=%s, comment=%s",
                result.retcode, result.comment,
            )
        else:
            logger.info(
                "Position closed: ticket=%s, volume=%.2f, price=%.5f, profit=%.2f",
                pos.ticket, pos.volume, close_price, pos.profit,
            )
            closed_any = True
    return closed_any


def modify_position_sl(symbol: str, ticket: int, new_sl: float, tp: float) -> bool:
    """Modify the SL of an open position in MT5."""
    request = {
        "action": mt5.TRADE_ACTION_SLTP,
        "symbol": symbol,
        "position": ticket,
        "sl": new_sl,
        "tp": tp,
    }
    logger.info("Modifying SL for ticket=%s: new_sl=%.5f", ticket, new_sl)
    result = mt5.order_send(request)
    if result is None:
        logger.error("modify_position_sl returned None: %s", mt5.last_error())
        return False
    if result.retcode != mt5.TRADE_RETCODE_DONE:
        logger.error(
            "modify_position_sl failed: retcode=%s, comment=%s",
            result.retcode, result.comment,
        )
        return False
    logger.info("SL modified successfully for ticket=%s", ticket)
    return True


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
