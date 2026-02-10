from __future__ import annotations

import logging

import MetaTrader5 as mt5

logger = logging.getLogger(__name__)


def _is_buy_order(position) -> bool:
    return position.type == mt5.ORDER_TYPE_BUY


def _modify_position(position, new_sl: float | None = None, new_tp: float | None = None) -> bool:
    sl = new_sl if new_sl is not None else position.sl
    tp = new_tp if new_tp is not None else position.tp
    request = {
        "action": mt5.TRADE_ACTION_SLTP,
        "position": position.ticket,
        "symbol": position.symbol,
        "sl": sl,
        "tp": tp,
    }
    result = mt5.order_send(request)
    if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
        logger.warning("Failed to modify position %s: %s", position.ticket, result)
        return False
    return True


def update_sl_to_breakeven(ticket: int, entry_price: float, sl_buffer: float = 0.5) -> bool:
    """
    Fiyat kar yonunde ilerlediginde SL seviyesini giris fiyatina yakin bir noktaya ceker.
    """
    positions = mt5.positions_get(ticket=ticket)
    if not positions:
        logger.warning("Position %s not found for breakeven update", ticket)
        return False
    position = positions[0]
    is_buy = _is_buy_order(position)
    new_sl = entry_price + sl_buffer if is_buy else entry_price - sl_buffer
    return _modify_position(position, new_sl=new_sl)


def update_trailing_tp(ticket: int, current_price: float, trail_gap: float = 1.0) -> bool:
    """
    TP seviyesini fiyatla birlikte yukari tasiyarak daha fazla kar hedefler.
    """
    positions = mt5.positions_get(ticket=ticket)
    if not positions:
        logger.warning("Position %s not found for trailing TP update", ticket)
        return False
    position = positions[0]
    is_buy = _is_buy_order(position)
    new_tp = current_price + trail_gap if is_buy else current_price - trail_gap
    return _modify_position(position, new_tp=new_tp)


def smart_trailing_tp(
    ticket: int,
    current_price: float,
    entry_price: float,
    original_tp: float,
    atr: float,
) -> bool:
    """Akilli trailing TP: Fiyat TP'ye yaklastikca TP'yi genisletir.

    Eger fiyat orijinal TP mesafesinin %70'ini asmissa ve momentum devam ediyorsa,
    TP'yi ATR'nin %50'si kadar daha ileri tasir. Bu sayede kazananlar daha cok kazanir.
    """
    positions = mt5.positions_get(ticket=ticket)
    if not positions:
        return False
    position = positions[0]
    is_buy = _is_buy_order(position)

    tp_distance = abs(original_tp - entry_price)
    if tp_distance <= 0:
        return False

    # Mevcut ilerleme
    if is_buy:
        progress = (current_price - entry_price) / tp_distance
    else:
        progress = (entry_price - current_price) / tp_distance

    # Fiyat TP'nin %80'ine ulastiysa, TP'yi genislet
    if progress >= 0.80:
        extension = atr * 0.6  # ATR'nin %60'i kadar uzat
        current_tp = position.tp
        if is_buy:
            new_tp = max(current_tp, current_price + extension)
        else:
            new_tp = min(current_tp, current_price - extension)

        if (is_buy and new_tp > current_tp) or (not is_buy and new_tp < current_tp):
            logger.info(
                "Smart trailing TP: ticket=%s, progress=%.0f%%, TP %.2f -> %.2f",
                ticket, progress * 100, current_tp, new_tp,
            )
            return _modify_position(position, new_tp=new_tp)
    return False
