from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import pandas as pd

from .indicators import calculate_atr


@dataclass(frozen=True)
class SimilaritySettings:
    rsi_tolerance: float = 5.0
    macd_slope_tolerance: float = 0.0005
    atr_tolerance_ratio: float = 0.2
    max_history_bars: int = 1000
    max_similar_cases: int = 100
    tp_lookahead_bars: int = 20
    recent_days_boost: int = 30
    recent_weight_boost: float = 1.2
    volatility_weight_boost: float = 1.1


def evaluate_tp_success_likelihood(df: pd.DataFrame, signal: dict) -> float:
    """Estimate TP success likelihood from the last 100 similar situations.

    Args:
        df: Candle dataframe with OHLC and indicator columns.
        signal: Dict with keys like rsi, macd_slope, trend_direction,
            atr, candle_pattern, direction, and optional overrides.

    Returns:
        Float between 0 and 1 indicating TP success likelihood.
    """
    if df.empty:
        return 0.0

    settings = _parse_similarity_settings(signal)
    history = df.tail(settings.max_history_bars).reset_index(drop=True)

    rsi_series = _resolve_rsi_series(history)
    macd_slope_series = _resolve_macd_slope_series(history)
    atr_series = _resolve_atr_series(history)
    trend_series = _resolve_trend_series(history)
    pattern_series = _resolve_pattern_series(history)
    timestamp_series = _resolve_timestamp_series(history)

    mask = pd.Series([True] * len(history))
    mask = _apply_rsi_filter(mask, rsi_series, signal, settings)
    mask = _apply_macd_filter(mask, macd_slope_series, signal, settings)
    mask = _apply_trend_filter(mask, trend_series, signal)
    mask = _apply_atr_filter(mask, atr_series, signal, settings)
    mask = _apply_pattern_filter(mask, pattern_series, signal)

    if not mask.any():
        return 0.0

    matched = history[mask].tail(settings.max_similar_cases)
    if matched.empty:
        return 0.0

    tp_results = _resolve_tp_results(matched)
    if tp_results is None:
        tp_results = _simulate_tp_hits(history, matched.index, signal, settings)

    if not tp_results:
        return 0.0

    weights = _build_weights(history, matched.index, timestamp_series, atr_series, signal, settings)
    weighted_success = sum(weight for hit, weight in zip(tp_results, weights) if hit)
    total_weight = sum(weights)
    if total_weight == 0:
        return 0.0
    return float(weighted_success / total_weight)


def _parse_similarity_settings(signal: dict) -> SimilaritySettings:
    overrides = signal.get("tp_similarity", {}) if isinstance(signal, dict) else {}
    return SimilaritySettings(
        rsi_tolerance=float(overrides.get("rsi_tolerance", 5.0)),
        macd_slope_tolerance=float(overrides.get("macd_slope_tolerance", 0.0005)),
        atr_tolerance_ratio=float(overrides.get("atr_tolerance_ratio", 0.2)),
        max_history_bars=int(overrides.get("max_history_bars", 1000)),
        max_similar_cases=int(overrides.get("max_similar_cases", 100)),
        tp_lookahead_bars=int(overrides.get("tp_lookahead_bars", 20)),
        recent_days_boost=int(overrides.get("recent_days_boost", 30)),
        recent_weight_boost=float(overrides.get("recent_weight_boost", 1.2)),
        volatility_weight_boost=float(overrides.get("volatility_weight_boost", 1.1)),
    )


def _resolve_rsi_series(history: pd.DataFrame) -> pd.Series | None:
    if "rsi" in history.columns:
        return history["rsi"].astype(float)
    if "close" not in history.columns:
        return None
    delta = history["close"].diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    avg_gain = gain.rolling(window=14).mean()
    avg_loss = loss.rolling(window=14).mean()
    rs = avg_gain / avg_loss.replace(0, pd.NA)
    rsi = 100 - (100 / (1 + rs))
    return rsi


def _resolve_macd_slope_series(history: pd.DataFrame) -> pd.Series | None:
    if "macd_slope" in history.columns:
        return history["macd_slope"].astype(float)
    if "macd_hist" in history.columns:
        return history["macd_hist"].diff().astype(float)
    if "macd" in history.columns:
        return history["macd"].diff().astype(float)
    return None


def _resolve_atr_series(history: pd.DataFrame) -> pd.Series | None:
    if "atr" in history.columns:
        return history["atr"].astype(float)
    if all(column in history.columns for column in ("high", "low", "close")):
        return calculate_atr(history)
    return None


def _resolve_trend_series(history: pd.DataFrame) -> pd.Series | None:
    if "trend_direction" in history.columns:
        return history["trend_direction"]
    if "ema_20" in history.columns and "ema_50" in history.columns:
        return (history["ema_20"] > history["ema_50"]).map(lambda value: 1 if value else -1)
    if "trend" in history.columns:
        return history["trend"]
    return None


def _resolve_pattern_series(history: pd.DataFrame) -> pd.Series | None:
    for column in ("candle_pattern", "pattern"):
        if column in history.columns:
            return history[column]
    return None


def _resolve_timestamp_series(history: pd.DataFrame) -> pd.Series | None:
    for column in ("timestamp", "time", "date"):
        if column in history.columns:
            series = pd.to_datetime(history[column], errors="coerce")
            if series.notna().any():
                return series
    return None


def _apply_rsi_filter(
    mask: pd.Series,
    rsi_series: pd.Series | None,
    signal: dict,
    settings: SimilaritySettings,
) -> pd.Series:
    rsi_value = signal.get("rsi")
    if rsi_series is None or rsi_value is None:
        return mask
    tolerance = float(signal.get("rsi_tolerance", settings.rsi_tolerance))
    return mask & rsi_series.between(rsi_value - tolerance, rsi_value + tolerance)


def _apply_macd_filter(
    mask: pd.Series,
    macd_series: pd.Series | None,
    signal: dict,
    settings: SimilaritySettings,
) -> pd.Series:
    macd_slope = signal.get("macd_slope")
    if macd_series is None or macd_slope is None:
        return mask
    tolerance = float(signal.get("macd_slope_tolerance", settings.macd_slope_tolerance))
    return mask & macd_series.between(macd_slope - tolerance, macd_slope + tolerance)


def _apply_trend_filter(mask: pd.Series, trend_series: pd.Series | None, signal: dict) -> pd.Series:
    trend_value = signal.get("trend_direction") or signal.get("trend")
    if trend_series is None or trend_value is None:
        return mask
    return mask & (trend_series == trend_value)


def _apply_atr_filter(
    mask: pd.Series,
    atr_series: pd.Series | None,
    signal: dict,
    settings: SimilaritySettings,
) -> pd.Series:
    atr_value = signal.get("atr")
    if atr_series is None or atr_value is None:
        return mask
    tolerance_ratio = float(signal.get("atr_tolerance_ratio", settings.atr_tolerance_ratio))
    lower = atr_value * (1.0 - tolerance_ratio)
    upper = atr_value * (1.0 + tolerance_ratio)
    return mask & atr_series.between(lower, upper)


def _apply_pattern_filter(
    mask: pd.Series,
    pattern_series: pd.Series | None,
    signal: dict,
) -> pd.Series:
    pattern_value = signal.get("candle_pattern") or signal.get("pattern")
    if pattern_series is None or pattern_value is None:
        return mask
    return mask & (pattern_series == pattern_value)


def _resolve_tp_results(matched: pd.DataFrame) -> list[bool] | None:
    if "tp_hit" in matched.columns:
        return [bool(value) for value in matched["tp_hit"]]
    if "tp_result" in matched.columns:
        return [str(value).lower() == "tp" for value in matched["tp_result"]]
    if "result" in matched.columns:
        return [str(value).lower() == "tp" for value in matched["result"]]
    return None


def _simulate_tp_hits(
    history: pd.DataFrame,
    indices: Iterable[int],
    signal: dict,
    settings: SimilaritySettings,
) -> list[bool]:
    if not {"high", "low", "close"}.issubset(history.columns):
        return []

    direction = _resolve_direction(signal)
    tp_distance = _resolve_tp_distance(history, signal)
    if tp_distance <= 0:
        return []

    results: list[bool] = []
    for position in indices:
        entry = float(history.loc[position, "close"])
        future = history.loc[position + 1 : position + settings.tp_lookahead_bars]
        if future.empty:
            results.append(False)
            continue
        if direction == "short":
            hit = entry - float(future["low"].min()) >= tp_distance
        else:
            hit = float(future["high"].max()) - entry >= tp_distance
        results.append(hit)
    return results


def _resolve_direction(signal: dict) -> str:
    direction = str(signal.get("direction") or signal.get("trend_direction") or "long").lower()
    if direction in {"sell", "short", "down", "-1"}:
        return "short"
    return "long"


def _resolve_tp_distance(history: pd.DataFrame, signal: dict) -> float:
    tp_distance = signal.get("tp_distance") or signal.get("tp_pips")
    if tp_distance is not None:
        return float(tp_distance)
    atr_value = signal.get("atr")
    if atr_value is not None:
        return float(atr_value)
    if "atr" in history.columns and history["atr"].notna().any():
        return float(history["atr"].iloc[-1])
    atr_series = _resolve_atr_series(history)
    if atr_series is not None and atr_series.notna().any():
        return float(atr_series.iloc[-1])
    return 0.0


def _build_weights(
    history: pd.DataFrame,
    indices: Iterable[int],
    timestamps: pd.Series | None,
    atr_series: pd.Series | None,
    signal: dict,
    settings: SimilaritySettings,
) -> list[float]:
    weights: list[float] = []
    recent_cutoff = None
    if timestamps is not None:
        latest = timestamps.max()
        if pd.notna(latest):
            recent_cutoff = latest - pd.Timedelta(days=settings.recent_days_boost)

    volatility_regime = None
    if atr_series is not None and atr_series.notna().any():
        median_atr = float(atr_series.median())
        signal_atr = signal.get("atr")
        if signal_atr is not None:
            volatility_regime = "high" if float(signal_atr) >= median_atr else "low"

    for position in indices:
        weight = 1.0
        if timestamps is not None and recent_cutoff is not None:
            timestamp = timestamps.iloc[position]
            if pd.notna(timestamp) and timestamp >= recent_cutoff:
                weight *= settings.recent_weight_boost
        if atr_series is not None and volatility_regime is not None:
            atr_value = atr_series.iloc[position]
            if pd.notna(atr_value):
                current_regime = "high" if float(atr_value) >= float(atr_series.median()) else "low"
                if current_regime == volatility_regime:
                    weight *= settings.volatility_weight_boost
        weights.append(weight)
    return weights
