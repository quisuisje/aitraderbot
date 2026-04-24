"""XAUUSD multi-timeframe strategy.

Flow (per project spec):
  1. M15 EMA50      → Trend filter (close above → BUY only, below → SELL only)
  2. M5  HH/HL-LL/LH → Market structure confirmation
  3. M1  pullback + first trigger candle close → Entry trigger
  4. Volume teyidi (M1 / M5 / M15)
  5. Dynamic TP/SL from M5 ATR (targeting ~5 minute TP hit)
  6. Dynamic ATR-based lot in [dynamic_lot_min, dynamic_lot_max]
"""
from __future__ import annotations

import traceback
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .logger import setup_logger

log = setup_logger("Strategy")


@dataclass
class SignalResult:
    """Signal container consumed by UI / DB / TradeManager."""

    direction: Optional[str] = None       # "BUY" | "SELL" | None
    strength: float = 0.0
    active_signals: List[str] = field(default_factory=list)

    # Price / risk
    atr: float = 0.0
    sl_distance: float = 0.0
    tp_distance: float = 0.0
    entry_price: float = 0.0
    sl_price: float = 0.0
    tp_price: float = 0.0
    details: Dict[str, Any] = field(default_factory=dict)

    # Dynamic lot size (ATR based, clamped to [0.02, 0.07] by default)
    dynamic_lot: float = 0.0

    # Backward-compat fields consumed by web_server / UI / trade_manager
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


# ------------------------------------------------------------------
# Indicator helpers (also imported by trade_manager chart helpers)
# ------------------------------------------------------------------
def _ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def _rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    # Bars with no losses (strictly rising) → RSI = 100.
    rsi = rsi.where(~((avg_loss == 0) & (avg_gain > 0)), 100.0)
    # Bars with no movement at all → neutral 50 rather than NaN.
    rsi = rsi.where(~((avg_loss == 0) & (avg_gain == 0)), 50.0)
    return rsi


def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["high"]
    low = df["low"]
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1 / period, adjust=False).mean()


def _volume_series(df: Optional[pd.DataFrame]) -> pd.Series:
    """Return the best-available volume column as a float Series.

    Prefers `real_volume` (broker level) and falls back to `tick_volume`
    (which is always populated by MT5).
    """
    if df is None or len(df) == 0:
        return pd.Series(dtype=float)
    rv = df.get("real_volume") if hasattr(df, "get") else None
    tv = df.get("tick_volume") if hasattr(df, "get") else None
    if rv is not None and float(rv.sum() or 0.0) > 0.0:
        return rv.astype(float)
    if tv is not None:
        return tv.astype(float)
    return pd.Series(np.zeros(len(df)), index=df.index)


# ------------------------------------------------------------------
# Swing / market-structure detection (HH / HL / LL / LH)
# ------------------------------------------------------------------
def _find_swing_points(
    df: pd.DataFrame, left: int = 2, right: int = 2
) -> Tuple[List[Tuple[int, float]], List[Tuple[int, float]]]:
    """Return lists of (bar_index, price) for confirmed swing highs and lows.

    A swing high at bar *i* requires `high[i]` to be the maximum within the
    window `[i-left, i+right]`; a swing low mirrors this with the minimum.
    Only swings that already have `right` bars after them are returned — this
    means they are confirmed and won't flip on the next tick.
    """
    if df is None or len(df) < (left + right + 1):
        return [], []

    highs = df["high"].values
    lows = df["low"].values
    last_i = len(df) - right - 1

    swings_high: List[Tuple[int, float]] = []
    swings_low: List[Tuple[int, float]] = []

    for i in range(left, last_i + 1):
        window_h = highs[i - left:i + right + 1]
        window_l = lows[i - left:i + right + 1]
        if float(highs[i]) == float(window_h.max()):
            swings_high.append((i, float(highs[i])))
        if float(lows[i]) == float(window_l.min()):
            swings_low.append((i, float(lows[i])))

    return swings_high, swings_low


def _is_hh_hl(swings_high, swings_low) -> bool:
    """Higher High + Higher Low structure (bullish continuation)."""
    if len(swings_high) < 2 or len(swings_low) < 2:
        return False
    return (
        swings_high[-1][1] > swings_high[-2][1]
        and swings_low[-1][1] > swings_low[-2][1]
    )


def _is_ll_lh(swings_high, swings_low) -> bool:
    """Lower Low + Lower High structure (bearish continuation)."""
    if len(swings_high) < 2 or len(swings_low) < 2:
        return False
    return (
        swings_low[-1][1] < swings_low[-2][1]
        and swings_high[-1][1] < swings_high[-2][1]
    )


# ------------------------------------------------------------------
# Main strategy class
# ------------------------------------------------------------------
class GoldStrategy:
    """Multi-timeframe XAUUSD strategy implementing:

    - M15 EMA50 trend filter
    - M5  HH/HL (long) or LL/LH (short) structure confirmation
    - M1  pullback + trigger candle entry
    - Volume teyidi across M1/M5/M15
    - Dynamic ATR-based TP/SL (~5 minute TP target)
    - Dynamic ATR-based lot in [lot_min, lot_max]
    """

    def __init__(self, config: dict):
        self.config = config or {}
        self._load_params()

    def reload_config(self, config: dict):
        self.config = config or {}
        self._load_params()

    def _load_params(self):
        strat = (self.config.get("strategy") or {})
        risk = (self.config.get("risk") or {})
        filters = (self.config.get("filters") or {})

        # Master on/off switch
        self.enabled: bool = bool(strat.get("enabled", True))

        # Strategy / indicator parameters
        self.ema_period: int = int(strat.get("ema50_period", 50))
        self.atr_period: int = int(strat.get("atr_period", 14))
        self.swing_left: int = int(strat.get("swing_left", 2))
        self.swing_right: int = int(strat.get("swing_right", 2))
        self.swing_lookback: int = int(strat.get("swing_lookback", 5))
        self.pullback_bars: int = int(strat.get("pullback_bars", 3))

        # TP/SL distance multipliers (applied to M5 ATR)
        self.tp_atr_mult: float = float(strat.get("tp_atr_mult", 0.5))
        self.sl_atr_mult: float = float(strat.get("sl_atr_mult", 0.8))

        # Volume filter
        self.vol_ma_period: int = int(strat.get("volume_ma_period", 20))
        self.vol_min_mult: float = float(strat.get("volume_min_multiplier", 0.8))

        # Volatility filter: reject signals when current ATR is too extreme
        # compared to its rolling average.
        volf = strat.get("volatility_filter") or {}
        self.atr_max_mult: float = float(volf.get("atr_max_multiplier", 2.0))
        self.atr_min_mult: float = float(volf.get("atr_min_multiplier", 0.5))

        # Night filter: skip signals during the configured quiet window.
        self.night_start: str = str(filters.get("night_filter_start", "") or "")
        self.night_end: str = str(filters.get("night_filter_end", "") or "")

        # Dynamic ATR → lot mapping
        self.lot_min: float = float(risk.get("dynamic_lot_min", 0.02))
        self.lot_max: float = float(risk.get("dynamic_lot_max", 0.07))
        self.atr_min_for_lot: float = float(risk.get("dynamic_lot_atr_min", 0.3))
        self.atr_max_for_lot: float = float(risk.get("dynamic_lot_atr_max", 3.0))

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def _in_night_window(self, now: Optional[datetime] = None) -> bool:
        """True if local time falls inside [night_filter_start, night_filter_end].

        The window may wrap midnight (e.g. 23:00 → 01:00).
        Empty/invalid values disable the filter.
        """
        start_s = self.night_start
        end_s = self.night_end
        if not start_s or not end_s:
            return False

        def _to_min(val: str) -> int:
            try:
                hh, mm = str(val).split(":")
                return int(hh) * 60 + int(mm)
            except Exception:
                return -1

        start = _to_min(start_s)
        end = _to_min(end_s)
        if start < 0 or end < 0:
            return False

        n = now or datetime.now()
        cur = n.hour * 60 + n.minute
        if start == end:
            return False
        if start < end:
            return start <= cur <= end
        # Wrap past midnight
        return cur >= start or cur <= end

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
        result = SignalResult()
        result.timeframe_scores = {"H1": 0.0, "M15": 0.0, "M5": 0.0, "M1": 0.0}
        result.details["spread"] = float(spread)

        # Master switch — if strategy disabled, return empty signal.
        if not self.enabled:
            result.details["filter_reason"] = "Strateji devre dışı (strategy.enabled=false)"
            return result

        # Night filter — no new signals during the configured quiet window.
        if self._in_night_window():
            result.details["filter_reason"] = (
                f"Gece filtresi aktif ({self.night_start}-{self.night_end})"
            )
            return result

        try:
            # ---- Data sanity ------------------------------------------------
            min_m5_bars = max(self.ema_period + 10, 60)
            min_m15_bars = max(self.ema_period + 10, 60)
            min_m1_bars = self.pullback_bars + 5

            if df_m5 is None or len(df_m5) < min_m5_bars:
                result.details["filter_reason"] = "Yetersiz M5 veri"
                return result
            if df_m15 is None or len(df_m15) < min_m15_bars:
                result.details["filter_reason"] = "Yetersiz M15 veri"
                return result
            if df_m1 is None or len(df_m1) < min_m1_bars:
                result.details["filter_reason"] = "Yetersiz M1 veri"
                return result

            # ---- Entry price & ATR (M5) -------------------------------------
            entry_price = float(df_m1["close"].iloc[-1])
            result.entry_price = entry_price

            atr_m5_series = _atr(df_m5, self.atr_period)
            atr_m5 = float(atr_m5_series.iloc[-1])
            if not np.isfinite(atr_m5) or atr_m5 <= 0:
                atr_m5 = float(mt5_atr or 0.0)
            result.atr = atr_m5

            if atr_m5 <= 0:
                result.details["filter_reason"] = "ATR geçersiz"
                return result

            # Volatility filter: skip signal when current ATR is wildly out of
            # range relative to its recent average. Protects against flash moves
            # (too high) and dead market (too low).
            try:
                atr_tail = atr_m5_series.tail(max(self.vol_ma_period, 20)).dropna()
                atr_avg = float(atr_tail.mean()) if len(atr_tail) > 0 else 0.0
                if atr_avg > 0:
                    upper = atr_avg * self.atr_max_mult
                    lower = atr_avg * self.atr_min_mult
                    result.details["atr_avg"] = atr_avg
                    result.details["atr_upper_limit"] = upper
                    result.details["atr_lower_limit"] = lower
                    if atr_m5 > upper:
                        result.details["filter_reason"] = (
                            f"Volatilite yüksek: ATR={atr_m5:.3f} > {upper:.3f} "
                            f"(avg*{self.atr_max_mult:.2f})"
                        )
                        return result
                    if atr_m5 < lower:
                        result.details["filter_reason"] = (
                            f"Volatilite düşük: ATR={atr_m5:.3f} < {lower:.3f} "
                            f"(avg*{self.atr_min_mult:.2f})"
                        )
                        return result
            except Exception as _volf_exc:
                log.debug(f"[Strategy] volatility_filter hatası: {_volf_exc}")

            # ---- Volume data (M1 / M5 / M15) --------------------------------
            vol_m1 = _volume_series(df_m1)
            vol_m5 = _volume_series(df_m5)
            vol_m15 = _volume_series(df_m15)

            def _last(series: pd.Series) -> float:
                return float(series.iloc[-1]) if len(series) > 0 else 0.0

            def _avg(series: pd.Series) -> float:
                if len(series) == 0:
                    return 0.0
                tail = series.tail(self.vol_ma_period)
                return float(tail.mean()) if len(tail) > 0 else 0.0

            vol_m1_last, vol_m1_avg = _last(vol_m1), _avg(vol_m1)
            vol_m5_last, vol_m5_avg = _last(vol_m5), _avg(vol_m5)
            vol_m15_last, vol_m15_avg = _last(vol_m15), _avg(vol_m15)

            result.details.update({
                "volume_m1":      vol_m1_last,
                "volume_m5":      vol_m5_last,
                "volume_m15":     vol_m15_last,
                "volume_m1_avg":  vol_m1_avg,
                "volume_m5_avg":  vol_m5_avg,
                "volume_m15_avg": vol_m15_avg,
            })

            # ---- 1) M15 EMA50 trend filter ----------------------------------
            ema50_m15_series = _ema(df_m15["close"], self.ema_period)
            ema50_m15_last = float(ema50_m15_series.iloc[-1])
            m15_close_last = float(df_m15["close"].iloc[-1])

            if not np.isfinite(ema50_m15_last) or ema50_m15_last <= 0:
                result.details["filter_reason"] = "M15 EMA50 hesaplanamadı"
                return result

            if m15_close_last > ema50_m15_last:
                trend_dir = "BUY"
            elif m15_close_last < ema50_m15_last:
                trend_dir = "SELL"
            else:
                trend_dir = None

            result.details.update({
                "m15_close":  m15_close_last,
                "m15_ema50":  ema50_m15_last,
                "m15_trend":  trend_dir or "NEUTRAL",
            })

            if trend_dir is None:
                result.details["filter_reason"] = "M15 trendi nötr (close == EMA50)"
                return result

            # Also compute M5 EMA50 (asked for in spec, used as secondary context)
            ema50_m5_last = float(_ema(df_m5["close"], self.ema_period).iloc[-1])
            result.details["m5_ema50"] = ema50_m5_last

            # ---- 2) M5 HH/HL (BUY) or LL/LH (SELL) structure ---------------
            swings_hi_m5, swings_lo_m5 = _find_swing_points(
                df_m5, left=self.swing_left, right=self.swing_right
            )
            swings_hi_m5 = swings_hi_m5[-self.swing_lookback:]
            swings_lo_m5 = swings_lo_m5[-self.swing_lookback:]

            structure_label = "NONE"
            structure_ok = False
            if trend_dir == "BUY" and _is_hh_hl(swings_hi_m5, swings_lo_m5):
                structure_ok = True
                structure_label = "HH+HL"
            elif trend_dir == "SELL" and _is_ll_lh(swings_hi_m5, swings_lo_m5):
                structure_ok = True
                structure_label = "LL+LH"

            result.details["m5_structure"] = structure_label
            result.details["m5_swings_hi"] = [round(p, 5) for _, p in swings_hi_m5]
            result.details["m5_swings_lo"] = [round(p, 5) for _, p in swings_lo_m5]

            if not structure_ok:
                result.details["filter_reason"] = (
                    f"M5 yapısı {trend_dir} trendine uymuyor (structure={structure_label})"
                )
                return result

            # ---- 3) M1 pullback + trigger candle ----------------------------
            m1_open = df_m1["open"].values
            m1_close = df_m1["close"].values

            # Need at least pullback_bars + 1 closed trigger + 1 forming bar
            if len(m1_close) < self.pullback_bars + 2:
                result.details["filter_reason"] = "M1 pullback için yeterli bar yok"
                return result

            # Use the most recently CLOSED M1 bar as the trigger candidate
            # (index -1 is still forming and unstable tick-to-tick).
            trig = len(m1_close) - 2
            trigger_bull = m1_close[trig] > m1_open[trig]
            trigger_bear = m1_close[trig] < m1_open[trig]

            prior_start = max(0, trig - self.pullback_bars)
            prior_opens = m1_open[prior_start:trig]
            prior_closes = m1_close[prior_start:trig]

            if trend_dir == "BUY":
                against = int(np.sum(prior_closes < prior_opens))
                pullback_ok = against >= 1 and trigger_bull
            else:  # SELL
                against = int(np.sum(prior_closes > prior_opens))
                pullback_ok = against >= 1 and trigger_bear

            result.details.update({
                "m1_pullback_against": against,
                "m1_trigger_bull":     bool(trigger_bull),
                "m1_trigger_bear":     bool(trigger_bear),
            })

            if not pullback_ok:
                result.details["filter_reason"] = (
                    f"M1 tetik yok (against={against} "
                    f"bull={trigger_bull} bear={trigger_bear})"
                )
                return result

            # ---- Volume confirmation (M1 / M5 / M15) ------------------------
            vol_ok_m1 = vol_m1_last >= vol_m1_avg * self.vol_min_mult
            vol_ok_m5 = vol_m5_last >= vol_m5_avg * self.vol_min_mult
            vol_ok_m15 = vol_m15_last >= vol_m15_avg * self.vol_min_mult
            result.details.update({
                "vol_ok_m1":  vol_ok_m1,
                "vol_ok_m5":  vol_ok_m5,
                "vol_ok_m15": vol_ok_m15,
            })

            if not (vol_ok_m1 and vol_ok_m5 and vol_ok_m15):
                result.details["filter_reason"] = (
                    f"Hacim teyidi yetersiz "
                    f"(m1={vol_ok_m1}, m5={vol_ok_m5}, m15={vol_ok_m15})"
                )
                return result

            # ---- 4) Dynamic TP/SL (M5 ATR scaled for ~5 min TP hit) ---------
            tp_distance = atr_m5 * self.tp_atr_mult
            sl_distance = atr_m5 * self.sl_atr_mult

            if trend_dir == "BUY":
                sl_price = entry_price - sl_distance
                tp_price = entry_price + tp_distance
            else:
                sl_price = entry_price + sl_distance
                tp_price = entry_price - tp_distance

            result.direction = trend_dir
            result.sl_distance = sl_distance
            result.tp_distance = tp_distance
            result.sl_price = round(sl_price, 5)
            result.tp_price = round(tp_price, 5)
            # TP1/TP2 mirror tp_price so existing partial-TP code stays consistent
            result.tp1_price = result.tp_price
            result.tp2_price = result.tp_price
            result.swing_sl = result.sl_price

            # ---- 5) Dynamic ATR-based lot -----------------------------------
            result.dynamic_lot = self.calculate_dynamic_lot(atr_m5)

            # ---- Scoring & UI fields ----------------------------------------
            result.total_score = 85.0
            result.strength = 85.0
            result.active_signals = [
                f"M15_EMA50_{trend_dir}",
                f"M5_{structure_label}",
                "M1_PULLBACK_TRIGGER",
                "VOL_OK_M1_M5_M15",
            ]
            result.timeframe_scores = {
                "H1": 0.0, "M15": 90.0, "M5": 85.0, "M1": 80.0,
            }
            result.m15_score = 90.0
            result.m5_score = 85.0
            result.m1_score = 80.0
            result.scalping_signal = True
            result.details.pop("filter_reason", None)
            result.details.update({
                "tp_atr_mult": self.tp_atr_mult,
                "sl_atr_mult": self.sl_atr_mult,
                "dynamic_lot": result.dynamic_lot,
            })
            return result

        except Exception as exc:
            tb = traceback.format_exc()
            log.error(f"[Strategy] analyze hatası: {exc}\n{tb}")
            err = SignalResult()
            err.details["error"] = str(exc)
            err.details["traceback"] = tb
            return err

    # ------------------------------------------------------------------
    # Dynamic ATR-based lot sizing
    # ------------------------------------------------------------------
    def calculate_dynamic_lot(self, atr: float) -> float:
        """Map current M5 ATR to a lot size inside [lot_min, lot_max].

        Low volatility → larger lot (closer to lot_max, safer to size up).
        High volatility → smaller lot (closer to lot_min, protect equity).

        The result is rounded to the standard 0.01 lot step.
        """
        lo = max(1e-9, float(self.atr_min_for_lot))
        hi = max(lo + 1e-9, float(self.atr_max_for_lot))
        a = max(lo, min(float(atr), hi))
        t = (a - lo) / (hi - lo)  # 0..1 (0=calm, 1=volatile)
        lot = self.lot_max - t * (self.lot_max - self.lot_min)
        lot = max(self.lot_min, min(self.lot_max, lot))
        lot = round(lot / 0.01) * 0.01
        return round(lot, 2)

    # ------------------------------------------------------------------
    # Legacy helpers kept for API compatibility (no-ops)
    # ------------------------------------------------------------------
    def analyze_slow(self, *args, **kwargs):
        return None

    def analyze_fast(self, *args, **kwargs) -> SignalResult:
        result = SignalResult()
        result.timeframe_scores = {"H1": 0.0, "M15": 0.0, "M5": 0.0, "M1": 0.0}
        return result
