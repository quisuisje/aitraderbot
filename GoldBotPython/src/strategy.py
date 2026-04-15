"""Skeleton strategy module for template mode.

This file intentionally contains no active indicator- or strategy-based
trade generation logic. It keeps only the contract expected by the rest
of the bot so strategy can be rebuilt from scratch later.
"""
from __future__ import annotations

import traceback
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from .logger import setup_logger

log = setup_logger("Strategy")


@dataclass
class SignalResult:
    """Neutral signal container used by UI/DB/trade manager."""

    direction: Optional[str] = None
    strength: float = 0.0
    active_signals: List[str] = field(default_factory=list)
    atr: float = 0.0
    sl_distance: float = 0.0
    tp_distance: float = 0.0
    entry_price: float = 0.0
    sl_price: float = 0.0
    tp_price: float = 0.0
    details: Dict[str, Any] = field(default_factory=dict)

    # Backward-compatible fields expected by UI and manager code.
    total_score: float = 0.0
    timeframe_scores: Dict[str, float] = field(default_factory=dict)
    session_boost: bool = False
    scalping_signal: bool = False
    swing_sl: float = 0.0
    tp1_price: float = 0.0
    tp2_price: float = 0.0
    h1_score: float = 0.0
    m15_score: float = 0.0
    m5_score: float = 0.0
    m1_score: float = 0.0


# Kept for compatibility (trade_manager chart helpers import these).
def _ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def _rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["high"]
    low = df["low"]
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1 / period, adjust=False).mean()


class GoldStrategy:
    """Template strategy: always returns neutral (no-trade) signal."""

    def __init__(self, config: dict):
        self.config = config or {}

    def reload_config(self, config: dict):
        self.config = config or {}

    def analyze(
        self,
        df_m5: pd.DataFrame,
        df_h1: Optional[pd.DataFrame] = None,
        df_m1: Optional[pd.DataFrame] = None,
        df_m15: Optional[pd.DataFrame] = None,
        df_d1: Optional[pd.DataFrame] = None,
        df_h4: Optional[pd.DataFrame] = None,
        spread: float = 0.0,
        mt5_atr: float = 0.0,
    ) -> SignalResult:
        try:
            result = SignalResult()
            if df_m5 is not None and len(df_m5) > 0:
                result.entry_price = float(df_m5["close"].iloc[-1])
            result.timeframe_scores = {"H1": 0.0, "M15": 0.0, "M5": 0.0, "M1": 0.0}
            result.details.update(
                {
                    "template_mode": True,
                    "filter_reason": "Strateji/indikatör modülü temizlendi. Yeni strateji bekleniyor.",
                }
            )
            return result
        except Exception as exc:
            tb = traceback.format_exc()
            log.error(f"[Strategy] Template analyze hatası: {exc}\n{tb}")
            result = SignalResult()
            result.details["error"] = str(exc)
            result.details["traceback"] = tb
            return result

    def analyze_slow(
        self,
        df_m5: pd.DataFrame,
        df_h1: Optional[pd.DataFrame] = None,
        df_m15: Optional[pd.DataFrame] = None,
        df_d1: Optional[pd.DataFrame] = None,
        df_h4: Optional[pd.DataFrame] = None,
        spread: float = 0.0,
        mt5_atr: float = 0.0,
    ) -> Optional[Dict[str, Any]]:
        return None

    def analyze_fast(
        self,
        df_m1: Optional[pd.DataFrame],
        df_m5: Optional[pd.DataFrame] = None,
        df_d1: Optional[pd.DataFrame] = None,
        df_h4: Optional[pd.DataFrame] = None,
    ) -> SignalResult:
        result = SignalResult()
        result.timeframe_scores = {"H1": 0.0, "M15": 0.0, "M5": 0.0, "M1": 0.0}
        result.details["template_mode"] = True
        result.details["filter_reason"] = "Template strategy active"
        return result
