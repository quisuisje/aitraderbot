from __future__ import annotations

import logging

import pandas as pd

logger = logging.getLogger(__name__)


def is_similar_pattern_successful(df: pd.DataFrame, signal: dict) -> bool:
    """Check if similar historical patterns reached TP with >=80% success.

    Similarity rules:
    - RSI within ±5
    - MACD slope within ±10% of the signal MACD slope
    - Pattern type matches
    """
    if df.empty:
        logger.info("Pattern similarity skipped due to empty history.")
        return False

    history = df.tail(5000).reset_index(drop=True)
    pattern_value = signal.get("candle_pattern") or signal.get("pattern")
    if pattern_value is None:
        logger.info("Pattern similarity skipped due to missing pattern.")
        return False

    rsi_series = _resolve_rsi_series(history)
    macd_series = _resolve_macd_slope_series(history)
    if rsi_series is None or macd_series is None:
        logger.info("Pattern similarity skipped due to missing RSI/MACD data.")
        return False

    signal_rsi = signal.get("rsi")
    signal_macd = signal.get("macd_slope")
    if signal_rsi is None or signal_macd is None:
        logger.info("Pattern similarity skipped due to missing signal RSI/MACD.")
        return False

    rsi_tolerance = float(signal.get("rsi_tolerance", 5.0))
    macd_tolerance = _resolve_macd_tolerance(float(signal_macd))

    pattern_series = _resolve_pattern_series(history)
    if pattern_series is None:
        logger.info("Pattern similarity skipped due to missing pattern history.")
        return False

    mask = pattern_series == pattern_value
    mask &= rsi_series.between(signal_rsi - rsi_tolerance, signal_rsi + rsi_tolerance)
    mask &= macd_series.between(signal_macd - macd_tolerance, signal_macd + macd_tolerance)

    if not mask.any():
        logger.info("Pattern similarity found no matches for validation.")
        return False

    matched = history[mask]
    success_flags = _resolve_tp_results(matched)
    if not success_flags:
        logger.info("Pattern similarity could not resolve TP results.")
        return False

    success_rate = sum(success_flags) / len(success_flags)
    logger.info("Pattern similarity success rate: %.2f", success_rate)
    return success_rate >= 0.8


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
    return 100 - (100 / (1 + rs))


def _resolve_macd_slope_series(history: pd.DataFrame) -> pd.Series | None:
    if "macd_slope" in history.columns:
        return history["macd_slope"].astype(float)
    if "macd_hist" in history.columns:
        return history["macd_hist"].diff().astype(float)
    if "macd" in history.columns:
        return history["macd"].diff().astype(float)
    return None


def _resolve_pattern_series(history: pd.DataFrame) -> pd.Series | None:
    for column in ("candle_pattern", "pattern"):
        if column in history.columns:
            return history[column]
    return None


def _resolve_tp_results(matched: pd.DataFrame) -> list[bool] | None:
    if "tp_hit" in matched.columns:
        return [bool(value) for value in matched["tp_hit"]]
    if "tp_result" in matched.columns:
        return [str(value).lower() == "tp" for value in matched["tp_result"]]
    if "result" in matched.columns:
        return [str(value).lower() == "tp" for value in matched["result"]]
    return None


def _resolve_macd_tolerance(signal_macd: float) -> float:
    base = abs(signal_macd) * 0.10
    return base if base > 0 else 0.0001
