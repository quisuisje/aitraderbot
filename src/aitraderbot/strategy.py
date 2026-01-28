from dataclasses import dataclass

import MetaTrader5 as mt5
import pandas as pd

from .config import FeaturesConfig, RiskConfig
from .indicators import IndicatorSignals, evaluate_indicators
from .learning import get_dynamic_weights


@dataclass(frozen=True)
class StrategyDecision:
    should_trade: bool
    reason: str
    score: float
    signals: IndicatorSignals


def evaluate_strategy(df: pd.DataFrame, features: FeaturesConfig) -> StrategyDecision:
    signals = evaluate_indicators(df)
    weights = get_dynamic_weights()
    active_signals = []

    if features.use_fvg and signals.fvg:
        active_signals.append("FVG")
    if features.use_stochastic and signals.stochastic:
        active_signals.append("Stochastic")
    if features.use_bollinger and signals.bollinger:
        active_signals.append("Bollinger")
    if features.use_volume and signals.volume:
        active_signals.append("Volume")

    total_score = 0.0
    if features.use_fvg and signals.fvg:
        total_score += weights["fvg"]
    if features.use_stochastic and signals.stochastic:
        total_score += weights["stochastic"]
    if features.use_bollinger and signals.bollinger:
        total_score += weights["bollinger"]
    if features.use_volume and signals.volume:
        total_score += weights["volume"]

    should_trade = total_score >= 2.2
    reason = ", ".join(active_signals) if active_signals else "No active signals"
    if should_trade:
        reason = f"{reason} | Score: {total_score:.2f}"
    return StrategyDecision(
        should_trade=should_trade,
        reason=reason,
        score=total_score,
        signals=signals,
    )


def build_order_request(
    symbol: str,
    price: float,
    risk: RiskConfig,
    atr: float,
    deviation: int = 20,
) -> dict:
    if risk.use_atr:
        sl_distance = atr * risk.atr_multiplier
        tp_distance = atr * risk.atr_multiplier
    else:
        sl_distance = risk.stop_loss_points * 0.01
        tp_distance = risk.take_profit_points * 0.01
    return {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "volume": risk.lot_size,
        "type": mt5.ORDER_TYPE_BUY,
        "price": price,
        "sl": price - sl_distance,
        "tp": price + tp_distance,
        "deviation": deviation,
        "comment": "ai-traderbot",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }
