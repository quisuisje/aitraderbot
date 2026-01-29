from __future__ import annotations


def update_sl_to_breakeven(order_id: int, entry_price: float, sl_buffer: float = 0.5):
    """
    Fiyat kâr yönünde ilerlediğinde SL seviyesini giriş fiyatına yakın bir noktaya çeker.
    """
    new_sl = entry_price + sl_buffer if is_buy_order(order_id) else entry_price - sl_buffer
    modify_sl(order_id, new_sl)


def update_trailing_tp(order_id: int, current_price: float, trail_gap: float = 1.0):
    """
    TP seviyesini fiyatla birlikte yukarı taşıyarak daha fazla kâr hedefler.
    """
    new_tp = current_price + trail_gap if is_buy_order(order_id) else current_price - trail_gap
    modify_tp(order_id, new_tp)
