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


def calculate_stochastic(df: pd.DataFrame, k_window: int = 14, d_window: int = 3) -> tuple[pd.Series, pd.Series]:
    low_min = df["low"].rolling(window=k_window).min()
    high_max = df["high"].rolling(window=k_window).max()
    k_percent = 100 * (df["close"] - low_min) / (high_max - low_min)
    d_percent = k_percent.rolling(window=d_window).mean()
    return k_percent, d_percent


def calculate_bollinger(df: pd.DataFrame, window: int = 20, num_std: float = 2.0) -> tuple[pd.Series, pd.Series]:
    mid = df["close"].rolling(window=window).mean()
    std = df["close"].rolling(window=window).std()
    upper = mid + num_std * std
    lower = mid - num_std * std
    return upper, lower


def detect_fvg(df: pd.DataFrame, lookback: int = 3) -> pd.Series:
    if len(df) < lookback + 2:
        return pd.Series([False] * len(df), index=df.index)
    gap_up = df["low"].shift(1) > df["high"].shift(2)
    gap_down = df["high"].shift(1) < df["low"].shift(2)
    return gap_up | gap_down


def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high_low = df["high"] - df["low"]
    high_close = np.abs(df["high"] - df["close"].shift())
    low_close = np.abs(df["low"] - df["close"].shift())
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()
    return atr


def calculate_ema(df: pd.DataFrame, span: int) -> pd.Series:
    return df["close"].ewm(span=span, adjust=False).mean()


def evaluate_indicators(df: pd.DataFrame) -> IndicatorSignals:
    # ATR hesaplaması: risk yönetimi ve dashboard için kullanılır.
    atr_series = calculate_atr(df)
    atr_value = atr_series.iloc[-1]
    if pd.isna(atr_value):
        atr_value = 0.0
    fvg_signal = bool(detect_fvg(df).iloc[-1])

    k_percent, d_percent = calculate_stochastic(df)
    stochastic_signal = bool(k_percent.iloc[-1] < 20 and d_percent.iloc[-1] < 20)

    upper, lower = calculate_bollinger(df)
    bollinger_signal = bool(df["close"].iloc[-1] < lower.iloc[-1])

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
    )


def normalize_rates(rates: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rates)
    if df.empty:
        return df
    df = df.rename(columns={"time": "timestamp"})
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s")
    df = df.set_index("timestamp")
    return df
