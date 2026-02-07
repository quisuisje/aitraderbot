"""AI Order Flow Analyzer - Infers institutional order flow from candle data.

Since we only have OHLCV data (not Level 2 or tick data), this module
uses candle microstructure analysis to infer order flow:

1. Volume Delta Estimation - Estimate buy/sell volume from candle structure
2. Volume Profile - Build volume-at-price distribution
3. Point of Control (POC) - Highest volume price level
4. Value Area - Price range containing 70% of volume
5. Imbalance Detection - Where buyers/sellers dominated
6. Cumulative Delta - Track buying vs selling pressure over time
7. Volume Climax Detection - Exhaustion moves with extreme volume
8. Institutional Footprint - Detect large order activity patterns
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class VolumeDelta:
    """Estimated buy/sell volume breakdown for a period."""
    buy_volume: float
    sell_volume: float
    delta: float  # buy - sell
    delta_percent: float  # delta as % of total
    cumulative_delta: float  # Running total


@dataclass(frozen=True)
class VolumeProfile:
    """Volume-at-price distribution."""
    poc_price: float  # Point of Control - highest volume price
    value_area_high: float  # Upper boundary of 70% volume area
    value_area_low: float  # Lower boundary of 70% volume area
    total_volume: float
    price_vs_poc: str  # "above", "below", "at" - current price relative to POC


@dataclass(frozen=True)
class OrderImbalance:
    """Detected order imbalance zone."""
    price_level: float
    imbalance_type: str  # "buy_imbalance", "sell_imbalance"
    strength: float  # 0-100
    candles_ago: int


@dataclass
class OrderFlowAnalysis:
    """Complete order flow analysis."""
    # Volume delta
    current_delta: VolumeDelta
    delta_trend: str  # "bullish_divergence", "bearish_divergence", "confirming", "neutral"
    # Volume profile
    volume_profile: VolumeProfile
    # Imbalances
    imbalances: list[OrderImbalance] = field(default_factory=list)
    # Climax detection
    volume_climax: str = "none"  # "buying_climax", "selling_climax", "none"
    climax_confidence: float = 0.0
    # Institutional activity
    institutional_bias: str = "neutral"  # "bullish", "bearish", "neutral"
    institutional_confidence: float = 0.0
    # Composite scores
    buy_pressure: float = 50.0  # 0-100
    sell_pressure: float = 50.0  # 0-100
    flow_score: float = 0.0  # -100 to 100 (negative=bearish, positive=bullish)


def analyze_order_flow(
    df: pd.DataFrame,
    current_price: float | None = None,
    lookback: int = 100,
) -> OrderFlowAnalysis:
    """Analyze order flow from OHLCV data.

    Uses candle microstructure to estimate institutional order flow:
    - Body/wick ratios reveal buyer/seller conviction
    - Volume with price reveals absorption and distribution
    - Cumulative delta reveals hidden pressure

    Args:
        df: OHLCV DataFrame
        current_price: Current market price
        lookback: Number of candles to analyze

    Returns:
        OrderFlowAnalysis with complete flow assessment
    """
    if df.empty or len(df) < 20:
        return _empty_flow_analysis()

    if current_price is None:
        current_price = float(df["close"].iloc[-1])

    data = df.tail(lookback).copy()

    # Estimate volume delta
    deltas = _estimate_volume_deltas(data)
    current_delta = deltas[-1] if deltas else VolumeDelta(0, 0, 0, 0, 0)

    # Detect delta-price divergence
    delta_trend = _analyze_delta_trend(data, deltas)

    # Build volume profile
    vol_profile = _build_volume_profile(data, current_price)

    # Detect imbalances
    imbalances = _detect_imbalances(data, current_price)

    # Detect volume climax
    climax_type, climax_conf = _detect_volume_climax(data, deltas)

    # Detect institutional activity
    inst_bias, inst_conf = _detect_institutional_activity(data, deltas)

    # Calculate pressure scores
    buy_pressure, sell_pressure = _calculate_pressure(
        deltas, vol_profile, imbalances, current_price
    )

    # Composite flow score
    flow_score = buy_pressure - sell_pressure

    return OrderFlowAnalysis(
        current_delta=current_delta,
        delta_trend=delta_trend,
        volume_profile=vol_profile,
        imbalances=imbalances,
        volume_climax=climax_type,
        climax_confidence=round(climax_conf, 1),
        institutional_bias=inst_bias,
        institutional_confidence=round(inst_conf, 1),
        buy_pressure=round(buy_pressure, 1),
        sell_pressure=round(sell_pressure, 1),
        flow_score=round(flow_score, 1),
    )


def _estimate_volume_deltas(df: pd.DataFrame) -> list[VolumeDelta]:
    """Estimate buy/sell volume for each candle using candle structure.

    Method: Use the candle body position within the range to estimate
    what percentage of volume was buying vs selling:
    - If close > open: buyers dominated, delta = positive
    - Close near high: strong buying
    - Close near low: strong selling
    - Long wicks: rejection / absorption
    """
    deltas: list[VolumeDelta] = []
    cumulative = 0.0

    for i in range(len(df)):
        row = df.iloc[i]
        high = float(row["high"])
        low = float(row["low"])
        open_p = float(row["open"])
        close_p = float(row["close"])
        volume = float(row["tick_volume"]) if "tick_volume" in df.columns else 0.0

        candle_range = high - low
        if candle_range <= 0 or volume <= 0:
            deltas.append(VolumeDelta(
                buy_volume=volume / 2, sell_volume=volume / 2,
                delta=0, delta_percent=0, cumulative_delta=cumulative,
            ))
            continue

        # Estimate buy percentage using close position within range
        close_position = (close_p - low) / candle_range  # 0 = close at low, 1 = close at high

        # Adjust for candle body strength
        body = abs(close_p - open_p)
        body_ratio = body / candle_range

        # Strong body + close at high = strong buying
        if close_p > open_p:  # Bullish candle
            buy_pct = 0.5 + close_position * 0.3 + body_ratio * 0.2
        else:  # Bearish candle
            buy_pct = 0.5 - (1 - close_position) * 0.3 - body_ratio * 0.2

        buy_pct = max(0.1, min(0.9, buy_pct))
        buy_vol = volume * buy_pct
        sell_vol = volume * (1 - buy_pct)
        delta = buy_vol - sell_vol
        cumulative += delta

        delta_pct = (delta / volume * 100) if volume > 0 else 0

        deltas.append(VolumeDelta(
            buy_volume=round(buy_vol, 1),
            sell_volume=round(sell_vol, 1),
            delta=round(delta, 1),
            delta_percent=round(delta_pct, 1),
            cumulative_delta=round(cumulative, 1),
        ))

    return deltas


def _analyze_delta_trend(df: pd.DataFrame, deltas: list[VolumeDelta]) -> str:
    """Analyze if cumulative delta diverges from price (hidden pressure).

    Divergence between price and cumulative delta signals:
    - Bullish divergence: Price falling but cumulative delta rising (hidden buying)
    - Bearish divergence: Price rising but cumulative delta falling (hidden selling)
    """
    if len(deltas) < 10:
        return "neutral"

    recent_deltas = deltas[-10:]
    recent_prices = df["close"].values[-10:]

    # Price trend
    price_change = recent_prices[-1] - recent_prices[0]
    price_rising = price_change > 0

    # Delta trend
    delta_change = recent_deltas[-1].cumulative_delta - recent_deltas[0].cumulative_delta
    delta_rising = delta_change > 0

    if price_rising and not delta_rising:
        return "bearish_divergence"
    elif not price_rising and delta_rising:
        return "bullish_divergence"
    elif price_rising and delta_rising:
        return "confirming"
    elif not price_rising and not delta_rising:
        return "confirming"

    return "neutral"


def _build_volume_profile(df: pd.DataFrame, current_price: float) -> VolumeProfile:
    """Build volume-at-price distribution to find POC and value area."""
    if len(df) < 10:
        return VolumeProfile(
            poc_price=current_price,
            value_area_high=current_price * 1.001,
            value_area_low=current_price * 0.999,
            total_volume=0,
            price_vs_poc="at",
        )

    prices = df["close"].values
    volumes = df["tick_volume"].values if "tick_volume" in df.columns else np.ones(len(df))

    price_min = float(np.min(prices))
    price_max = float(np.max(prices))
    price_range = price_max - price_min

    if price_range <= 0:
        return VolumeProfile(
            poc_price=current_price,
            value_area_high=current_price * 1.001,
            value_area_low=current_price * 0.999,
            total_volume=float(np.sum(volumes)),
            price_vs_poc="at",
        )

    # Create price bins
    num_bins = min(50, len(df) // 2)
    if num_bins < 5:
        num_bins = 5
    bin_size = price_range / num_bins
    bins = np.zeros(num_bins)
    bin_prices = np.zeros(num_bins)

    for i in range(num_bins):
        bin_prices[i] = price_min + bin_size * (i + 0.5)

    # Distribute volume across bins
    for i in range(len(df)):
        row = df.iloc[i]
        high = float(row["high"])
        low = float(row["low"])
        vol = float(volumes[i])

        for j in range(num_bins):
            bin_low = price_min + bin_size * j
            bin_high = bin_low + bin_size
            # Check overlap between candle range and bin
            overlap = max(0, min(high, bin_high) - max(low, bin_low))
            candle_range = high - low
            if candle_range > 0 and overlap > 0:
                bins[j] += vol * (overlap / candle_range)

    # Find POC (Point of Control)
    poc_idx = int(np.argmax(bins))
    poc_price = float(bin_prices[poc_idx])

    # Calculate value area (70% of volume)
    total_vol = float(np.sum(bins))
    target_vol = total_vol * 0.70

    # Expand from POC outward
    va_low_idx = poc_idx
    va_high_idx = poc_idx
    current_vol = bins[poc_idx]

    while current_vol < target_vol and (va_low_idx > 0 or va_high_idx < num_bins - 1):
        low_add = bins[va_low_idx - 1] if va_low_idx > 0 else 0
        high_add = bins[va_high_idx + 1] if va_high_idx < num_bins - 1 else 0

        if low_add >= high_add and va_low_idx > 0:
            va_low_idx -= 1
            current_vol += low_add
        elif va_high_idx < num_bins - 1:
            va_high_idx += 1
            current_vol += high_add
        else:
            break

    va_low = float(bin_prices[va_low_idx] - bin_size / 2)
    va_high = float(bin_prices[va_high_idx] + bin_size / 2)

    # Price vs POC
    if current_price > poc_price + bin_size:
        price_vs = "above"
    elif current_price < poc_price - bin_size:
        price_vs = "below"
    else:
        price_vs = "at"

    return VolumeProfile(
        poc_price=round(poc_price, 5),
        value_area_high=round(va_high, 5),
        value_area_low=round(va_low, 5),
        total_volume=round(total_vol, 1),
        price_vs_poc=price_vs,
    )


def _detect_imbalances(df: pd.DataFrame, current_price: float) -> list[OrderImbalance]:
    """Detect order imbalances from candle patterns.

    Imbalance: Where one side clearly dominated (large body, small wicks, high volume).
    """
    imbalances: list[OrderImbalance] = []
    if len(df) < 5:
        return imbalances

    volumes = df["tick_volume"].values if "tick_volume" in df.columns else None
    avg_vol = float(np.mean(volumes[-20:])) if volumes is not None and len(volumes) >= 20 else 0.0

    for i in range(-10, 0):
        if abs(i) > len(df):
            continue

        row = df.iloc[i]
        high = float(row["high"])
        low = float(row["low"])
        open_p = float(row["open"])
        close_p = float(row["close"])
        vol = float(volumes[i]) if volumes is not None else 0

        candle_range = high - low
        if candle_range <= 0:
            continue

        body = abs(close_p - open_p)
        body_ratio = body / candle_range

        # Strong imbalance: large body (>70% of range) + high volume
        if body_ratio > 0.7 and avg_vol > 0 and vol > avg_vol * 1.3:
            if close_p > open_p:
                imbalances.append(OrderImbalance(
                    price_level=round(low, 5),
                    imbalance_type="buy_imbalance",
                    strength=min(body_ratio * 100, 95),
                    candles_ago=abs(i),
                ))
            else:
                imbalances.append(OrderImbalance(
                    price_level=round(high, 5),
                    imbalance_type="sell_imbalance",
                    strength=min(body_ratio * 100, 95),
                    candles_ago=abs(i),
                ))

    return imbalances[:5]  # Top 5 most recent


def _detect_volume_climax(
    df: pd.DataFrame, deltas: list[VolumeDelta]
) -> tuple[str, float]:
    """Detect volume climax - exhaustion move with extreme volume.

    Volume climax often marks the end of a move:
    - Buying climax: Highest volume + bullish candle at top = potential reversal down
    - Selling climax: Highest volume + bearish candle at bottom = potential reversal up
    """
    if len(df) < 10 or len(deltas) < 10:
        return "none", 0.0

    volumes = df["tick_volume"].values if "tick_volume" in df.columns else None
    if volumes is None:
        return "none", 0.0

    recent_vol = volumes[-5:]
    avg_vol = np.mean(volumes[-20:])
    if avg_vol <= 0:
        return "none", 0.0

    max_recent_vol = np.max(recent_vol)
    vol_ratio = max_recent_vol / avg_vol

    if vol_ratio < 2.0:
        return "none", 0.0

    # Find which candle had the climax
    max_idx = int(np.argmax(recent_vol))
    candle_idx = len(df) - 5 + max_idx

    close_p = float(df["close"].iloc[candle_idx])
    open_p = float(df["open"].iloc[candle_idx])

    confidence = min(40 + vol_ratio * 15, 90)

    if close_p > open_p:  # Bullish climax candle
        return "buying_climax", confidence
    else:
        return "selling_climax", confidence


def _detect_institutional_activity(
    df: pd.DataFrame, deltas: list[VolumeDelta]
) -> tuple[str, float]:
    """Detect institutional order flow patterns.

    Institutional traders leave footprints:
    - Large volume with small price movement (iceberg orders)
    - Consistent cumulative delta direction despite price noise
    - Volume clustering at specific price levels
    """
    if len(df) < 20 or len(deltas) < 20:
        return "neutral", 0.0

    # Check for consistent delta direction over last 20 candles
    recent_deltas = deltas[-20:]
    positive_deltas = sum(1 for d in recent_deltas if d.delta > 0)
    negative_deltas = sum(1 for d in recent_deltas if d.delta < 0)

    total = positive_deltas + negative_deltas
    if total == 0:
        return "neutral", 0.0

    bullish_ratio = positive_deltas / total
    bearish_ratio = negative_deltas / total

    # Check for iceberg orders (high volume + small price change)
    volumes = df["tick_volume"].values[-20:] if "tick_volume" in df.columns else None
    if volumes is not None:
        avg_vol = np.mean(volumes)
        closes = df["close"].values[-20:]
        price_changes = np.abs(np.diff(closes))
        avg_change = np.mean(price_changes) if len(price_changes) > 0 else 0

        # Count iceberg candles: high vol but small price change
        iceberg_count = 0
        for i in range(len(volumes)):
            if avg_vol > 0 and volumes[i] > avg_vol * 1.5:
                if i < len(price_changes) and avg_change > 0 and price_changes[i] < avg_change * 0.5:
                    iceberg_count += 1

        iceberg_bonus = min(iceberg_count * 5, 20)
    else:
        iceberg_bonus = 0

    if bullish_ratio > 0.65:
        confidence = bullish_ratio * 80 + iceberg_bonus
        return "bullish", min(confidence, 90)
    elif bearish_ratio > 0.65:
        confidence = bearish_ratio * 80 + iceberg_bonus
        return "bearish", min(confidence, 90)

    return "neutral", 0.0


def _calculate_pressure(
    deltas: list[VolumeDelta],
    vol_profile: VolumeProfile,
    imbalances: list[OrderImbalance],
    current_price: float,
) -> tuple[float, float]:
    """Calculate buy and sell pressure scores (0-100)."""
    buy_pressure = 50.0
    sell_pressure = 50.0

    if not deltas:
        return buy_pressure, sell_pressure

    # Recent delta contribution
    recent = deltas[-5:] if len(deltas) >= 5 else deltas
    avg_delta_pct = np.mean([d.delta_percent for d in recent])

    if avg_delta_pct > 10:
        buy_pressure += min(avg_delta_pct, 30)
    elif avg_delta_pct < -10:
        sell_pressure += min(abs(avg_delta_pct), 30)

    # Volume profile contribution
    if vol_profile.price_vs_poc == "above":
        buy_pressure += 10  # Price above POC = buyers in control
    elif vol_profile.price_vs_poc == "below":
        sell_pressure += 10

    # Imbalance contribution
    for imb in imbalances:
        if imb.imbalance_type == "buy_imbalance" and imb.candles_ago <= 5:
            buy_pressure += imb.strength * 0.15
        elif imb.imbalance_type == "sell_imbalance" and imb.candles_ago <= 5:
            sell_pressure += imb.strength * 0.15

    # Cumulative delta trend
    if len(deltas) >= 10:
        cum_change = deltas[-1].cumulative_delta - deltas[-10].cumulative_delta
        if cum_change > 0:
            buy_pressure += min(10, abs(cum_change) / 100)
        else:
            sell_pressure += min(10, abs(cum_change) / 100)

    return min(100, buy_pressure), min(100, sell_pressure)


def _empty_flow_analysis() -> OrderFlowAnalysis:
    return OrderFlowAnalysis(
        current_delta=VolumeDelta(0, 0, 0, 0, 0),
        delta_trend="neutral",
        volume_profile=VolumeProfile(0, 0, 0, 0, "at"),
    )
