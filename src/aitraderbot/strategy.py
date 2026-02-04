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
    if signals.ema_20 and signals.ema_50:
        active_signals.append("EMA Trend")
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
        atr_mean = float(atr_series.rolling(window=50).mean().iloc[-1]) if not atr_series.empty else 0.0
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
    return {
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


def _determine_trade_direction(signals: IndicatorSignals, df: pd.DataFrame | None = None) -> str:
    if signals.ema_20 == 0.0 and signals.ema_50 == 0.0:
        return "none"

    # Multi-factor direction scoring instead of just EMA cross
    long_score = 0
    short_score = 0

    # Factor 1: EMA cross (weight: 1)
    if signals.ema_20 > signals.ema_50:
        long_score += 1
    else:
        short_score += 1

    # Factor 2: RSI momentum (weight: 1)
    if signals.rsi_value > 55:
        long_score += 1
    elif signals.rsi_value < 45:
        short_score += 1

    # Factor 3: Price momentum - recent candle direction (weight: 2, most important)
    if signals.price_momentum > 0.02:
        long_score += 2
    elif signals.price_momentum < -0.02:
        short_score += 2
    elif signals.price_momentum > 0:
        long_score += 1
    elif signals.price_momentum < 0:
        short_score += 1

    # Factor 4: Last 5 candles direction (weight: 1)
    if df is not None and len(df) >= 6:
        recent_closes = df["close"].iloc[-6:]
        up_candles = (recent_closes.diff().dropna() > 0).sum()
        if up_candles >= 4:
            long_score += 1
        elif up_candles <= 1:
            short_score += 1

    if long_score > short_score:
        return "long"
    elif short_score > long_score:
        return "short"
    # Tie: use EMA as tiebreaker
    return "long" if signals.ema_20 > signals.ema_50 else "short"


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
