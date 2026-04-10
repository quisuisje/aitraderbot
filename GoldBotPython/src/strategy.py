"""
Trend-Follow + Momentum Strategy for GoldBotPython.

3-Step Entry Logic:
  Step 1 — M5 Supertrend Ana Trend (hard filter):
      M5 Supertrend birincil yön belirleyicidir (period=10, multiplier=2).
      M5 Supertrend BUY → sadece BUY işlem açılır.
      M5 Supertrend SELL → sadece SELL işlem açılır.
      H1 EMA50 ve EMA200 bonus puan kaynağıdır (zorunlu filtre değil).
      Supertrend NONE veya hesaplanamadıysa H1 EMA50'ye dönülür.
      M15 verisi sadece BOS ve HH-HL tespiti için kullanılır.
      Skor: M5 Supertrend +10, H1 EMA50 aynı yönde +3, H1 EMA200 aynı yönde +2 (maks. 15).

  Step 2 — M5 Entry Conditions:
      Core (zorunlu): EMA çaprazı geçmeli (1/3 minimum)
      Bonus (opsiyonel): RSI +5, MACD +12, BB +10 ek puan katar, zorunlu değil
      H1 güçlü trend (EMA50+EMA200 aynı yön) varsa 1/4 yeterli
      BUY için:
        • EMA9 > EMA21 (core)
        • RSI > 40 → +5 bonus puan (işlemi engellemez)
        • MACD histogram pozitif VEYA sıfırı yukarı kesiyor (bonus +12)
        • Fiyat BB orta bandının üzerinde (bonus +10)
      SELL için:
        • EMA9 < EMA21 (core)
        • RSI < 60 → +5 bonus puan (işlemi engellemez)
        • MACD histogram negatif VEYA sıfırı aşağı kesiyor (bonus +12)
        • Fiyat BB orta bandının altında (bonus +10)

  Step 3 — M1 Trigger (dual condition — biri yeterli):
      BUY için:  close > prev_high  VEYA  (close > prev_close AND MACD hist > 0)
      SELL için: close < prev_low   VEYA  (close < prev_close AND MACD hist < 0)
      Log'da hangi koşulun (A/B/A+B) tetiklendiği belirtilir.

SL: Swing tabanlı (ATR destekli).
TP: SL mesafesinin 2 katı (1:2 RR).

Skor dağılımı (maks):
  H1=15 (Supertrend=10, EMA50=+3, EMA200=+2)
  M15=35 (Swing=12, BOS=15, Momentum=8)
  M5=83 (RSI_bonus=5, MACD=12, BB=10, EMA=8, Trendbox=8, HMA=15, Pivot=15, HMA_chg=10)
  M1=10
  Bonus: LiquiditySweep=+10, ATR_Normal=+5, Session_Boost=strength*1.5, BB_Squeeze=+15
  → temel toplam: H1+M15+M5+M1 = maks. 143 puan (bonuslar hariç)
"""
from __future__ import annotations

import traceback
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Any, Tuple, Union

import numpy as np
import pandas as pd

from .logger import setup_logger

log = setup_logger("Strategy")

# BotState — singleton erişimi (circular import olmaz: bot_state → strategy değil)
try:
    from .bot_state import BotState as _BotState
except ImportError:
    _BotState = None


# ---------------------------------------------------------------------------
# Data containers
# ---------------------------------------------------------------------------

@dataclass
class SignalResult:
    """Signal produced by the trend-follow strategy engine."""
    direction: Optional[str] = None        # "BUY", "SELL", or None
    strength: float = 0.0                  # 0-100 (100 = all conditions met)
    active_signals: List[str] = field(default_factory=list)
    atr: float = 0.0
    sl_distance: float = 0.0
    tp_distance: float = 0.0
    entry_price: float = 0.0
    sl_price: float = 0.0
    tp_price: float = 0.0
    details: Dict[str, Any] = field(default_factory=dict)

    # Kept for UI/DB compatibility
    total_score: float = 0.0
    timeframe_scores: Dict[str, float] = field(default_factory=dict)
    session_boost: bool = False
    scalping_signal: bool = False
    swing_sl: float = 0.0
    tp1_price: float = 0.0
    tp2_price: float = 0.0

    # Per-timeframe scores for dashboard progress bars
    h1_score: float = 0.0    # 0-15
    m15_score: float = 0.0   # 0-35
    m5_score: float = 0.0    # 0-35
    m1_score: float = 0.0    # 0-10


# ---------------------------------------------------------------------------
# Indicator helpers
# ---------------------------------------------------------------------------

def _ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def _sma(series: pd.Series, period: int) -> pd.Series:
    return series.rolling(period).mean()


def _rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def _macd(series: pd.Series, fast: int = 12, slow: int = 26,
          signal: int = 9) -> Tuple[pd.Series, pd.Series, pd.Series]:
    ema_fast = _ema(series, fast)
    ema_slow = _ema(series, slow)
    macd_line = ema_fast - ema_slow
    signal_line = _ema(macd_line, signal)
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram


def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["high"]
    low = df["low"]
    prev_close = df["close"].shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / period, adjust=False).mean()


def _bollinger(series: pd.Series, period: int = 20,
               dev: float = 2.0) -> Tuple[pd.Series, pd.Series, pd.Series]:
    mid = _sma(series, period)
    std = series.rolling(period).std()
    return mid + dev * std, mid, mid - dev * std


def _stochastic(df: pd.DataFrame, k_period: int = 14,
                d_period: int = 3,
                slowing: int = 3) -> Tuple[pd.Series, pd.Series]:
    """Stochastic oscillator: returns (%K, %D)."""
    low_min  = df["low"].rolling(k_period).min()
    high_max = df["high"].rolling(k_period).max()
    denom = high_max - low_min
    denom = denom.replace(0, np.nan)
    raw_k = (df["close"] - low_min) / denom * 100
    k = raw_k.rolling(slowing).mean()  # smoothed %K
    d = k.rolling(d_period).mean()     # signal %D
    return k, d


def _cci(df: pd.DataFrame, period: int = 20) -> pd.Series:
    """Commodity Channel Index."""
    tp  = (df["high"] + df["low"] + df["close"]) / 3
    sma = tp.rolling(period).mean()
    mad = tp.rolling(period).apply(lambda x: np.mean(np.abs(x - x.mean())), raw=True)
    mad = mad.replace(0, np.nan)
    return (tp - sma) / (0.015 * mad)


def _supertrend(df: pd.DataFrame, period: int = 10,
                multiplier: float = 2.0) -> pd.Series:
    """
    Supertrend indicator.

    Returns a Series of "BUY" / "SELL" strings aligned to df's index.
    Algorithm:
        ATR  = RMA(TR, period)
        HL2  = (high + low) / 2
        upper_band = HL2 + multiplier * ATR
        lower_band = HL2 - multiplier * ATR
        Trend = BUY  when close > upper_band (price above upper band)
                SELL when close < lower_band  (price below lower band)
        Bands are adjusted (trailing-stop style) each bar.
    """
    high  = df["high"]
    low   = df["low"]
    close = df["close"]

    atr = _atr(df, period)
    hl2 = (high + low) / 2.0

    raw_upper = hl2 + multiplier * atr
    raw_lower = hl2 - multiplier * atr

    n = len(df)
    upper = raw_upper.copy()
    lower = raw_lower.copy()
    trend = pd.Series(["BUY"] * n, index=df.index, dtype=object)

    for i in range(1, n):
        # Adjust upper band: only tighten (never widen) while in SELL
        if raw_upper.iloc[i] < upper.iat[i - 1] or close.iloc[i - 1] > upper.iat[i - 1]:
            upper.iat[i] = raw_upper.iloc[i]
        else:
            upper.iat[i] = upper.iat[i - 1]

        # Adjust lower band: only tighten (never widen) while in BUY
        if raw_lower.iloc[i] > lower.iat[i - 1] or close.iloc[i - 1] < lower.iat[i - 1]:
            lower.iat[i] = raw_lower.iloc[i]
        else:
            lower.iat[i] = lower.iat[i - 1]

        # Determine trend
        prev_trend = trend.iat[i - 1]
        if prev_trend == "SELL" and close.iloc[i] > upper.iat[i]:
            trend.iat[i] = "BUY"
        elif prev_trend == "BUY" and close.iloc[i] < lower.iat[i]:
            trend.iat[i] = "SELL"
        else:
            trend.iloc[i] = prev_trend

    return trend


def _bb_squeeze(series: pd.Series, period: int = 20,
                dev: float = 2.0) -> Tuple[bool, bool]:
    """
    Bollinger Band squeeze detector.

    Returns:
        (in_squeeze, expanding_from_squeeze)
        in_squeeze:              current width is at/near the rolling minimum
        expanding_from_squeeze:  previous bar was in squeeze, current bar is widening
    """
    upper, mid, lower = _bollinger(series, period, dev)
    width = upper - lower

    min_len = period + 5
    if len(width) < min_len or float(width.iloc[-1]) == 0:
        return False, False

    cur_width  = float(width.iloc[-1])
    prev_width = float(width.iloc[-2])
    rolling_min = float(width.iloc[-period:].min())

    # Squeeze: current width within 10 % of the rolling minimum
    in_squeeze = cur_width <= rolling_min * 1.10

    # Expanding: previous bar was squeezed, current bar is widening (≥2 %)
    prev_in_squeeze = prev_width <= rolling_min * 1.15
    expanding = prev_in_squeeze and (cur_width > prev_width * 1.02)

    return in_squeeze, expanding


def _trendbox_dominant_signal(
    df: pd.DataFrame,
    ema_period: int = 34,
    atr_period: int = 14,
    atr_mult: float = 1.6,
    rsi_period: int = 14,
) -> Tuple[str, float, Dict[str, float]]:
    """
    Trendbox-style dominant direction estimator.

    NOTE:
    "Dominant Strategy - Star Of The Market - TRENDBOX" is a proprietary script.
    This function provides an in-house approximation with similar intent:
      - Trend basis: EMA
      - Volatility envelope: ATR channel
      - Momentum confirmation: RSI
    """
    close = df["close"]
    ema = _ema(close, ema_period)
    atr = _atr(df, atr_period)
    rsi = _rsi(close, rsi_period)

    price = float(close.iloc[-1])
    ema_last = float(ema.iloc[-1])
    atr_last = float(atr.iloc[-1]) if not np.isnan(atr.iloc[-1]) else 0.0
    rsi_last = float(rsi.iloc[-1]) if not np.isnan(rsi.iloc[-1]) else 50.0

    upper = ema_last + (atr_last * atr_mult)
    lower = ema_last - (atr_last * atr_mult)

    bullish_votes = 0
    bearish_votes = 0

    # 1) Price location vs EMA
    if price > ema_last:
        bullish_votes += 1
    elif price < ema_last:
        bearish_votes += 1

    # 2) Channel breakout bias
    if price >= upper:
        bullish_votes += 1
    elif price <= lower:
        bearish_votes += 1

    # 3) Momentum (RSI)
    if rsi_last >= 55:
        bullish_votes += 1
    elif rsi_last <= 45:
        bearish_votes += 1

    if bullish_votes > bearish_votes:
        direction = "BUY"
    elif bearish_votes > bullish_votes:
        direction = "SELL"
    else:
        direction = "NONE"

    confidence = abs(bullish_votes - bearish_votes) / 3.0 * 100.0
    meta = {
        "price": round(price, 5),
        "ema": round(ema_last, 5),
        "atr": round(atr_last, 5),
        "upper": round(upper, 5),
        "lower": round(lower, 5),
        "rsi": round(rsi_last, 2),
        "bullish_votes": float(bullish_votes),
        "bearish_votes": float(bearish_votes),
    }
    return direction, confidence, meta


def _swing_low(df: pd.DataFrame, lookback: int = 20) -> float:
    """Highest swing low within the last *lookback* bars. Returns nan if data unavailable."""
    lows = df["low"].values[-lookback:]
    lows = lows[~np.isnan(lows)]   # NaN değerleri filtrele
    if len(lows) < 3:
        return float("nan")
    swings = [
        float(lows[i])
        for i in range(1, len(lows) - 1)
        if lows[i] < lows[i - 1] and lows[i] < lows[i + 1]
    ]
    if swings:
        return max(swings)
    return float(lows.min())


def _swing_high(df: pd.DataFrame, lookback: int = 20) -> float:
    """Lowest swing high within the last *lookback* bars. Returns nan if data unavailable."""
    highs = df["high"].values[-lookback:]
    highs = highs[~np.isnan(highs)]   # NaN değerleri filtrele
    if len(highs) < 3:
        return float("nan")
    swings = [
        float(highs[i])
        for i in range(1, len(highs) - 1)
        if highs[i] > highs[i - 1] and highs[i] > highs[i + 1]
    ]
    if swings:
        return min(swings)
    return float(highs.max())


# ---------------------------------------------------------------------------
# Hull Moving Average helpers
# ---------------------------------------------------------------------------

def _wma(series: pd.Series, period: int) -> pd.Series:
    """Weighted Moving Average."""
    weights = np.arange(1, period + 1, dtype=float)
    return series.rolling(period).apply(
        lambda x: np.dot(x, weights) / weights.sum(), raw=True
    )


def _hma(series: pd.Series, period: int = 20) -> pd.Series:
    """
    Hull Moving Average (HMA).

    HMA = WMA(2*WMA(n/2) − WMA(n), sqrt(n))
    """
    half   = max(period // 2, 1)
    sqrt_p = max(int(period ** 0.5), 1)
    wma_half = _wma(series, half)
    wma_full = _wma(series, period)
    diff = wma_half * 2.0 - wma_full
    return _wma(diff, sqrt_p)


def _calc_hma_pivot(
    df: pd.DataFrame,
    hma_period: int = 20,
    lookback: int = 20,
) -> Tuple[str, bool, str, float, float]:
    """
    HMA yönü ve Dinamik Pivot Kutu hesabı (M5 verisi üzerinde).

    Returns:
        (hma_direction, hma_changed_last3, pivot_zone, pivot_high, pivot_low)

        hma_direction    : "UP" | "DOWN" | "FLAT"
        hma_changed_last3: son 3 mumda yön değişimi olduysa True
        pivot_zone       : "UP"   → fiyat pivot_high üzerinde
                           "DOWN" → fiyat pivot_low altında
                           "RANGE"→ arada
        pivot_high       : son *lookback* mumun en yüksek high'ı
        pivot_low        : son *lookback* mumun en düşük low'u
    """
    close = df["close"]
    high  = df["high"]
    low   = df["low"]

    # --- HMA hesapla ---
    hma_series = _hma(close, hma_period)
    if len(hma_series) < 2 or np.isnan(hma_series.iloc[-1]) or np.isnan(hma_series.iloc[-2]):
        return "FLAT", False, "RANGE", float("nan"), float("nan")

    hma_cur  = float(hma_series.iloc[-1])
    hma_prev = float(hma_series.iloc[-2])

    if hma_cur > hma_prev:
        hma_direction = "UP"
    elif hma_cur < hma_prev:
        hma_direction = "DOWN"
    else:
        hma_direction = "FLAT"

    # --- Son 3 mumda yön değişimi (4 HMA değeri → 3 ardışık fark) ---
    hma_changed = False
    if len(hma_series) >= 4:
        vals = hma_series.iloc[-4:].values
        dirs = []
        for i in range(1, len(vals)):
            if np.isnan(vals[i]) or np.isnan(vals[i - 1]):
                continue
            if vals[i] > vals[i - 1]:
                dirs.append("UP")
            elif vals[i] < vals[i - 1]:
                dirs.append("DOWN")
        unique_dirs = set(dirs)
        hma_changed = len(unique_dirs) > 1  # en az bir yön değişimi

    # --- Pivot Box: son *lookback* mumun high/low ---
    recent = df.tail(lookback)
    pivot_high = float(recent["high"].max())
    pivot_low  = float(recent["low"].min())

    current_price = float(close.iloc[-1])
    if current_price > pivot_high:
        pivot_zone = "UP"
    elif current_price < pivot_low:
        pivot_zone = "DOWN"
    else:
        pivot_zone = "RANGE"

    return hma_direction, hma_changed, pivot_zone, pivot_high, pivot_low


def _detect_m15_swing_structure(df: pd.DataFrame,
                                lookback: int = 50) -> Optional[str]:
    """
    Son *lookback* M15 mumunda HH/HL veya LH/LL yapısı tespit eder.

    Swing high: highs[i] > highs[i-1] AND highs[i] > highs[i+1]
    Swing low : lows[i]  < lows[i-1]  AND lows[i]  < lows[i+1]

    En az 2 swing noktası gereklidir (2 high VEYA 2 low yeterli; kısmi tespit
    yapılır — sadece mevcut çift(ler) ile yön belirlenir).

    Döndürür:
        "BUY"  — HH (son swing high > önceki) VE/VEYA HL (son swing low > önceki)
        "SELL" — LH (son swing high < önceki) VE/VEYA LL (son swing low < önceki)
        None   — yapı tamamlanmadı veya yeterli veri yok
    """
    if df is None or len(df) < lookback + 2:
        return None

    window = df.tail(lookback + 2)
    highs = window["high"].values
    lows  = window["low"].values
    n = len(highs)

    swing_highs = [
        float(highs[i])
        for i in range(1, n - 1)
        if highs[i] > highs[i - 1] and highs[i] > highs[i + 1]
    ]
    swing_lows = [
        float(lows[i])
        for i in range(1, n - 1)
        if lows[i] < lows[i - 1] and lows[i] < lows[i + 1]
    ]

    has_high_pair = len(swing_highs) >= 2
    has_low_pair  = len(swing_lows) >= 2

    # En az bir türde 2 swing noktası gerekli
    if not has_high_pair and not has_low_pair:
        return None

    higher_high: Optional[bool] = None
    higher_low:  Optional[bool] = None
    lower_high:  Optional[bool] = None
    lower_low:   Optional[bool] = None

    if has_high_pair:
        last_sh, prev_sh = swing_highs[-1], swing_highs[-2]
        higher_high = last_sh > prev_sh
        lower_high  = last_sh < prev_sh

    if has_low_pair:
        last_sl, prev_sl = swing_lows[-1], swing_lows[-2]
        higher_low = last_sl > prev_sl
        lower_low  = last_sl < prev_sl

    # İki çift mevcutsa her ikisi de aynı yönü göstermelidir
    if has_high_pair and has_low_pair:
        if higher_high and higher_low:
            return "BUY"
        if lower_high and lower_low:
            return "SELL"
    elif has_high_pair:
        if higher_high:
            return "BUY"
        if lower_high:
            return "SELL"
    else:  # has_low_pair only
        if higher_low:
            return "BUY"
        if lower_low:
            return "SELL"
    return None


# ---------------------------------------------------------------------------
# Main Strategy Engine
# ---------------------------------------------------------------------------

class GoldStrategy:
    """
    Trend-Follow + Momentum strategy for XAUUSD.

    Entry only in H1 EMA50 trend direction.
    M5 conditions must ALL pass before waiting for M1 trigger candle.
    """

    MIN_BARS_H1  = 55    # EMA50 için minimum (EMA200 ve Supertrend opsiyonel)
    MIN_BARS_M15 = 100   # swing tespiti için önerilen M15 bar sayısı
    MIN_BARS_M5  = 35    # enough for EMA21 + BB20 + MACD
    MIN_BARS_M1  = 5     # need at least 2 closed candles

    def __init__(self, config: dict):
        self.config = config or {}
        self._load_params()
        self._prev_tf_scores: Dict[str, float] = {"H1": 0.0, "M15": 0.0, "M5": 0.0, "M1": 0.0}
        # Cache for analyze_slow() results used by analyze_fast()
        self._h1m5_cache: Optional[Dict[str, Any]] = None
        # Last signal time for 30-second cooldown in analyze_fast()
        self._last_signal_time: Optional[datetime] = None

    def _load_params(self):
        """Load/reload all parameters from self.config."""
        strat = self.config.get("strategy", {})
        rsi_cfg = strat.get("rsi", {})

        self.ema_trend     = int(strat.get("ema", {}).get("slow", 50))   # H1 trend EMA
        self.ema_fast      = int(strat.get("ema", {}).get("fast", 9))
        self.ema_medium    = int(strat.get("ema", {}).get("medium", 21))
        self.rsi_period    = int(rsi_cfg.get("period", 14))
        # Entry RSI bounds: BUY için RSI > rsi_low, SELL için RSI < rsi_high
        self.rsi_low       = int(rsi_cfg.get("entry_low", 35))
        self.rsi_high      = int(rsi_cfg.get("entry_high", 65))
        self.macd_fast     = int(strat.get("macd", {}).get("fast", 12))
        self.macd_slow     = int(strat.get("macd", {}).get("slow", 26))
        self.macd_signal   = int(strat.get("macd", {}).get("signal", 9))
        self.bb_period     = int(strat.get("bollinger", {}).get("period", 20))
        self.bb_dev        = float(strat.get("bollinger", {}).get("deviation", 2.0))
        self.atr_period    = int(strat.get("atr", {}).get("period", 14))
        self.atr_sl_mult   = float(strat.get("atr", {}).get("sl_multiplier", 2.2))
        self.rr_ratio      = float(strat.get("min_rr", 2.0))
        self.sl_lookback   = int(strat.get("smart_sl", {}).get("lookback", 20))

        sf = strat.get("spread_filter", {})
        self.max_spread    = float(sf.get("max_spread_points", 150))

        vf = strat.get("volatility_filter", {})
        self.atr_max_multiplier = float(vf.get("atr_max_multiplier", 2.0))
        self.atr_min_multiplier = float(vf.get("atr_min_multiplier", 0.5))

        self.liquidity_sweep_enabled = bool(strat.get("liquidity_sweep_enabled", True))
        self.min_score = float(strat.get("min_score", 55.0))
        self.cooldown_seconds = float(strat.get("cooldown_seconds", 30.0))

        # Supertrend params — config'den oku (varsayılan: period=10, multiplier=3.0)
        self.supertrend_period = int(strat.get("supertrend_period", 10))
        self.supertrend_multiplier = float(strat.get("supertrend_multiplier", 3.0))

        # BOS ve HH-HL lookback — config'den oku
        self.bos_lookback = int(strat.get("bos_lookback", 10))

    def reload_config(self, config: dict):
        """Hot-reload all strategy parameters without restarting."""
        self.config = config or {}
        self._load_params()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def analyze(self,
                df_m5: pd.DataFrame,
                df_h1: Optional[pd.DataFrame] = None,
                df_m1: Optional[pd.DataFrame] = None,
                df_m15: Optional[pd.DataFrame] = None,   # kept for signature compat
                df_d1: Optional[pd.DataFrame] = None,
                df_h4: Optional[pd.DataFrame] = None,
                spread: float = 0.0,
                mt5_atr: float = 0.0) -> SignalResult:
        """
        Run 3-step strategy analysis.

        Returns SignalResult with direction set only when ALL 3 steps pass.
        Never raises — catches all exceptions, logs them, and returns an empty SignalResult.
        """
        try:
            # --- Session opening filter (UTC+3 Türkiye saati) ---
            blocked, block_reason = self._is_session_opening_blocked()
            if blocked:
                log.info(
                    f"[SessionFilter] Seans açılış filtresi aktif, işlem açılmıyor "
                    f"({block_reason} yakın)"
                )
                result = SignalResult()
                result.details["filter_reason"] = (
                    f"Seans açılış filtresi aktif ({block_reason} yakın)"
                )
                return result

            return self._analyze_inner(
                df_m5=df_m5, df_h1=df_h1, df_m1=df_m1, df_m15=df_m15,
                df_d1=df_d1, df_h4=df_h4,
                spread=spread, mt5_atr=mt5_atr,
            )
        except Exception as exc:
            tb = traceback.format_exc()
            log.error(
                f"[Strategy] Beklenmeyen hata — analiz iptal edildi: {exc}\n{tb}"
            )
            result = SignalResult()
            result.details["error"] = str(exc)
            result.details["traceback"] = tb
            return result

    def analyze_slow(self,
                     df_m5: pd.DataFrame,
                     df_h1: Optional[pd.DataFrame] = None,
                     df_m15: Optional[pd.DataFrame] = None,
                     df_d1: Optional[pd.DataFrame] = None,
                     df_h4: Optional[pd.DataFrame] = None,
                     spread: float = 0.0,
                     mt5_atr: float = 0.0) -> Optional[Dict[str, Any]]:
        """
        H1 + M5 yavaş analiz (her M5 kapanışında bir kez çağrılır).

        Sonucu self._h1m5_cache dict'ine kaydeder:
          {trend, m5_ok, score, sl, tp, direction, timestamp}

        Cache geçerliyse dict döner, analiz başarısızsa None döner.
        """
        try:
            # --- Session filter ---
            blocked, block_reason = self._is_session_opening_blocked()
            if blocked:
                log.info(
                    f"[analyze_slow] Seans filtresi aktif, cache güncellenmedi "
                    f"({block_reason} yakın)"
                )
                self._h1m5_cache = None
                return None

            # --- Veri yeterliliği ---
            if df_m5 is None or len(df_m5) < self.MIN_BARS_M5:
                bars = len(df_m5) if df_m5 is not None else 0
                log.info(f"[analyze_slow] Yetersiz M5 verisi: {bars} < {self.MIN_BARS_M5}")
                self._h1m5_cache = None
                return None

            # --- Spread filter ---
            if spread > 0 and spread > self.max_spread:
                log.info(f"[analyze_slow] SPREAD BLOCKED: {spread:.0f} > {self.max_spread:.0f}")
                self._h1m5_cache = None
                return None

            # --- ATR ---
            atr_series = _atr(df_m5, self.atr_period)
            local_atr = float(atr_series.iloc[-1])
            if mt5_atr > 0:
                current_atr = mt5_atr
            elif not np.isnan(local_atr) and local_atr > 0:
                current_atr = local_atr
            else:
                log.warning("[analyze_slow] ATR hesaplanamadı — cache güncellenmedi")
                self._h1m5_cache = None
                return None

            if self.config:
                self.config["_last_atr"] = current_atr

            # --- ATR volatilite filtresi (session opening block ile birlikte çalışır) ---
            atr_blocked, atr_reason = self._check_atr_volatility_filter(atr_series, current_atr)
            if atr_blocked:
                log.info(f"[analyze_slow] ATR volatilite filtresi: {atr_reason} — cache güncellenmedi")
                self._h1m5_cache = None
                return None

            # --- Step 1: M5 Supertrend → ana trend ---
            h1_trend, h1_score, h1_strong = self._h1_trend(df_h1, df_m15, df_m5)
            if h1_trend is None:
                n_h1  = len(df_h1)  if df_h1  is not None else 0
                n_m15 = len(df_m15) if df_m15 is not None else 0
                log.info(
                    f"[analyze_slow] Trend belirlenemedi — "
                    f"M15 veri sayısı: {n_m15}, H1 veri sayısı: {n_h1}, "
                    f"EMA50 için {self.ema_trend + 5} lazım — cache güncellenmedi"
                )
                self._h1m5_cache = None
                return None

            log.info(f"[analyze_slow/Step1] trend={h1_trend}, h1_score={h1_score:.0f}/15")

            self._prev_tf_scores["H1"] = h1_score

            m15_score = 0.0
            if df_m15 is not None and len(df_m15) > 0:
                m15_score, _m15_blocked = self._m15_score(df_m15, h1_trend)
                self._prev_tf_scores["M15"] = m15_score
            else:
                m15_score = self._prev_tf_scores.get("M15", 0.0)

            # --- Step 2: M5 conditions ---
            m5_ok, _, m5_details = self._m5_conditions(df_m5, h1_trend, h1_strong)
            m5_score = m5_details.get("m5_score", 0.0)  # maks. 35

            self._prev_tf_scores["M5"] = m5_score

            log.info(
                f"[analyze_slow/Step2] M5 {'PASS' if m5_ok else 'FAIL'} "
                f"score={m5_score:.1f}/35"
            )

            # --- SL/TP (sadece m5_ok ise anlamlı) ---
            current_price = float(df_m5["close"].iloc[-1])
            sl_price = 0.0
            tp_price = 0.0
            sl_dist = 0.0
            tp_dist = 0.0

            if m5_ok:
                if h1_trend == "BUY":
                    swing_sl = _swing_low(df_m5, self.sl_lookback)
                    # NaN koruması: swing bulunamazsa ATR tabanlı mesafeyi kullan
                    min_dist = current_atr * self.atr_sl_mult
                    if np.isnan(swing_sl):
                        sl_dist = min_dist
                        swing_sl = current_price - sl_dist
                    else:
                        sl_dist = current_price - swing_sl
                        if sl_dist < min_dist:
                            sl_dist = min_dist
                            swing_sl = current_price - sl_dist
                    sl_price = swing_sl
                else:
                    swing_sl = _swing_high(df_m5, self.sl_lookback)
                    min_dist = current_atr * self.atr_sl_mult
                    if np.isnan(swing_sl):
                        sl_dist = min_dist
                        swing_sl = current_price + sl_dist
                    else:
                        sl_dist = swing_sl - current_price
                        if sl_dist < min_dist:
                            sl_dist = min_dist
                            swing_sl = current_price + sl_dist
                    sl_price = swing_sl

                tp_dist = sl_dist * self.rr_ratio
                if h1_trend == "BUY":
                    tp_price = current_price + tp_dist
                else:
                    tp_price = current_price - tp_dist

            total_score = h1_score + m15_score + m5_score

            # ------------------------------------------------------------------
            # Potansiyel Tepe / Dip tespiti (HMA, RSI, BB tabanlı)
            # ------------------------------------------------------------------
            pot_top, pot_bottom, hma_dir, t_box, hma_val = self._detect_peak_bottom(
                df_m5, current_atr
            )

            if pot_top:
                log.warning(
                    f"[analyze_slow] *** POTANSİYEL TEPE tespit edildi *** "
                    f"(RSI yüksek, fiyat BB üst bandına yakın, HMA yavaşlıyor) — "
                    f"BUY sinyali engellendi"
                )
            if pot_bottom:
                log.warning(
                    f"[analyze_slow] *** POTANSİYEL DİP tespit edildi *** "
                    f"(RSI düşük, fiyat BB alt bandına yakın, HMA yavaşlıyor) — "
                    f"SELL sinyali engellendi"
                )

            # Kutu içi HMA dokunuş sinyali
            hma_touch = self._detect_hma_touch_signal(df_m5, current_atr, t_box)
            if hma_touch:
                log.info(
                    f"[analyze_slow] Kutu içi HMA dokunuş sinyali: {hma_touch} "
                    f"(trend_box={t_box})"
                )

            # BotState güncelle
            if _BotState is not None:
                try:
                    _BotState.get().update_peak_detection({
                        "potential_top":    pot_top,
                        "potential_bottom": pot_bottom,
                        "trend_box":        t_box,
                        "hma_direction":    hma_dir,
                        "hma_value":        hma_val,
                    })
                except Exception as _bs_exc:
                    log.debug(f"[analyze_slow] BotState güncelleme hatası: {_bs_exc}")

            self._h1m5_cache = {
                "trend":     h1_trend,
                "direction": h1_trend,
                "m5_ok":     m5_ok,
                "score":     round(total_score, 2),
                "sl":        round(sl_price, 5),
                "tp":        round(tp_price, 5),
                "sl_dist":   round(sl_dist, 5),
                "tp_dist":   round(tp_dist, 5),
                "atr":       round(current_atr, 5),
                "entry_price": round(current_price, 5),
                "h1_score":  h1_score,
                "m15_score": m15_score,
                "m5_score":  m5_score,
                "m5_details": m5_details,
                "df_d1":     df_d1,
                "df_h4":     df_h4,
                "df_m5":     df_m5,
                "timestamp": datetime.now(),
                # Peak / Bottom detection sonuçları (analyze_fast tarafından kullanılır)
                "potential_top":    pot_top,
                "potential_bottom": pot_bottom,
                "trend_box":        t_box,
                "hma_direction":    hma_dir,
                "hma_value":        hma_val,
                "hma_touch_signal": hma_touch,
            }
            log.info(
                f"[analyze_slow] Cache güncellendi: trend={h1_trend}, "
                f"m5_ok={m5_ok}, score={total_score:.1f} "
                f"pot_top={pot_top} pot_bottom={pot_bottom} "
                f"trend_box={t_box} hma_dir={hma_dir}"
            )
            return self._h1m5_cache

        except Exception as exc:
            tb = traceback.format_exc()
            log.error(f"[analyze_slow] Hata: {exc}\n{tb}")
            self._h1m5_cache = None
            return None

    def analyze_fast(self,
                     df_m1: Optional[pd.DataFrame],
                     df_m5: Optional[pd.DataFrame] = None,
                     df_d1: Optional[pd.DataFrame] = None,
                     df_h4: Optional[pd.DataFrame] = None) -> SignalResult:
        """
        M1 hızlı tetik kontrolü (her M1 kapanışında veya tick'te çağrılır).

        self._h1m5_cache kullanır; cache geçersizse veya m5_ok=False ise
        boş SignalResult döner.

        Tetik koşulları:
          BUY  A: price > prev_m1_high
          BUY  B: price > prev_m1_close VE RSI>50 VE MACD_hist>0
          SELL A: price < prev_m1_low
          SELL B: price < prev_m1_close VE RSI<50 VE MACD_hist<0

        30 saniyelik cooldown uygulanır.
        """
        result = SignalResult()

        # --- Cache kontrolü ---
        if self._h1m5_cache is None:
            result.details["filter_reason"] = "analyze_slow cache boş — önce analyze_slow() çağırın"
            return result

        cache = self._h1m5_cache

        if not cache.get("m5_ok", False):
            result.details["filter_reason"] = "M5 koşulları sağlanmadı (analyze_slow cache)"
            result.total_score = cache.get("score", 0.0)
            result.strength = result.total_score
            return result

        # --- M1 veri kontrolü ---
        if df_m1 is None or len(df_m1) < self.MIN_BARS_M1:
            bars = len(df_m1) if df_m1 is not None else 0
            result.details["filter_reason"] = f"Yetersiz M1 verisi: {bars} < {self.MIN_BARS_M1}"
            return result

        trend = cache["trend"]

        # --- Potansiyel Tepe / Dip bloklaması ---
        if trend == "BUY" and cache.get("potential_top", False):
            log.info(
                "[analyze_fast] POTANSİYEL TEPE aktif — BUY işlem açılmıyor"
            )
            result.details["filter_reason"] = "POTANSİYEL TEPE — BUY işlem açılmıyor"
            result.total_score = cache.get("score", 0.0)
            result.strength    = result.total_score
            return result

        if trend == "SELL" and cache.get("potential_bottom", False):
            log.info(
                "[analyze_fast] POTANSİYEL DİP aktif — SELL işlem açılmıyor"
            )
            result.details["filter_reason"] = "POTANSİYEL DİP — SELL işlem açılmıyor"
            result.total_score = cache.get("score", 0.0)
            result.strength    = result.total_score
            return result

        # --- M1 indikatörler ---
        try:
            last_close = float(df_m1["close"].iloc[-1])
            prev_close = float(df_m1["close"].iloc[-2])
            prev_high  = float(df_m1["high"].iloc[-2])
            prev_low   = float(df_m1["low"].iloc[-2])
        except Exception as exc:
            result.details["filter_reason"] = f"M1 veri hatası: {exc}"
            return result

        if any(np.isnan(v) for v in [last_close, prev_close, prev_high, prev_low]):
            result.details["filter_reason"] = "M1 veri NaN"
            return result

        try:
            rsi_series = _rsi(df_m1["close"], self.rsi_period)
            _, _, hist_series = _macd(
                df_m1["close"], self.macd_fast, self.macd_slow, self.macd_signal
            )
            m1_rsi  = float(rsi_series.iloc[-1])
            m1_hist = float(hist_series.iloc[-1]) if not np.isnan(hist_series.iloc[-1]) else 0.0
        except Exception:
            m1_rsi  = float("nan")
            m1_hist = 0.0

        rsi_valid = not np.isnan(m1_rsi)

        rsi_str = f"{m1_rsi:.1f}" if rsi_valid else "N/A"

        # --- Tetik koşulları ---
        if trend == "BUY":
            cond_a = last_close > prev_high
            # RSI koşulu kaldırıldı — sadece close > prev_close yeterli
            cond_b = last_close > prev_close and m1_hist > 0
            triggered = cond_a or cond_b
            if triggered:
                if cond_a and cond_b:
                    trigger_label = (
                        f"A+B: close({last_close:.2f})>prev_high({prev_high:.2f}) "
                        f"& close>prev_close MACD_hist={m1_hist:.5f}>0 (RSI={rsi_str})"
                    )
                elif cond_a:
                    trigger_label = f"A: close({last_close:.2f})>prev_high({prev_high:.2f})"
                else:
                    trigger_label = (
                        f"B: close({last_close:.2f})>prev_close({prev_close:.2f}), "
                        f"MACD_hist={m1_hist:.5f}>0 (RSI={rsi_str})"
                    )
            else:
                trigger_label = (
                    f"MISS — close({last_close:.2f}) prev_high({prev_high:.2f}) "
                    f"prev_close({prev_close:.2f}) RSI={rsi_str} MACD_hist={m1_hist:.5f}"
                )
        else:  # SELL
            cond_a = last_close < prev_low
            # RSI koşulu kaldırıldı — sadece close < prev_close yeterli
            cond_b = last_close < prev_close and m1_hist < 0
            triggered = cond_a or cond_b
            if triggered:
                if cond_a and cond_b:
                    trigger_label = (
                        f"A+B: close({last_close:.2f})<prev_low({prev_low:.2f}) "
                        f"& close<prev_close MACD_hist={m1_hist:.5f}<0 (RSI={rsi_str})"
                    )
                elif cond_a:
                    trigger_label = f"A: close({last_close:.2f})<prev_low({prev_low:.2f})"
                else:
                    trigger_label = (
                        f"B: close({last_close:.2f})<prev_close({prev_close:.2f}), "
                        f"MACD_hist={m1_hist:.5f}<0 (RSI={rsi_str})"
                    )
            else:
                trigger_label = (
                    f"MISS — close({last_close:.2f}) prev_low({prev_low:.2f}) "
                    f"prev_close({prev_close:.2f}) RSI={rsi_str} MACD_hist={m1_hist:.5f}"
                )

        log.info(f"[analyze_fast/M1] trend={trend} trigger={'PASS' if triggered else 'FAIL'}: {trigger_label}")

        if not triggered:
            result.details["filter_reason"] = f"M1 tetik ateşlenmedi ({trigger_label})"
            result.total_score = cache.get("score", 0.0)
            result.strength = result.total_score
            return result

        # --- Cooldown kontrolü ---
        now = datetime.now()
        if self._last_signal_time is not None:
            elapsed = (now - self._last_signal_time).total_seconds()
            if elapsed < self.cooldown_seconds:
                remaining = self.cooldown_seconds - elapsed
                log.info(
                    f"[analyze_fast] Cooldown aktif — son sinyalden {elapsed:.1f}s geçti, "
                    f"{remaining:.1f}s daha bekleniyor"
                )
                result.details["filter_reason"] = (
                    f"Cooldown: {remaining:.1f}s kaldı ({self.cooldown_seconds:.0f}s limit)"
                )
                result.total_score = cache.get("score", 0.0)
                result.strength = result.total_score
                return result

        # --- Sinyal üret ---
        self._last_signal_time = now

        m1_score = 10.0
        self._prev_tf_scores["M1"] = m1_score
        log.info(f"[analyze_fast/M1] Trigger PASS → +10 puan eklendi (m1_score={m1_score:.0f})")

        total_score = cache.get("score", 0.0) + m1_score

        result.direction   = trend
        result.entry_price = cache.get("entry_price", round(last_close, 5))
        result.atr         = cache.get("atr", 0.0)
        result.sl_price    = cache.get("sl", 0.0)
        result.tp_price    = cache.get("tp", 0.0)
        result.sl_distance = cache.get("sl_dist", 0.0)
        result.tp_distance = cache.get("tp_dist", 0.0)
        result.swing_sl    = cache.get("sl", 0.0)
        result.total_score = round(total_score, 2)
        result.strength    = result.total_score
        result.h1_score    = cache.get("h1_score", 0.0)
        result.m15_score   = cache.get("m15_score", 0.0)
        result.m5_score    = cache.get("m5_score", 0.0)
        result.m1_score    = m1_score
        result.timeframe_scores = {
            "H1":  cache.get("h1_score", 0.0),
            "M15": cache.get("m15_score", 0.0),
            "M5":  cache.get("m5_score", 0.0),
            "M1":  m1_score,
        }
        result.active_signals = [f"H1_{trend}", "M1_Trigger"]
        result.details.update({
            "h1_trend":     trend,
            "m1_trigger":   trigger_label,
            "cache_ts":     str(cache.get("timestamp", "")),
        })

        # --- Ekstra Bonus: Likidite sweep tespiti → +10 puan ---
        _df_m5 = df_m5 if df_m5 is not None else cache.get("df_m5")
        _df_d1 = df_d1 if df_d1 is not None else cache.get("df_d1")
        _df_h4 = df_h4 if df_h4 is not None else cache.get("df_h4")
        if _df_m5 is not None:
            sweep_detected, sweep_msg = self._detect_liquidity_sweep(
                _df_d1, _df_h4, _df_m5, trend
            )
            if sweep_detected:
                log.info(f"[LiquiditySweep] {sweep_msg}")
                result.total_score = round(result.total_score + 10.0, 2)
                result.strength    = min(result.strength + 10.0, 150.0)
                result.active_signals.append("Liquidity_Sweep")
                result.details["liquidity_sweep"] = sweep_msg

            # --- Ekstra Bonus: ATR normal aralıkta (0.5x – 1.5x ort.) → +5 puan ---
            try:
                _atr_series = _atr(_df_m5, self.atr_period)
                _cur_atr = cache.get("atr", 0.0)
                _ATR_BONUS_LOOKBACK = 20
                if _cur_atr > 0 and len(_atr_series) >= _ATR_BONUS_LOOKBACK:
                    _avg_atr = float(_atr_series.iloc[-_ATR_BONUS_LOOKBACK:].mean())
                    if _avg_atr > 0 and not np.isnan(_avg_atr):
                        _atr_ratio = _cur_atr / _avg_atr
                        if 0.5 <= _atr_ratio <= 1.5:
                            result.total_score = round(result.total_score + 5.0, 2)
                            result.strength    = min(result.strength + 5.0, 150.0)
                            result.active_signals.append("ATR_Normal_Range")
                            log.info(
                                f"[ATR] Normal aralık bonusu: ATR/ort={_atr_ratio:.2f} → +5 puan"
                            )
            except Exception as _exc:
                log.debug(f"[analyze_fast] ATR bonus hesaplama hatası: {_exc}")

        # --- Skor eşik kontrolü ---
        if result.total_score < self.min_score:
            log.info(
                f"[Score] Skor yetersiz: {result.total_score:.1f} < {self.min_score:.0f} "
                f"— işlem açılmıyor"
            )
            result.direction = None
            result.details["filter_reason"] = (
                f"Skor yetersiz ({result.total_score:.1f} < {self.min_score:.0f})"
            )
            return result

        if result.total_score >= 85.0:
            log.info(f"[Score] GÜÇLÜ SİNYAL: skor={result.total_score:.1f}")

        log.info(
            f"[analyze_fast] SİNYAL: {trend} | "
            f"entry={result.entry_price:.2f} SL={result.sl_price:.2f} "
            f"TP={result.tp_price:.2f} | score={result.total_score:.1f}"
        )
        return result

    def _analyze_inner(self,
                       df_m5: pd.DataFrame,
                       df_h1=None,
                       df_m1=None,
                       df_m15=None,
                       df_d1=None,
                       df_h4=None,
                       spread: float = 0.0,
                       mt5_atr: float = 0.0) -> SignalResult:
        """Internal implementation — called by analyze() which handles all exceptions."""
        result = SignalResult()
        # Initialise dashboard-visible signal fields (updated as analysis progresses)
        result.details.update({
            "h1_trend":               "NONE",
            "m15_structure":          "NONE",
            "atr_status":             "NORMAL",
            "supertrend":             "NONE",
            "trendbox_dominant":      "NONE",
            "liquidity_sweep_detected": False,
        })

        # --- Basic data guard ---
        if df_m5 is None or len(df_m5) < self.MIN_BARS_M5:
            bars = len(df_m5) if df_m5 is not None else 0
            log.info(f"[Strategy] NO SIGNAL — insufficient M5 bars: {bars} < {self.MIN_BARS_M5}")
            result.details["filter_reason"] = "Not enough M5 bars"
            return result

        current_price = float(df_m5["close"].iloc[-1])
        result.entry_price = round(current_price, 5)

        # --- Spread filter ---
        if spread > 0 and spread > self.max_spread:
            log.info(f"[Strategy] SPREAD BLOCKED: {spread:.0f} > {self.max_spread:.0f}")
            result.details["filter_reason"] = f"Spread too high: {spread:.0f}"
            return result

        # --- ATR: MT5'ten gelen değer önceliklidir; yoksa lokal hesaplamaya fallback ---
        atr_series = _atr(df_m5, self.atr_period)
        local_atr = float(atr_series.iloc[-1])

        if mt5_atr > 0:
            current_atr = mt5_atr
            log.debug(f"[Strategy] ATR: MT5 kaynaklı kullanılıyor ({mt5_atr:.5f})")
        elif not np.isnan(local_atr) and local_atr > 0:
            current_atr = local_atr
            log.debug(f"[Strategy] ATR: lokal hesaplama kullanılıyor ({local_atr:.5f})")
        else:
            log.warning("[Strategy] ATR unavailable (MT5 ve lokal ikisi de geçersiz)")
            result.details["filter_reason"] = "ATR unavailable"
            return result

        result.atr = round(current_atr, 5)
        if self.config:
            self.config["_last_atr"] = current_atr

        # --- M5 Supertrend (dashboard badge — config params) ---
        try:
            st_vals = _supertrend(
                df_m5,
                period=self.supertrend_period,
                multiplier=self.supertrend_multiplier,
            )
            result.details["supertrend"] = str(st_vals.iloc[-1])
        except Exception:
            pass

        # --- ATR volatilite filtresi (session opening block ile birlikte çalışır) ---
        atr_blocked, atr_reason = self._check_atr_volatility_filter(atr_series, current_atr)
        if atr_blocked:
            log.info(f"[Strategy] ATR volatilite filtresi aktif, işlem açılmıyor: {atr_reason}")
            result.details["atr_status"] = "HIGH" if "yüksek" in atr_reason.lower() else "LOW"
            result.details["filter_reason"] = atr_reason
            return result
        result.details["atr_status"] = "NORMAL"

        # ------------------------------------------------------------------
        # STEP 1 — M5 Supertrend → ana trend (hard filter)
        # ------------------------------------------------------------------
        h1_trend, h1_score, h1_strong = self._h1_trend(df_h1, df_m15, df_m5)
        if h1_trend is None:
            n_h1  = len(df_h1)  if df_h1  is not None else 0
            n_m15 = len(df_m15) if df_m15 is not None else 0
            log.info(
                f"[Strategy] NO SIGNAL — Ana trend belirlenemedi: "
                f"M15 veri sayısı: {n_m15}, H1 veri sayısı: {n_h1}, "
                f"EMA50 için {self.ema_trend + 5} lazım"
            )
            result.details["filter_reason"] = (
                f"Ana trend undetermined — M15 veri sayısı: {n_m15}, "
                f"H1 veri sayısı: {n_h1}"
            )
            result.timeframe_scores = {"H1": 0.0, "M15": 0.0, "M5": 0.0, "M1": 0.0}
            return result

        log.info(f"[Step1] trend={h1_trend}, h1_score={h1_score:.0f}/15")

        result.h1_score = h1_score
        self._prev_tf_scores["H1"] = h1_score
        result.details["h1_trend"] = h1_trend

        # M15 skoru: 0-35 puan (H1 trend yönüne göre bağımsız hesaplanır)
        if df_m15 is not None and len(df_m15) > 0:
            m15_score, _m15_blocked = self._m15_score(df_m15, h1_trend)
            self._prev_tf_scores["M15"] = m15_score
            # M15 swing structure for dashboard
            try:
                _sw = _detect_m15_swing_structure(df_m15, lookback=50)
                result.details["m15_structure"] = (
                    "HH-HL" if _sw == "BUY" else ("LH-LL" if _sw == "SELL" else "NONE")
                )
            except Exception:
                pass
            # M15 artık engelleyici değil — sadece bonus puan kaynağı
        else:
            log.warning("[Strategy] M15 verisi boş — önceki skor kullanılıyor")
            m15_score = self._prev_tf_scores.get("M15", 0.0)
        result.m15_score = m15_score

        # ------------------------------------------------------------------
        # STEP 2 — M5 Entry Conditions (all must pass)
        # ------------------------------------------------------------------
        m5_ok, m5_signals, m5_details = self._m5_conditions(df_m5, h1_trend, h1_strong)
        if m5_ok:
            log.info("[Step2] M5 conditions PASS ✓ → Step3 M1 trigger kontrol ediliyor...")
        else:
            fail_reasons = m5_details.get('m5_failed', [])
            if len(fail_reasons) > 0:
                log.info(f"[Step2] M5 conditions FAIL ✗ — başarısız: {fail_reasons}")
            else:
                log.info("[Step2] M5 conditions FAIL ✗ — nedenler belirlenemedi")

        m5_score = m5_details.get("m5_score", 0.0)  # maks. 35
        result.m5_score = m5_score
        self._prev_tf_scores["M5"] = m5_score
        result.timeframe_scores = {
            "H1":  h1_score,
            "M15": m15_score,
            "M5":  m5_score,
            "M1":  0.0,
        }
        result.details.update({
            "h1_trend": h1_trend,
            "m5_pass":  m5_ok,
            "m5_signals": m5_signals,
            **m5_details,
        })

        # ------------------------------------------------------------------
        # Potansiyel Tepe / Dip tespiti — M5 koşulları değerlendirildikten sonra
        # ------------------------------------------------------------------
        try:
            _pot_top, _pot_bottom, _hma_dir, _t_box, _hma_val = self._detect_peak_bottom(
                df_m5, current_atr
            )

            if _pot_top:
                log.warning(
                    "[_analyze_inner] *** POTANSİYEL TEPE tespit edildi *** "
                    "(RSI yüksek, fiyat BB üst bandına yakın, HMA yavaşlıyor)"
                )
            if _pot_bottom:
                log.warning(
                    "[_analyze_inner] *** POTANSİYEL DİP tespit edildi *** "
                    "(RSI düşük, fiyat BB alt bandına yakın, HMA yavaşlıyor)"
                )

            # Kutu içi HMA dokunuş sinyali
            _hma_touch = self._detect_hma_touch_signal(df_m5, current_atr, _t_box)
            if _hma_touch:
                log.info(
                    f"[_analyze_inner] Kutu içi HMA dokunuş sinyali: {_hma_touch} "
                    f"(trend_box={_t_box})"
                )
                result.active_signals.append(f"HMA_Touch_{_hma_touch}")

            # BotState güncelle
            if _BotState is not None:
                try:
                    _BotState.get().update_peak_detection({
                        "potential_top":    _pot_top,
                        "potential_bottom": _pot_bottom,
                        "trend_box":        _t_box,
                        "hma_direction":    _hma_dir,
                        "hma_value":        _hma_val,
                    })
                except Exception as _bs_exc:
                    log.debug(f"[_analyze_inner] BotState güncelleme hatası: {_bs_exc}")

            result.details.update({
                "potential_top":    _pot_top,
                "potential_bottom": _pot_bottom,
                "trend_box":        _t_box,
                "hma_direction":    _hma_dir,
                "hma_value":        round(_hma_val, 5),
                "hma_touch_signal": _hma_touch,
            })

            # POTANSİYEL TEPE aktifken BUY, POTANSİYEL DİP aktifken SELL engelle
            if h1_trend == "BUY" and _pot_top:
                log.info("[_analyze_inner] POTANSİYEL TEPE — BUY işlem açılmıyor")
                result.details["filter_reason"] = "POTANSİYEL TEPE — BUY işlem açılmıyor"
                result.total_score = h1_score + m15_score + m5_score
                result.strength    = result.total_score
                result.active_signals = [f"H1_{h1_trend}"] + m5_signals
                return result

            if h1_trend == "SELL" and _pot_bottom:
                log.info("[_analyze_inner] POTANSİYEL DİP — SELL işlem açılmıyor")
                result.details["filter_reason"] = "POTANSİYEL DİP — SELL işlem açılmıyor"
                result.total_score = h1_score + m15_score + m5_score
                result.strength    = result.total_score
                result.active_signals = [f"H1_{h1_trend}"] + m5_signals
                return result

        except Exception as _pd_exc:
            log.debug(f"[_analyze_inner] Peak/Bottom tespit hatası: {_pd_exc}")

        if not m5_ok:
            reason = f"M5 conditions not met for {h1_trend}: {m5_signals}"
            result.details["filter_reason"] = reason
            result.total_score = h1_score + m15_score + m5_score
            result.strength    = result.total_score
            result.active_signals = [f"H1_{h1_trend}"] + m5_signals
            return result

        # ------------------------------------------------------------------
        # STEP 3 — M1 Trigger (breakout of previous candle)
        # ------------------------------------------------------------------
        m1_ok, m1_detail = self._m1_trigger(df_m1, h1_trend)
        log.info(f"[Step3] M1 trigger {'PASS' if m1_ok else 'FAIL'}: {m1_detail}")

        m1_score = 10.0 if m1_ok else 0.0
        result.timeframe_scores["M1"] = m1_score
        result.m1_score = m1_score
        self._prev_tf_scores["M1"] = m1_score
        result.details["m1_trigger"] = m1_detail
        result.active_signals = [f"H1_{h1_trend}"] + m5_signals

        if not m1_ok:
            reason = f"M1 trigger not fired yet ({m1_detail})"
            result.details["filter_reason"] = reason
            result.total_score = h1_score + m15_score + m5_score
            result.strength    = result.total_score
            return result

        # ------------------------------------------------------------------
        # ALL STEPS PASSED — build trade levels
        # ------------------------------------------------------------------
        result.active_signals.append("M1_Trigger")
        direction = h1_trend

        # SL: swing-based, ATR-backed minimum — NaN koruması ile
        if direction == "BUY":
            swing_sl = _swing_low(df_m5, self.sl_lookback)
            min_dist = current_atr * self.atr_sl_mult
            if np.isnan(swing_sl):
                sl_dist  = min_dist
                swing_sl = current_price - sl_dist
            else:
                sl_dist  = current_price - swing_sl
                if sl_dist < min_dist:
                    sl_dist  = min_dist
                    swing_sl = current_price - sl_dist
            sl_price = swing_sl
        else:
            swing_sl = _swing_high(df_m5, self.sl_lookback)
            min_dist = current_atr * self.atr_sl_mult
            if np.isnan(swing_sl):
                sl_dist  = min_dist
                swing_sl = current_price + sl_dist
            else:
                sl_dist  = swing_sl - current_price
                if sl_dist < min_dist:
                    sl_dist  = min_dist
                    swing_sl = current_price + sl_dist
            sl_price = swing_sl

        tp_dist  = sl_dist * self.rr_ratio
        tp1_dist = sl_dist * 1.0   # 1R partial
        tp2_dist = sl_dist * 1.5   # 1.5R partial

        if direction == "BUY":
            tp_price  = current_price + tp_dist
            tp1_price = current_price + tp1_dist
            tp2_price = current_price + tp2_dist
        else:
            tp_price  = current_price - tp_dist
            tp1_price = current_price - tp1_dist
            tp2_price = current_price - tp2_dist

        result.direction    = direction
        result.total_score  = h1_score + m15_score + m5_score + m1_score  # maks. 110 + bonus
        result.strength     = result.total_score
        result.sl_distance  = round(sl_dist, 5)
        result.tp_distance  = round(tp_dist, 5)
        result.sl_price     = round(sl_price, 5)
        result.tp_price     = round(tp_price, 5)
        result.tp1_price    = round(tp1_price, 5)
        result.tp2_price    = round(tp2_price, 5)
        result.swing_sl     = round(swing_sl, 5)
        result.details.update({
            "sl_dist": round(sl_dist, 5),
            "tp_dist": round(tp_dist, 5),
            "rr":      round(tp_dist / max(sl_dist, 1e-9), 2),
        })

        # ------------------------------------------------------------------
        # Session boost: London/NY kesişimi 15:30–19:00 TSİ → +50% sinyal gücü
        # ------------------------------------------------------------------
        if self._is_london_ny_session():
            result.session_boost = True
            result.strength    = min(150.0, result.strength * 1.5)
            # total_score TF toplamı ile sabit; session_boost badge olarak gösterilir
            result.active_signals.append("London_NY_Session_Boost")
            log.info("[Session] London/NY session boost uygulandı (strength +50%, badge aktif)")

        # ------------------------------------------------------------------
        # BB squeeze expansion bonus
        # ------------------------------------------------------------------
        if result.details.get("bb_expanding"):
            bonus = 15.0
            result.strength = min(result.strength + bonus, 150.0)
            # total_score TF toplamı ile sabit; BB squeeze bonus strength'e eklenir
            result.active_signals.append("BB_Squeeze_Expansion_Bonus")
            log.info("[BB] Squeeze genişlemesi bonusu uygulandı (strength +15 puan)")

        # ------------------------------------------------------------------
        # Ekstra Bonus: Likidite sweep tespiti → +10 puan
        # ------------------------------------------------------------------
        sweep_detected, sweep_msg = self._detect_liquidity_sweep(df_d1, df_h4, df_m5, direction)
        result.details["liquidity_sweep_detected"] = sweep_detected
        if sweep_detected:
            log.info(f"[LiquiditySweep] {sweep_msg}")
            result.total_score = round(result.total_score + 10.0, 2)
            result.strength    = min(result.strength + 10.0, 150.0)
            result.active_signals.append("Liquidity_Sweep")
            result.details["liquidity_sweep"] = sweep_msg

        # ------------------------------------------------------------------
        # Ekstra Bonus: ATR normal aralıkta (0.5x – 1.5x ortalama ATR) → +5 puan
        # ------------------------------------------------------------------
        _ATR_BONUS_LOOKBACK = 20
        if len(atr_series) >= _ATR_BONUS_LOOKBACK:
            _avg_atr = float(atr_series.iloc[-_ATR_BONUS_LOOKBACK:].mean())
            if _avg_atr > 0 and not np.isnan(_avg_atr):
                _atr_ratio = current_atr / _avg_atr
                if 0.5 <= _atr_ratio <= 1.5:
                    result.total_score = round(result.total_score + 5.0, 2)
                    result.strength    = min(result.strength + 5.0, 150.0)
                    result.active_signals.append("ATR_Normal_Range")
                    log.info(
                        f"[ATR] Normal aralık bonusu: ATR/ort={_atr_ratio:.2f} → +5 puan"
                    )

        # ------------------------------------------------------------------
        # Skor eşik kontrolü
        # ------------------------------------------------------------------
        if result.total_score < self.min_score:
            log.info(
                f"[Score] Skor yetersiz: {result.total_score:.1f} < {self.min_score:.0f} "
                f"— işlem açılmıyor"
            )
            result.direction = None
            result.details["filter_reason"] = (
                f"Skor yetersiz ({result.total_score:.1f} < {self.min_score:.0f})"
            )
            return result

        if result.total_score >= 85.0:
            log.info(f"[Score] GÜÇLÜ SİNYAL: skor={result.total_score:.1f}")

        log.info(
            f"[Signal] {direction} | "
            f"entry={current_price:.2f} SL={sl_price:.2f} "
            f"TP1={tp1_price:.2f} TP2={tp2_price:.2f} TP={tp_price:.2f} | "
            f"RR=1:{self.rr_ratio:.1f} | ATR={current_atr:.4f} | "
            f"score={result.total_score:.1f} strength={result.strength:.1f} "
            f"session_boost={result.session_boost}"
        )
        return result

    # ------------------------------------------------------------------
    # Peak / Bottom detection
    # ------------------------------------------------------------------

    def _detect_peak_bottom(
        self,
        df: pd.DataFrame,
        current_atr: float,
    ) -> Tuple[bool, bool, str, str, float]:
        """
        Potansiyel tepe (TOP) ve dip (BOTTOM) tespiti.

        POTANSİYEL TEPE koşulları (üçü birden sağlanmalı):
          1. RSI > 72
          2. Fiyat Bollinger üst bandına yakın: (bb_upper - close) < ATR * 0.3
          3. HMA yavaşlıyor: son 3 ardışık HMA farkının mutlak değeri azalıyor

        POTANSİYEL DİP koşulları (üçü birden sağlanmalı):
          1. RSI < 28
          2. Fiyat Bollinger alt bandına yakın: (close - bb_lower) < ATR * 0.3
          3. HMA yavaşlıyor

        HMA yavaşlama tespiti:
          d1 = HMA[-1] - HMA[-2],  d2 = HMA[-2] - HMA[-3],  d3 = HMA[-3] - HMA[-4]
          Yavaşlıyor = |d1| < |d2| ve |d2| < |d3|  (hız azalıyor)

        Returns:
            (potential_top, potential_bottom, hma_dir, trend_box, hma_value)
            hma_dir   : "UP" | "DOWN" | "FLAT"
            trend_box : "UP" | "DOWN" | "RANGE"
            hma_value : float
        """
        potential_top    = False
        potential_bottom = False
        hma_dir          = "FLAT"
        trend_box        = "RANGE"
        hma_val          = 0.0

        try:
            if df is None or len(df) < 5:
                return potential_top, potential_bottom, hma_dir, trend_box, hma_val

            close = df["close"]
            price = float(close.iloc[-1])

            # --- RSI ---
            rsi_series = _rsi(close, self.rsi_period)
            rsi = float(rsi_series.iloc[-1])
            if np.isnan(rsi):
                return potential_top, potential_bottom, hma_dir, trend_box, hma_val

            # --- Bollinger Bands ---
            bb_upper_s, _, bb_lower_s = _bollinger(close, self.bb_period, self.bb_dev)
            bb_up = float(bb_upper_s.iloc[-1])
            bb_lo = float(bb_lower_s.iloc[-1])

            # --- HMA (20) serisi — en az 4 değer gerekli ---
            hma_series = _hma(close, 20)
            if len(hma_series) < 4:
                return potential_top, potential_bottom, hma_dir, trend_box, hma_val

            hma_cur  = float(hma_series.iloc[-1])
            hma_prev = float(hma_series.iloc[-2])
            hma_val  = hma_cur if not np.isnan(hma_cur) else 0.0

            if np.isnan(hma_cur) or np.isnan(hma_prev):
                return potential_top, potential_bottom, hma_dir, trend_box, hma_val

            if hma_cur > hma_prev:
                hma_dir = "UP"
            elif hma_cur < hma_prev:
                hma_dir = "DOWN"
            else:
                hma_dir = "FLAT"

            # --- Trend box (pivot zone: son 20 mumun high/low) ---
            recent     = df.tail(20)
            pivot_high = float(recent["high"].max())
            pivot_low  = float(recent["low"].min())
            if price > pivot_high:
                trend_box = "UP"
            elif price < pivot_low:
                trend_box = "DOWN"
            else:
                trend_box = "RANGE"

            # --- HMA yavaşlama tespiti (en az 4 değer gerekli) ---
            hma_slowing = False
            if len(hma_series) >= 4:
                hv = hma_series.values
                d1 = hv[-1] - hv[-2]
                d2 = hv[-2] - hv[-3]
                d3 = hv[-3] - hv[-4]
                if not any(np.isnan(v) for v in [d1, d2, d3]):
                    hma_slowing = (abs(d1) < abs(d2)) and (abs(d2) < abs(d3))

            # --- Potansiyel TEPE ---
            if (rsi > 72
                    and not np.isnan(bb_up)
                    and (bb_up - price) < current_atr * 0.3
                    and hma_slowing):
                potential_top = True

            # --- Potansiyel DİP ---
            if (rsi < 28
                    and not np.isnan(bb_lo)
                    and (price - bb_lo) < current_atr * 0.3
                    and hma_slowing):
                potential_bottom = True

        except Exception as exc:
            log.debug(f"[PeakDetect] Hesaplama hatası: {exc}")

        return potential_top, potential_bottom, hma_dir, trend_box, hma_val

    def _detect_hma_touch_signal(
        self,
        df: pd.DataFrame,
        current_atr: float,
        trend_box: str,
    ) -> Optional[str]:
        """
        Kutu içi HMA dokunuş-ve-geri dönüş sinyali.

        UP TREND kutusunda:
          Son 2 mumda fiyat HMA'ya ATR*0.5 mesafede yaklaşmış VE
          şu anki kapanış HMA'nın üzerinde → LONG sinyali.

        DOWN TREND kutusunda:
          Son 2 mumda fiyat HMA'ya ATR*0.5 mesafede yaklaşmış VE
          şu anki kapanış HMA'nın altında → SHORT sinyali.

        Returns:
            "LONG" | "SHORT" | None
        """
        if trend_box not in ("UP", "DOWN"):
            return None

        try:
            if df is None or len(df) < 3:
                return None

            close = df["close"]
            hma_series = _hma(close, 20)
            if len(hma_series) < 3:
                return None

            close_vals = close.values
            hma_vals   = hma_series.values

            # Son 2 mum (indeks -3 ve -2) içinde HMA dokunuşu kontrolü
            touched = False
            for i in (-3, -2):
                try:
                    c_i = float(close_vals[i])
                    h_i = float(hma_vals[i])
                    if np.isnan(c_i) or np.isnan(h_i):
                        continue
                    if abs(c_i - h_i) <= current_atr * 0.5:
                        touched = True
                        break
                except (IndexError, ValueError):
                    continue

            if not touched:
                return None

            # Mevcut kapanışın HMA'ya göre konumuna bakarak geri dönüş yönünü belirle
            cur_close = float(close_vals[-1])
            cur_hma   = float(hma_vals[-1])
            if np.isnan(cur_hma):
                return None

            if trend_box == "UP" and cur_close > cur_hma:
                return "LONG"
            if trend_box == "DOWN" and cur_close < cur_hma:
                return "SHORT"

        except Exception as exc:
            log.debug(f"[HMATouchSignal] Hesaplama hatası: {exc}")

        return None

    # ------------------------------------------------------------------
    # Step 1 helpers
    # ------------------------------------------------------------------

    def _h1_trend(self, df_h1: Optional[pd.DataFrame],
                  df_m15: Optional[pd.DataFrame] = None,
                  df_m5: Optional[pd.DataFrame] = None) -> Tuple[Optional[str], float, bool]:
        """
        Ana trend filtresi — M5 Supertrend birincil yön belirleyici, H1 EMA50 + EMA200 bonus puan.

        Ana Trend Skoru (maks. 15 puan):
            M5 Supertrend BUY veya SELL  : +10 (ana yön belirleyici, period=10, multiplier=2)
            H1 EMA50 aynı yönde          : +3 bonus
            H1 EMA200 aynı yönde         : +2 bonus

        BUY  koşulları: M5 Supertrend = BUY
        SELL koşulları: M5 Supertrend = SELL
        Fallback: M5 Supertrend NONE veya hesaplanamadıysa H1 EMA50'ye dön.
        M15 verisi sadece BOS ve HH-HL tespiti için kullanılır (bu metotta kullanılmaz).

        Returns:
            (trend, h1_score, h1_strong) where:
            trend    = 'BUY' | 'SELL' | None
            h1_score = 0-15 puan
            h1_strong = True when H1 EMA50 confirms Supertrend direction
        """
        # --- H1 EMA50 / EMA200 (bonus için) ---
        e50  = float("nan")
        e200 = float("nan")
        h1_price = float("nan")

        if df_h1 is not None and len(df_h1) > 0:
            n_h1 = len(df_h1)
            min_ema50  = self.ema_trend + 5   # EMA50 için ~55 bar
            min_ema200 = 200
            h1_close   = df_h1["close"]
            h1_price   = float(h1_close.iloc[-1])

            log.info(
                f"H1 veri sayısı: {n_h1}, EMA50 için {min_ema50} lazım, "
                f"EMA200 için {min_ema200} lazım"
            )

            if n_h1 >= min_ema50:
                ema50_val = float(_ema(h1_close, self.ema_trend).iloc[-1])
                if not np.isnan(ema50_val):
                    e50 = ema50_val

            if n_h1 >= min_ema200:
                ema200_val = float(_ema(h1_close, 200).iloc[-1])
                if not np.isnan(ema200_val):
                    e200 = ema200_val
                else:
                    log.info("[H1] EMA200 NaN — bonus atlandı")
            else:
                log.info(f"[H1] EMA200 atlandı — veri sayısı {n_h1} < {min_ema200}")
        else:
            try:
                import MetaTrader5 as _mt5_err
                log.warning(f"H1 veri çekilemedi: {str(_mt5_err.last_error())}")
            except Exception:
                log.warning("H1 veri çekilemedi: mt5 erişilemiyor")

        e50_str  = f"{e50:.2f}"  if not np.isnan(e50)  else "N/A"
        e200_str = f"{e200:.2f}" if not np.isnan(e200) else "N/A"

        # --- M5 Supertrend hesapla (ana yön belirleyici — config: supertrend_period/multiplier) ---
        min_st = self.supertrend_period * 3   # period'un 3 katı kadar bar gerekli
        st_val = "NONE"
        if df_m5 is not None and len(df_m5) >= min_st:
            try:
                st_series = _supertrend(
                    df_m5,
                    period=self.supertrend_period,
                    multiplier=self.supertrend_multiplier,
                )
                st_val = str(st_series.iloc[-1])   # "BUY" or "SELL"
                log.info(
                    f"[Step1] M5 Supertrend={st_val} "
                    f"(period={self.supertrend_period}, mult={self.supertrend_multiplier})"
                )
            except Exception as exc:
                log.warning(f"[M5] Supertrend hesaplama hatası: {exc}")
                st_val = "NONE"
        else:
            n_m5 = len(df_m5) if df_m5 is not None else 0
            log.info(f"[M5] Supertrend atlandı — veri sayısı {n_m5} < {min_st}")

        # ------------------------------------------------------------------
        # Ana yön: M5 Supertrend (BUY/SELL) → +10 puan
        # ------------------------------------------------------------------
        if st_val in ("BUY", "SELL"):
            trend    = st_val
            h1_score = 10.0
            h1_strong = False

            # H1 EMA50 bonus: +3 puan (zorunlu değil, sadece bonus)
            if not np.isnan(h1_price) and not np.isnan(e50):
                above_ema50 = h1_price > e50
                if (trend == "BUY" and above_ema50) or (trend == "SELL" and not above_ema50):
                    h1_score += 3.0
                    h1_strong = True
                    log.debug(f"[H1] EMA50 yönü uygun ({trend}) → +3 bonus")

            # H1 EMA200 bonus: +2 puan
            if not np.isnan(h1_price) and not np.isnan(e200):
                above_ema200 = h1_price > e200
                if (trend == "BUY" and above_ema200) or (trend == "SELL" and not above_ema200):
                    h1_score += 2.0
                    log.debug(f"[H1] EMA200 yönü uygun ({trend}) → +2 bonus")

            log.info(
                f"[Step1] M5 Supertrend={st_val} trend={trend} "
                f"H1 EMA50={e50_str} H1 EMA200={e200_str} "
                f"h1_score={h1_score:.0f}/15 h1_strong={h1_strong}"
            )
            return trend, h1_score, h1_strong

        # ------------------------------------------------------------------
        # Fallback: M5 Supertrend NONE → H1 EMA50'ye dön
        # ------------------------------------------------------------------
        log.info(f"[Step1] M5 Supertrend={st_val} — H1 EMA50 fallback devrede")

        if np.isnan(e50):
            log.warning(
                f"M5 Supertrend={st_val} ve H1 EMA50=N/A — trend belirlenemiyor"
            )
            return None, 0.0, False

        above_ema50 = h1_price > e50
        trend       = "BUY" if above_ema50 else "SELL"
        h1_score    = 8.0   # EMA50 fallback puanı (Supertrend'den daha az)
        h1_strong   = False

        # H1 EMA200 bonus (fallback modunda da hesaplanır): +2
        if not np.isnan(h1_price) and not np.isnan(e200):
            above_ema200 = h1_price > e200
            if (trend == "BUY" and above_ema200) or (trend == "SELL" and not above_ema200):
                h1_score += 2.0
                h1_strong = True
                log.debug(f"[H1] EMA200 yönü uygun ({trend}) → +2 bonus (EMA50 fallback)")

        log.info(
            f"[Step1] M5 Supertrend=NONE trend={trend} "
            f"H1 EMA50={e50_str} H1 EMA200={e200_str} "
            f"h1_score={h1_score:.0f}/15 h1_strong={h1_strong} (H1 EMA50 fallback)"
        )
        return trend, h1_score, h1_strong

    def _m15_score(self, df_m15: pd.DataFrame, trend: str) -> Tuple[float, bool]:
        """
        M15 Yapı Skoru (maks. 35 puan) — sadece bonus puan kaynağı, engelleyici değil:
            HH-HL veya LH-LL yapısı H1 ile hizalı : +12 puan
            HH-HL veya LH-LL yapısı H1 ile zıt    :  0 puan (işlem açılmaya devam eder)
            Swing yapısı tespit edilemedi           :  0 puan
            BOS kırılımı var                        : +15 puan
            M15 momentum (EMA/MACD)                 : +8 puan

        Returns:
            (score, blocked) — blocked her zaman False (artık engelleyici değil)
        """
        MIN_BARS = 15
        if len(df_m15) < MIN_BARS:
            log.warning(f"[M15] Yetersiz veri: {len(df_m15)} < {MIN_BARS} bar — önceki skor kullanılıyor")
            return self._prev_tf_scores.get("M15", 0.0), False

        score = 0.0

        # --- HH/HL veya LH/LL swing yapısı ---
        swing_structure = _detect_m15_swing_structure(df_m15, lookback=50)

        if swing_structure == trend:
            score += 12.0
            label = "HH-HL (BUY)" if trend == "BUY" else "LH-LL (SELL)"
            log.info(f"[M15] Swing yapısı {label} — H1 trend ile hizalı → +12 puan")
        elif swing_structure is not None and swing_structure != trend:
            opposite_label = "LH-LL (SELL)" if trend == "BUY" else "HH-HL (BUY)"
            log.info(
                f"[M15] Swing yapısı {opposite_label} — H1 trend ({trend}) ile ZIT yön, "
                f"M15 puanı 0 (işlem devam eder)"
            )
            # score 0 kalır, işlem engellenmez
        else:
            log.debug("[M15] Swing yapısı tespit edilemedi (yeterli swing noktası yok)")

        # --- BOS (Break of Structure) kırılımı — config: bos_lookback ---
        try:
            current_price = float(df_m15["close"].iloc[-1])
            if trend == "BUY":
                last_swing_high = _swing_high(df_m15, lookback=self.bos_lookback)
                if not np.isnan(last_swing_high) and current_price > last_swing_high:
                    score += 15.0
                    log.info(
                        f"[M15] BOS kırılımı (BUY): price({current_price:.2f}) > "
                        f"swing_high({last_swing_high:.2f}) → +15 puan"
                    )
                else:
                    log.debug(
                        f"[M15] BOS yok (BUY): price({current_price:.2f}) <= "
                        f"swing_high({last_swing_high:.2f})"
                    )
            else:
                last_swing_low = _swing_low(df_m15, lookback=self.bos_lookback)
                if not np.isnan(last_swing_low) and current_price < last_swing_low:
                    score += 15.0
                    log.info(
                        f"[M15] BOS kırılımı (SELL): price({current_price:.2f}) < "
                        f"swing_low({last_swing_low:.2f}) → +15 puan"
                    )
                else:
                    log.debug(
                        f"[M15] BOS yok (SELL): price({current_price:.2f}) >= "
                        f"swing_low({last_swing_low:.2f})"
                    )
        except Exception as exc:
            log.debug(f"[M15] BOS hesaplama hatası: {exc}")

        # --- M15 momentum (EMA/MACD) ---
        try:
            close = df_m15["close"]
            ema_fast = _ema(close, 9)
            ema_slow = _ema(close, 21)
            _, _, hist = _macd(close, self.macd_fast, self.macd_slow, self.macd_signal)
            ema_ok = bool(ema_fast.iloc[-1] > ema_slow.iloc[-1]) if trend == "BUY" else bool(ema_fast.iloc[-1] < ema_slow.iloc[-1])
            macd_ok = bool(hist.iloc[-1] > 0) if trend == "BUY" else bool(hist.iloc[-1] < 0)
            if ema_ok and macd_ok:
                score += 8.0
                log.info(f"[M15] Momentum (EMA/MACD) {trend} yönünde → +8 puan")
        except Exception as exc:
            log.debug(f"[M15] Momentum hesaplama hatası: {exc}")

        log.info(f"[M15] Skor: {score:.1f}/35 (trend={trend})")
        return score, False

    def _check_atr_volatility_filter(self, atr_series: pd.Series,
                                      current_atr: float) -> Tuple[bool, str]:
        """
        M5 ATR volatilite filtresi.

        Son 20 mum ATR ortalamasını hesaplar ve current_atr ile karşılaştırır:
          - current_atr > avg_atr * atr_max_multiplier → çok volatil, işlem açma
          - current_atr < avg_atr * atr_min_multiplier → çok sakin, işlem açma
          - normal aralık → filtre geçti

        Returns:
            (blocked, reason)
        """
        ATR_LOOKBACK = 20
        if len(atr_series) < ATR_LOOKBACK:
            return False, ""

        avg_atr = float(atr_series.iloc[-ATR_LOOKBACK:].mean())
        if avg_atr <= 0 or np.isnan(avg_atr):
            return False, ""

        if current_atr > avg_atr * self.atr_max_multiplier:
            reason = "ATR çok yüksek, haber anı olabilir"
            log.info(
                f"[ATRFilter] {reason} "
                f"(ATR={current_atr:.5f} > avg={avg_atr:.5f} * {self.atr_max_multiplier})"
            )
            return True, reason

        if current_atr < avg_atr * self.atr_min_multiplier:
            reason = "ATR çok düşük, sıkışma bölgesi"
            log.info(
                f"[ATRFilter] {reason} "
                f"(ATR={current_atr:.5f} < avg={avg_atr:.5f} * {self.atr_min_multiplier})"
            )
            return True, reason

        return False, ""

    def _is_london_ny_session(self) -> bool:
        """Return True if local time is within the London/NY session window."""
        filters   = self.config.get("filters", {})
        start_str = filters.get("london_ny_session_start", "15:30")
        end_str   = filters.get("london_ny_session_end",   "19:00")
        try:
            sh, sm = map(int, start_str.split(":"))
            eh, em = map(int, end_str.split(":"))
            now = datetime.now()
            cur = now.hour * 60 + now.minute
            return (sh * 60 + sm) <= cur < (eh * 60 + em)
        except Exception as exc:
            log.warning(f"[Session] Seans saati kontrolü başarısız, varsayılan False döndürülüyor: {exc}")
            return False

    def _is_session_opening_blocked(self) -> Tuple[bool, str]:
        """
        Seans açılış yasak bölgesi kontrolü (UTC+3 Türkiye saati).

        Londra açılışı 10:00, New York açılışı 16:30, ekonomik haber 15:30
        etrafında ±session_filter_minutes dakikalık pencerede yeni işlem yasak.
        Mevcut açık pozisyonlara dokunmaz; sadece yeni işlem açmayı engeller.

        Returns:
            (is_blocked, reason_label)
        """
        filters = self.config.get("filters", {})

        # Gece filtresi (UTC+3): varsayılan 23:00 → 01:00 arası yeni işlem açma
        if filters.get("night_filter_enabled", True):
            night_start = str(filters.get("night_filter_start", "23:00"))
            night_end = str(filters.get("night_filter_end", "01:00"))
            try:
                if self._is_time_in_range(now=datetime.now(), start_str=night_start, end_str=night_end):
                    return True, f"gece filtresi {night_start}-{night_end}"
            except Exception as exc:
                log.warning(f"[SessionFilter] Gece filtresi saat ayrıştırma hatası: {exc}")

        # Ana toggle — false ise filtre tamamen devre dışı
        if not filters.get("session_filter_enabled", True):
            return False, ""

        minutes = int(filters.get("session_filter_minutes", 15))
        now = datetime.now()
        cur = now.hour * 60 + now.minute

        # Londra açılış filtresi (varsayılan 10:00 UTC+3)
        if filters.get("london_filter_enabled", True):
            opening_str = filters.get("london_opening_time", "10:00")
            try:
                oh, om = map(int, opening_str.split(":"))
                opening_min = oh * 60 + om
                if (opening_min - minutes) <= cur < (opening_min + minutes):
                    return True, f"Londra açılışı {opening_str}"
            except Exception as exc:
                log.warning(f"[SessionFilter] Londra filtresi saat ayrıştırma hatası: {exc}")

        # New York açılış filtresi (varsayılan 16:30 UTC+3)
        if filters.get("newyork_filter_enabled", True):
            opening_str = filters.get("newyork_opening_time", "16:30")
            try:
                oh, om = map(int, opening_str.split(":"))
                opening_min = oh * 60 + om
                if (opening_min - minutes) <= cur < (opening_min + minutes):
                    return True, f"New York açılışı {opening_str}"
            except Exception as exc:
                log.warning(f"[SessionFilter] New York filtresi saat ayrıştırma hatası: {exc}")

        # Ekonomik haber saati filtresi (varsayılan 15:30 UTC+3 — NFP, CPI vb.)
        if filters.get("news_session_filter_enabled", True):
            news_str = filters.get("news_session_time", "15:30")
            try:
                nh, nm = map(int, news_str.split(":"))
                news_min = nh * 60 + nm
                if (news_min - minutes) <= cur < (news_min + minutes):
                    return True, f"ekonomik haber saati {news_str}"
            except Exception as exc:
                log.warning(f"[SessionFilter] Haber filtresi saat ayrıştırma hatası: {exc}")

        return False, ""

    def _is_time_in_range(self, now: datetime, start_str: str, end_str: str) -> bool:
        """
        Check whether *now* is in [start, end) minute range.
        Handles ranges that cross midnight (e.g. 23:00 -> 01:00).
        """
        sh, sm = map(int, start_str.split(":"))
        eh, em = map(int, end_str.split(":"))
        cur_min = now.hour * 60 + now.minute
        start_min = sh * 60 + sm
        end_min = eh * 60 + em

        if start_min == end_min:
            return False
        if start_min < end_min:
            return start_min <= cur_min < end_min
        return cur_min >= start_min or cur_min < end_min

    # ------------------------------------------------------------------
    # Liquidity sweep detection
    # ------------------------------------------------------------------

    def _detect_liquidity_sweep(
        self,
        df_d1: Optional[pd.DataFrame],
        df_h4: Optional[pd.DataFrame],
        df_m5: pd.DataFrame,
        direction: str,
    ) -> Tuple[bool, str]:
        """
        Likidite sweep tespiti.

        D1 önceki günün high/low ve H4 önceki periyot high/low seviyelerini hesaplar.
        Son 3 M5 mumunda bu seviyelerin aşılıp geri dönülüp dönülmediğini kontrol eder.

        Bullish sweep: fiyat önceki günün/H4 low'unun altına inip geri döndü → BUY güçlenir
        Bearish sweep: fiyat önceki günün/H4 high'ının üstüne çıkıp geri döndü → SELL güçlenir

        Returns:
            (sweep_detected, log_message)
        """
        if not self.liquidity_sweep_enabled:
            return False, ""

        if df_m5 is None or len(df_m5) < 3:
            return False, "Yetersiz M5 verisi — sweep kontrolü atlandı"

        # D1: önceki günün high/low
        prev_day_high: Optional[float] = None
        prev_day_low:  Optional[float] = None
        if df_d1 is not None and len(df_d1) >= 2:
            prev_day_high = float(df_d1["high"].iloc[-2])
            prev_day_low  = float(df_d1["low"].iloc[-2])

        # H4: önceki 4 saatin high/low
        prev_h4_high: Optional[float] = None
        prev_h4_low:  Optional[float] = None
        if df_h4 is not None and len(df_h4) >= 2:
            prev_h4_high = float(df_h4["high"].iloc[-2])
            prev_h4_low  = float(df_h4["low"].iloc[-2])

        if prev_day_high is None and prev_h4_high is None:
            return False, "D1/H4 verisi yok — sweep kontrolü atlandı"

        # Son 3 M5 mumu
        last_3 = df_m5.tail(3)
        current_close = float(df_m5["close"].iloc[-1])

        levels_low  = [("D1", prev_day_low),  ("H4", prev_h4_low)]
        levels_high = [("D1", prev_day_high), ("H4", prev_h4_high)]

        if direction == "BUY":
            # Bullish sweep: son 3 M5 low'u prev_low'un altına indi, kapanış tekrar üstünde
            sweep_low = float(last_3["low"].min())
            for level_name, prev_low in levels_low:
                if prev_low is None or np.isnan(prev_low):
                    continue
                if sweep_low < prev_low and current_close > prev_low:
                    msg = (
                        f"Likidite sweep tespit edildi: BULLISH "
                        f"prev_low={prev_low:.5f} sweep_low={sweep_low:.5f} ({level_name})"
                    )
                    return True, msg
        else:  # SELL
            # Bearish sweep: son 3 M5 high'ı prev_high'ın üstüne çıktı, kapanış tekrar altında
            sweep_high = float(last_3["high"].max())
            for level_name, prev_high in levels_high:
                if prev_high is None or np.isnan(prev_high):
                    continue
                if sweep_high > prev_high and current_close < prev_high:
                    msg = (
                        f"Likidite sweep tespit edildi: BEARISH "
                        f"prev_high={prev_high:.5f} sweep_high={sweep_high:.5f} ({level_name})"
                    )
                    return True, msg

        return False, "Likidite sweep tespit edilmedi"

    # ------------------------------------------------------------------
    # Step 2 helpers
    # ------------------------------------------------------------------

    def _m5_conditions(self, df: pd.DataFrame,
                       trend: str,
                       h1_strong: bool = False) -> Tuple[bool, List[str], Dict[str, Any]]:
        """
        Check M5 conditions for the given trend direction.

        Geçiş mantığı:
          - EMA çaprazı (core koşul) geçmeli — zorunlu filtre
          - RSI doğru yönde ise +8 bonus puan (filtre değil, işlemi engellemez)
          - MACD ve BB bonus puan katar ama zorunlu değil
          - H1 güçlü trend (EMA50+EMA200 aynı yön) varsa herhangi 1/3 yeterli

        Returns (all_passed, passed_labels, detail_dict).
        """
        close = df["close"]
        passed: List[str] = []
        failed: List[str] = []
        details: Dict[str, Any] = {}

        try:
            rsi_series = _rsi(close, self.rsi_period)
            _, _, hist  = _macd(close, self.macd_fast, self.macd_slow, self.macd_signal)
            _, bb_mid, _ = _bollinger(close, self.bb_period, self.bb_dev)
            ema9  = _ema(close, self.ema_fast)
            ema21 = _ema(close, self.ema_medium)

            rsi      = float(rsi_series.iloc[-1])
            hist_cur = float(hist.iloc[-1]) if not np.isnan(hist.iloc[-1]) else 0.0
            hist_prv = float(hist.iloc[-2]) if len(hist) > 1 and not np.isnan(hist.iloc[-2]) else 0.0
            mid      = float(bb_mid.iloc[-1]) if not np.isnan(bb_mid.iloc[-1]) else float(close.iloc[-1])
            e9       = float(ema9.iloc[-1])
            e21      = float(ema21.iloc[-1])
            price    = float(close.iloc[-1])

            details.update({
                "rsi": round(rsi, 2),
                "macd_hist": round(hist_cur, 5),
                "macd_hist_prev": round(hist_prv, 5),
                "bb_mid": round(mid, 5),
                "ema9": round(e9, 5),
                "ema21": round(e21, 5),
                "price": round(price, 5),
            })
        except Exception as exc:
            log.debug(f"[Step2] Indicator error: {exc}")
            return False, [], {"error": str(exc)}

        # RSI bonus — filtre değil, sadece puan kaynağı (+5 doğru yönde, +0 yanlış)
        # Config'den oku: rsi.entry_low ve rsi.entry_high
        rsi_buy_threshold  = self.rsi_low   # config: strategy.rsi.entry_low  (default 35)
        rsi_sell_threshold = self.rsi_high  # config: strategy.rsi.entry_high (default 65)
        if trend == "BUY":
            rsi_ok = rsi > rsi_buy_threshold
        else:
            rsi_ok = rsi < rsi_sell_threshold
        rsi_bonus = 5.0 if rsi_ok else 0.0
        log.info(
            f"[Step2] RSI bonus: RSI={rsi:.1f} → "
            f"{'RSI bonus +5' if rsi_ok else 'RSI bonus +0'} (filtre değil)"
        )

        # Condition 1 (core): MACD histogram positive or crossing zero upward (BUY)
        #                     MACD histogram negative or crossing zero downward (SELL)
        if trend == "BUY":
            macd_ok = hist_cur > 0 or (hist_prv < 0 and hist_cur >= 0)
            label = f"MACD_hist({hist_cur:.5f}>0 or↑cross)"
            (passed if macd_ok else failed).append(label)
            log.info(f"[Step2] MACD koşulu: {label} → {'PASS ✓' if macd_ok else 'FAIL ✗'}")
        else:
            macd_ok = hist_cur < 0 or (hist_prv > 0 and hist_cur <= 0)
            label = f"MACD_hist({hist_cur:.5f}<0 or↓cross)"
            (passed if macd_ok else failed).append(label)
            log.info(f"[Step2] MACD koşulu: {label} → {'PASS ✓' if macd_ok else 'FAIL ✗'}")

        # Condition 2 (core): Price vs BB mid band
        if trend == "BUY":
            bb_ok = price > mid
            label = f"BB_mid: price({price:.2f})>mid({mid:.2f})"
            (passed if bb_ok else failed).append(f"price({price:.2f})>BB_mid({mid:.2f})")
            log.info(f"[Step2] BB orta bant koşulu: {label} → {'PASS ✓' if bb_ok else 'FAIL ✗'}")
        else:
            bb_ok = price < mid
            label = f"BB_mid: price({price:.2f})<mid({mid:.2f})"
            (passed if bb_ok else failed).append(f"price({price:.2f})<BB_mid({mid:.2f})")
            log.info(f"[Step2] BB orta bant koşulu: {label} → {'PASS ✓' if bb_ok else 'FAIL ✗'}")

        # Condition 3 (core): EMA9 vs EMA21
        if trend == "BUY":
            ema_ok = e9 > e21
            label = f"EMA9({e9:.2f})>EMA21({e21:.2f})"
            (passed if ema_ok else failed).append(label)
            log.info(f"[Step2] EMA çapraz koşulu: {label} → {'PASS ✓' if ema_ok else 'FAIL ✗'}")
        else:
            ema_ok = e9 < e21
            label = f"EMA9({e9:.2f})<EMA21({e21:.2f})"
            (passed if ema_ok else failed).append(label)
            log.info(f"[Step2] EMA çapraz koşulu: {label} → {'PASS ✓' if ema_ok else 'FAIL ✗'}")

        # M5 momentum skoru: RSI_bonus=5, MACD=12, BB=10, EMA=8 → alt toplam maks. 35
        # + Trendbox=8, HMA=15, Pivot=15, HMA_chg=10 → genel M5 maks. 83 puan
        m5_score = (
            rsi_bonus +
            (12.0 if macd_ok else 0.0) +
            (10.0 if bb_ok   else 0.0) +
            (8.0  if ema_ok  else 0.0)
        )

        # Trendbox Dominant (yaklaşım): yön uyumu varsa +8 bonus
        try:
            tb_dir, tb_conf, tb_meta = _trendbox_dominant_signal(
                df=df,
                ema_period=34,
                atr_period=self.atr_period,
                atr_mult=1.6,
                rsi_period=self.rsi_period,
            )
            tb_match = tb_dir == trend
            tb_bonus = 8.0 if tb_match else 0.0
            m5_score += tb_bonus

            details.update({
                "trendbox_dominant": tb_dir,
                "trendbox_confidence": round(tb_conf, 2),
                "trendbox_bonus": tb_bonus,
                "trendbox_meta": tb_meta,
            })
            if tb_match:
                passed.append(f"Trendbox_{tb_dir}")

            log.info(
                f"[Step2] Trendbox dominant={tb_dir} conf={tb_conf:.1f}% "
                f"trend={trend} bonus={tb_bonus:.0f}"
            )
        except Exception as exc:
            log.debug(f"[Step2] Trendbox hesaplama hatası: {exc}")
            details.update({
                "trendbox_dominant": "NONE",
                "trendbox_confidence": 0.0,
                "trendbox_bonus": 0.0,
            })

        # ------------------------------------------------------------------
        # HMA (20) + Dinamik Pivot Kutu bonusları
        #   HMA yönü trend ile uyumlu       : +15 puan
        #   Pivot kutu yönü trend ile uyumlu: +15 puan
        #   Son 3 mumda HMA yön değişimi     : +10 puan (sadece HMA uyumluysa)
        # ------------------------------------------------------------------
        hma_dir           = "FLAT"
        pivot_zone        = "RANGE"
        hma_pivot_conflict = False
        try:
            hma_dir, hma_changed_3, pivot_zone, piv_high, piv_low = _calc_hma_pivot(df)

            hma_matches   = (trend == "BUY"  and hma_dir    == "UP")   or \
                            (trend == "SELL" and hma_dir    == "DOWN")
            pivot_matches = (trend == "BUY"  and pivot_zone == "UP")   or \
                            (trend == "SELL" and pivot_zone == "DOWN")

            hma_bonus     = 15.0 if hma_matches else 0.0
            pivot_bonus   = 15.0 if pivot_matches else 0.0
            hma_chg_bonus = 10.0 if (hma_changed_3 and hma_matches) else 0.0

            m5_score += hma_bonus + pivot_bonus + hma_chg_bonus

            if hma_matches:
                passed.append(f"HMA_{hma_dir}")
            if pivot_matches:
                passed.append(f"Pivot_{pivot_zone}")
            if hma_changed_3 and hma_matches:
                passed.append("HMA_Dir_Change")

            # Çelişki: HMA ve Pivot zıt yönleri gösteriyor mu?
            hma_pivot_conflict = (
                (hma_dir == "UP"   and pivot_zone == "DOWN") or
                (hma_dir == "DOWN" and pivot_zone == "UP")
            )

            details.update({
                "hma_direction":     hma_dir,
                "hma_changed_3":     hma_changed_3,
                "pivot_zone":        pivot_zone,
                "pivot_high":        round(piv_high, 5),
                "pivot_low":         round(piv_low, 5),
                "hma_bonus":         hma_bonus,
                "pivot_bonus":       pivot_bonus,
                "hma_change_bonus":  hma_chg_bonus,
                "hma_pivot_conflict": hma_pivot_conflict,
            })
            log.info(
                f"[Step2] HMA={hma_dir} changed3={hma_changed_3} "
                f"PivotZone={pivot_zone}(H={piv_high:.2f}/L={piv_low:.2f}) "
                f"hma_bonus={hma_bonus:.0f} pivot_bonus={pivot_bonus:.0f} "
                f"hma_chg={hma_chg_bonus:.0f} conflict={hma_pivot_conflict}"
            )
        except Exception as exc:
            log.debug(f"[Step2] HMA/Pivot hesaplama hatası: {exc}")

        details["m5_failed"] = failed
        details["m5_main_pass_count"] = 3 - len(failed)  # 3 core koşuldan kaç tanesi geçti
        details["m5_score"] = m5_score
        details["rsi_bonus"] = rsi_bonus

        # BB squeeze detection — bonus signal, not a hard requirement
        try:
            squeeze, expanding = _bb_squeeze(close, self.bb_period, self.bb_dev)
            details["bb_squeeze"]   = squeeze
            details["bb_expanding"] = expanding
            if expanding:
                squeeze_dir_ok = (
                    (trend == "BUY"  and price > mid) or
                    (trend == "SELL" and price < mid)
                )
                if squeeze_dir_ok:
                    passed.append(f"BB_Squeeze_Expand_{trend}")
                    log.debug(f"[Step2] BB squeeze genişlemesi {trend} yönünde tespit edildi")
        except Exception as exc:
            log.debug(f"[Step2] BB squeeze hatası: {exc}")
            details["bb_squeeze"]   = False
            details["bb_expanding"] = False

        # ------------------------------------------------------------------
        # HMA-Pivot çelişki filtresi
        # HMA ve Pivot zıt yönleri gösteriyorsa = RANGE sinyali → işlem açma
        # ------------------------------------------------------------------
        if hma_pivot_conflict:
            log.info(
                f"[Step2] HMA({hma_dir}) ↔ Pivot({pivot_zone}) çelişiyor — "
                f"RANGE sinyali, işlem açılmıyor"
            )
            details["m5_failed"] = details.get("m5_failed", failed) + ["HMA_Pivot_Conflict"]
            details["filter_reason"] = f"HMA({hma_dir}) ↔ Pivot({pivot_zone}) çelişiyor — RANGE"
            return False, passed, details

        # Geçiş mantığı:
        #   H1 güçlü trend (EMA50+EMA200 aynı yön): herhangi 1/3 yeterli
        #   Normal: EMA çaprazı (core koşul) geçmeli — RSI artık filtre değil
        pass_count = 3 - len(failed)
        if h1_strong:
            all_ok = pass_count >= 1
            log.info(
                f"[Step2] H1 güçlü trend — M5 eşik: 1/3 "
                f"(geçen: {pass_count}/3) RSI bonus={rsi_bonus:.0f} | passed={passed} failed={failed}"
            )
        else:
            # Sadece EMA çaprazı zorunlu (core) — RSI filtreden çıkarıldı
            all_ok = ema_ok
            log.info(
                f"[Step2] M5 {'PASS ✓' if all_ok else 'FAIL ✗'} "
                f"({pass_count}/3, core: EMA={'✓' if ema_ok else '✗'}) "
                f"RSI bonus={rsi_bonus:.0f} | passed={passed} failed={failed}"
            )
        return all_ok, passed, details

    # ------------------------------------------------------------------
    # Step 3 helpers
    # ------------------------------------------------------------------

    def _m1_trigger(self, df_m1: Optional[pd.DataFrame],
                    trend: str) -> Tuple[bool, str]:
        """
        M1 trigger — dual condition logic.

        BUY:  (close > prev_high)
              OR (close > prev_close AND RSI > 50 AND MACD hist positive)

        SELL: (close < prev_low)
              OR (close < prev_close AND RSI < 50 AND MACD hist negative)

        Either condition is sufficient to trigger entry.
        """
        if df_m1 is None or len(df_m1) < self.MIN_BARS_M1:
            bars = len(df_m1) if df_m1 is not None else 0
            return False, f"insufficient M1 bars ({bars})"

        last_close  = float(df_m1["close"].iloc[-1])
        prev_close  = float(df_m1["close"].iloc[-2])
        prev_high   = float(df_m1["high"].iloc[-2])
        prev_low    = float(df_m1["low"].iloc[-2])

        if np.isnan(last_close) or np.isnan(prev_high) or np.isnan(prev_low) or np.isnan(prev_close):
            return False, "M1 veri NaN — trigger kontrolü yapılamıyor"

        # RSI and MACD for momentum confirmation (use available bars, may be short)
        try:
            rsi_series = _rsi(df_m1["close"], self.rsi_period)
            _, _, hist_series = _macd(
                df_m1["close"], self.macd_fast, self.macd_slow, self.macd_signal
            )
            m1_rsi  = float(rsi_series.iloc[-1])
            m1_hist = float(hist_series.iloc[-1]) if not np.isnan(hist_series.iloc[-1]) else 0.0
        except Exception:
            m1_rsi  = float("nan")
            m1_hist = 0.0

        rsi_valid = not np.isnan(m1_rsi)

        rsi_str = f"{m1_rsi:.1f}" if rsi_valid else "N/A"

        if trend == "BUY":
            # Condition A: classic breakout
            cond_a = last_close > prev_high
            # Condition B: close > prev_close (RSI koşulu kaldırıldı — sadece close yeterli)
            cond_b = last_close > prev_close and m1_hist > 0
            ok = cond_a or cond_b
            if ok:
                if cond_a and cond_b:
                    trigger_label = (
                        f"A+B: close({last_close:.2f})>prev_high({prev_high:.2f}) "
                        f"& close>prev_close MACD_hist={m1_hist:.5f}>0 (RSI={rsi_str})"
                    )
                elif cond_a:
                    trigger_label = f"A: close({last_close:.2f})>prev_high({prev_high:.2f})"
                else:
                    trigger_label = (
                        f"B: close({last_close:.2f})>prev_close({prev_close:.2f}), "
                        f"MACD_hist={m1_hist:.5f}>0 (RSI={rsi_str})"
                    )
            else:
                trigger_label = (
                    f"MISS — close({last_close:.2f}) prev_high({prev_high:.2f}) "
                    f"prev_close({prev_close:.2f}) RSI={rsi_str} MACD_hist={m1_hist:.5f}"
                )
        else:
            # Condition A: classic breakdown
            cond_a = last_close < prev_low
            # Condition B: close < prev_close (RSI koşulu kaldırıldı — sadece close yeterli)
            cond_b = last_close < prev_close and m1_hist < 0
            ok = cond_a or cond_b
            if ok:
                if cond_a and cond_b:
                    trigger_label = (
                        f"A+B: close({last_close:.2f})<prev_low({prev_low:.2f}) "
                        f"& close<prev_close MACD_hist={m1_hist:.5f}<0 (RSI={rsi_str})"
                    )
                elif cond_a:
                    trigger_label = f"A: close({last_close:.2f})<prev_low({prev_low:.2f})"
                else:
                    trigger_label = (
                        f"B: close({last_close:.2f})<prev_close({prev_close:.2f}), "
                        f"MACD_hist={m1_hist:.5f}<0 (RSI={rsi_str})"
                    )
            else:
                trigger_label = (
                    f"MISS — close({last_close:.2f}) prev_low({prev_low:.2f}) "
                    f"prev_close({prev_close:.2f}) RSI={rsi_str} MACD_hist={m1_hist:.5f}"
                )

        return ok, trigger_label
