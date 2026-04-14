from __future__ import annotations

import logging
from typing import Literal

import MetaTrader5 as mt5

from bot.config import BotConfig

logger = logging.getLogger(__name__)

OrderSide = Literal["buy", "sell"]


class ExecutionService:
    """Order send template. No strategy decision included."""

    def __init__(self, config: BotConfig) -> None:
        self.config = config

    def place_market_order(self, symbol: str, side: OrderSide, lot: float, sl: float = 0.0, tp: float = 0.0) -> dict:
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            raise RuntimeError("tick data unavailable")

        order_type = mt5.ORDER_TYPE_BUY if side == "buy" else mt5.ORDER_TYPE_SELL
        price = tick.ask if side == "buy" else tick.bid

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": lot,
            "type": order_type,
            "price": price,
            "sl": sl,
            "tp": tp,
            "deviation": 20,
            "magic": self.config.magic_number,
            "comment": "template-order",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }

        if self.config.dry_run:
            logger.info("DRY_RUN order payload: %s", request)
            return {"dry_run": True, "request": request}

        result = mt5.order_send(request)
        if result is None:
            raise RuntimeError(f"order_send returned None: {mt5.last_error()}")

        logger.info("order_send result: %s", result)
        return result._asdict() if hasattr(result, "_asdict") else {"raw": str(result)}
