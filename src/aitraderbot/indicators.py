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
    # New high-value indicators
    macd_histogram: float = 0.0
    macd_signal_cross: int = 0  # 1=bullish cross, -1=bearish cross, 0=none
    macd_above_signal: bool = False
    adx_value: float = 0.0  # Trend strength 0-100
    adx_trending: bool = False  # ADX > 20 = trending market
    adx_strong_trend: bool = False  # ADX > 30 = strong trend
    plus_di: float = 0.0  # +DI value
    minus_di: float = 0.0  # -DI value
    vwap_value: float = 0.0
    price_above_vwap: bool = False
    price_below_vwap: bool = False
    stochastic_k: float = 50.0  # Raw K% value for finer analysis
    stochastic_d: float = 50.0  # Raw D% value
    ema_9: float = 0.0  # Fast EMA for quick momentum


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


def calculate_macd(df: pd.DataFrame, fast: int = 12, slow: int = 26, signal: int = 9) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Calculate MACD line, signal line, and histogram.

    Returns (macd_line, signal_line, histogram).
    """
    ema_fast = df["close"].ewm(span=fast, adjust=False).mean()
    ema_slow = df["close"].ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram


def _detect_macd_cross(macd_line: pd.Series, signal_line: pd.Series) -> int:
    """Detect MACD/Signal crossover on the last 2 bars.

    Returns 1 for bullish cross, -1 for bearish cross, 0 for none.
    """
    if len(macd_line) < 2 or len(signal_line) < 2:
        return 0
    prev_diff = float(macd_line.iloc[-2] - signal_line.iloc[-2])
    curr_diff = float(macd_line.iloc[-1] - signal_line.iloc[-1])
    if prev_diff <= 0 and curr_diff > 0:
        return 1  # Bullish cross
    if prev_diff >= 0 and curr_diff < 0:
        return -1  # Bearish cross
    return 0


def calculate_adx(df: pd.DataFrame, period: int = 14) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Calculate ADX, +DI, and -DI.

    ADX measures trend strength regardless of direction.
    +DI/-DI indicate directional movement.
    """
    high = df["high"]
    low = df["low"]
    close = df["close"]

    # True Range
    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    # Directional Movement
    up_move = high - high.shift()
    down_move = low.shift() - low

    plus_dm = pd.Series(np.where((up_move > down_move) & (up_move > 0), up_move, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down_move > up_move) & (down_move > 0), down_move, 0.0), index=df.index)

    # Smoothed averages
    atr_smooth = tr.rolling(window=period).mean()
    plus_dm_smooth = plus_dm.rolling(window=period).mean()
    minus_dm_smooth = minus_dm.rolling(window=period).mean()

    # +DI and -DI
    plus_di = 100 * (plus_dm_smooth / atr_smooth.replace(0, np.nan))
    minus_di = 100 * (minus_dm_smooth / atr_smooth.replace(0, np.nan))

    # DX and ADX
    di_sum = plus_di + minus_di
    di_diff = (plus_di - minus_di).abs()
    dx = 100 * (di_diff / di_sum.replace(0, np.nan))
    adx = dx.rolling(window=period).mean()

    return adx.fillna(0), plus_di.fillna(0), minus_di.fillna(0)


def calculate_vwap(df: pd.DataFrame) -> pd.Series:
    """Calculate Volume Weighted Average Price.

    VWAP is a key institutional level - price above VWAP = bullish bias,
    below = bearish bias.
    """
    typical_price = (df["high"] + df["low"] + df["close"]) / 3
    volume = df["tick_volume"]
    cumulative_tp_vol = (typical_price * volume).cumsum()
    cumulative_vol = volume.cumsum()
    vwap = cumulative_tp_vol / cumulative_vol.replace(0, np.nan)
    return vwap.fillna(typical_price)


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

    # FVG detection - check current AND previous bar (wider net)
    fvg_bullish_series, fvg_bearish_series = detect_fvg(df)
    fvg_bullish = bool(fvg_bullish_series.iloc[-1])
    fvg_bearish = bool(fvg_bearish_series.iloc[-1])
    # Also check 1 bar back - FVG from previous bar is still valid
    if len(fvg_bullish_series) >= 2:
        fvg_bullish = fvg_bullish or bool(fvg_bullish_series.iloc[-2])
        fvg_bearish = fvg_bearish or bool(fvg_bearish_series.iloc[-2])
    fvg_signal = fvg_bullish or fvg_bearish

    # Stochastic - WIDENED zones: 25/75 instead of 20/80 to catch more signals
    k_percent, d_percent = calculate_stochastic(df)
    k_val = float(k_percent.iloc[-1]) if not pd.isna(k_percent.iloc[-1]) else 50.0
    d_val = float(d_percent.iloc[-1]) if not pd.isna(d_percent.iloc[-1]) else 50.0
    stochastic_signal = k_val < 25 and d_val < 30
    stochastic_overbought = k_val > 75 and d_val > 70
    # Also detect stochastic cross (K crossing D from below = bullish)
    if len(k_percent) >= 2:
        prev_k = float(k_percent.iloc[-2]) if not pd.isna(k_percent.iloc[-2]) else 50.0
        prev_d = float(d_percent.iloc[-2]) if not pd.isna(d_percent.iloc[-2]) else 50.0
        # Bullish cross in oversold zone
        if prev_k <= prev_d and k_val > d_val and k_val < 35:
            stochastic_signal = True
        # Bearish cross in overbought zone
        if prev_k >= prev_d and k_val < d_val and k_val > 65:
            stochastic_overbought = True

    # Bollinger Bands - WIDENED: also trigger when price touches band (not just beyond)
    upper, lower = calculate_bollinger(df)
    close_val = float(df["close"].iloc[-1])
    upper_val = float(upper.iloc[-1]) if not pd.isna(upper.iloc[-1]) else close_val + 1
    lower_val = float(lower.iloc[-1]) if not pd.isna(lower.iloc[-1]) else close_val - 1
    bb_range = upper_val - lower_val
    # Trigger at band touch (within 10% of band distance)
    bb_threshold = bb_range * 0.10
    bollinger_signal = close_val <= lower_val + bb_threshold
    bollinger_upper = close_val >= upper_val - bb_threshold

    # Volume - slightly lower threshold for volume signal
    volume_avg = df["tick_volume"].rolling(window=20).mean()
    volume_value = df["tick_volume"].iloc[-1]
    volume_avg_value = volume_avg.iloc[-1]
    volume_signal = bool(volume_value > volume_avg_value * 0.9)  # 90% of avg is enough
    if pd.isna(volume_avg_value) or volume_avg_value == 0:
        volume_strength = 0.0
    else:
        volume_strength = float(volume_value / volume_avg_value)

    breakout_status = evaluate_breakout(df)

    # EMAs
    ema_9_series = calculate_ema(df, span=9)
    ema_20_series = calculate_ema(df, span=20)
    ema_50_series = calculate_ema(df, span=50)
    ema_9_value = float(ema_9_series.iloc[-1]) if not pd.isna(ema_9_series.iloc[-1]) else 0.0
    ema_20_value = float(ema_20_series.iloc[-1]) if not pd.isna(ema_20_series.iloc[-1]) else 0.0
    ema_50_value = float(ema_50_series.iloc[-1]) if not pd.isna(ema_50_series.iloc[-1]) else 0.0
    trend_direction = 1 if ema_20_value > ema_50_value else -1

    rsi_value = _calculate_rsi_value(df["close"])
    price_momentum = _calculate_price_momentum(df)

    # === NEW INDICATORS ===

    # MACD
    macd_line, signal_line, histogram = calculate_macd(df)
    macd_hist_val = float(histogram.iloc[-1]) if not pd.isna(histogram.iloc[-1]) else 0.0
    macd_cross = _detect_macd_cross(macd_line, signal_line)
    macd_above = float(macd_line.iloc[-1]) > float(signal_line.iloc[-1]) if len(macd_line) > 0 else False

    # ADX
    adx_series, plus_di_series, minus_di_series = calculate_adx(df)
    adx_val = float(adx_series.iloc[-1]) if not pd.isna(adx_series.iloc[-1]) else 0.0
    plus_di_val = float(plus_di_series.iloc[-1]) if not pd.isna(plus_di_series.iloc[-1]) else 0.0
    minus_di_val = float(minus_di_series.iloc[-1]) if not pd.isna(minus_di_series.iloc[-1]) else 0.0

    # VWAP
    vwap_series = calculate_vwap(df)
    vwap_val = float(vwap_series.iloc[-1]) if not pd.isna(vwap_series.iloc[-1]) else close_val

    return IndicatorSignals(
        fvg=fvg_signal,
        stochastic=stochastic_signal,
        bollinger=bollinger_signal,
        volume=volume_signal,
        breakout=breakout_status.breakout,
        atr=float(atr_value),
        ema_20=ema_20_value,
        ema_50=ema_50_value,
        volume_strength=volume_strength,
        trend_direction=trend_direction,
        stochastic_overbought=stochastic_overbought,
        bollinger_upper=bollinger_upper,
        rsi_value=rsi_value,
        price_momentum=price_momentum,
        fvg_bullish=fvg_bullish,
        fvg_bearish=fvg_bearish,
        # New indicators
        macd_histogram=macd_hist_val,
        macd_signal_cross=macd_cross,
        macd_above_signal=macd_above,
        adx_value=adx_val,
        adx_trending=adx_val > 20,
        adx_strong_trend=adx_val > 30,
        plus_di=plus_di_val,
        minus_di=minus_di_val,
        vwap_value=vwap_val,
        price_above_vwap=close_val > vwap_val,
        price_below_vwap=close_val < vwap_val,
        stochastic_k=k_val,
        stochastic_d=d_val,
        ema_9=ema_9_value,
    )


def normalize_rates(rates: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rates)
    if df.empty:
        return df
    df = df.rename(columns={"time": "timestamp"})
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s")
    df = df.set_index("timestamp")
    return df
