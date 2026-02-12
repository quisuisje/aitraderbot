from dataclasses import dataclass
from datetime import datetime

import MetaTrader5 as mt5
import pandas as pd

from .candle_match import is_candle_pattern_matching
from .confidence_engine import calculate_confidence_score
from .config import FeaturesConfig
from .indicators import IndicatorSignals, calculate_atr, evaluate_indicators
from .learning import get_dynamic_weights, get_top_signal_combos
from .regime import MarketRegime, detect_market_regime
from .signal_heatmap import adjust_score_with_heatmap
from .time_weight import get_time_weight_adjustment
from types import SimpleNamespace

from .rr_optimizer import get_dynamic_tp_sl
from .tp_time_predictor import is_fast_tp_possible


@dataclass(frozen=True)
class StrategyDecision:
    should_trade: bool
    reason: str
    score: float
    confidence_score: float
    signals: IndicatorSignals
    trade_direction: str
    trade_power_index: float
    market_regime: MarketRegime
    active_signals: tuple[str, ...] = ()


def evaluate_strategy(
    df: pd.DataFrame,
    features: FeaturesConfig,
    timestamp: datetime | None = None,
    score_threshold: float = 0.8,
    atr_mean: float | None = None,
    spread_pips: float | None = None,
    min_confidence_score: int = 10,
    history_df: pd.DataFrame | None = None,
) -> StrategyDecision:
    signals = evaluate_indicators(df)
    weights = get_dynamic_weights()
    regime = detect_market_regime(df)
    active_signals = []

    total_score = 0.0

    # Determine direction first so we can score signals directionally
    trade_direction = _determine_trade_direction(signals, df)
    is_long = trade_direction == "long"
    is_short = trade_direction == "short"

    # Direction-aware signal scoring: only count signals that align with direction
    if features.use_fvg and signals.fvg:
        # FVG is now direction-aware: bullish FVG supports long, bearish FVG supports short
        if signals.fvg_bullish and is_long:
            active_signals.append("FVG")
            total_score += weights["fvg"]
        elif signals.fvg_bearish and is_short:
            active_signals.append("FVG")
            total_score += weights["fvg"]
        elif signals.fvg_bullish and is_short:
            # Bullish FVG but trying to sell = contradictory, penalize
            total_score -= weights["fvg"] * 0.5
        elif signals.fvg_bearish and is_long:
            # Bearish FVG but trying to buy = contradictory, penalize
            total_score -= weights["fvg"] * 0.5
    if features.use_stochastic:
        # Oversold stochastic = buy signal only, overbought = sell signal only
        if signals.stochastic and is_long:
            active_signals.append("Stochastic")
            total_score += weights["stochastic"]
        elif signals.stochastic_overbought and is_short:
            active_signals.append("Stochastic")
            total_score += weights["stochastic"]
        elif signals.stochastic and is_short:
            # Oversold but trying to sell = contradictory, penalize
            total_score -= weights["stochastic"] * 0.5
        elif signals.stochastic_overbought and is_long:
            # Overbought but trying to buy = contradictory, penalize
            total_score -= weights["stochastic"] * 0.5
    if features.use_bollinger:
        # Lower band = buy signal only, upper band = sell signal only
        if signals.bollinger and is_long:
            active_signals.append("Bollinger")
            total_score += weights["bollinger"]
        elif signals.bollinger_upper and is_short:
            active_signals.append("Bollinger")
            total_score += weights["bollinger"]
        elif signals.bollinger and is_short:
            # Below lower band but selling = contradictory, penalize
            total_score -= weights["bollinger"] * 0.5
        elif signals.bollinger_upper and is_long:
            # Above upper band but buying = contradictory, penalize
            total_score -= weights["bollinger"] * 0.5
    if features.use_volume and signals.volume:
        active_signals.append("Volume")
        total_score += weights["volume"]
    if features.use_breakout and signals.breakout:
        active_signals.append("Breakout")
        total_score += weights["breakout"]
    # RSI trend confirmation (replaces EMA trend signal)
    if signals.rsi_value > 55 and is_long:
        active_signals.append("RSI Trend")
        total_score += 0.4
    elif signals.rsi_value < 45 and is_short:
        active_signals.append("RSI Trend")
        total_score += 0.4

    heatmap_adjustment = adjust_score_with_heatmap(total_score, active_signals, timestamp)
    total_score = heatmap_adjustment.adjusted_score
    signal_flags = {
        "fvg": signals.fvg,
        "stochastic": signals.stochastic,
        "bollinger": signals.bollinger,
        "volume": signals.volume,
        "breakout": signals.breakout,
    }
    time_adjustment = get_time_weight_adjustment(signal_flags, history_df, timestamp)
    total_score *= time_adjustment.multiplier
    candle_match = is_candle_pattern_matching(signal_flags, df)
    if candle_match:
        total_score += 0.3

    should_trade = total_score >= score_threshold
    # trade_direction already determined above for directional scoring
    if atr_mean is None:
        atr_series = calculate_atr(df)
        _rolling_val = atr_series.rolling(window=50).mean().iloc[-1] if not atr_series.empty else float("nan")
        if pd.isna(_rolling_val):
            atr_mean = float(atr_series.dropna().mean()) if not atr_series.dropna().empty else 0.0
        else:
            atr_mean = float(_rolling_val)
    confidence = calculate_confidence_score(
        signals=signals,
        atr_value=signals.atr,
        atr_mean=atr_mean,
        spread_pips=spread_pips,
        trade_direction=trade_direction,
        timestamp=timestamp,
        min_confidence_score=min_confidence_score,
    )
    if trade_direction == "none":
        should_trade = False
    reason = ", ".join(active_signals) if active_signals else "No active signals"
    combo_reason = _build_combo_reason(active_signals)
    if combo_reason:
        reason = f"{reason} | {combo_reason}"
    if heatmap_adjustment.reason:
        reason = f"{reason} | {heatmap_adjustment.reason}"
    if time_adjustment.reason:
        reason = f"{reason} | {time_adjustment.reason}"
    if active_signals and not candle_match:
        reason = f"{reason} | Candle mismatch"
    if confidence.score < min_confidence_score:
        reason = f"{reason} | Confidence: {confidence.score:.0f}/100 below {min_confidence_score}"
    else:
        reason = f"{reason} | Confidence: {confidence.score:.0f}/100"
    if should_trade:
        reason = f"{reason} | Score: {total_score:.2f}"
    # Only block on confidence, candle mismatch is informational for micro scalping
    if confidence.score < min_confidence_score:
        should_trade = False
    trade_power_index = _calculate_trade_power_index(df, signals, total_score, weights)
    return StrategyDecision(
        should_trade=should_trade,
        reason=reason,
        score=total_score,
        confidence_score=confidence.score,
        signals=signals,
        trade_direction=trade_direction,
        trade_power_index=trade_power_index,
        market_regime=regime,
        active_signals=tuple(active_signals),
    )


def is_tp_duration_fast(
    df: pd.DataFrame,
    tp_distance: float,
    atr: float,
    config,
) -> bool:
    return is_fast_tp_possible(df, tp_distance, atr, config)


def build_order_request(
    symbol: str,
    price: float,
    config,
    atr: float,
    direction: str,
    trend_strength: float,
    lot_size: float | None = None,
    deviation: int = 20,
) -> dict:
    is_long = direction == "long"
    risk = config.risk if hasattr(config, "risk") else config
    rr_config = SimpleNamespace(risk=risk, trade_direction=direction)
    tp, sl = get_dynamic_tp_sl(price, trend_strength, atr, rr_config, symbol=symbol)
    if tp == price or sl == price:
        sl_distance = risk.stop_loss_points * 0.01
        tp_distance = risk.take_profit_points * 0.01
        sl = price - sl_distance if is_long else price + sl_distance
        tp = price + tp_distance if is_long else price - tp_distance
    order_type = mt5.ORDER_TYPE_BUY if is_long else mt5.ORDER_TYPE_SELL
    # SL toggle: enable_stop_loss false ise genis guvenlik agi SL kullan (broker SL zorunlu tutuyor)
    enable_sl = getattr(risk, "enable_stop_loss", True)
    if not enable_sl:
        # Broker SL zorunlu tutuyorsa 0.0 gonderilemez - genis guvenlik agi SL koy
        # Normal SL mesafesinin 3x'i: trailing stop asil koruma saglar
        sl_distance = abs(price - sl) if sl != price else (atr * 2)
        safety_sl_distance = sl_distance * 3.0
        sl = price - safety_sl_distance if is_long else price + safety_sl_distance
    order = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "volume": lot_size if lot_size is not None else risk.lot_size,
        "type": order_type,
        "price": price,
        "sl": sl,
        "tp": tp,
        "deviation": deviation,
        "comment": "ai-traderbot",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }
    return order


def _determine_trade_direction(signals: IndicatorSignals, df: pd.DataFrame | None = None) -> str:
    """Smart multi-factor direction detection without EMA dependency.

    Uses 7 independent factors with weighted scoring for fast, accurate
    direction finding:
      1. RSI momentum & zones (weight: 3) - primary momentum indicator
      2. Price momentum (weight: 3) - immediate price action
      3. Candle body analysis (weight: 2) - order flow proxy
      4. Higher-high / lower-low structure (weight: 2) - market structure
      5. Stochastic cross direction (weight: 1) - mean-reversion timing
      6. Bollinger band position (weight: 1) - volatility context
      7. Volume-weighted direction (weight: 1) - smart money confirmation
    """
    long_score = 0.0
    short_score = 0.0

    # Factor 1: RSI momentum & zones (weight: 3)
    rsi = signals.rsi_value
    if rsi > 60:
        long_score += 3.0
    elif rsi > 55:
        long_score += 2.0
    elif rsi > 50:
        long_score += 1.0
    elif rsi < 40:
        short_score += 3.0
    elif rsi < 45:
        short_score += 2.0
    elif rsi < 50:
        short_score += 1.0

    # Factor 2: Price momentum (weight: 3)
    pm = signals.price_momentum
    if pm > 0.05:
        long_score += 3.0
    elif pm > 0.02:
        long_score += 2.0
    elif pm > 0.005:
        long_score += 1.0
    elif pm < -0.05:
        short_score += 3.0
    elif pm < -0.02:
        short_score += 2.0
    elif pm < -0.005:
        short_score += 1.0

    if df is not None and len(df) >= 20:
        closes = df["close"].values
        highs = df["high"].values
        lows = df["low"].values
        opens = df["open"].values if "open" in df.columns else closes
        volumes = df["tick_volume"].values if "tick_volume" in df.columns else None

        # Factor 3: Candle body analysis - order flow proxy (weight: 2)
        # Analyze last 5 candle bodies: strong bodies = conviction
        body_sum = 0.0
        for i in range(-5, 0):
            body = closes[i] - opens[i]
            candle_range = highs[i] - lows[i]
            if candle_range > 0:
                body_ratio = abs(body) / candle_range
                if body_ratio > 0.6:  # Strong body = conviction candle
                    body_sum += body
                else:
                    body_sum += body * 0.5  # Weak body = less conviction
        if body_sum > 0:
            long_score += min(2.0, abs(body_sum) / (closes[-1] * 0.001) * 2.0)
        elif body_sum < 0:
            short_score += min(2.0, abs(body_sum) / (closes[-1] * 0.001) * 2.0)

        # Factor 4: Higher-high/lower-low market structure (weight: 2)
        # Check last 3 swing points
        recent_highs = highs[-10:]
        recent_lows = lows[-10:]
        hh_count = 0
        ll_count = 0
        for i in range(2, len(recent_highs)):
            if recent_highs[i] > recent_highs[i - 2]:
                hh_count += 1
            if recent_lows[i] < recent_lows[i - 2]:
                ll_count += 1
        if hh_count >= 3 and hh_count > ll_count:
            long_score += 2.0
        elif hh_count >= 2 and hh_count > ll_count:
            long_score += 1.0
        if ll_count >= 3 and ll_count > hh_count:
            short_score += 2.0
        elif ll_count >= 2 and ll_count > hh_count:
            short_score += 1.0

        # Factor 5: Volume-weighted direction (weight: 1)
        if volumes is not None and len(volumes) >= 10:
            vol_weighted_dir = 0.0
            total_vol = 0.0
            for i in range(-10, 0):
                direction = 1.0 if closes[i] > opens[i] else -1.0
                vol_weighted_dir += direction * volumes[i]
                total_vol += volumes[i]
            if total_vol > 0:
                vwap_dir = vol_weighted_dir / total_vol
                if vwap_dir > 0.3:
                    long_score += 1.0
                elif vwap_dir < -0.3:
                    short_score += 1.0

        # Factor 6: Last 3 candle acceleration (weight: 1)
        # Are candles getting bigger in one direction?
        if len(closes) >= 4:
            c1 = closes[-3] - opens[-3]
            c2 = closes[-2] - opens[-2]
            c3 = closes[-1] - opens[-1]
            if c1 > 0 and c2 > 0 and c3 > 0 and c3 > c2 > c1:
                long_score += 1.0  # Accelerating bullish
            elif c1 < 0 and c2 < 0 and c3 < 0 and c3 < c2 < c1:
                short_score += 1.0  # Accelerating bearish

    # Factor 7: Stochastic zone (weight: 1)
    if signals.stochastic:  # Oversold
        long_score += 1.0
    if signals.stochastic_overbought:
        short_score += 1.0

    # Factor 8: Bollinger band position (weight: 1)
    if signals.bollinger:  # Below lower band
        long_score += 1.0
    if signals.bollinger_upper:  # Above upper band
        short_score += 1.0

    # Decision with minimum threshold
    total = long_score + short_score
    if total == 0:
        return "none"

    if long_score > short_score:
        dominance = long_score / total
        if dominance < 0.55:
            return "none"  # Not enough conviction
        return "long"
    elif short_score > long_score:
        dominance = short_score / total
        if dominance < 0.55:
            return "none"
        return "short"

    return "none"  # Tie = no trade, don't guess


def _build_combo_reason(active_signals: list[str]) -> str:
    if not active_signals:
        return ""
    active_set = {signal.lower() for signal in active_signals}
    for combo in get_top_signal_combos():
        combo_signals = set(combo["combo"].split("+"))
        if combo_signals.issubset(active_set):
            win_rate = combo["win_rate"] * 100
            return f"Top Combo: {combo['combo']} ({win_rate:.1f}% TP)"
    return ""


def _calculate_trade_power_index(
    df: pd.DataFrame,
    signals: IndicatorSignals,
    score: float,
    weights: dict[str, float],
) -> float:
    max_score = sum(weights.values()) or 1.0
    signal_norm = min(score / max_score, 1.0)
    price = df["close"].iloc[-1]
    atr_norm = 0.0
    if price > 0:
        atr_norm = min(signals.atr / (price * 0.005), 1.0)
    volume_norm = min(signals.volume_strength / 2.0, 1.0) if signals.volume_strength > 0 else 0.0
    trend_norm = 1.0 if signals.trend_direction in {1, -1} else 0.0
    power_index = (0.4 * signal_norm + 0.2 * atr_norm + 0.2 * trend_norm + 0.2 * volume_norm) * 10
    return max(0.0, min(power_index, 10.0))
