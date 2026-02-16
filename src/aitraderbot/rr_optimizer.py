from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

# Track warnings that have already been emitted to avoid log spam
_warned_max_tp_clamp: set[str] = set()
_warned_rr_too_low: set[str] = set()


def _pip_value_for_symbol(symbol: str | None) -> float:
    """Return the pip value for a given symbol.

    GOLD/XAUUSD uses 0.01 (1 pip = $0.01 price movement).
    JPY pairs use 0.01, standard forex uses 0.0001.
    """
    if not symbol:
        return 0.01
    upper = symbol.upper()
    if upper in {"GOLD", "XAUUSD"}:
        return 0.01
    if "JPY" in upper:
        return 0.01
    return 0.0001


def get_dynamic_tp_sl(price: float, trend_strength: float, atr: float, config: Any, symbol: str | None = None, timestamp: Any | None = None) -> tuple[float, float]:
    risk = getattr(config, "risk", config)
    rr_ratio = float(getattr(risk, "rr_ratio", 2.0))
    min_tp_pips = float(getattr(risk, "min_tp_pips", 0.0))
    max_tp_pips = float(getattr(risk, "max_tp_pips", 0.0))
    pip_value = _pip_value_for_symbol(symbol)
    min_tp_distance = min_tp_pips * pip_value if min_tp_pips > 0 else 0.0
    max_tp_distance = max_tp_pips * pip_value if max_tp_pips > 0 else 0.0

    atr_value = max(float(atr), 0.0)
    if atr_value <= 0:
        atr_value = min_tp_distance or max_tp_distance

    # Ensure min/max TP clamps are not tighter than the ATR.
    # If ATR-based TP would be clamped to < 50% of ATR, the clamp is
    # clearly misconfigured for this instrument and we ignore it.
    atr_based_tp_floor = atr_value * 0.5
    _sym_key = symbol or "default"
    if max_tp_distance > 0 and max_tp_distance < atr_based_tp_floor:
        if _sym_key not in _warned_max_tp_clamp:
            logger.warning(
                "max_tp_pips clamp (%.2f distance) is < 50%% of ATR (%.2f). "
                "Ignoring max_tp_pips clamp to prevent unreachable TP.",
                max_tp_distance,
                atr_value,
            )
            _warned_max_tp_clamp.add(_sym_key)
        max_tp_distance = 0.0  # disable the clamp
    if min_tp_distance > 0 and min_tp_distance > atr_value * 2.0:
        logger.warning(
            "min_tp_pips clamp (%.2f) is > 2x ATR (%.2f). Capping to ATR.",
            min_tp_distance,
            atr_value,
        )
        min_tp_distance = atr_value

    low_atr_threshold = min_tp_distance or (price * 0.0005)

    # Detect trading session for session-specific TP optimization
    import datetime as _dt
    if timestamp is not None:
        if hasattr(timestamp, 'hour'):
            _ts = timestamp
            if _ts.tzinfo is None:
                _ts = _ts.replace(tzinfo=_dt.timezone.utc)
            _now = _ts
        else:
            _now = _dt.datetime.now(_dt.timezone.utc)
    else:
        _now = _dt.datetime.now(_dt.timezone.utc)
    _hour = _now.hour
    _is_london = 7 <= _hour < 13
    _is_ny = 13 <= _hour < 22
    _is_overlap = 13 <= _hour < 16  # London/NY overlap = highest volatility

    # Session-specific ATR multipliers for GOLD
    # London/NY overlap: highest vol = larger TP achievable
    # Asian session: low vol = tighter TP needed
    session_mult = 1.0
    if _is_overlap:
        session_mult = 1.15  # Overlap has most movement
    elif _is_london or _is_ny:
        session_mult = 1.05  # Active sessions
    else:
        session_mult = 0.85  # Asian/off hours = tighter TP

    # ATR-based TP: OPTIMIZED for maximum TP hit rate
    # Philosophy: TP should be RELIABLY reachable, trailing stop captures extended moves
    # Key insight: 1.2-1.5x ATR balances reachability and reward for GOLD M5
    if atr_value <= low_atr_threshold:
        tp_distance = atr_value * 1.0 * session_mult
    elif trend_strength > 80:
        tp_distance = atr_value * 1.5 * session_mult  # Very strong trend = wider TP
    elif trend_strength > 60:
        tp_distance = atr_value * 1.3 * session_mult  # Good trend = achievable TP
    elif trend_strength > 40:
        tp_distance = atr_value * 1.2 * session_mult  # Moderate = solid TP
    elif trend_strength < 30:
        tp_distance = atr_value * 1.0 * session_mult  # Weak trend = conservative TP
    else:
        tp_distance = atr_value * 1.1 * session_mult  # Normal = balanced TP

    # Apply clamps only if they are reasonable
    if min_tp_distance > 0:
        tp_distance = max(tp_distance, min_tp_distance)
    if max_tp_distance > 0:
        tp_distance = min(tp_distance, max_tp_distance)

    # SL is always derived from TP and RR ratio to guarantee minimum RR
    sl_distance = tp_distance / max(rr_ratio, 0.5)

    # Ensure SL is at least reasonable relative to ATR.
    # GOLD has large intrabar wicks that routinely sweep 1x ATR on M5.
    # 1.0x ATR was still too tight - SL gets clipped by normal wick noise.
    # Raised to 1.5x ATR to survive GOLD's volatile M5 candles.
    min_sl = atr_value * 1.5
    if sl_distance < min_sl:
        sl_distance = min_sl

    if sl_distance <= 0:
        sl_distance = tp_distance / max(rr_ratio, 0.5)

    # Final RR sanity check - enforce minimum 1.2 RR for profitable trading.
    # Lowered from 1.5 to 1.2: forcing TP too far makes it unreachable,
    # especially when SL is already at the ATR floor. A 1.2 RR with higher
    # win rate is more profitable than 1.5 RR with low win rate.
    if tp_distance > 0 and sl_distance > 0:
        actual_rr = tp_distance / sl_distance
        if actual_rr < 1.2:
            if _sym_key not in _warned_rr_too_low:
                logger.warning(
                    "RR ratio too low (%.2f). Increasing TP to enforce minimum RR=1.2",
                    actual_rr,
                )
                _warned_rr_too_low.add(_sym_key)
            tp_distance = sl_distance * 1.2

    # Enforce minimum distances for GOLD to avoid spread-eating trades
    # Raised from 200 to 400 pips ($4.00 for GOLD): 2-point TP is eaten by
    # spread + slippage. 4-point minimum gives price room to reach TP.
    min_distance = pip_value * 400  # At least 400 pips ($4.00 for GOLD)
    if tp_distance < min_distance:
        logger.warning(
            "TP distance too small (%.4f < %.4f). Adjusting to minimum.",
            tp_distance, min_distance,
        )
        tp_distance = min_distance
        # Re-derive SL but respect the ATR-based floor
        sl_distance = max(tp_distance / max(rr_ratio, 1.2), min_sl)

    direction = getattr(config, "trade_direction", "long")
    is_long = direction == "long"
    tp_price = price + tp_distance if is_long else price - tp_distance
    sl_price = price - sl_distance if is_long else price + sl_distance
    return tp_price, sl_price
