from __future__ import annotations

import logging
import math
import time
from typing import Literal

import MetaTrader5 as mt5

from bot.config import BotConfig

logger = logging.getLogger(__name__)

OrderSide = Literal["buy", "sell"]


class ExecutionService:
    """Order send template with ATR-based dynamic lot sizing and position management."""

    LOT_MIN = 0.02
    LOT_MAX = 0.07

    _TIMEFRAME_MAP = {
        "M1": mt5.TIMEFRAME_M1,
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "M30": mt5.TIMEFRAME_M30,
        "H1": mt5.TIMEFRAME_H1,
        "H4": mt5.TIMEFRAME_H4,
        "D1": mt5.TIMEFRAME_D1,
    }

    def __init__(self, config: BotConfig) -> None:
        self.config = config

    def _mt5_timeframe(self, timeframe: str) -> int:
        tf = timeframe.strip().upper()
        if tf not in self._TIMEFRAME_MAP:
            raise ValueError(f"Unsupported timeframe for lot sizing: {timeframe}")
        return self._TIMEFRAME_MAP[tf]

    @staticmethod
    def _timeframe_minutes(timeframe: str) -> int:
        mapping = {
            "M1": 1,
            "M5": 5,
            "M15": 15,
            "M30": 30,
            "H1": 60,
            "H4": 240,
            "D1": 1440,
        }
        return mapping.get(timeframe.strip().upper(), 15)

    def _compute_atr(self, symbol: str) -> float | None:
        timeframe = self._mt5_timeframe(self.config.lot_atr_timeframe)
        count = self.config.lot_atr_period + 1
        rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, count)
        if rates is None or len(rates) < count:
            return None

        bars = list(rates)[::-1]  # oldest -> newest
        true_ranges: list[float] = []
        for idx in range(1, len(bars)):
            high = float(bars[idx]["high"])
            low = float(bars[idx]["low"])
            prev_close = float(bars[idx - 1]["close"])
            tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
            true_ranges.append(tr)

        if len(true_ranges) < self.config.lot_atr_period:
            return None

        return sum(true_ranges[-self.config.lot_atr_period :]) / self.config.lot_atr_period

    @staticmethod
    def _round_to_step(value: float, step: float) -> float:
        if step <= 0:
            return value
        steps = math.floor(value / step)
        return round(steps * step, 2)

    def suggest_lot(self, symbol: str) -> float:
        """Return ATR-based dynamic lot size, constrained to 0.02 - 0.07."""
        atr = self._compute_atr(symbol)
        account = mt5.account_info()
        symbol_info = mt5.symbol_info(symbol)

        if atr is None or atr <= 0 or account is None or symbol_info is None:
            return self.LOT_MIN

        tick_size = float(symbol_info.trade_tick_size or 0)
        tick_value = float(symbol_info.trade_tick_value or 0)
        if tick_size <= 0 or tick_value <= 0:
            return self.LOT_MIN

        risk_amount = float(account.balance) * self.config.lot_risk_fraction
        if risk_amount <= 0:
            return self.LOT_MIN

        atr_ticks = atr / tick_size
        one_lot_risk = atr_ticks * tick_value
        if one_lot_risk <= 0:
            return self.LOT_MIN

        raw_lot = risk_amount / one_lot_risk

        symbol_min = float(getattr(symbol_info, "volume_min", self.LOT_MIN) or self.LOT_MIN)
        symbol_max = float(getattr(symbol_info, "volume_max", self.LOT_MAX) or self.LOT_MAX)
        symbol_step = float(getattr(symbol_info, "volume_step", 0.01) or 0.01)

        clamped = min(max(raw_lot, max(self.LOT_MIN, symbol_min)), min(self.LOT_MAX, symbol_max))
        rounded = self._round_to_step(clamped, symbol_step)
        final_lot = min(max(rounded, self.LOT_MIN), self.LOT_MAX)
        return round(final_lot, 2)

    def dynamic_sl_tp_for_max_5m(self, symbol: str, side: OrderSide) -> tuple[float, float]:
        """
        Build dynamic SL/TP around current price so trade logic is aligned with a max 5-minute management window.

        Uses ATR as volatility source and scales expected move to 5 minutes relative to LOT_ATR_TIMEFRAME.
        """
        tick = mt5.symbol_info_tick(symbol)
        symbol_info = mt5.symbol_info(symbol)
        atr = self._compute_atr(symbol)
        if tick is None or symbol_info is None or atr is None or atr <= 0:
            return 0.0, 0.0

        price = float(tick.ask if side == "buy" else tick.bid)
        digits = int(getattr(symbol_info, "digits", 5) or 5)
        point = float(getattr(symbol_info, "point", 0.00001) or 0.00001)
        stop_level_points = float(getattr(symbol_info, "trade_stops_level", 0) or 0)
        min_stop_distance = max(stop_level_points * point, point * 5)

        atr_tf_minutes = self._timeframe_minutes(self.config.lot_atr_timeframe)
        scale_5m = min(5.0 / float(max(atr_tf_minutes, 1)), 1.0)
        move_5m = max(atr * scale_5m, min_stop_distance)

        sl_distance = move_5m
        tp_distance = max(move_5m * 1.5, min_stop_distance)

        if side == "buy":
            sl = round(price - sl_distance, digits)
            tp = round(price + tp_distance, digits)
        else:
            sl = round(price + sl_distance, digits)
            tp = round(price - tp_distance, digits)

        return sl, tp

    def _modify_position_sl(self, position, sl: float) -> bool:
        request = {
            "action": mt5.TRADE_ACTION_SLTP,
            "symbol": position.symbol,
            "position": position.ticket,
            "sl": sl,
            "tp": position.tp,
            "magic": self.config.magic_number,
            "comment": "timed-breakeven",
        }
        if self.config.dry_run:
            logger.info("DRY_RUN modify SL payload: %s", request)
            return True

        result = mt5.order_send(request)
        if result is None:
            logger.warning("SL modify failed ticket=%s err=%s", position.ticket, mt5.last_error())
            return False

        retcode = getattr(result, "retcode", None)
        if retcode != mt5.TRADE_RETCODE_DONE:
            logger.warning("SL modify rejected ticket=%s retcode=%s", position.ticket, retcode)
            return False

        return True

    def _close_position(self, position) -> bool:
        tick = mt5.symbol_info_tick(position.symbol)
        if tick is None:
            logger.warning("Tick unavailable for close ticket=%s", position.ticket)
            return False

        is_buy = position.type == mt5.POSITION_TYPE_BUY
        close_type = mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY
        close_price = tick.bid if is_buy else tick.ask

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": position.symbol,
            "position": position.ticket,
            "volume": position.volume,
            "type": close_type,
            "price": close_price,
            "deviation": 20,
            "magic": self.config.magic_number,
            "comment": "timed-tp10-close",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }

        if self.config.dry_run:
            logger.info("DRY_RUN close position payload: %s", request)
            return True

        result = mt5.order_send(request)
        if result is None:
            logger.warning("Close failed ticket=%s err=%s", position.ticket, mt5.last_error())
            return False

        retcode = getattr(result, "retcode", None)
        if retcode != mt5.TRADE_RETCODE_DONE:
            logger.warning("Close rejected ticket=%s retcode=%s", position.ticket, retcode)
            return False

        return True

    def _is_timed_rule_active(self, position) -> bool:
        age_seconds = time.time() - float(position.time)
        max_minutes = min(int(self.config.timed_max_minutes), 5)
        return age_seconds >= float(max_minutes * 60)

    def _tp10_target_price(self, position) -> float | None:
        tp = float(position.tp or 0.0)
        open_price = float(position.price_open)
        if tp <= 0:
            return None

        is_buy = position.type == mt5.POSITION_TYPE_BUY
        if is_buy and tp <= open_price:
            return None
        if not is_buy and tp >= open_price:
            return None

        ratio = self.config.timed_tp_ratio
        if is_buy:
            return open_price + ((tp - open_price) * ratio)
        return open_price - ((open_price - tp) * ratio)

    def manage_open_positions(self, symbol: str) -> set[int]:
        positions = mt5.positions_get(symbol=symbol)
        if positions is None:
            return set()

        closed_by_bot: set[int] = set()

        for pos in positions:
            if getattr(pos, "magic", 0) != self.config.magic_number:
                continue
            if not self._is_timed_rule_active(pos):
                continue

            open_price = float(pos.price_open)
            symbol_info = mt5.symbol_info(pos.symbol)
            point = float(symbol_info.point) if symbol_info is not None else 0.00001
            be_applied = abs(float(pos.sl or 0.0) - open_price) <= (point * 0.5)

            if not be_applied:
                ok = self._modify_position_sl(pos, sl=open_price)
                if ok:
                    logger.info("Break-even set ticket=%s sl=%.5f", pos.ticket, open_price)

            tp10 = self._tp10_target_price(pos)
            if tp10 is None:
                continue

            tick = mt5.symbol_info_tick(pos.symbol)
            if tick is None:
                continue

            is_buy = pos.type == mt5.POSITION_TYPE_BUY
            reached = tick.bid >= tp10 if is_buy else tick.ask <= tp10
            if reached:
                if self._close_position(pos):
                    logger.info("Timed TP10 close executed ticket=%s target=%.5f", pos.ticket, tp10)
                    closed_by_bot.add(int(pos.ticket))

        return closed_by_bot

    def place_market_order(
        self,
        symbol: str,
        side: OrderSide,
        lot: float | None = None,
        sl: float = 0.0,
        tp: float = 0.0,
    ) -> dict:
        mt5.symbol_select(symbol, True)
        tick = mt5.symbol_info_tick(symbol)
        if tick is None:
            raise RuntimeError("tick data unavailable")

        used_lot = lot if lot is not None else self.suggest_lot(symbol)

        order_type = mt5.ORDER_TYPE_BUY if side == "buy" else mt5.ORDER_TYPE_SELL
        price = tick.ask if side == "buy" else tick.bid

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": used_lot,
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
