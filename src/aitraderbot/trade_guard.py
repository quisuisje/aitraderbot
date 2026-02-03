from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TradeGuardResult:
    passed: bool
    reason: str


def evaluate_trade_guard(
    atr: float,
    sl_distance: float,
    tp_distance: float,
    spread_pips: float | None,
    symbol: str | None = None,
) -> TradeGuardResult:
    spread_limit = 10.0 if symbol and symbol.upper() in {"GOLD", "XAUUSD"} else 5.0
    if spread_pips is not None and spread_pips > spread_limit:
        return TradeGuardResult(False, "🛡️ SL Guard Active – Spread too high, skipping trade")
    if atr > 0 and sl_distance < atr * 0.1:
        return TradeGuardResult(False, "🛡️ SL Guard Active – SL too close to ATR, skipping trade")
    if sl_distance <= 0 or tp_distance <= 0:
        return TradeGuardResult(False, "🛡️ SL Guard Active – Invalid TP/SL distances")
    rr_ratio = tp_distance / sl_distance
    if rr_ratio < 1.2:
        return TradeGuardResult(False, f"🛡️ SL Guard Active – RR too low ({rr_ratio:.1f} < 1.2), skipping trade")
    return TradeGuardResult(True, "🛡️ SL Guard Active – Passed")
