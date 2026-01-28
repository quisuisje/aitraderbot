from dataclasses import dataclass

import MetaTrader5 as mt5
import pandas as pd

from .config import FeaturesConfig, RiskConfig
from .indicators import (
    IndicatorSignals,
    calculate_bollinger,
    calculate_stochastic,
    detect_fvg,
    evaluate_indicators,
)


@dataclass(frozen=True)
class StrategyDecision:
    should_trade: bool
    reason: str
    signals: IndicatorSignals
    signal_scores: "SignalScore"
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


def _calculate_atr(df: pd.DataFrame, window: int = 14) -> float:
    if len(df) < window + 1:
        return 0.0
    high = df["high"]
    low = df["low"]
    close = df["close"]
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            (high - low),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr = tr.rolling(window=window).mean()
    return float(atr.iloc[-1])


def _score_stochastic(df: pd.DataFrame) -> float:
    k_percent, d_percent = calculate_stochastic(df)
    if k_percent.empty or d_percent.empty:
        return 0.0
    k_value = float(k_percent.iloc[-1])
    d_value = float(d_percent.iloc[-1])
    if pd.isna(k_value) or pd.isna(d_value):
        return 0.0
    max_value = max(k_value, d_value)
    if max_value < 20:
        return 1.0
    if max_value < 30:
        return 0.5
    return 0.0


def _score_bollinger(df: pd.DataFrame) -> float:
    upper, lower = calculate_bollinger(df)
    if lower.empty:
        return 0.0
    lower_value = float(lower.iloc[-1])
    close_value = float(df["close"].iloc[-1])
    if pd.isna(lower_value) or pd.isna(close_value):
        return 0.0
    if close_value >= lower_value:
        return 0.0
    distance_ratio = (lower_value - close_value) / lower_value
    return max(0.0, min(1.0, distance_ratio * 20))


def _score_volume(df: pd.DataFrame) -> float:
    volume_avg = df["tick_volume"].rolling(window=20).mean()
    avg_value = float(volume_avg.iloc[-1])
    latest_volume = float(df["tick_volume"].iloc[-1])
    if pd.isna(avg_value) or avg_value == 0:
        return 0.0
    if latest_volume <= avg_value:
        return 0.0
    ratio = latest_volume / avg_value
    return max(0.0, min(1.0, (ratio - 1.0) * 1.5))


def _build_signal_scores(df: pd.DataFrame, features: FeaturesConfig) -> SignalScore:
    fvg_signal = bool(detect_fvg(df).iloc[-1])
    fvg_score = 1.0 if fvg_signal and features.use_fvg else 0.0
    stochastic_score = _score_stochastic(df) if features.use_stochastic else 0.0
    bollinger_score = _score_bollinger(df) if features.use_bollinger else 0.0
    volume_score = _score_volume(df) if features.use_volume else 0.0
    return SignalScore(
        fvg=fvg_score,
        stochastic=stochastic_score,
        bollinger=bollinger_score,
        volume=volume_score,
    )


def evaluate_strategy(df: pd.DataFrame, features: FeaturesConfig) -> StrategyDecision:
    signals = evaluate_indicators(df)
    active_signals = []
    signal_scores = _build_signal_scores(df, features)

    if features.use_fvg and signals.fvg:
        active_signals.append("FVG")
    if features.use_stochastic and signals.stochastic:
        active_signals.append("Stochastic")
    if features.use_bollinger and signals.bollinger:
        active_signals.append("Bollinger")
    if features.use_volume and signals.volume:
        active_signals.append("Volume")

    has_signal = len(active_signals) >= 1
    confidence_score = signal_scores.total
    should_trade = has_signal and confidence_score >= 2.5
    reason = ", ".join(active_signals) if active_signals else "No active signals"
    if should_trade:
        reason = f"{reason} | Score: {confidence_score:.2f}"
    return StrategyDecision(
        should_trade=should_trade,
        reason=reason,
        signals=signals,
        signal_scores=signal_scores,
        confidence_score=confidence_score,
    )


def build_order_request(
    symbol: str,
    price: float,
    risk: RiskConfig,
    atr: float,
    deviation: int = 20,
) -> dict:
    base_sl = risk.stop_loss_points * 0.01
    base_tp = risk.take_profit_points * 0.01
    atr_sl = atr * 1.2 if atr else 0.0
    atr_tp = atr * 1.8 if atr else 0.0
    time_multiplier = min(1.0, risk.time_limit_minutes / 10)
    sl_distance = max(base_sl, atr_sl) * time_multiplier
    tp_distance = max(base_tp, atr_tp) * time_multiplier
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


def calculate_atr(df: pd.DataFrame, window: int = 14) -> float:
    return _calculate_atr(df, window=window)
