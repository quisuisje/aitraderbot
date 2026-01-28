from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class IndicatorSignals:
    fvg: bool
    stochastic: bool
    bollinger: bool
    volume: bool
    atr: float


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


def calculate_atr(df: pd.DataFrame, window: int = 14) -> float:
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
    latest_atr = atr.iloc[-1]
    if pd.isna(latest_atr):
        return 0.0
    return float(latest_atr)


def evaluate_indicators(df: pd.DataFrame) -> IndicatorSignals:
    # ATR hesaplaması: risk yönetimi ve dashboard için kullanılır.
    atr_value = calculate_atr(df)
    fvg_signal = bool(detect_fvg(df).iloc[-1])

    k_percent, d_percent = calculate_stochastic(df)
    stochastic_signal = bool(k_percent.iloc[-1] < 20 and d_percent.iloc[-1] < 20)

    upper, lower = calculate_bollinger(df)
    bollinger_signal = bool(df["close"].iloc[-1] < lower.iloc[-1])

    volume_avg = df["tick_volume"].rolling(window=20).mean()
    volume_signal = bool(df["tick_volume"].iloc[-1] > volume_avg.iloc[-1])

    return IndicatorSignals(
        fvg=fvg_signal,
        stochastic=stochastic_signal,
        bollinger=bollinger_signal,
        volume=volume_signal,
        atr=atr_value,
    )


def normalize_rates(rates: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rates)
    if df.empty:
        return df
    df = df.rename(columns={"time": "timestamp"})
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s")
    df = df.set_index("timestamp")
    return df
