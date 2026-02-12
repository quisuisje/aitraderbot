"""AI Trap Detector - Detects fake breakouts, stop hunts, liquidity sweeps, and market traps.

This module analyzes price action microstructure to identify:
1. Stop Hunt Detection - When price briefly pierces a key level to trigger stops then reverses
2. Fake Breakout Detection - When price breaks a level but lacks follow-through
3. Liquidity Sweep Detection - When smart money sweeps liquidity pools before reversing
4. Bull/Bear Trap Detection - When price creates false signals to trap traders
5. Whipsaw Detection - Rapid back-and-forth movements designed to shake out positions
6. Absorption Detection - When large orders absorb selling/buying pressure at key levels
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TrapSignal:
    """Individual trap detection signal."""
    trap_type: str  # "stop_hunt", "fake_breakout", "liquidity_sweep", "bull_trap", "bear_trap", "whipsaw", "absorption"
    direction: str  # "bullish" (trap was bearish, real move is up), "bearish" (trap was bullish, real move is down)
    confidence: float  # 0-100
    level: float  # Price level where trap occurred
    description: str


@dataclass
class TrapAnalysis:
    """Complete trap analysis result."""
    traps_detected: list[TrapSignal] = field(default_factory=list)
    trap_risk_score: float = 0.0  # 0-100, higher = more dangerous to trade
    safe_to_trade: bool = True
    recommended_direction: str = "none"  # Direction suggested by trap analysis
    trap_count: int = 0
    description: str = ""

    @property
    def has_traps(self) -> bool:
        return len(self.traps_detected) > 0

    @property
    def highest_confidence_trap(self) -> TrapSignal | None:
        if not self.traps_detected:
            return None
        return max(self.traps_detected, key=lambda t: t.confidence)


def analyze_traps(
    df: pd.DataFrame,
    current_price: float | None = None,
    lookback: int = 50,
) -> TrapAnalysis:
    """Perform comprehensive trap analysis on price data.

    Args:
        df: OHLCV DataFrame
        current_price: Current market price
        lookback: Number of candles to analyze

    Returns:
        TrapAnalysis with all detected traps and risk assessment
    """
    if df.empty or len(df) < 20:
        return TrapAnalysis()

    if current_price is None:
        current_price = float(df["close"].iloc[-1])

    data = df.tail(lookback).copy()
    traps: list[TrapSignal] = []

    # Run all trap detectors
    traps.extend(_detect_stop_hunts(data, current_price))
    traps.extend(_detect_fake_breakouts(data, current_price))
    traps.extend(_detect_liquidity_sweeps(data, current_price))
    traps.extend(_detect_bull_bear_traps(data, current_price))
    traps.extend(_detect_whipsaws(data))
    traps.extend(_detect_absorption(data, current_price))
    traps.extend(_detect_volume_divergence_traps(data, current_price))

    # Calculate overall trap risk
    trap_risk = _calculate_trap_risk(traps, data)

    # Determine recommended direction from traps
    rec_direction = _trap_recommended_direction(traps)

    safe = trap_risk < 60

    descriptions = [t.description for t in traps[:3]]  # Top 3
    desc = " | ".join(descriptions) if descriptions else "Tuzak tespit edilmedi"

    return TrapAnalysis(
        traps_detected=traps,
        trap_risk_score=round(trap_risk, 1),
        safe_to_trade=safe,
        recommended_direction=rec_direction,
        trap_count=len(traps),
        description=desc,
    )


def _detect_stop_hunts(df: pd.DataFrame, current_price: float) -> list[TrapSignal]:
    """Detect stop hunt patterns.

    Stop hunt: Price briefly pierces a key level (recent high/low),
    triggers stops, then reverses sharply. Characterized by:
    - Long wick beyond key level
    - Close back inside the range
    - Increased volume on the wick candle
    """
    traps = []
    if len(df) < 15:
        return traps

    highs = df["high"].values
    lows = df["low"].values
    closes = df["close"].values
    opens = df["open"].values
    volumes = df["tick_volume"].values if "tick_volume" in df.columns else None

    # Find recent swing highs and lows (last 20 candles, excluding last 3)
    swing_high = np.max(highs[-20:-3]) if len(highs) >= 20 else np.max(highs[:-3])
    swing_low = np.min(lows[-20:-3]) if len(lows) >= 20 else np.min(lows[:-3])

    # Check last 3 candles for stop hunt above
    for i in range(-3, 0):
        candle_high = highs[i]
        candle_close = closes[i]
        candle_open = opens[i]
        candle_low = lows[i]
        candle_range = candle_high - candle_low
        if candle_range <= 0:
            continue

        # Stop hunt above: wick above swing high but close below
        if candle_high > swing_high and candle_close < swing_high:
            upper_wick = candle_high - max(candle_close, candle_open)
            wick_ratio = upper_wick / candle_range

            confidence = 40.0
            if wick_ratio > 0.6:
                confidence += 25
            elif wick_ratio > 0.4:
                confidence += 15

            if candle_close < candle_open:  # Bearish candle after wick
                confidence += 15

            if volumes is not None:
                avg_vol = np.mean(volumes[-20:-3])
                if avg_vol > 0 and volumes[i] > avg_vol * 1.3:
                    confidence += 10

            if confidence >= 50:
                traps.append(TrapSignal(
                    trap_type="stop_hunt",
                    direction="bearish",
                    confidence=min(confidence, 95),
                    level=swing_high,
                    description=f"Stop hunt yukarida: {swing_high:.2f} uzerinde wick, geri dondu",
                ))

        # Stop hunt below: wick below swing low but close above
        if candle_low < swing_low and candle_close > swing_low:
            lower_wick = min(candle_close, candle_open) - candle_low
            wick_ratio = lower_wick / candle_range

            confidence = 40.0
            if wick_ratio > 0.6:
                confidence += 25
            elif wick_ratio > 0.4:
                confidence += 15

            if candle_close > candle_open:  # Bullish candle after wick
                confidence += 15

            if volumes is not None:
                avg_vol = np.mean(volumes[-20:-3])
                if avg_vol > 0 and volumes[i] > avg_vol * 1.3:
                    confidence += 10

            if confidence >= 50:
                traps.append(TrapSignal(
                    trap_type="stop_hunt",
                    direction="bullish",
                    confidence=min(confidence, 95),
                    level=swing_low,
                    description=f"Stop hunt asagida: {swing_low:.2f} altinda wick, geri dondu",
                ))

    return traps


def _detect_fake_breakouts(df: pd.DataFrame, current_price: float) -> list[TrapSignal]:
    """Detect fake breakout patterns.

    Fake breakout: Price breaks a key level but fails to maintain it.
    Characterized by:
    - Clear break of support/resistance
    - Quick reversal back inside range within 2-3 candles
    - Declining volume on the breakout (no conviction)
    """
    traps = []
    if len(df) < 20:
        return traps

    highs = df["high"].values
    lows = df["low"].values
    closes = df["close"].values
    volumes = df["tick_volume"].values if "tick_volume" in df.columns else None

    # Define range from bars -20 to -5
    range_high = np.max(highs[-20:-5])
    range_low = np.min(lows[-20:-5])
    range_size = range_high - range_low
    if range_size <= 0:
        return traps

    # Check if price broke above range then came back
    recent_highs = highs[-5:]
    recent_closes = closes[-5:]

    # Fake breakout above
    broke_above = np.any(recent_highs > range_high)
    back_inside = recent_closes[-1] < range_high

    if broke_above and back_inside:
        confidence = 45.0
        max_penetration = (np.max(recent_highs) - range_high) / range_size
        if max_penetration < 0.2:  # Shallow penetration = more likely fake
            confidence += 20
        if current_price < range_high - range_size * 0.1:
            confidence += 15

        # Volume check: fake breakouts often have declining volume
        if volumes is not None:
            breakout_vol = np.max(volumes[-5:])
            avg_vol = np.mean(volumes[-20:-5])
            if avg_vol > 0 and breakout_vol < avg_vol * 1.1:
                confidence += 10  # Low volume breakout = likely fake

        if confidence >= 50:
            traps.append(TrapSignal(
                trap_type="fake_breakout",
                direction="bearish",
                confidence=min(confidence, 95),
                level=range_high,
                description=f"Sahte kirilim yukari: {range_high:.2f} kirildi ama tutunamadi",
            ))

    # Fake breakout below
    recent_lows = lows[-5:]
    broke_below = np.any(recent_lows < range_low)
    back_inside_low = recent_closes[-1] > range_low

    if broke_below and back_inside_low:
        confidence = 45.0
        max_penetration = (range_low - np.min(recent_lows)) / range_size
        if max_penetration < 0.2:
            confidence += 20
        if current_price > range_low + range_size * 0.1:
            confidence += 15

        if volumes is not None:
            breakout_vol = np.max(volumes[-5:])
            avg_vol = np.mean(volumes[-20:-5])
            if avg_vol > 0 and breakout_vol < avg_vol * 1.1:
                confidence += 10

        if confidence >= 50:
            traps.append(TrapSignal(
                trap_type="fake_breakout",
                direction="bullish",
                confidence=min(confidence, 95),
                level=range_low,
                description=f"Sahte kirilim asagi: {range_low:.2f} kirildi ama geri dondu",
            ))

    return traps


def _detect_liquidity_sweeps(df: pd.DataFrame, current_price: float) -> list[TrapSignal]:
    """Detect liquidity sweep patterns.

    Liquidity sweep: Smart money pushes price to collect stop-loss orders
    at known liquidity pools (equal highs, equal lows, round numbers),
    then reverses direction.
    """
    traps = []
    if len(df) < 20:
        return traps

    highs = df["high"].values
    lows = df["low"].values
    closes = df["close"].values
    opens = df["open"].values

    # Detect equal highs (liquidity pool above)
    tolerance = current_price * 0.0005  # 0.05% tolerance for "equal" levels
    equal_highs = _find_equal_levels(highs[:-3], tolerance, mode="high")
    equal_lows = _find_equal_levels(lows[:-3], tolerance, mode="low")

    # Check if recent candles swept equal highs then reversed
    for level in equal_highs:
        for i in range(-3, 0):
            if highs[i] > level + tolerance and closes[i] < level:
                body = abs(closes[i] - opens[i])
                upper_wick = highs[i] - max(closes[i], opens[i])
                if body > 0 and upper_wick > body * 0.5:
                    traps.append(TrapSignal(
                        trap_type="liquidity_sweep",
                        direction="bearish",
                        confidence=70.0,
                        level=level,
                        description=f"Likidite taramasi yukari: Esit yuksekler {level:.2f} taranip geri donuldu",
                    ))

    # Check if recent candles swept equal lows then reversed
    for level in equal_lows:
        for i in range(-3, 0):
            if lows[i] < level - tolerance and closes[i] > level:
                body = abs(closes[i] - opens[i])
                lower_wick = min(closes[i], opens[i]) - lows[i]
                if body > 0 and lower_wick > body * 0.5:
                    traps.append(TrapSignal(
                        trap_type="liquidity_sweep",
                        direction="bullish",
                        confidence=70.0,
                        level=level,
                        description=f"Likidite taramasi asagi: Esit dusukler {level:.2f} taranip geri donuldu",
                    ))

    return traps


def _detect_bull_bear_traps(df: pd.DataFrame, current_price: float) -> list[TrapSignal]:
    """Detect bull and bear trap patterns.

    Bull trap: Price breaks above resistance creating a buy signal,
    but then reverses sharply downward, trapping buyers.

    Bear trap: Price breaks below support creating a sell signal,
    but then reverses sharply upward, trapping sellers.
    """
    traps = []
    if len(df) < 15:
        return traps

    closes = df["close"].values
    highs = df["high"].values
    lows = df["low"].values
    opens = df["open"].values
    volumes = df["tick_volume"].values if "tick_volume" in df.columns else None

    # Bull trap: Strong bullish candle(s) followed by sharp reversal
    # Check if 3-5 candles ago we had a strong up move, then reversed
    for start_idx in range(-5, -2):
        end_idx = start_idx + 2
        if end_idx >= 0:
            end_idx = -1

        # Was there a strong up move?
        move_up = closes[end_idx] - closes[start_idx]
        recent_reversal = closes[-1] - closes[end_idx]

        # Bull trap: moved up strongly then came back down
        if move_up > 0 and recent_reversal < -move_up * 0.6:
            # Confirm with candle structure
            last_candle_bearish = closes[-1] < opens[-1]
            confidence = 50.0
            if last_candle_bearish:
                confidence += 15
            if abs(recent_reversal) > abs(move_up):
                confidence += 15
            # Volume confirmation
            if volumes is not None:
                reversal_vol = np.mean(volumes[-2:])
                up_vol = np.mean(volumes[start_idx:end_idx])
                if up_vol > 0 and reversal_vol > up_vol * 1.2:
                    confidence += 10

            if confidence >= 55:
                traps.append(TrapSignal(
                    trap_type="bull_trap",
                    direction="bearish",
                    confidence=min(confidence, 90),
                    level=float(np.max(highs[start_idx:end_idx + 1 if end_idx != -1 else len(highs)])),
                    description="Bull trap: Guclu yukselis sonrasi sert geri donus",
                ))
                break  # One trap per type is enough

        # Bear trap: moved down strongly then came back up
        move_down = closes[start_idx] - closes[end_idx]
        recent_recovery = closes[-1] - closes[end_idx]

        if move_down > 0 and recent_recovery > move_down * 0.6:
            last_candle_bullish = closes[-1] > opens[-1]
            confidence = 50.0
            if last_candle_bullish:
                confidence += 15
            if abs(recent_recovery) > abs(move_down):
                confidence += 15
            if volumes is not None:
                recovery_vol = np.mean(volumes[-2:])
                down_vol = np.mean(volumes[start_idx:end_idx])
                if down_vol > 0 and recovery_vol > down_vol * 1.2:
                    confidence += 10

            if confidence >= 55:
                traps.append(TrapSignal(
                    trap_type="bear_trap",
                    direction="bullish",
                    confidence=min(confidence, 90),
                    level=float(np.min(lows[start_idx:end_idx + 1 if end_idx != -1 else len(lows)])),
                    description="Bear trap: Guclu dusus sonrasi sert geri donus",
                ))
                break

    return traps


def _detect_whipsaws(df: pd.DataFrame) -> list[TrapSignal]:
    """Detect whipsaw patterns - rapid direction changes designed to shake out positions.

    Whipsaw: Price rapidly changes direction multiple times,
    creating confusion and triggering stops on both sides.
    """
    traps = []
    if len(df) < 10:
        return traps

    closes = df["close"].values[-10:]

    # Count direction changes in recent candles
    direction_changes = 0
    for i in range(2, len(closes)):
        prev_dir = closes[i - 1] - closes[i - 2]
        curr_dir = closes[i] - closes[i - 1]
        if prev_dir * curr_dir < 0:  # Direction changed
            direction_changes += 1

    # Whipsaw: many direction changes in short period
    if direction_changes >= 6:
        confidence = min(50 + (direction_changes - 5) * 10, 90)
        traps.append(TrapSignal(
            trap_type="whipsaw",
            direction="none",
            confidence=confidence,
            level=float(closes[-1]),
            description=f"Whipsaw: Son 10 mumda {direction_changes} yon degisikligi - piyasa kaosu",
        ))

    return traps


def _detect_absorption(df: pd.DataFrame, current_price: float) -> list[TrapSignal]:
    """Detect absorption patterns - when large orders absorb selling/buying pressure.

    Absorption occurs at key levels where one side (buyers/sellers) absorbs
    all the pressure from the other side, usually visible as:
    - High volume candles with small bodies at key levels
    - Multiple rejections at the same level
    - Volume increasing but price not moving (one side absorbing the other)
    """
    traps = []
    if len(df) < 15:
        return traps

    closes = df["close"].values
    opens = df["open"].values
    highs = df["high"].values
    lows = df["low"].values
    volumes = df["tick_volume"].values if "tick_volume" in df.columns else None

    if volumes is None:
        return traps

    avg_volume = np.mean(volumes[-20:]) if len(volumes) >= 20 else np.mean(volumes)
    if avg_volume <= 0:
        return traps

    # Check last 5 candles for absorption
    for i in range(-5, 0):
        candle_range = highs[i] - lows[i]
        body = abs(closes[i] - opens[i])
        vol = volumes[i]

        if candle_range <= 0:
            continue

        body_ratio = body / candle_range
        vol_ratio = vol / avg_volume

        # Absorption sign: high volume + small body = one side absorbing the other
        if vol_ratio > 1.5 and body_ratio < 0.3:
            # Determine direction: if at bottom of range, buyers absorbing sellers
            recent_low = np.min(lows[-10:])
            recent_high = np.max(highs[-10:])
            price_range = recent_high - recent_low
            if price_range <= 0:
                continue

            price_position = (closes[i] - recent_low) / price_range

            if price_position < 0.3:
                # At bottom + high vol + small body = buyers absorbing
                traps.append(TrapSignal(
                    trap_type="absorption",
                    direction="bullish",
                    confidence=min(55 + vol_ratio * 10, 90),
                    level=float(lows[i]),
                    description=f"Alici emilimi: Yuksek hacim + kucuk govde dipte - alicilar saticlari yuttu",
                ))
            elif price_position > 0.7:
                # At top + high vol + small body = sellers absorbing
                traps.append(TrapSignal(
                    trap_type="absorption",
                    direction="bearish",
                    confidence=min(55 + vol_ratio * 10, 90),
                    level=float(highs[i]),
                    description=f"Satici emilimi: Yuksek hacim + kucuk govde tepede - saticilar alicilari yuttu",
                ))

    return traps


def _find_equal_levels(values: np.ndarray, tolerance: float, mode: str = "high") -> list[float]:
    """Find clusters of equal price levels (liquidity pools).

    Equal highs/lows indicate liquidity pools where stops are likely placed.
    """
    if len(values) < 5:
        return []

    levels: list[float] = []
    used = set()

    for i in range(len(values)):
        if i in used:
            continue
        cluster = [values[i]]
        for j in range(i + 1, len(values)):
            if j in used:
                continue
            if abs(values[j] - values[i]) <= tolerance:
                cluster.append(values[j])
                used.add(j)

        if len(cluster) >= 3:  # At least 3 touches = significant level
            levels.append(float(np.mean(cluster)))

    return levels


def _detect_volume_divergence_traps(df: pd.DataFrame, current_price: float) -> list[TrapSignal]:
    """Detect volume-price divergence traps using OBV analysis.

    When price makes new highs/lows but volume (OBV) doesn't confirm,
    it signals a potential trap/reversal. This is one of the most reliable
    trap detection methods used by institutional traders.
    """
    traps = []
    if len(df) < 20 or "tick_volume" not in df.columns:
        return traps

    closes = df["close"].values
    volumes = df["tick_volume"].values

    # Calculate OBV
    obv = np.zeros(len(closes))
    for i in range(1, len(closes)):
        if closes[i] > closes[i - 1]:
            obv[i] = obv[i - 1] + volumes[i]
        elif closes[i] < closes[i - 1]:
            obv[i] = obv[i - 1] - volumes[i]
        else:
            obv[i] = obv[i - 1]

    # Check if price made new high but OBV didn't (bearish divergence = bull trap)
    recent_price_high = np.max(closes[-10:])
    past_price_high = np.max(closes[-20:-10]) if len(closes) >= 20 else np.max(closes[:10])
    recent_obv_high = np.max(obv[-10:])
    past_obv_high = np.max(obv[-20:-10]) if len(obv) >= 20 else np.max(obv[:10])

    if recent_price_high > past_price_high and recent_obv_high < past_obv_high:
        # Price making new highs but OBV declining = hidden distribution
        confidence = 65.0
        price_diff = (recent_price_high - past_price_high) / past_price_high * 100
        if price_diff > 0.1:
            confidence += 10
        traps.append(TrapSignal(
            trap_type="bull_trap",
            direction="bearish",
            confidence=min(confidence, 90),
            level=float(recent_price_high),
            description="OBV sapması: Fiyat yeni zirve ama hacim onaylamıyor - gizli dağıtım",
        ))

    # Check if price made new low but OBV didn't (bullish divergence = bear trap)
    recent_price_low = np.min(closes[-10:])
    past_price_low = np.min(closes[-20:-10]) if len(closes) >= 20 else np.min(closes[:10])
    recent_obv_low = np.min(obv[-10:])
    past_obv_low = np.min(obv[-20:-10]) if len(obv) >= 20 else np.min(obv[:10])

    if recent_price_low < past_price_low and recent_obv_low > past_obv_low:
        # Price making new lows but OBV rising = hidden accumulation
        confidence = 65.0
        price_diff = (past_price_low - recent_price_low) / past_price_low * 100
        if price_diff > 0.1:
            confidence += 10
        traps.append(TrapSignal(
            trap_type="bear_trap",
            direction="bullish",
            confidence=min(confidence, 90),
            level=float(recent_price_low),
            description="OBV sapması: Fiyat yeni dip ama hacim onaylamıyor - gizli birikim",
        ))

    return traps


def _calculate_trap_risk(traps: list[TrapSignal], df: pd.DataFrame) -> float:
    """Calculate overall trap risk score (0-100)."""
    if not traps:
        return 0.0

    risk = 0.0

    # Weighted by confidence
    for trap in traps:
        weight = {
            "stop_hunt": 1.2,
            "liquidity_sweep": 1.3,
            "fake_breakout": 1.1,
            "bull_trap": 1.0,
            "bear_trap": 1.0,
            "whipsaw": 1.5,  # Whipsaw is most dangerous
            "absorption": 0.8,  # Absorption can be opportunity
            "volume_divergence": 1.1,  # OBV-based divergence trap
        }.get(trap.trap_type, 1.0)

        risk += trap.confidence * weight * 0.3

    # Multiple traps compound risk
    if len(traps) >= 3:
        risk *= 1.3
    elif len(traps) >= 2:
        risk *= 1.15

    return min(100, risk)


def _trap_recommended_direction(traps: list[TrapSignal]) -> str:
    """Determine recommended direction based on trap analysis.

    Traps often reveal smart money's true intention - the real move
    is usually opposite to the trap.
    """
    if not traps:
        return "none"

    bullish_score = 0.0
    bearish_score = 0.0

    for trap in traps:
        if trap.direction == "bullish":
            bullish_score += trap.confidence
        elif trap.direction == "bearish":
            bearish_score += trap.confidence

    if bullish_score > bearish_score and bullish_score > 100:
        return "long"
    elif bearish_score > bullish_score and bearish_score > 100:
        return "short"
    return "none"
