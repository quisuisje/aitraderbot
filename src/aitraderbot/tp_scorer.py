from __future__ import annotations

from dataclasses import asdict

import pandas as pd

from .indicators import IndicatorSignals, calculate_ema
from .learning import get_top_signal_combos


def score_tp_feasibility(
    df: pd.DataFrame,
    atr: float,
    tp_distance: float,
    signals: IndicatorSignals | dict[str, bool] | list[str],
    time_of_day: int,
    trend_strength: float,
    trade_direction: str = "none",
) -> dict[str, float | bool]:
    score = 0.0

    # ATR coverage - granular scoring based on TP/ATR ratio
    # Closer to 1x ATR = highest reachability
    if tp_distance > 0 and atr > 0:
        atr_ratio = tp_distance / atr
        if atr_ratio <= 0.8:
            score += 25.0  # Well within 1 ATR
        elif atr_ratio <= 1.0:
            score += 22.0  # Within 1 ATR
        elif atr_ratio <= 1.3:
            score += 18.0  # Slightly beyond 1 ATR
        elif atr_ratio <= 1.8:
            score += 12.0  # Needs good momentum
        elif atr_ratio <= 2.5:
            score += 6.0   # Difficult but possible
        # Beyond 2.5x ATR gets 0

    active_signals = _extract_active_signals(signals)
    score += 7.0 * len(active_signals)

    if _has_high_win_combo(active_signals):
        score += 12.0

    if _is_trend_aligned(df, signals):
        score += 10.0

    # Extended trading hours - GOLD is active longer
    if 7 <= time_of_day <= 21:
        score += 8.0
    elif 6 <= time_of_day <= 22:
        score += 4.0

    if _has_volume_momentum(df):
        score += 8.0

    if _has_low_spread(df):
        score += 4.0

    # Direction-aware advanced indicator scoring for TP feasibility
    if isinstance(signals, IndicatorSignals):
        is_long = trade_direction == "long"
        is_short = trade_direction == "short"

        # ADX trending - strong predictor of TP reachability
        if signals.adx_trending:
            score += 8.0
            if signals.adx_strong_trend:
                score += 4.0  # Strong trend bonus

        # MACD momentum toward TP direction
        if signals.macd_signal_cross != 0:
            if (signals.macd_signal_cross == 1 and is_long) or \
               (signals.macd_signal_cross == -1 and is_short):
                score += 8.0  # Fresh MACD cross in TP direction
            else:
                score += 2.0
        elif signals.macd_histogram != 0:
            if (signals.macd_histogram > 0 and is_long) or \
               (signals.macd_histogram < 0 and is_short):
                score += 4.0

        # Ichimoku alignment for TP probability
        if (is_long and signals.ichimoku_above_cloud and signals.ichimoku_cloud_bullish) or \
           (is_short and signals.ichimoku_below_cloud and not signals.ichimoku_cloud_bullish):
            score += 6.0  # Full Ichimoku alignment
        elif (is_long and signals.ichimoku_above_cloud) or \
             (is_short and signals.ichimoku_below_cloud):
            score += 3.0

        # Momentum persistence toward TP
        if len(df) >= 5:
            closes = df["close"].values
            mom_3 = closes[-1] - closes[-4]
            mom_1 = closes[-1] - closes[-2]
            if is_long and mom_3 > 0 and mom_1 > 0:
                score += 5.0  # Momentum persisting toward TP
            elif is_short and mom_3 < 0 and mom_1 < 0:
                score += 5.0
            elif (is_long and mom_3 > 0) or (is_short and mom_3 < 0):
                score += 2.0  # Momentum partially aligned

        # ATR expansion check: expanding ATR = more likely to reach TP
        if len(df) >= 20:
            from .indicators import calculate_atr as _calc_atr
            _atr_series = _calc_atr(df)
            if len(_atr_series) >= 10:
                _atr_recent = float(_atr_series.iloc[-1]) if not pd.isna(_atr_series.iloc[-1]) else 0.0
                _atr_prev = float(_atr_series.iloc[-10]) if not pd.isna(_atr_series.iloc[-10]) else 0.0
                if _atr_prev > 0:
                    _atr_change = (_atr_recent - _atr_prev) / _atr_prev
                    if _atr_change > 0.10:
                        score += 4.0  # Expanding volatility = TP reachable
                    elif _atr_change < -0.15:
                        score -= 3.0  # Contracting = harder to reach

    final_score = max(0.0, min(score, 100.0))
    return {
        "tp_score": final_score,
        "should_trade": final_score >= 65.0,  # Balanced threshold
    }


def _extract_active_signals(signals: IndicatorSignals | dict[str, bool] | list[str]) -> list[str]:
    if isinstance(signals, IndicatorSignals):
        # Only check the 5 primary signal fields, not derived/numeric fields
        signal_fields = {
            "fvg": signals.fvg,
            "stochastic": signals.stochastic,
            "bollinger": signals.bollinger,
            "volume": signals.volume,
            "breakout": signals.breakout,
        }
        return [name for name, active in signal_fields.items() if active]
    if isinstance(signals, dict):
        return [name for name, active in signals.items() if active]
    return [str(signal) for signal in signals if str(signal).strip()]


def _has_high_win_combo(active_signals: list[str]) -> bool:
    if len(active_signals) < 2:
        return False
    active_set = {signal.lower() for signal in active_signals}
    for combo in get_top_signal_combos():
        win_rate = float(combo.get("win_rate", 0.0))
        if win_rate < 0.65:
            continue
        combo_signals = {signal.strip().lower() for signal in str(combo.get("combo", "")).split("+")}
        if combo_signals and combo_signals.issubset(active_set):
            return True
    return False


def _is_trend_aligned(df: pd.DataFrame, signals: IndicatorSignals | dict[str, bool] | list[str]) -> bool:
    ema_20 = None
    ema_50 = None
    if isinstance(signals, IndicatorSignals):
        ema_20 = signals.ema_20
        ema_50 = signals.ema_50

    if ema_20 is None or ema_50 is None:
        if df.empty:
            return False
        ema_20 = float(calculate_ema(df, span=20).iloc[-1])
        ema_50 = float(calculate_ema(df, span=50).iloc[-1])

    rsi_value = _calculate_rsi(df)
    # Check both bullish AND bearish alignment (was only checking bullish)
    bullish_aligned = ema_20 > ema_50 and rsi_value > 50.0
    bearish_aligned = ema_20 < ema_50 and rsi_value < 50.0
    return bullish_aligned or bearish_aligned


def _calculate_rsi(df: pd.DataFrame, period: int = 14) -> float:
    if df.empty or "close" not in df.columns:
        return 0.0
    delta = df["close"].diff()
    gains = delta.where(delta > 0, 0.0)
    losses = -delta.where(delta < 0, 0.0)
    avg_gain = gains.rolling(window=period).mean()
    avg_loss = losses.rolling(window=period).mean()
    last_gain = avg_gain.iloc[-1]
    last_loss = avg_loss.iloc[-1]
    if pd.isna(last_gain) or pd.isna(last_loss):
        return 0.0
    if last_loss == 0:
        return 100.0 if last_gain > 0 else 0.0
    rs = last_gain / last_loss
    return float(100 - (100 / (1 + rs)))


def _has_volume_momentum(df: pd.DataFrame) -> bool:
    if df.empty or len(df) < 2:
        return False
    required_columns = {"open", "close", "high", "low", "tick_volume"}
    if not required_columns.issubset(df.columns):
        return False
    volume_mean = df["tick_volume"].rolling(window=20).mean()
    body_size = (df["close"] - df["open"]).abs()
    body_mean = body_size.rolling(window=20).mean()
    # Only require the LAST candle to show volume momentum, not both last 2.
    # Requiring both was overly restrictive and rarely triggered.
    idx = df.index[-1]
    volume_value = float(df.loc[idx, "tick_volume"])
    volume_avg = volume_mean.loc[idx]
    body_value = float(body_size.loc[idx])
    body_avg = body_mean.loc[idx]
    if pd.isna(volume_avg) or pd.isna(body_avg) or volume_avg <= 0 or body_avg <= 0:
        return False
    if volume_value < volume_avg * 0.9:  # Relaxed from 1.1 to 0.9
        return False
    if body_value < body_avg * 0.7:  # Relaxed from 0.9 to 0.7
        return False
    return True


def _has_low_spread(df: pd.DataFrame) -> bool:
    if df.empty or "spread_pips" not in df.columns:
        return False
    spread_value = df["spread_pips"].iloc[-1]
    if pd.isna(spread_value):
        return False
    return float(spread_value) < 5.0
