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
    signal_scores: "SignalScore"
    total_score: float
    confidence_score: float


@dataclass(frozen=True)
class SignalScore:
    fvg: float
    stochastic: float
    bollinger: float
    volume: float

    @property
    def total(self) -> float:
        return self.fvg + self.stochastic + self.bollinger + self.volume


def _build_signal_scores(signals: IndicatorSignals, features: FeaturesConfig) -> SignalScore:
    # Her gösterge sabit bir skor üretir; sinyal aktifse skor hesaplamaya dahil edilir.
    fvg_score = 1.0 if signals.fvg and features.use_fvg else 0.0
    stochastic_score = 0.8 if signals.stochastic and features.use_stochastic else 0.0
    bollinger_score = 0.7 if signals.bollinger and features.use_bollinger else 0.0
    volume_score = 0.5 if signals.volume and features.use_volume else 0.0
    return SignalScore(
        fvg=fvg_score,
        stochastic=stochastic_score,
        bollinger=bollinger_score,
        volume=volume_score,
    )


def evaluate_strategy(df: pd.DataFrame, features: FeaturesConfig) -> StrategyDecision:
    signals = evaluate_indicators(df)
    active_signals = []
    signal_scores = _build_signal_scores(signals, features)

    if features.use_fvg and signals.fvg:
        active_signals.append("FVG")
    if features.use_stochastic and signals.stochastic:
        active_signals.append("Stochastic")
    if features.use_bollinger and signals.bollinger:
        active_signals.append("Bollinger")
    if features.use_volume and signals.volume:
        active_signals.append("Volume")

    has_signal = len(active_signals) >= 1
    weight_fvg = 1.0
    weight_stochastic = 1.0
    weight_bollinger = 1.0
    weight_volume = 1.0
    total_score = (
        signal_scores.fvg * weight_fvg
        + signal_scores.stochastic * weight_stochastic
        + signal_scores.bollinger * weight_bollinger
        + signal_scores.volume * weight_volume
    )
    should_trade = has_signal and total_score >= 2.2
    reason = ", ".join(active_signals) if active_signals else "No active signals"
    if should_trade:
        reason = f"{reason} | Score: {total_score:.2f}"
    return StrategyDecision(
        should_trade=should_trade,
        reason=reason,
        signals=signals,
        signal_scores=signal_scores,
        total_score=total_score,
        confidence_score=total_score,
    )


def build_order_request(
    symbol: str,
    price: float,
    risk: RiskConfig,
    atr: float,
    deviation: int = 20,
) -> dict:
    if risk.use_atr and atr > 0:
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
