from dataclasses import dataclass

import MetaTrader5 as mt5
import pandas as pd

from .config import FeaturesConfig, RiskConfig
from .indicators import IndicatorSignals, evaluate_indicators


@dataclass(frozen=True)
class StrategyDecision:
    should_trade: bool
    reason: str
    signals: IndicatorSignals


def evaluate_strategy(df: pd.DataFrame, features: FeaturesConfig) -> StrategyDecision:
    signals = evaluate_indicators(df)
    active_signals = []

    if features.use_fvg and signals.fvg:
        active_signals.append("FVG")
    if features.use_stochastic and signals.stochastic:
        active_signals.append("Stochastic")
    if features.use_bollinger and signals.bollinger:
        active_signals.append("Bollinger")
    if features.use_volume and signals.volume:
        active_signals.append("Volume")

    should_trade = len(active_signals) >= 2
    reason = ", ".join(active_signals) if active_signals else "No active signals"
    return StrategyDecision(should_trade=should_trade, reason=reason, signals=signals)


def build_order_request(
    symbol: str,
    price: float,
    risk: RiskConfig,
    deviation: int = 20,
) -> dict:
    return {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": symbol,
        "volume": risk.lot_size,
        "type": mt5.ORDER_TYPE_BUY,
        "price": price,
        "sl": price - risk.stop_loss_points * 0.01,
        "tp": price + risk.take_profit_points * 0.01,
        "deviation": deviation,
        "comment": "ai-traderbot",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }
