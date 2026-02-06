from dataclasses import dataclass

import numpy as np
import pandas as pd

from .liquidity import evaluate_breakout

@dataclass(frozen=True)
class IndicatorSignals:
    fvg: bool
    stochastic: bool
    bollinger: bool
    volume: bool
    breakout: bool
    atr: float
    ema_20: float
    ema_50: float
    volume_strength: float
    trend_direction: int
    stochastic_overbought: bool = False
    bollinger_upper: bool = False
    rsi_value: float = 50.0
    price_momentum: float = 0.0
    fvg_bullish: bool = False
    fvg_bearish: bool = False


def calculate_stochastic(df: pd.DataFrame, k_window: int = 14, d_window: int = 3) -> tuple[pd.Series, pd.Series]:
    low_min = df["low"].rolling(window=k_window).min()
    high_max = df["high"].rolling(window=k_window).max()
    denom = high_max - low_min
    # Guard against division by zero in flat markets
    denom = denom.replace(0, np.nan)
    k_percent = 100 * (df["close"] - low_min) / denom
    k_percent = k_percent.fillna(50.0)  # Flat market → neutral stochastic
    d_percent = k_percent.rolling(window=d_window).mean()
    return k_percent, d_percent


def calculate_bollinger(df: pd.DataFrame, window: int = 20, num_std: float = 2.0) -> tuple[pd.Series, pd.Series]:
    mid = df["close"].rolling(window=window).mean()
    std = df["close"].rolling(window=window).std()
    upper = mid + num_std * std
    lower = mid - num_std * std
    return upper, lower


def detect_fvg(df: pd.DataFrame, lookback: int = 3) -> tuple[pd.Series, pd.Series]:
    """Detect Fair Value Gaps using proper 3-candle pattern.

    A bullish FVG occurs when candle[i]'s low is above candle[i-2]'s high,
    meaning candle[i-1] created an upward gap that price may fill.
    A bearish FVG is the opposite: candle[i]'s high is below candle[i-2]'s low.

    Returns (bullish_fvg, bearish_fvg) Series.
    """
    if len(df) < lookback + 2:
        empty = pd.Series([False] * len(df), index=df.index)
        return empty, empty.copy()
    # Bullish FVG: current candle low > high of 2 candles ago (gap up)
    bullish_fvg = df["low"] > df["high"].shift(2)
    # Bearish FVG: current candle high < low of 2 candles ago (gap down)
    bearish_fvg = df["high"] < df["low"].shift(2)
    return bullish_fvg, bearish_fvg


def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high_low = df["high"] - df["low"]
    high_close = np.abs(df["high"] - df["close"].shift())
    low_close = np.abs(df["low"] - df["close"].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()
    return atr


def calculate_ema(df: pd.DataFrame, span: int) -> pd.Series:
    return df["close"].ewm(span=span, adjust=False).mean()


def _calculate_rsi_value(series: pd.Series, period: int = 14) -> float:
    if len(series) < period + 1:
        return 50.0
    delta = series.diff().dropna()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    avg_gain = gain.rolling(window=period).mean().iloc[-1]
    avg_loss = loss.rolling(window=period).mean().iloc[-1]
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return float(100 - (100 / (1 + rs)))


def _calculate_price_momentum(df: pd.DataFrame, lookback: int = 10) -> float:
    """Calculate price momentum as percentage change over lookback candles.

    Positive = bullish momentum, negative = bearish momentum.
    """
    if len(df) < lookback + 1:
        return 0.0
    current = float(df["close"].iloc[-1])
    past = float(df["close"].iloc[-lookback - 1])
    if past == 0:
        return 0.0
    return (current - past) / past * 100


def evaluate_indicators(df: pd.DataFrame) -> IndicatorSignals:
    # ATR hesaplaması: risk yönetimi ve dashboard için kullanılır.
    atr_series = calculate_atr(df)
    atr_value = atr_series.iloc[-1]
    if pd.isna(atr_value):
        atr_value = 0.0
    fvg_bullish_series, fvg_bearish_series = detect_fvg(df)
    fvg_bullish = bool(fvg_bullish_series.iloc[-1])
    fvg_bearish = bool(fvg_bearish_series.iloc[-1])
    fvg_signal = fvg_bullish or fvg_bearish

    k_percent, d_percent = calculate_stochastic(df)
    stochastic_signal = bool(k_percent.iloc[-1] < 20 and d_percent.iloc[-1] < 20)
    stochastic_overbought = bool(k_percent.iloc[-1] > 80 and d_percent.iloc[-1] > 80)

    upper, lower = calculate_bollinger(df)
    bollinger_signal = bool(df["close"].iloc[-1] < lower.iloc[-1])
    bollinger_upper = bool(df["close"].iloc[-1] > upper.iloc[-1])

    volume_avg = df["tick_volume"].rolling(window=20).mean()
    volume_value = df["tick_volume"].iloc[-1]
    volume_avg_value = volume_avg.iloc[-1]
    volume_signal = bool(volume_value > volume_avg_value)
    if pd.isna(volume_avg_value) or volume_avg_value == 0:
        volume_strength = 0.0
    else:
        volume_strength = float(volume_value / volume_avg_value)

    breakout_status = evaluate_breakout(df)

    ema_20_series = calculate_ema(df, span=20)
    ema_50_series = calculate_ema(df, span=50)
    ema_20_value = ema_20_series.iloc[-1]
    ema_50_value = ema_50_series.iloc[-1]
    if pd.isna(ema_20_value):
        ema_20_value = 0.0
    if pd.isna(ema_50_value):
        ema_50_value = 0.0
    trend_direction = 1 if ema_20_value > ema_50_value else -1

    rsi_value = _calculate_rsi_value(df["close"])
    price_momentum = _calculate_price_momentum(df)

    return IndicatorSignals(
        fvg=fvg_signal,
        stochastic=stochastic_signal,
        bollinger=bollinger_signal,
        volume=volume_signal,
        breakout=breakout_status.breakout,
        atr=float(atr_value),
        ema_20=float(ema_20_value),
        ema_50=float(ema_50_value),
        volume_strength=volume_strength,
        trend_direction=trend_direction,
        stochastic_overbought=stochastic_overbought,
        bollinger_upper=bollinger_upper,
        rsi_value=rsi_value,
        price_momentum=price_momentum,
        fvg_bullish=fvg_bullish,
        fvg_bearish=fvg_bearish,
    )


def normalize_rates(rates: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rates)
    if df.empty:
        return df
    df = df.rename(columns={"time": "timestamp"})
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s")
    df = df.set_index("timestamp")
    return df
