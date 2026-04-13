"""
Dominant Strategy - Star Of The Market - TRENDBOX

Tek sinyal kaynağı: _trendbox_dominant_signal() yaklaşımı
  - Trend temeli:    EMA(ema_period)
  - Volatilite:      ATR kanalı (atr_mult × ATR)
  - Momentum:        RSI(rsi_period)

Oylama mantığı (3 oy):
  BUY  oyları: price > EMA   |  price >= üst kanal   |  RSI >= 55
  SELL oyları: price < EMA   |  price <= alt kanal    |  RSI <= 45

  BUY  → bullish_votes > bearish_votes
  SELL → bearish_votes > bullish_votes
  NONE → oylar eşit (sinyal yok)

SL: Swing tabanlı (ATR destekli minimum).
TP: SL mesafesi × RR oranı.
"""
from __future__ import annotations

import traceback
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Any, Tuple

import numpy as np
import pandas as pd

from .logger import setup_logger

log = setup_logger("Strategy")

try:
    from .bot_state import BotState as _BotState
except ImportError:
    _BotState = None


# ---------------------------------------------------------------------------
# Data containers
# ---------------------------------------------------------------------------

@dataclass
class SignalResult:
    """Signal produced by the Trendbox strategy engine."""
    direction: Optional[str] = None        # "BUY", "SELL", or None
    strength: float = 0.0                  # 0-100 (100 = max confidence)
    active_signals: List[str] = field(default_factory=list)
    atr: float = 0.0
    sl_distance: float = 0.0
    tp_distance: float = 0.0
    entry_price: float = 0.0
    sl_price: float = 0.0
    tp_price: float = 0.0
    details: Dict[str, Any] = field(default_factory=dict)

    # UI/DB uyumluluğu için
    total_score: float = 0.0
    timeframe_scores: Dict[str, float] = field(default_factory=dict)
    session_boost: bool = False
    scalping_signal: bool = False
    swing_sl: float = 0.0
    tp1_price: float = 0.0
    tp2_price: float = 0.0

    # Dashboard progress bar'ları için
    h1_score: float = 0.0
    m15_score: float = 0.0
    m5_score: float = 0.0
    m1_score: float = 0.0


# ---------------------------------------------------------------------------
# Indicator helpers — trade_manager.py chart görselleştirmesi için korunur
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
    k = raw_k.rolling(slowing).mean()
    d = k.rolling(d_period).mean()
    return k, d


def _cci(df: pd.DataFrame, period: int = 20) -> pd.Series:
    """Commodity Channel Index."""
    tp  = (df["high"] + df["low"] + df["close"]) / 3
    sma = tp.rolling(period).mean()
    mad = tp.rolling(period).apply(lambda x: np.mean(np.abs(x - x.mean())), raw=True)
    mad = mad.replace(0, np.nan)
    return (tp - sma) / (0.015 * mad)


# ---------------------------------------------------------------------------
# Swing SL hesaplaması için
# ---------------------------------------------------------------------------

def _swing_low(df: pd.DataFrame, lookback: int = 20) -> float:
    """Son *lookback* bar içindeki en yüksek swing low. Veri yoksa nan döner."""
    lows = df["low"].values[-lookback:]
    lows = lows[~np.isnan(lows)]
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
    """Son *lookback* bar içindeki en düşük swing high. Veri yoksa nan döner."""
    highs = df["high"].values[-lookback:]
    highs = highs[~np.isnan(highs)]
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
# Trendbox Dominant Signal — tek sinyal kaynağı
# ---------------------------------------------------------------------------

def _trendbox_dominant_signal(
    df: pd.DataFrame,
    ema_period: int = 34,
    atr_period: int = 14,
    atr_mult: float = 1.6,
    rsi_period: int = 14,
) -> Tuple[str, float, Dict[str, float]]:
    """
    Dominant Strategy - Star Of The Market - TRENDBOX yaklaşımı.

    3 oy sistemi:
      1. Fiyat vs EMA    → price > ema  →  BUY;  price < ema  →  SELL
      2. Kanal kırılımı  → price ≥ üst  →  BUY;  price ≤ alt  →  SELL
      3. RSI momentumu   → RSI ≥ 55     →  BUY;  RSI ≤ 45     →  SELL

    Döndürür:
        direction    : "BUY" | "SELL" | "NONE"
        confidence   : 0.0 | 33.3 | 66.7 | 100.0  (oy çoğunluğu %)
        meta         : dict (fiyat, ema, atr, kanallar, rsi, oy sayıları)
    """
    close = df["close"]
    ema   = _ema(close, ema_period)
    atr   = _atr(df, atr_period)
    rsi   = _rsi(close, rsi_period)

    price    = float(close.iloc[-1])
    ema_last = float(ema.iloc[-1])
    atr_last = float(atr.iloc[-1]) if not np.isnan(atr.iloc[-1]) else 0.0
    rsi_last = float(rsi.iloc[-1]) if not np.isnan(rsi.iloc[-1]) else 50.0

    upper = ema_last + (atr_last * atr_mult)
    lower = ema_last - (atr_last * atr_mult)

    bullish_votes = 0
    bearish_votes = 0

    # Oy 1: Fiyat vs EMA
    if price > ema_last:
        bullish_votes += 1
    elif price < ema_last:
        bearish_votes += 1

    # Oy 2: Kanal kırılımı
    if price >= upper:
        bullish_votes += 1
    elif price <= lower:
        bearish_votes += 1

    # Oy 3: RSI momentumu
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
        "price":          round(price, 5),
        "ema":            round(ema_last, 5),
        "atr":            round(atr_last, 5),
        "upper":          round(upper, 5),
        "lower":          round(lower, 5),
        "rsi":            round(rsi_last, 2),
        "bullish_votes":  float(bullish_votes),
        "bearish_votes":  float(bearish_votes),
    }
    return direction, confidence, meta


# ---------------------------------------------------------------------------
# Ana Strateji Motoru — Sadece Trendbox
# ---------------------------------------------------------------------------

class GoldStrategy:
    """
    Dominant Strategy - Star Of The Market - TRENDBOX tabanlı XAUUSD botu.

    Tek sinyal kaynağı: _trendbox_dominant_signal()
      - EMA(34) trend temeli
      - ATR kanalı (çarpan: 1.6)
      - RSI(14) momentum

    SL: Swing tabanlı, minimum = ATR × sl_multiplier
    TP: SL × RR oranı
    """

    MIN_BARS_M5 = 35   # EMA34 + ATR14 + RSI14 için yeterli minimum bar

    def __init__(self, config: dict):
        self.config = config or {}
        self._load_params()
        self._prev_tf_scores: Dict[str, float] = {"H1": 0.0, "M15": 0.0, "M5": 0.0, "M1": 0.0}
        self._h1m5_cache: Optional[Dict[str, Any]] = None
        self._last_signal_time: Optional[datetime] = None

    def _load_params(self):
        """Tüm parametreleri self.config'den yükle / yenile."""
        strat = self.config.get("strategy", {})
        tb    = strat.get("trendbox", {})

        # Trendbox parametreleri
        self.tb_ema_period = int(tb.get("ema_period", 34))
        self.tb_atr_period = int(tb.get("atr_period", 14))
        self.tb_atr_mult   = float(tb.get("atr_mult", 1.6))
        self.tb_rsi_period = int(tb.get("rsi_period", 14))

        # ATR tabanlı SL/TP
        atr_cfg = strat.get("atr", {})
        self.atr_period  = int(atr_cfg.get("period", 14))
        self.atr_sl_mult = float(atr_cfg.get("sl_multiplier", 2.2))
        self.rr_ratio    = float(strat.get("min_rr", 2.0))
        self.sl_lookback = int(strat.get("smart_sl", {}).get("lookback", 20))

        # Spread ve volatilite filtreleri
        sf = strat.get("spread_filter", {})
        self.max_spread = float(sf.get("max_spread_points", 150))

        vf = strat.get("volatility_filter", {})
        self.atr_max_multiplier = float(vf.get("atr_max_multiplier", 2.0))
        self.atr_min_multiplier = float(vf.get("atr_min_multiplier", 0.5))

        # Minimum güven ve cooldown
        self.min_score        = float(strat.get("min_score", 33.0))
        self.cooldown_seconds = float(strat.get("cooldown_seconds", 180.0))

    def reload_config(self, config: dict):
        """Config'i yeniden yükle (yeniden başlatmaya gerek yok)."""
        self.config = config or {}
        self._load_params()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def analyze(self,
                df_m5: pd.DataFrame,
                df_h1: Optional[pd.DataFrame] = None,
                df_m1: Optional[pd.DataFrame] = None,
                df_m15: Optional[pd.DataFrame] = None,
                df_d1: Optional[pd.DataFrame] = None,
                df_h4: Optional[pd.DataFrame] = None,
                spread: float = 0.0,
                mt5_atr: float = 0.0) -> SignalResult:
        """
        Trendbox tabanlı strateji analizi.
        Hiçbir zaman exception fırlatmaz — hata durumunda boş SignalResult döner.
        """
        try:
            blocked, block_reason = self._is_session_opening_blocked()
            if blocked:
                log.info(f"[SessionFilter] Seans açılış filtresi aktif ({block_reason})")
                result = SignalResult()
                result.details["filter_reason"] = f"Seans açılış filtresi ({block_reason})"
                return result

            return self._analyze_inner(df_m5=df_m5, spread=spread, mt5_atr=mt5_atr)

        except Exception as exc:
            tb = traceback.format_exc()
            log.error(f"[Strategy] Beklenmeyen hata: {exc}\n{tb}")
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
        Trendbox yavaş analiz — M5 kapanışında bir kez çağrılır.
        Sonucu self._h1m5_cache'e kaydeder.
        """
        try:
            blocked, _ = self._is_session_opening_blocked()
            if blocked:
                self._h1m5_cache = None
                return None

            if df_m5 is None or len(df_m5) < self.MIN_BARS_M5:
                self._h1m5_cache = None
                return None

            if spread > 0 and spread > self.max_spread:
                self._h1m5_cache = None
                return None

            atr_series = _atr(df_m5, self.atr_period)
            local_atr  = float(atr_series.iloc[-1])
            if mt5_atr > 0:
                current_atr = mt5_atr
            elif not np.isnan(local_atr) and local_atr > 0:
                current_atr = local_atr
            else:
                self._h1m5_cache = None
                return None

            if self.config:
                self.config["_last_atr"] = current_atr

            atr_blocked, _ = self._check_atr_volatility_filter(atr_series, current_atr)
            if atr_blocked:
                self._h1m5_cache = None
                return None

            tb_dir, tb_conf, tb_meta = _trendbox_dominant_signal(
                df=df_m5,
                ema_period=self.tb_ema_period,
                atr_period=self.tb_atr_period,
                atr_mult=self.tb_atr_mult,
                rsi_period=self.tb_rsi_period,
            )

            current_price = float(df_m5["close"].iloc[-1])
            m5_ok = tb_dir in ("BUY", "SELL") and tb_conf >= self.min_score

            sl_price = sl_dist = tp_price = tp_dist = 0.0
            if m5_ok:
                sl_price, sl_dist, tp_price, tp_dist = self._calc_sl_tp(
                    df_m5, tb_dir, current_price, current_atr
                )

            self._h1m5_cache = {
                "trend":         tb_dir,
                "direction":     tb_dir,
                "m5_ok":         m5_ok,
                "score":         round(tb_conf, 2),
                "sl":            round(sl_price, 5),
                "tp":            round(tp_price, 5),
                "sl_dist":       round(sl_dist, 5),
                "tp_dist":       round(tp_dist, 5),
                "atr":           round(current_atr, 5),
                "entry_price":   round(current_price, 5),
                "h1_score":      0.0,
                "m15_score":     0.0,
                "m5_score":      round(tb_conf, 2),
                "trendbox_meta": tb_meta,
                "df_m5":         df_m5,
                "timestamp":     datetime.now(),
            }
            log.info(
                f"[analyze_slow] Trendbox: direction={tb_dir} "
                f"confidence={tb_conf:.1f}% m5_ok={m5_ok}"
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
        Hızlı sinyal kontrolü — cache üzerinden Trendbox yönünü döner.
        Cache geçerliyse ve m5_ok=True ise yönü onaylar.
        """
        result = SignalResult()

        if self._h1m5_cache is None:
            result.details["filter_reason"] = "Cache boş — önce analyze_slow() çağırın"
            return result

        cache = self._h1m5_cache

        if not cache.get("m5_ok", False):
            result.details["filter_reason"] = "Trendbox yön belirsiz veya güven düşük"
            result.total_score = cache.get("score", 0.0)
            result.strength    = result.total_score
            return result

        # Cooldown
        now = datetime.now()
        if self._last_signal_time is not None:
            elapsed = (now - self._last_signal_time).total_seconds()
            if elapsed < self.cooldown_seconds:
                remaining = self.cooldown_seconds - elapsed
                result.details["filter_reason"] = f"Cooldown: {remaining:.1f}s kaldı"
                result.total_score = cache.get("score", 0.0)
                result.strength    = result.total_score
                return result

        self._last_signal_time = now
        trend   = cache["trend"]
        tb_conf = cache.get("score", 0.0)

        result.direction   = trend
        result.entry_price = cache.get("entry_price", 0.0)
        result.atr         = cache.get("atr", 0.0)
        result.sl_price    = cache.get("sl", 0.0)
        result.tp_price    = cache.get("tp", 0.0)
        result.sl_distance = cache.get("sl_dist", 0.0)
        result.tp_distance = cache.get("tp_dist", 0.0)
        result.swing_sl    = cache.get("sl", 0.0)
        result.total_score = round(tb_conf, 2)
        result.strength    = round(tb_conf, 2)
        result.m5_score    = round(tb_conf, 2)
        result.timeframe_scores = {
            "H1": 0.0, "M15": 0.0, "M5": round(tb_conf, 2), "M1": 0.0
        }
        result.active_signals = [f"Trendbox_{trend}"]
        result.details.update({
            "trendbox_dominant": trend,
            "cache_ts":          str(cache.get("timestamp", "")),
            "trendbox_meta":     cache.get("trendbox_meta", {}),
        })

        log.info(
            f"[analyze_fast] SİNYAL: {trend} | "
            f"entry={result.entry_price:.2f} SL={result.sl_price:.2f} "
            f"TP={result.tp_price:.2f} | confidence={tb_conf:.1f}%"
        )
        return result

    # ------------------------------------------------------------------
    # Ana analiz
    # ------------------------------------------------------------------

    def _analyze_inner(self,
                       df_m5: pd.DataFrame,
                       spread: float = 0.0,
                       mt5_atr: float = 0.0) -> SignalResult:
        """Trendbox tabanlı ana analiz — session filtresi dışında tüm mantık burada."""
        result = SignalResult()
        result.details.update({
            "trendbox_dominant": "NONE",
            "atr_status":        "NORMAL",
        })

        # --- Veri yeterliliği ---
        if df_m5 is None or len(df_m5) < self.MIN_BARS_M5:
            bars = len(df_m5) if df_m5 is not None else 0
            result.details["filter_reason"] = (
                f"Yetersiz M5 verisi: {bars} < {self.MIN_BARS_M5}"
            )
            return result

        current_price = float(df_m5["close"].iloc[-1])
        result.entry_price = round(current_price, 5)

        # --- Spread filtresi ---
        if spread > 0 and spread > self.max_spread:
            result.details["filter_reason"] = (
                f"Spread çok yüksek: {spread:.0f} > {self.max_spread:.0f}"
            )
            return result

        # --- ATR ---
        atr_series = _atr(df_m5, self.atr_period)
        local_atr  = float(atr_series.iloc[-1])

        if mt5_atr > 0:
            current_atr = mt5_atr
        elif not np.isnan(local_atr) and local_atr > 0:
            current_atr = local_atr
        else:
            result.details["filter_reason"] = "ATR hesaplanamadı"
            return result

        result.atr = round(current_atr, 5)
        if self.config:
            self.config["_last_atr"] = current_atr

        # --- ATR volatilite filtresi ---
        atr_blocked, atr_reason = self._check_atr_volatility_filter(atr_series, current_atr)
        if atr_blocked:
            result.details["atr_status"]    = "HIGH" if "yüksek" in atr_reason.lower() else "LOW"
            result.details["filter_reason"] = atr_reason
            return result
        result.details["atr_status"] = "NORMAL"

        # --- Trendbox Dominant Signal ---
        tb_dir, tb_conf, tb_meta = _trendbox_dominant_signal(
            df=df_m5,
            ema_period=self.tb_ema_period,
            atr_period=self.tb_atr_period,
            atr_mult=self.tb_atr_mult,
            rsi_period=self.tb_rsi_period,
        )

        result.details.update({
            "trendbox_dominant":   tb_dir,
            "trendbox_confidence": round(tb_conf, 2),
            "trendbox_meta":       tb_meta,
        })

        log.info(
            f"[Trendbox] direction={tb_dir} confidence={tb_conf:.1f}% | "
            f"price={tb_meta.get('price')} EMA={tb_meta.get('ema')} "
            f"RSI={tb_meta.get('rsi')} "
            f"bull_votes={int(tb_meta.get('bullish_votes', 0))} "
            f"bear_votes={int(tb_meta.get('bearish_votes', 0))}"
        )

        if tb_dir == "NONE":
            result.details["filter_reason"] = (
                f"Trendbox: oylar eşit "
                f"(bull={int(tb_meta.get('bullish_votes', 0))} "
                f"bear={int(tb_meta.get('bearish_votes', 0))})"
            )
            result.timeframe_scores = {"H1": 0.0, "M15": 0.0, "M5": 0.0, "M1": 0.0}
            return result

        if tb_conf < self.min_score:
            result.details["filter_reason"] = (
                f"Trendbox güven düşük: {tb_conf:.1f}% < {self.min_score:.0f}%"
            )
            result.total_score = round(tb_conf, 2)
            result.strength    = round(tb_conf, 2)
            result.timeframe_scores = {
                "H1": 0.0, "M15": 0.0, "M5": round(tb_conf, 2), "M1": 0.0
            }
            return result

        # --- Cooldown ---
        now = datetime.now()
        if self._last_signal_time is not None:
            elapsed = (now - self._last_signal_time).total_seconds()
            if elapsed < self.cooldown_seconds:
                remaining = self.cooldown_seconds - elapsed
                log.info(
                    f"[Cooldown] Son sinyalden {elapsed:.1f}s geçti, "
                    f"{remaining:.1f}s daha bekleniyor"
                )
                result.details["filter_reason"] = (
                    f"Cooldown: {remaining:.1f}s kaldı "
                    f"({self.cooldown_seconds:.0f}s limit)"
                )
                result.total_score = round(tb_conf, 2)
                result.strength    = round(tb_conf, 2)
                result.timeframe_scores = {
                    "H1": 0.0, "M15": 0.0, "M5": round(tb_conf, 2), "M1": 0.0
                }
                return result

        # --- SL / TP hesapla ---
        direction = tb_dir
        sl_price, sl_dist, tp_price, tp_dist = self._calc_sl_tp(
            df_m5, direction, current_price, current_atr
        )

        tp1_dist  = sl_dist * 1.0
        tp2_dist  = sl_dist * 1.5
        if direction == "BUY":
            tp1_price = current_price + tp1_dist
            tp2_price = current_price + tp2_dist
        else:
            tp1_price = current_price - tp1_dist
            tp2_price = current_price - tp2_dist

        # --- Sinyal üret ---
        self._last_signal_time = now

        result.direction   = direction
        result.total_score = round(tb_conf, 2)
        result.strength    = round(tb_conf, 2)
        result.sl_distance = round(sl_dist, 5)
        result.tp_distance = round(tp_dist, 5)
        result.sl_price    = round(sl_price, 5)
        result.tp_price    = round(tp_price, 5)
        result.tp1_price   = round(tp1_price, 5)
        result.tp2_price   = round(tp2_price, 5)
        result.swing_sl    = round(sl_price, 5)
        result.m5_score    = round(tb_conf, 2)
        result.timeframe_scores = {
            "H1": 0.0, "M15": 0.0, "M5": round(tb_conf, 2), "M1": 0.0
        }
        result.active_signals = [f"Trendbox_{direction}"]
        result.details.update({
            "sl_dist": round(sl_dist, 5),
            "tp_dist": round(tp_dist, 5),
            "rr":      round(tp_dist / max(sl_dist, 1e-9), 2),
        })

        # Session boost: London/NY kesişimi
        if self._is_london_ny_session():
            result.session_boost = True
            result.strength = min(150.0, result.strength * 1.5)
            result.active_signals.append("London_NY_Session_Boost")
            log.info("[Session] London/NY session boost uygulandı (+50%)")

        log.info(
            f"[Signal] {direction} | "
            f"entry={current_price:.2f} SL={sl_price:.2f} "
            f"TP1={tp1_price:.2f} TP2={tp2_price:.2f} TP={tp_price:.2f} | "
            f"RR=1:{self.rr_ratio:.1f} | ATR={current_atr:.4f} | "
            f"confidence={tb_conf:.1f}% session_boost={result.session_boost}"
        )
        return result

    # ------------------------------------------------------------------
    # SL/TP hesaplama
    # ------------------------------------------------------------------

    def _calc_sl_tp(
        self,
        df_m5: pd.DataFrame,
        direction: str,
        current_price: float,
        current_atr: float,
    ) -> Tuple[float, float, float, float]:
        """
        Swing tabanlı SL, ATR destekli minimum; TP = SL × RR oranı.

        Returns: (sl_price, sl_dist, tp_price, tp_dist)
        """
        min_dist = current_atr * self.atr_sl_mult

        if direction == "BUY":
            swing_sl = _swing_low(df_m5, self.sl_lookback)
            if np.isnan(swing_sl):
                sl_dist  = min_dist
                sl_price = current_price - sl_dist
            else:
                sl_dist = current_price - swing_sl
                if sl_dist < min_dist:
                    sl_dist = min_dist
                sl_price = current_price - sl_dist
            tp_dist  = sl_dist * self.rr_ratio
            tp_price = current_price + tp_dist
        else:
            swing_sl = _swing_high(df_m5, self.sl_lookback)
            if np.isnan(swing_sl):
                sl_dist  = min_dist
                sl_price = current_price + sl_dist
            else:
                sl_dist = swing_sl - current_price
                if sl_dist < min_dist:
                    sl_dist = min_dist
                sl_price = current_price + sl_dist
            tp_dist  = sl_dist * self.rr_ratio
            tp_price = current_price - tp_dist

        return sl_price, sl_dist, tp_price, tp_dist

    # ------------------------------------------------------------------
    # ATR volatilite filtresi
    # ------------------------------------------------------------------

    def _check_atr_volatility_filter(self, atr_series: pd.Series,
                                      current_atr: float) -> Tuple[bool, str]:
        """
        ATR çok yüksek (haber) veya çok düşük (sıkışma) ise işlem açma.
        Returns: (blocked, reason)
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
                f"(ATR={current_atr:.5f} > avg={avg_atr:.5f} × {self.atr_max_multiplier})"
            )
            return True, reason

        if current_atr < avg_atr * self.atr_min_multiplier:
            reason = "ATR çok düşük, sıkışma bölgesi"
            log.info(
                f"[ATRFilter] {reason} "
                f"(ATR={current_atr:.5f} < avg={avg_atr:.5f} × {self.atr_min_multiplier})"
            )
            return True, reason

        return False, ""

    # ------------------------------------------------------------------
    # Seans filtreleri
    # ------------------------------------------------------------------

    def _is_london_ny_session(self) -> bool:
        """London/NY overlap oturumunda mı? (Varsayılan 15:30–19:00 TSİ)"""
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
            log.warning(f"[Session] Seans saati kontrolü başarısız: {exc}")
            return False

    def _is_session_opening_blocked(self) -> Tuple[bool, str]:
        """
        Seans açılış / gece / haber yasak bölgesi kontrolü (UTC+3).
        Returns: (is_blocked, reason_label)
        """
        filters = self.config.get("filters", {})

        # Gece filtresi
        if filters.get("night_filter_enabled", True):
            night_start = str(filters.get("night_filter_start", "23:00"))
            night_end   = str(filters.get("night_filter_end",   "01:00"))
            try:
                if self._is_time_in_range(
                    now=datetime.now(), start_str=night_start, end_str=night_end
                ):
                    return True, f"gece filtresi {night_start}-{night_end}"
            except Exception as exc:
                log.warning(f"[SessionFilter] Gece filtresi saat ayrıştırma hatası: {exc}")

        if not filters.get("session_filter_enabled", True):
            return False, ""

        minutes = int(filters.get("session_filter_minutes", 15))
        now = datetime.now()
        cur = now.hour * 60 + now.minute

        if filters.get("london_filter_enabled", True):
            opening_str = filters.get("london_opening_time", "10:00")
            try:
                oh, om     = map(int, opening_str.split(":"))
                opening_min = oh * 60 + om
                if (opening_min - minutes) <= cur < (opening_min + minutes):
                    return True, f"Londra açılışı {opening_str}"
            except Exception as exc:
                log.warning(f"[SessionFilter] Londra filtresi saat ayrıştırma hatası: {exc}")

        if filters.get("newyork_filter_enabled", True):
            opening_str = filters.get("newyork_opening_time", "16:30")
            try:
                oh, om     = map(int, opening_str.split(":"))
                opening_min = oh * 60 + om
                if (opening_min - minutes) <= cur < (opening_min + minutes):
                    return True, f"New York açılışı {opening_str}"
            except Exception as exc:
                log.warning(f"[SessionFilter] New York filtresi saat ayrıştırma hatası: {exc}")

        if filters.get("news_session_filter_enabled", True):
            news_str = filters.get("news_session_time", "15:30")
            try:
                nh, nm   = map(int, news_str.split(":"))
                news_min = nh * 60 + nm
                if (news_min - minutes) <= cur < (news_min + minutes):
                    return True, f"ekonomik haber saati {news_str}"
            except Exception as exc:
                log.warning(f"[SessionFilter] Haber filtresi saat ayrıştırma hatası: {exc}")

        return False, ""

    def _is_time_in_range(self, now: datetime, start_str: str, end_str: str) -> bool:
        """Gece yarısını aşan aralıkları da destekleyen saat karşılaştırması."""
        sh, sm = map(int, start_str.split(":"))
        eh, em = map(int, end_str.split(":"))
        cur_min   = now.hour * 60 + now.minute
        start_min = sh * 60 + sm
        end_min   = eh * 60 + em

        if start_min == end_min:
            return False
        if start_min < end_min:
            return start_min <= cur_min < end_min
        return cur_min >= start_min or cur_min < end_min
