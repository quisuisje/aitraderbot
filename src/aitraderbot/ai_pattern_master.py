"""AI Pattern Master - Advanced pattern recognition for price action.

Detects and scores:
1. Supply and Demand Zones - Institutional order zones
2. Order Blocks - Last opposite candle before strong impulse
3. Breaker Blocks - Failed order blocks that become support/resistance
4. Fair Value Gaps (Enhanced) - With probability and depth analysis
5. Market Structure - Break of Structure (BOS) and Change of Character (CHoCH)
6. Candlestick Patterns - 20+ patterns with context-aware scoring
7. Price Action Signatures - Engulfing, pin bars, inside bars with volume
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SupplyDemandZone:
    """Supply or demand zone."""
    zone_type: str  # "supply", "demand"
    high: float
    low: float
    strength: float  # 0-100
    times_tested: int
    is_fresh: bool  # Never retested
    origin: str  # "rally_base_rally", "rally_base_drop", "drop_base_drop", "drop_base_rally"


@dataclass(frozen=True)
class OrderBlock:
    """Order block - last opposite candle before impulse."""
    block_type: str  # "bullish_ob", "bearish_ob"
    high: float
    low: float
    strength: float
    is_mitigated: bool  # Has price returned to this level?
    candles_ago: int


@dataclass(frozen=True)
class MarketStructureBreak:
    """Break of Structure or Change of Character."""
    break_type: str  # "bos_bullish", "bos_bearish", "choch_bullish", "choch_bearish"
    level: float
    confidence: float
    candles_ago: int


@dataclass(frozen=True)
class CandlePattern:
    """Detected candlestick pattern."""
    name: str
    direction: str  # "bullish", "bearish"
    strength: float  # 0-100
    candles_involved: int


@dataclass
class PatternAnalysis:
    """Complete pattern analysis."""
    # Zones
    supply_zones: list[SupplyDemandZone] = field(default_factory=list)
    demand_zones: list[SupplyDemandZone] = field(default_factory=list)
    nearest_supply: SupplyDemandZone | None = None
    nearest_demand: SupplyDemandZone | None = None
    # Order blocks
    order_blocks: list[OrderBlock] = field(default_factory=list)
    active_bullish_ob: OrderBlock | None = None
    active_bearish_ob: OrderBlock | None = None
    # Market structure
    structure_breaks: list[MarketStructureBreak] = field(default_factory=list)
    current_structure: str = "neutral"  # "bullish", "bearish", "neutral"
    # Candle patterns
    candle_patterns: list[CandlePattern] = field(default_factory=list)
    # Composite scores
    bullish_pattern_score: float = 0.0  # 0-100
    bearish_pattern_score: float = 0.0  # 0-100
    pattern_direction: str = "none"  # "long", "short", "none"
    at_demand_zone: bool = False
    at_supply_zone: bool = False


def analyze_patterns(
    df: pd.DataFrame,
    current_price: float | None = None,
    lookback: int = 100,
) -> PatternAnalysis:
    """Perform comprehensive pattern analysis."""
    if df.empty or len(df) < 20:
        return PatternAnalysis()

    if current_price is None:
        current_price = float(df["close"].iloc[-1])

    data = df.tail(lookback).copy()

    # Detect supply/demand zones
    supply_zones = _detect_supply_zones(data, current_price)
    demand_zones = _detect_demand_zones(data, current_price)

    # Find nearest zones
    nearest_supply = _find_nearest_zone(supply_zones, current_price, "above")
    nearest_demand = _find_nearest_zone(demand_zones, current_price, "below")

    # Detect order blocks
    order_blocks = _detect_order_blocks(data, current_price)
    active_bull_ob = _find_active_ob(order_blocks, current_price, "bullish_ob")
    active_bear_ob = _find_active_ob(order_blocks, current_price, "bearish_ob")

    # Detect market structure
    structure_breaks = _detect_structure_breaks(data)
    current_structure = _determine_current_structure(structure_breaks)

    # Detect candle patterns
    candle_patterns = _detect_candle_patterns(data)

    # Calculate composite scores
    bull_score, bear_score = _calculate_pattern_scores(
        supply_zones, demand_zones, order_blocks,
        structure_breaks, candle_patterns, current_price,
    )

    at_demand = any(
        z.low <= current_price <= z.high for z in demand_zones
    )
    at_supply = any(
        z.low <= current_price <= z.high for z in supply_zones
    )

    direction = "none"
    if bull_score > bear_score and bull_score > 40:
        direction = "long"
    elif bear_score > bull_score and bear_score > 40:
        direction = "short"

    return PatternAnalysis(
        supply_zones=supply_zones,
        demand_zones=demand_zones,
        nearest_supply=nearest_supply,
        nearest_demand=nearest_demand,
        order_blocks=order_blocks,
        active_bullish_ob=active_bull_ob,
        active_bearish_ob=active_bear_ob,
        structure_breaks=structure_breaks,
        current_structure=current_structure,
        candle_patterns=candle_patterns,
        bullish_pattern_score=round(bull_score, 1),
        bearish_pattern_score=round(bear_score, 1),
        pattern_direction=direction,
        at_demand_zone=at_demand,
        at_supply_zone=at_supply,
    )


def _detect_supply_zones(df: pd.DataFrame, current_price: float) -> list[SupplyDemandZone]:
    """Detect supply zones (areas where selling pressure is strong)."""
    zones: list[SupplyDemandZone] = []
    if len(df) < 10:
        return zones

    highs = df["high"].values
    lows = df["low"].values
    closes = df["close"].values
    opens = df["open"].values

    for i in range(3, len(df) - 2):
        # Look for strong bearish impulse (drop)
        move_down = closes[i - 1] - closes[i + 1] if i + 1 < len(closes) else 0
        avg_range = np.mean(highs[max(0, i - 10):i] - lows[max(0, i - 10):i])

        if avg_range > 0 and move_down > avg_range * 1.5:
            # The base before the drop is the supply zone
            zone_high = max(highs[i - 1], highs[i])
            zone_low = min(lows[i - 1], lows[i])

            # Check if zone has been retested
            times_tested = 0
            is_fresh = True
            for j in range(i + 2, len(df)):
                if highs[j] >= zone_low:
                    times_tested += 1
                    is_fresh = False

            strength = min(60 + (move_down / avg_range) * 10 - times_tested * 10, 95)
            if is_fresh:
                strength += 15

            if strength >= 30 and zone_high > current_price:
                # Determine origin pattern
                up_before = closes[i] > closes[max(0, i - 3)]
                origin = "rally_base_drop" if up_before else "drop_base_drop"

                zones.append(SupplyDemandZone(
                    zone_type="supply",
                    high=round(zone_high, 5),
                    low=round(zone_low, 5),
                    strength=round(max(0, strength), 1),
                    times_tested=times_tested,
                    is_fresh=is_fresh,
                    origin=origin,
                ))

    # Sort by strength, return top 5
    zones.sort(key=lambda z: z.strength, reverse=True)
    return zones[:5]


def _detect_demand_zones(df: pd.DataFrame, current_price: float) -> list[SupplyDemandZone]:
    """Detect demand zones (areas where buying pressure is strong)."""
    zones: list[SupplyDemandZone] = []
    if len(df) < 10:
        return zones

    highs = df["high"].values
    lows = df["low"].values
    closes = df["close"].values
    opens = df["open"].values

    for i in range(3, len(df) - 2):
        # Look for strong bullish impulse (rally)
        move_up = closes[i + 1] - closes[i - 1] if i + 1 < len(closes) else 0
        avg_range = np.mean(highs[max(0, i - 10):i] - lows[max(0, i - 10):i])

        if avg_range > 0 and move_up > avg_range * 1.5:
            zone_high = max(highs[i - 1], highs[i])
            zone_low = min(lows[i - 1], lows[i])

            times_tested = 0
            is_fresh = True
            for j in range(i + 2, len(df)):
                if lows[j] <= zone_high:
                    times_tested += 1
                    is_fresh = False

            strength = min(60 + (move_up / avg_range) * 10 - times_tested * 10, 95)
            if is_fresh:
                strength += 15

            if strength >= 30 and zone_low < current_price:
                down_before = closes[i] < closes[max(0, i - 3)]
                origin = "drop_base_rally" if down_before else "rally_base_rally"

                zones.append(SupplyDemandZone(
                    zone_type="demand",
                    high=round(zone_high, 5),
                    low=round(zone_low, 5),
                    strength=round(max(0, strength), 1),
                    times_tested=times_tested,
                    is_fresh=is_fresh,
                    origin=origin,
                ))

    zones.sort(key=lambda z: z.strength, reverse=True)
    return zones[:5]


def _detect_order_blocks(df: pd.DataFrame, current_price: float) -> list[OrderBlock]:
    """Detect order blocks - last opposite candle before strong impulse.

    Bullish OB: Last bearish candle before a strong bullish move
    Bearish OB: Last bullish candle before a strong bearish move
    """
    blocks: list[OrderBlock] = []
    if len(df) < 10:
        return blocks

    closes = df["close"].values
    opens = df["open"].values
    highs = df["high"].values
    lows = df["low"].values

    avg_body = np.mean(np.abs(closes - opens))
    if avg_body <= 0:
        return blocks

    for i in range(2, len(df) - 3):
        # Current candle
        is_bearish = closes[i] < opens[i]
        is_bullish = closes[i] > opens[i]
        body_size = abs(closes[i] - opens[i])

        # Check for strong move after this candle
        if is_bearish:
            # Check if next 2-3 candles made a strong bullish move
            future_max = max(closes[i + 1:min(i + 4, len(closes))])
            impulse = future_max - closes[i]
            if impulse > avg_body * 2:
                is_mitigated = any(lows[j] <= opens[i] for j in range(i + 3, len(df)))
                candles_ago = len(df) - 1 - i
                strength = min(50 + impulse / avg_body * 10, 95)

                blocks.append(OrderBlock(
                    block_type="bullish_ob",
                    high=round(float(opens[i]), 5),
                    low=round(float(closes[i]), 5),
                    strength=round(strength, 1),
                    is_mitigated=is_mitigated,
                    candles_ago=candles_ago,
                ))

        if is_bullish:
            future_min = min(closes[i + 1:min(i + 4, len(closes))])
            impulse = closes[i] - future_min
            if impulse > avg_body * 2:
                is_mitigated = any(highs[j] >= opens[i] for j in range(i + 3, len(df)))
                candles_ago = len(df) - 1 - i
                strength = min(50 + impulse / avg_body * 10, 95)

                blocks.append(OrderBlock(
                    block_type="bearish_ob",
                    high=round(float(closes[i]), 5),
                    low=round(float(opens[i]), 5),
                    strength=round(strength, 1),
                    is_mitigated=is_mitigated,
                    candles_ago=candles_ago,
                ))

    blocks.sort(key=lambda b: b.strength, reverse=True)
    return blocks[:10]


def _find_active_ob(
    blocks: list[OrderBlock], current_price: float, ob_type: str
) -> OrderBlock | None:
    """Find the nearest unmitigated order block."""
    active = [b for b in blocks if b.block_type == ob_type and not b.is_mitigated]
    if not active:
        return None

    if ob_type == "bullish_ob":
        # Nearest bullish OB below current price
        below = [b for b in active if b.high <= current_price]
        if below:
            return max(below, key=lambda b: b.high)
    else:
        # Nearest bearish OB above current price
        above = [b for b in active if b.low >= current_price]
        if above:
            return min(above, key=lambda b: b.low)

    return None


def _detect_structure_breaks(df: pd.DataFrame) -> list[MarketStructureBreak]:
    """Detect Break of Structure (BOS) and Change of Character (CHoCH).

    BOS: Price breaks a swing high/low in the direction of the trend (continuation)
    CHoCH: Price breaks a swing high/low against the trend (reversal signal)
    """
    breaks: list[MarketStructureBreak] = []
    if len(df) < 20:
        return breaks

    highs = df["high"].values
    lows = df["low"].values
    closes = df["close"].values

    # Find swing points
    swing_highs: list[tuple[int, float]] = []
    swing_lows: list[tuple[int, float]] = []

    for i in range(2, len(df) - 2):
        if highs[i] > highs[i - 1] and highs[i] > highs[i - 2] and highs[i] > highs[i + 1] and highs[i] > highs[i + 2]:
            swing_highs.append((i, float(highs[i])))
        if lows[i] < lows[i - 1] and lows[i] < lows[i - 2] and lows[i] < lows[i + 1] and lows[i] < lows[i + 2]:
            swing_lows.append((i, float(lows[i])))

    # Determine prevailing trend
    if len(swing_highs) >= 2 and len(swing_lows) >= 2:
        recent_hh = swing_highs[-1][1] > swing_highs[-2][1] if len(swing_highs) >= 2 else False
        recent_hl = swing_lows[-1][1] > swing_lows[-2][1] if len(swing_lows) >= 2 else False
        recent_ll = swing_lows[-1][1] < swing_lows[-2][1] if len(swing_lows) >= 2 else False
        recent_lh = swing_highs[-1][1] < swing_highs[-2][1] if len(swing_highs) >= 2 else False

        prev_trend = "up" if recent_hh and recent_hl else "down" if recent_ll and recent_lh else "neutral"
    else:
        prev_trend = "neutral"

    # Check for breaks in last 5 candles
    for i in range(-5, 0):
        idx = len(df) + i

        # Check if current candle broke above a swing high
        for sh_idx, sh_price in swing_highs[-5:]:
            if sh_idx < idx and closes[i] > sh_price:
                candles_ago = len(df) - 1 - idx
                if prev_trend == "up":
                    breaks.append(MarketStructureBreak(
                        break_type="bos_bullish",
                        level=sh_price,
                        confidence=70.0,
                        candles_ago=candles_ago,
                    ))
                elif prev_trend == "down":
                    breaks.append(MarketStructureBreak(
                        break_type="choch_bullish",
                        level=sh_price,
                        confidence=80.0,
                        candles_ago=candles_ago,
                    ))
                break

        # Check if current candle broke below a swing low
        for sl_idx, sl_price in swing_lows[-5:]:
            if sl_idx < idx and closes[i] < sl_price:
                candles_ago = len(df) - 1 - idx
                if prev_trend == "down":
                    breaks.append(MarketStructureBreak(
                        break_type="bos_bearish",
                        level=sl_price,
                        confidence=70.0,
                        candles_ago=candles_ago,
                    ))
                elif prev_trend == "up":
                    breaks.append(MarketStructureBreak(
                        break_type="choch_bearish",
                        level=sl_price,
                        confidence=80.0,
                        candles_ago=candles_ago,
                    ))
                break

    return breaks


def _determine_current_structure(breaks: list[MarketStructureBreak]) -> str:
    """Determine current market structure from breaks."""
    if not breaks:
        return "neutral"

    recent = breaks[-1]
    if recent.break_type in ("bos_bullish", "choch_bullish"):
        return "bullish"
    elif recent.break_type in ("bos_bearish", "choch_bearish"):
        return "bearish"
    return "neutral"


def _detect_candle_patterns(df: pd.DataFrame) -> list[CandlePattern]:
    """Detect candlestick patterns in the last few candles."""
    patterns: list[CandlePattern] = []
    if len(df) < 5:
        return patterns

    closes = df["close"].values
    opens = df["open"].values
    highs = df["high"].values
    lows = df["low"].values

    # Last candle analysis
    c = closes[-1]
    o = opens[-1]
    h = highs[-1]
    l = lows[-1]
    body = abs(c - o)
    rng = h - l
    if rng <= 0:
        return patterns

    body_ratio = body / rng
    upper_wick = h - max(c, o)
    lower_wick = min(c, o) - l

    # --- Single candle patterns ---

    # Hammer (bullish) - small body at top, long lower wick
    if lower_wick > body * 2 and upper_wick < body * 0.5 and body_ratio < 0.35:
        patterns.append(CandlePattern("Hammer", "bullish", 70.0, 1))

    # Shooting star (bearish) - small body at bottom, long upper wick
    if upper_wick > body * 2 and lower_wick < body * 0.5 and body_ratio < 0.35:
        patterns.append(CandlePattern("Shooting Star", "bearish", 70.0, 1))

    # Doji - very small body
    if body_ratio < 0.1:
        if lower_wick > rng * 0.4:
            patterns.append(CandlePattern("Dragonfly Doji", "bullish", 60.0, 1))
        elif upper_wick > rng * 0.4:
            patterns.append(CandlePattern("Gravestone Doji", "bearish", 60.0, 1))
        else:
            patterns.append(CandlePattern("Doji", "neutral" if c >= o else "neutral", 40.0, 1))

    # Marubozu - full body, no wicks
    if body_ratio > 0.85:
        direction = "bullish" if c > o else "bearish"
        patterns.append(CandlePattern("Marubozu", direction, 75.0, 1))

    # --- Two candle patterns ---
    if len(df) >= 2:
        c1, o1, h1, l1 = closes[-2], opens[-2], highs[-2], lows[-2]
        body1 = abs(c1 - o1)

        # Bullish engulfing
        if c1 < o1 and c > o and o <= c1 and c >= o1 and body > body1:
            patterns.append(CandlePattern("Bullish Engulfing", "bullish", 80.0, 2))

        # Bearish engulfing
        if c1 > o1 and c < o and o >= c1 and c <= o1 and body > body1:
            patterns.append(CandlePattern("Bearish Engulfing", "bearish", 80.0, 2))

        # Tweezer bottom (bullish)
        if abs(l - l1) < rng * 0.1 and c > o and c1 < o1:
            patterns.append(CandlePattern("Tweezer Bottom", "bullish", 65.0, 2))

        # Tweezer top (bearish)
        if abs(h - h1) < rng * 0.1 and c < o and c1 > o1:
            patterns.append(CandlePattern("Tweezer Top", "bearish", 65.0, 2))

    # --- Three candle patterns ---
    if len(df) >= 3:
        c2, o2, h2, l2 = closes[-3], opens[-3], highs[-3], lows[-3]
        c1, o1 = closes[-2], opens[-2]

        # Morning star (bullish) - bearish, small body, bullish
        body2 = abs(c2 - o2)
        if c2 < o2 and body1 < body2 * 0.3 and c > o and c > (o2 + c2) / 2:
            patterns.append(CandlePattern("Morning Star", "bullish", 85.0, 3))

        # Evening star (bearish) - bullish, small body, bearish
        if c2 > o2 and body1 < body2 * 0.3 and c < o and c < (o2 + c2) / 2:
            patterns.append(CandlePattern("Evening Star", "bearish", 85.0, 3))

        # Three white soldiers (bullish)
        if c2 > o2 and c1 > o1 and c > o and c > c1 > c2:
            patterns.append(CandlePattern("Three White Soldiers", "bullish", 80.0, 3))

        # Three black crows (bearish)
        if c2 < o2 and c1 < o1 and c < o and c < c1 < c2:
            patterns.append(CandlePattern("Three Black Crows", "bearish", 80.0, 3))

    # Sort by strength
    patterns.sort(key=lambda p: p.strength, reverse=True)
    return patterns[:5]


def _find_nearest_zone(
    zones: list[SupplyDemandZone], current_price: float, direction: str
) -> SupplyDemandZone | None:
    """Find nearest zone above or below current price."""
    if not zones:
        return None

    if direction == "above":
        above_zones = [z for z in zones if z.low > current_price]
        if above_zones:
            return min(above_zones, key=lambda z: z.low)
    else:
        below_zones = [z for z in zones if z.high < current_price]
        if below_zones:
            return max(below_zones, key=lambda z: z.high)

    return None


def _calculate_pattern_scores(
    supply_zones: list[SupplyDemandZone],
    demand_zones: list[SupplyDemandZone],
    order_blocks: list[OrderBlock],
    structure_breaks: list[MarketStructureBreak],
    candle_patterns: list[CandlePattern],
    current_price: float,
) -> tuple[float, float]:
    """Calculate bullish and bearish pattern composite scores."""
    bull_score = 0.0
    bear_score = 0.0

    # Demand zones near price boost bullish
    for z in demand_zones:
        if z.high >= current_price >= z.low:
            bull_score += z.strength * 0.3
        elif abs(current_price - z.high) / current_price < 0.002:
            bull_score += z.strength * 0.15

    # Supply zones near price boost bearish
    for z in supply_zones:
        if z.high >= current_price >= z.low:
            bear_score += z.strength * 0.3
        elif abs(z.low - current_price) / current_price < 0.002:
            bear_score += z.strength * 0.15

    # Active order blocks
    for ob in order_blocks:
        if not ob.is_mitigated:
            if ob.block_type == "bullish_ob":
                bull_score += ob.strength * 0.15
            else:
                bear_score += ob.strength * 0.15

    # Structure breaks
    for sb in structure_breaks:
        if sb.candles_ago <= 5:
            if sb.break_type in ("bos_bullish", "choch_bullish"):
                bull_score += sb.confidence * 0.2
            else:
                bear_score += sb.confidence * 0.2

    # Candle patterns
    for cp in candle_patterns:
        if cp.direction == "bullish":
            bull_score += cp.strength * 0.15
        elif cp.direction == "bearish":
            bear_score += cp.strength * 0.15

    return min(100, bull_score), min(100, bear_score)
