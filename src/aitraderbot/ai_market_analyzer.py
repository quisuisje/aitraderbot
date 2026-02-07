"""AI Market Analyzer - Deep multi-dimensional market analysis.

Provides the AI brain with comprehensive market intelligence:
- Multi-timeframe trend analysis
- Volatility regime detection and forecasting
- Liquidity analysis
- Market microstructure assessment
- Momentum divergence detection
- Support/resistance zone mapping
- Market phase classification (accumulation, markup, distribution, markdown)
- Order flow analysis (volume profile, delta, imbalances)
- Trap detection (stop hunts, fake breakouts, liquidity sweeps)
- Advanced pattern recognition (supply/demand, order blocks, structure breaks)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from .indicators import calculate_atr, calculate_ema, calculate_bollinger, calculate_stochastic, _calculate_rsi_value
from .ai_trap_detector import TrapAnalysis, analyze_traps
from .ai_order_flow import OrderFlowAnalysis, analyze_order_flow
from .ai_pattern_master import PatternAnalysis, analyze_patterns

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MarketPhase:
    """Market phase classification."""
    phase: str  # "accumulation", "markup", "distribution", "markdown", "uncertain"
    confidence: float  # 0-100
    duration_candles: int  # How long current phase has lasted


@dataclass(frozen=True)
class VolatilityProfile:
    """Detailed volatility analysis."""
    current_atr: float
    atr_mean: float
    atr_percentile: float  # 0-100, where is current ATR vs history
    volatility_trend: str  # "expanding", "contracting", "stable"
    volatility_regime: str  # "low", "medium", "high", "extreme"
    squeeze_detected: bool  # Bollinger squeeze = low vol about to expand


@dataclass(frozen=True)
class TrendProfile:
    """Multi-layer trend analysis."""
    micro_trend: str  # "up", "down", "flat" (last 5 candles)
    short_trend: str  # "up", "down", "flat" (last 20 candles)
    medium_trend: str  # "up", "down", "flat" (last 50 candles)
    trend_strength: float  # 0-100
    trend_consistency: float  # 0-100 (how consistent is the trend)
    trend_momentum: float  # Rate of change of trend
    ema_alignment: str  # "bullish", "bearish", "mixed"


@dataclass(frozen=True)
class MomentumProfile:
    """Momentum analysis."""
    rsi: float
    rsi_divergence: str  # "bullish_div", "bearish_div", "none"
    stochastic_k: float
    stochastic_d: float
    momentum_score: float  # -100 to 100 (negative=bearish, positive=bullish)
    acceleration: float  # Momentum change rate


@dataclass(frozen=True)
class LiquidityProfile:
    """Market liquidity assessment."""
    volume_strength: float  # Current vs average
    volume_trend: str  # "increasing", "decreasing", "stable"
    volume_spike: bool  # Abnormal volume detected
    spread_quality: str  # "tight", "normal", "wide", "extreme"


@dataclass(frozen=True)
class SupportResistance:
    """Key price levels."""
    nearest_support: float
    nearest_resistance: float
    support_strength: float  # 0-100
    resistance_strength: float  # 0-100
    price_position: float  # 0-1 (0 = at support, 1 = at resistance)


@dataclass
class MarketAnalysis:
    """Complete market analysis result."""
    timestamp: str
    symbol: str
    current_price: float
    phase: MarketPhase
    volatility: VolatilityProfile
    trend: TrendProfile
    momentum: MomentumProfile
    liquidity: LiquidityProfile
    support_resistance: SupportResistance
    # Composite scores
    buy_score: float = 0.0  # 0-100 how good for buying
    sell_score: float = 0.0  # 0-100 how good for selling
    trade_quality: float = 0.0  # 0-100 overall trade quality
    recommended_direction: str = "none"  # "long", "short", "none"
    market_condition_key: str = ""  # For memory lookup
    # Advanced analysis layers
    trap_analysis: TrapAnalysis | None = None  # Trap detection results
    order_flow: OrderFlowAnalysis | None = None  # Order flow analysis
    pattern_analysis: PatternAnalysis | None = None  # Advanced patterns


def analyze_market(
    df: pd.DataFrame,
    symbol: str,
    current_price: float | None = None,
    spread_pips: float | None = None,
    timestamp: datetime | None = None,
) -> MarketAnalysis:
    """Perform comprehensive market analysis."""
    if df.empty or len(df) < 50:
        return _empty_analysis(symbol, timestamp)

    if current_price is None:
        current_price = float(df["close"].iloc[-1])
    if timestamp is None:
        timestamp = datetime.now(timezone.utc)

    phase = _detect_market_phase(df)
    volatility = _analyze_volatility(df)
    trend = _analyze_trend(df)
    momentum = _analyze_momentum(df)
    liquidity = _analyze_liquidity(df, spread_pips, symbol)
    sr = _find_support_resistance(df, current_price)

    # Advanced analysis layers
    try:
        trap_result = analyze_traps(df, current_price)
    except Exception as exc:
        logger.warning("Trap analysis failed: %s", exc)
        trap_result = TrapAnalysis()

    try:
        flow_result = analyze_order_flow(df, current_price)
    except Exception as exc:
        logger.warning("Order flow analysis failed: %s", exc)
        flow_result = None

    try:
        pattern_result = analyze_patterns(df, current_price)
    except Exception as exc:
        logger.warning("Pattern analysis failed: %s", exc)
        pattern_result = None

    # Calculate composite scores with advanced layers
    buy_score, sell_score = _calculate_direction_scores(
        trend, momentum, volatility, phase, sr, liquidity,
        trap_analysis=trap_result,
        order_flow=flow_result,
        pattern_analysis=pattern_result,
    )
    trade_quality = _calculate_trade_quality(
        volatility, trend, momentum, liquidity, sr,
        trap_analysis=trap_result,
        order_flow=flow_result,
        pattern_analysis=pattern_result,
    )
    recommended_direction = "none"
    if trade_quality >= 30:
        if buy_score > sell_score and buy_score >= 45:
            recommended_direction = "long"
        elif sell_score > buy_score and sell_score >= 45:
            recommended_direction = "short"

    condition_key = f"{phase.phase}|{volatility.volatility_regime}|{trend.medium_trend}"

    return MarketAnalysis(
        timestamp=timestamp.isoformat(),
        symbol=symbol,
        current_price=current_price,
        phase=phase,
        volatility=volatility,
        trend=trend,
        momentum=momentum,
        liquidity=liquidity,
        support_resistance=sr,
        buy_score=round(buy_score, 1),
        sell_score=round(sell_score, 1),
        trade_quality=round(trade_quality, 1),
        recommended_direction=recommended_direction,
        market_condition_key=condition_key,
        trap_analysis=trap_result,
        order_flow=flow_result,
        pattern_analysis=pattern_result,
    )


def _detect_market_phase(df: pd.DataFrame) -> MarketPhase:
    """Detect Wyckoff-style market phase."""
    if len(df) < 50:
        return MarketPhase("uncertain", 0, 0)

    closes = df["close"].values[-50:]
    volumes = df["tick_volume"].values[-50:]

    # Calculate trend
    sma_20 = pd.Series(closes).rolling(20).mean().values
    sma_50_vals = pd.Series(closes).rolling(50).mean().values

    price_trend = (closes[-1] - closes[-20]) / closes[-20] if closes[-20] != 0 else 0
    vol_trend = (
        (np.mean(volumes[-10:]) - np.mean(volumes[-30:-10])) / np.mean(volumes[-30:-10])
        if np.mean(volumes[-30:-10]) > 0 else 0
    )

    # Recent range
    recent_range = (max(closes[-20:]) - min(closes[-20:])) / closes[-1] if closes[-1] > 0 else 0

    # Phase detection logic
    if recent_range < 0.005 and abs(price_trend) < 0.002:
        # Low range, low trend = accumulation or distribution
        if vol_trend > 0.1:
            phase = "accumulation"
            confidence = min(70 + vol_trend * 50, 90)
        elif vol_trend < -0.1:
            phase = "distribution"
            confidence = min(70 + abs(vol_trend) * 50, 90)
        else:
            phase = "accumulation" if closes[-1] < np.mean(closes[-50:]) else "distribution"
            confidence = 40.0
    elif price_trend > 0.005:
        phase = "markup"
        confidence = min(50 + price_trend * 1000, 95)
    elif price_trend < -0.005:
        phase = "markdown"
        confidence = min(50 + abs(price_trend) * 1000, 95)
    else:
        phase = "uncertain"
        confidence = 30.0

    # Estimate duration
    duration = 0
    recent_phases = []
    for i in range(min(50, len(closes))):
        idx = -(i + 1)
        local_trend = (closes[idx] - closes[max(idx - 5, -50)]) / closes[max(idx - 5, -50)] if closes[max(idx - 5, -50)] != 0 else 0
        if phase in ("markup", "accumulation") and local_trend >= 0:
            duration += 1
        elif phase in ("markdown", "distribution") and local_trend <= 0:
            duration += 1
        else:
            break

    return MarketPhase(phase=phase, confidence=round(confidence, 1), duration_candles=duration)


def _analyze_volatility(df: pd.DataFrame) -> VolatilityProfile:
    """Analyze volatility in detail."""
    atr_series = calculate_atr(df)
    current_atr = float(atr_series.iloc[-1]) if not pd.isna(atr_series.iloc[-1]) else 0.0
    atr_mean = float(atr_series.rolling(50).mean().iloc[-1]) if len(atr_series) >= 50 else float(atr_series.mean())
    if pd.isna(atr_mean) or atr_mean == 0:
        atr_mean = current_atr

    # ATR percentile
    atr_vals = atr_series.dropna().values
    if len(atr_vals) > 10:
        percentile = float(np.percentile(atr_vals, 50))
        atr_percentile = float(np.sum(atr_vals <= current_atr) / len(atr_vals) * 100)
    else:
        atr_percentile = 50.0

    # Volatility trend
    if len(atr_vals) >= 10:
        recent_atr = np.mean(atr_vals[-5:])
        past_atr = np.mean(atr_vals[-15:-5]) if len(atr_vals) >= 15 else np.mean(atr_vals[:-5])
        if past_atr > 0:
            vol_change = (recent_atr - past_atr) / past_atr
            if vol_change > 0.1:
                vol_trend = "expanding"
            elif vol_change < -0.1:
                vol_trend = "contracting"
            else:
                vol_trend = "stable"
        else:
            vol_trend = "stable"
    else:
        vol_trend = "stable"

    # Volatility regime
    if atr_mean > 0:
        ratio = current_atr / atr_mean
        if ratio > 1.5:
            regime = "extreme"
        elif ratio > 1.2:
            regime = "high"
        elif ratio < 0.7:
            regime = "low"
        else:
            regime = "medium"
    else:
        regime = "medium"

    # Bollinger squeeze detection
    upper, lower = calculate_bollinger(df)
    if not upper.empty and not lower.empty:
        band_width = (upper.iloc[-1] - lower.iloc[-1]) / df["close"].iloc[-1] if df["close"].iloc[-1] > 0 else 0
        band_width_history = ((upper - lower) / df["close"]).dropna()
        if len(band_width_history) >= 20:
            squeeze = band_width < band_width_history.quantile(0.2)
        else:
            squeeze = False
    else:
        squeeze = False

    return VolatilityProfile(
        current_atr=round(current_atr, 5),
        atr_mean=round(atr_mean, 5),
        atr_percentile=round(atr_percentile, 1),
        volatility_trend=vol_trend,
        volatility_regime=regime,
        squeeze_detected=bool(squeeze),
    )


def _analyze_trend(df: pd.DataFrame) -> TrendProfile:
    """Multi-layer trend analysis."""
    closes = df["close"]

    # Micro trend (5 candles)
    if len(closes) >= 6:
        micro_change = (float(closes.iloc[-1]) - float(closes.iloc[-6])) / float(closes.iloc[-6]) * 100
        micro_trend = "up" if micro_change > 0.05 else "down" if micro_change < -0.05 else "flat"
    else:
        micro_change = 0
        micro_trend = "flat"

    # Short trend (20 candles)
    ema_20 = calculate_ema(df, 20)
    if len(closes) >= 21:
        ema_20_past = float(ema_20.iloc[-20])
        if ema_20_past > 0:
            short_change = (float(ema_20.iloc[-1]) - ema_20_past) / ema_20_past * 100
        else:
            short_change = 0
        short_trend = "up" if short_change > 0.1 else "down" if short_change < -0.1 else "flat"
    else:
        short_change = 0
        short_trend = "flat"

    # Medium trend (50 candles)
    ema_50 = calculate_ema(df, 50)
    if len(closes) >= 51:
        ema_50_past = float(ema_50.iloc[-50])
        if ema_50_past > 0:
            medium_change = (float(ema_50.iloc[-1]) - ema_50_past) / ema_50_past * 100
        else:
            medium_change = 0
        medium_trend = "up" if medium_change > 0.2 else "down" if medium_change < -0.2 else "flat"
    else:
        medium_change = 0
        medium_trend = "flat"

    # Trend strength (0-100)
    if len(df) >= 50:
        price = float(closes.iloc[-1])
        ema20_val = float(ema_20.iloc[-1])
        ema50_val = float(ema_50.iloc[-1])

        # Distance from EMAs
        dist_20 = abs(price - ema20_val) / ema20_val * 100 if ema20_val > 0 else 0
        dist_50 = abs(price - ema50_val) / ema50_val * 100 if ema50_val > 0 else 0

        # EMA separation
        ema_sep = abs(ema20_val - ema50_val) / ema50_val * 100 if ema50_val > 0 else 0

        strength = min((dist_20 * 10 + dist_50 * 5 + ema_sep * 20), 100)
    else:
        strength = 50.0

    # Trend consistency
    if len(closes) >= 20:
        diffs = closes.diff().dropna().tail(20)
        if micro_trend == "up":
            consistency = float((diffs > 0).sum() / len(diffs) * 100)
        elif micro_trend == "down":
            consistency = float((diffs < 0).sum() / len(diffs) * 100)
        else:
            consistency = 50.0
    else:
        consistency = 50.0

    # EMA alignment
    if len(df) >= 50:
        ema20_val = float(ema_20.iloc[-1])
        ema50_val = float(ema_50.iloc[-1])
        if ema20_val > ema50_val and float(closes.iloc[-1]) > ema20_val:
            alignment = "bullish"
        elif ema20_val < ema50_val and float(closes.iloc[-1]) < ema20_val:
            alignment = "bearish"
        else:
            alignment = "mixed"
    else:
        alignment = "mixed"

    return TrendProfile(
        micro_trend=micro_trend,
        short_trend=short_trend,
        medium_trend=medium_trend,
        trend_strength=round(strength, 1),
        trend_consistency=round(consistency, 1),
        trend_momentum=round(micro_change, 3),
        ema_alignment=alignment,
    )


def _analyze_momentum(df: pd.DataFrame) -> MomentumProfile:
    """Analyze market momentum."""
    rsi = _calculate_rsi_value(df["close"])

    k, d = calculate_stochastic(df)
    stoch_k = float(k.iloc[-1]) if not pd.isna(k.iloc[-1]) else 50.0
    stoch_d = float(d.iloc[-1]) if not pd.isna(d.iloc[-1]) else 50.0

    # RSI divergence detection
    divergence = "none"
    if len(df) >= 20:
        prices = df["close"].values[-20:]
        # Simple divergence: price makes new low but RSI doesn't (bullish)
        # or price makes new high but RSI doesn't (bearish)
        price_low_idx = np.argmin(prices[-10:])
        price_high_idx = np.argmax(prices[-10:])

        rsi_series = []
        for i in range(min(20, len(df))):
            subset = df["close"].iloc[:len(df) - i]
            if len(subset) >= 15:
                rsi_series.append(_calculate_rsi_value(subset))
        rsi_series = rsi_series[::-1]

        if len(rsi_series) >= 10:
            rsi_vals = rsi_series[-10:]
            if (price_low_idx >= 7 and  # Recent new low
                    prices[-1] <= min(prices[-10:-3]) and
                    rsi_vals[-1] > min(rsi_vals[-10:-3])):
                divergence = "bullish_div"
            elif (price_high_idx >= 7 and
                  prices[-1] >= max(prices[-10:-3]) and
                  rsi_vals[-1] < max(rsi_vals[-10:-3])):
                divergence = "bearish_div"

    # Momentum score (-100 to 100)
    rsi_component = (rsi - 50) * 1.5  # -75 to 75
    stoch_component = (stoch_k - 50) * 0.5  # -25 to 25
    momentum_score = max(-100, min(100, rsi_component + stoch_component))

    # Acceleration
    if len(df) >= 10:
        recent_momentum = float(df["close"].iloc[-1] - df["close"].iloc[-3]) / float(df["close"].iloc[-3]) * 100 if float(df["close"].iloc[-3]) > 0 else 0
        past_momentum = float(df["close"].iloc[-3] - df["close"].iloc[-6]) / float(df["close"].iloc[-6]) * 100 if len(df) >= 6 and float(df["close"].iloc[-6]) > 0 else 0
        acceleration = recent_momentum - past_momentum
    else:
        acceleration = 0.0

    return MomentumProfile(
        rsi=round(rsi, 1),
        rsi_divergence=divergence,
        stochastic_k=round(stoch_k, 1),
        stochastic_d=round(stoch_d, 1),
        momentum_score=round(momentum_score, 1),
        acceleration=round(acceleration, 3),
    )


def _analyze_liquidity(df: pd.DataFrame, spread_pips: float | None, symbol: str | None = None) -> LiquidityProfile:
    """Analyze market liquidity."""
    volumes = df["tick_volume"]
    vol_mean = float(volumes.rolling(20).mean().iloc[-1]) if len(volumes) >= 20 else float(volumes.mean())
    current_vol = float(volumes.iloc[-1])

    if pd.isna(vol_mean) or vol_mean == 0:
        vol_strength = 1.0
    else:
        vol_strength = current_vol / vol_mean

    # Volume trend
    if len(volumes) >= 10:
        recent_vol = float(volumes.tail(5).mean())
        past_vol = float(volumes.iloc[-15:-5].mean()) if len(volumes) >= 15 else vol_mean
        if past_vol > 0:
            vol_change = (recent_vol - past_vol) / past_vol
            if vol_change > 0.15:
                vol_trend = "increasing"
            elif vol_change < -0.15:
                vol_trend = "decreasing"
            else:
                vol_trend = "stable"
        else:
            vol_trend = "stable"
    else:
        vol_trend = "stable"

    vol_spike = vol_strength > 2.0

    if spread_pips is not None:
        # GOLD/XAUUSD has naturally wider spreads (3-8 pips typical)
        is_gold = symbol and symbol.upper() in {"GOLD", "XAUUSD"}
        if is_gold:
            if spread_pips <= 3.0:
                spread_quality = "tight"
            elif spread_pips <= 5.0:
                spread_quality = "normal"
            elif spread_pips <= 8.0:
                spread_quality = "wide"
            else:
                spread_quality = "extreme"
        else:
            if spread_pips <= 1.0:
                spread_quality = "tight"
            elif spread_pips <= 2.5:
                spread_quality = "normal"
            elif spread_pips <= 5.0:
                spread_quality = "wide"
            else:
                spread_quality = "extreme"
    else:
        spread_quality = "normal"

    return LiquidityProfile(
        volume_strength=round(vol_strength, 2),
        volume_trend=vol_trend,
        volume_spike=vol_spike,
        spread_quality=spread_quality,
    )


def _find_support_resistance(df: pd.DataFrame, current_price: float) -> SupportResistance:
    """Find nearest support and resistance levels."""
    if len(df) < 20:
        return SupportResistance(
            nearest_support=current_price * 0.99,
            nearest_resistance=current_price * 1.01,
            support_strength=50.0,
            resistance_strength=50.0,
            price_position=0.5,
        )

    highs = df["high"].values[-100:] if len(df) >= 100 else df["high"].values
    lows = df["low"].values[-100:] if len(df) >= 100 else df["low"].values

    # Find pivot points
    supports = []
    resistances = []

    for i in range(2, len(lows) - 2):
        if lows[i] < lows[i - 1] and lows[i] < lows[i - 2] and lows[i] < lows[i + 1] and lows[i] < lows[i + 2]:
            supports.append(float(lows[i]))
        if highs[i] > highs[i - 1] and highs[i] > highs[i - 2] and highs[i] > highs[i + 1] and highs[i] > highs[i + 2]:
            resistances.append(float(highs[i]))

    # Find nearest
    supports_below = [s for s in supports if s < current_price]
    resistances_above = [r for r in resistances if r > current_price]

    nearest_support = max(supports_below) if supports_below else current_price * 0.995
    nearest_resistance = min(resistances_above) if resistances_above else current_price * 1.005

    # Calculate strength (how many times price touched the level)
    tolerance = current_price * 0.001  # 0.1% tolerance
    support_touches = sum(1 for l in lows if abs(l - nearest_support) <= tolerance)
    resistance_touches = sum(1 for h in highs if abs(h - nearest_resistance) <= tolerance)

    support_strength = min(support_touches * 25.0, 100.0)
    resistance_strength = min(resistance_touches * 25.0, 100.0)

    # Price position between S/R
    total_range = nearest_resistance - nearest_support
    if total_range > 0:
        price_position = (current_price - nearest_support) / total_range
    else:
        price_position = 0.5

    return SupportResistance(
        nearest_support=round(nearest_support, 5),
        nearest_resistance=round(nearest_resistance, 5),
        support_strength=round(support_strength, 1),
        resistance_strength=round(resistance_strength, 1),
        price_position=round(max(0, min(1, price_position)), 3),
    )


def _calculate_direction_scores(
    trend: TrendProfile,
    momentum: MomentumProfile,
    volatility: VolatilityProfile,
    phase: MarketPhase,
    sr: SupportResistance,
    liquidity: LiquidityProfile,
    trap_analysis: TrapAnalysis | None = None,
    order_flow: OrderFlowAnalysis | None = None,
    pattern_analysis: PatternAnalysis | None = None,
) -> tuple[float, float]:
    """Calculate buy and sell scores (0-100) using all analysis layers."""
    buy = 50.0
    sell = 50.0

    # Trend contribution (weight: 25%)
    if trend.medium_trend == "up":
        buy += 15
        sell -= 10
    elif trend.medium_trend == "down":
        sell += 15
        buy -= 10

    if trend.short_trend == "up":
        buy += 10
        sell -= 5
    elif trend.short_trend == "down":
        sell += 10
        buy -= 5

    if trend.ema_alignment == "bullish":
        buy += 5
    elif trend.ema_alignment == "bearish":
        sell += 5

    # Momentum contribution (weight: 20%)
    if momentum.momentum_score > 20:
        buy += min(momentum.momentum_score * 0.25, 15)
    elif momentum.momentum_score < -20:
        sell += min(abs(momentum.momentum_score) * 0.25, 15)

    if momentum.rsi_divergence == "bullish_div":
        buy += 10
    elif momentum.rsi_divergence == "bearish_div":
        sell += 10

    # Phase contribution (weight: 10%)
    if phase.phase == "accumulation":
        buy += 8
    elif phase.phase == "markup":
        buy += 12
    elif phase.phase == "distribution":
        sell += 8
    elif phase.phase == "markdown":
        sell += 12

    # Support/Resistance contribution (weight: 10%)
    if sr.price_position < 0.3:  # Near support
        buy += 10
        sell -= 5
    elif sr.price_position > 0.7:  # Near resistance
        sell += 10
        buy -= 5

    # Volatility adjustment (weight: 5%)
    if volatility.squeeze_detected:
        if trend.medium_trend == "up":
            buy += 8
        elif trend.medium_trend == "down":
            sell += 8
    if volatility.volatility_regime == "extreme":
        buy -= 5
        sell -= 5

    # Liquidity (weight: 5%)
    if liquidity.spread_quality == "extreme":
        buy -= 10
        sell -= 10
    elif liquidity.spread_quality == "tight":
        buy += 3
        sell += 3

    # === NEW: Trap analysis contribution (weight: 10%) ===
    if trap_analysis and trap_analysis.has_traps:
        for trap in trap_analysis.traps_detected:
            if trap.confidence >= 50:
                weight = trap.confidence * 0.08
                if trap.direction == "bullish":
                    buy += weight
                    sell -= weight * 0.5
                elif trap.direction == "bearish":
                    sell += weight
                    buy -= weight * 0.5
        # Whipsaw = danger for both sides
        if any(t.trap_type == "whipsaw" for t in trap_analysis.traps_detected):
            buy -= 5
            sell -= 5

    # === NEW: Order flow contribution (weight: 8%) ===
    if order_flow:
        if order_flow.flow_score > 20:
            buy += min(order_flow.flow_score * 0.12, 10)
        elif order_flow.flow_score < -20:
            sell += min(abs(order_flow.flow_score) * 0.12, 10)

        # Volume climax = potential reversal
        if order_flow.volume_climax == "buying_climax":
            sell += 5
            buy -= 3
        elif order_flow.volume_climax == "selling_climax":
            buy += 5
            sell -= 3

        # Institutional bias
        if order_flow.institutional_bias == "bullish" and order_flow.institutional_confidence > 60:
            buy += 7
        elif order_flow.institutional_bias == "bearish" and order_flow.institutional_confidence > 60:
            sell += 7

        # Delta divergence
        if order_flow.delta_trend == "bullish_divergence":
            buy += 6
        elif order_flow.delta_trend == "bearish_divergence":
            sell += 6

    # === NEW: Pattern analysis contribution (weight: 7%) ===
    if pattern_analysis:
        # Supply/demand zones
        if pattern_analysis.at_demand_zone:
            buy += 8
        if pattern_analysis.at_supply_zone:
            sell += 8

        # Market structure
        if pattern_analysis.current_structure == "bullish":
            buy += 5
        elif pattern_analysis.current_structure == "bearish":
            sell += 5

        # Pattern scores
        if pattern_analysis.bullish_pattern_score > 40:
            buy += min(pattern_analysis.bullish_pattern_score * 0.08, 8)
        if pattern_analysis.bearish_pattern_score > 40:
            sell += min(pattern_analysis.bearish_pattern_score * 0.08, 8)

    return max(0, min(100, buy)), max(0, min(100, sell))


def _calculate_trade_quality(
    volatility: VolatilityProfile,
    trend: TrendProfile,
    momentum: MomentumProfile,
    liquidity: LiquidityProfile,
    sr: SupportResistance,
    trap_analysis: TrapAnalysis | None = None,
    order_flow: OrderFlowAnalysis | None = None,
    pattern_analysis: PatternAnalysis | None = None,
) -> float:
    """Calculate overall trade quality score (0-100)."""
    quality = 50.0

    # Good volatility = not extreme, not too low
    if volatility.volatility_regime == "medium":
        quality += 10
    elif volatility.volatility_regime == "low":
        quality -= 5
    elif volatility.volatility_regime == "extreme":
        quality -= 15

    # Strong trend = better quality
    if trend.trend_strength > 60:
        quality += 15
    elif trend.trend_strength > 40:
        quality += 5
    elif trend.trend_strength < 20:
        quality -= 10

    # Trend consistency
    if trend.trend_consistency > 70:
        quality += 10
    elif trend.trend_consistency < 40:
        quality -= 5

    # Momentum confirmation
    if abs(momentum.momentum_score) > 30:
        quality += 8

    # Volume
    if liquidity.volume_strength > 1.2:
        quality += 5
    elif liquidity.volume_strength < 0.5:
        quality -= 10

    # Spread
    if liquidity.spread_quality == "tight":
        quality += 5
    elif liquidity.spread_quality == "wide":
        quality -= 8
    elif liquidity.spread_quality == "extreme":
        quality -= 20

    # S/R clarity
    if sr.support_strength > 50 or sr.resistance_strength > 50:
        quality += 5

    # === NEW: Trap safety ===
    if trap_analysis:
        if trap_analysis.trap_risk_score > 60:
            quality -= 12  # High trap risk = lower quality
        elif trap_analysis.trap_risk_score > 30:
            quality -= 5
        elif trap_analysis.trap_risk_score == 0 and trap_analysis.safe_to_trade:
            quality += 3  # No traps = safer environment

    # === NEW: Order flow confirmation ===
    if order_flow:
        if order_flow.institutional_confidence > 60:
            quality += 8  # Institutional activity = higher quality opportunity
        if abs(order_flow.flow_score) > 30:
            quality += 5  # Clear order flow = higher quality
        if order_flow.delta_trend in ("bullish_divergence", "bearish_divergence"):
            quality += 3  # Hidden pressure detected = opportunity

    # === NEW: Pattern clarity ===
    if pattern_analysis:
        if pattern_analysis.current_structure in ("bullish", "bearish"):
            quality += 5  # Clear market structure = easier to trade
        if pattern_analysis.at_demand_zone or pattern_analysis.at_supply_zone:
            quality += 5  # At a key zone = high quality entry area
        strong_patterns = [p for p in pattern_analysis.candle_patterns if p.strength >= 70]
        if strong_patterns:
            quality += 4  # Strong candlestick pattern present

    return max(0, min(100, quality))


def _empty_analysis(symbol: str, timestamp: datetime | None = None) -> MarketAnalysis:
    if timestamp is None:
        timestamp = datetime.now(timezone.utc)
    return MarketAnalysis(
        timestamp=timestamp.isoformat(),
        symbol=symbol,
        current_price=0.0,
        phase=MarketPhase("uncertain", 0, 0),
        volatility=VolatilityProfile(0, 0, 50, "stable", "medium", False),
        trend=TrendProfile("flat", "flat", "flat", 50, 50, 0, "mixed"),
        momentum=MomentumProfile(50, "none", 50, 50, 0, 0),
        liquidity=LiquidityProfile(1.0, "stable", False, "normal"),
        support_resistance=SupportResistance(0, 0, 50, 50, 0.5),
    )
