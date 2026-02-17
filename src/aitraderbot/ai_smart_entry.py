"""AI Smart Entry Optimizer - Finds the optimal entry point and timing.

Instead of entering immediately when a signal fires, this module:
1. Evaluates entry quality - Is this the best price to enter right now?
2. Pullback detection - Should we wait for a pullback before entering?
3. Momentum confirmation - Is momentum aligned with our direction?
4. Micro-timing - Analyzes recent candles for optimal entry candle
5. Risk/reward at entry - Calculates exact R:R from current price
6. Entry zone scoring - Rates how good the current price is within the expected range
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import pip_value_for_symbol
from .indicators import calculate_atr

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EntryQuality:
    """Assessment of entry quality at current price."""
    score: float  # 0-100, how good is this entry
    should_enter_now: bool  # Enter immediately or wait?
    wait_for_pullback: bool  # Should we wait for a pullback?
    expected_pullback_level: float  # Price to wait for if pullback recommended
    momentum_aligned: bool  # Is immediate momentum with us?
    entry_zone: str  # "optimal", "good", "fair", "poor"
    rr_at_entry: float  # Risk/reward at current price
    candle_timing: str  # "perfect", "good", "neutral", "bad"
    reasons: list[str]


def evaluate_entry_quality(
    df: pd.DataFrame,
    direction: str,
    current_price: float,
    tp_price: float,
    sl_price: float,
    spread_pips: float | None = None,
    symbol: str | None = None,
) -> EntryQuality:
    """Evaluate whether now is the optimal moment to enter a trade.

    This is the final quality gate before execution. Even if all signals
    agree, a bad entry price can turn a winner into a loser.

    Args:
        df: OHLCV DataFrame
        direction: "long" or "short"
        current_price: Current bid/ask price
        tp_price: Target take-profit price
        sl_price: Stop-loss price
        spread_pips: Current spread in pips

    Returns:
        EntryQuality with comprehensive entry assessment
    """
    if df.empty or len(df) < 10:
        return EntryQuality(
            score=50, should_enter_now=True, wait_for_pullback=False,
            expected_pullback_level=current_price, momentum_aligned=True,
            entry_zone="fair", rr_at_entry=1.5, candle_timing="neutral",
            reasons=["Yetersiz veri, varsayilan giris"],
        )

    is_long = direction == "long"
    reasons: list[str] = []
    score = 50.0

    # 1. Risk/Reward at current entry
    rr = _calculate_rr_at_entry(current_price, tp_price, sl_price, is_long)
    if rr >= 3.0:
        score += 15
        reasons.append(f"Mukemmel R:R ({rr:.1f})")
    elif rr >= 2.0:
        score += 10
        reasons.append(f"Iyi R:R ({rr:.1f})")
    elif rr >= 1.5:
        score += 5
        reasons.append(f"Kabul edilebilir R:R ({rr:.1f})")
    elif rr < 1.0:
        score -= 20
        reasons.append(f"Kotu R:R ({rr:.1f})")
    else:
        reasons.append(f"Dusuk R:R ({rr:.1f})")

    # 2. Entry zone analysis - Where is price relative to recent range?
    entry_zone, zone_score = _analyze_entry_zone(df, current_price, is_long)
    score += zone_score
    reasons.append(f"Giris bolgesi: {entry_zone}")

    # 3. Momentum confirmation
    momentum_aligned, momentum_score = _check_momentum_alignment(df, is_long)
    score += momentum_score
    if momentum_aligned:
        reasons.append("Momentum uyumlu")
    else:
        reasons.append("Momentum uyumsuz")

    # 4. Candle timing analysis
    candle_timing, timing_score = _analyze_candle_timing(df, is_long)
    score += timing_score
    reasons.append(f"Mum zamanlama: {candle_timing}")

    # 5. Pullback analysis
    should_wait, pullback_level, pullback_score = _analyze_pullback(
        df, current_price, is_long
    )
    score += pullback_score
    if should_wait:
        reasons.append(f"Pullback beklenmeli ({pullback_level:.2f})")

    # 6. Spread impact
    if spread_pips is not None:
        spread_score = _evaluate_spread_impact(spread_pips, tp_price, sl_price, current_price, is_long, symbol)
        score += spread_score
        if spread_score < -5:
            reasons.append(f"Spread etkisi yuksek ({spread_pips:.1f} pip)")

    # 7. Micro-structure confirmation
    micro_score = _analyze_micro_structure(df, is_long)
    score += micro_score

    # 8. Momentum exhaustion check - don't enter when momentum is fading
    exhaustion_score = _check_momentum_exhaustion(df, is_long)
    score += exhaustion_score
    if exhaustion_score < -5:
        reasons.append("Momentum tukenme riski")

    # 9. Volatility squeeze detection - great entry on squeeze breakout
    squeeze_score = _detect_squeeze_entry(df, is_long)
    score += squeeze_score
    if squeeze_score > 5:
        reasons.append("Squeeze kirilim girisi")

    # Final scoring
    score = max(0, min(100, score))
    should_enter = score >= 45 and not should_wait

    if score >= 75:
        zone = "optimal"
    elif score >= 55:
        zone = "good"
    elif score >= 40:
        zone = "fair"
    else:
        zone = "poor"

    return EntryQuality(
        score=round(score, 1),
        should_enter_now=should_enter,
        wait_for_pullback=should_wait,
        expected_pullback_level=round(pullback_level, 5),
        momentum_aligned=momentum_aligned,
        entry_zone=zone,
        rr_at_entry=round(rr, 2),
        candle_timing=candle_timing,
        reasons=reasons,
    )


def _calculate_rr_at_entry(
    entry: float, tp: float, sl: float, is_long: bool
) -> float:
    """Calculate actual risk/reward ratio at the entry price."""
    if is_long:
        risk = entry - sl
        reward = tp - entry
    else:
        risk = sl - entry
        reward = entry - tp

    if risk <= 0:
        return 0.0
    return reward / risk


def _analyze_entry_zone(
    df: pd.DataFrame, current_price: float, is_long: bool
) -> tuple[str, float]:
    """Analyze where current price sits within the recent range.

    For longs: Better to enter near the bottom of the range
    For shorts: Better to enter near the top of the range
    """
    recent = df.tail(20)
    range_high = float(recent["high"].max())
    range_low = float(recent["low"].min())
    total_range = range_high - range_low

    if total_range <= 0:
        return "neutral", 0.0

    position = (current_price - range_low) / total_range  # 0 = low, 1 = high

    if is_long:
        # For longs, lower is better
        if position < 0.25:
            return "optimal", 15.0
        elif position < 0.40:
            return "good", 8.0
        elif position < 0.60:
            return "fair", 0.0
        elif position < 0.80:
            return "poor", -8.0
        else:
            return "poor", -15.0
    else:
        # For shorts, higher is better
        if position > 0.75:
            return "optimal", 15.0
        elif position > 0.60:
            return "good", 8.0
        elif position > 0.40:
            return "fair", 0.0
        elif position > 0.20:
            return "poor", -8.0
        else:
            return "poor", -15.0


def _check_momentum_alignment(
    df: pd.DataFrame, is_long: bool
) -> tuple[bool, float]:
    """Check if short-term momentum supports entry direction."""
    if len(df) < 5:
        return True, 0.0

    closes = df["close"].values

    # 3-candle momentum
    mom3 = (closes[-1] - closes[-4]) / closes[-4] * 100 if closes[-4] > 0 else 0

    # Last candle direction
    last_bullish = closes[-1] > df["open"].values[-1]

    if is_long:
        if mom3 > 0.02 and last_bullish:
            return True, 10.0
        elif mom3 > 0 or last_bullish:
            return True, 3.0
        elif mom3 < -0.05:
            return False, -8.0
        else:
            return False, -3.0
    else:
        if mom3 < -0.02 and not last_bullish:
            return True, 10.0
        elif mom3 < 0 or not last_bullish:
            return True, 3.0
        elif mom3 > 0.05:
            return False, -8.0
        else:
            return False, -3.0


def _analyze_candle_timing(
    df: pd.DataFrame, is_long: bool
) -> tuple[str, float]:
    """Analyze the current candle pattern for entry timing.

    Best timing:
    - Entering on a candle that confirms our direction
    - Not entering on an exhaustion candle
    - Entering after a rejection candle (long wick in opposite direction)
    """
    if len(df) < 3:
        return "neutral", 0.0

    last = df.iloc[-1]
    prev = df.iloc[-2]

    high = float(last["high"])
    low = float(last["low"])
    open_p = float(last["open"])
    close_p = float(last["close"])
    candle_range = high - low

    if candle_range <= 0:
        return "neutral", 0.0

    body = abs(close_p - open_p)
    body_ratio = body / candle_range
    upper_wick = high - max(close_p, open_p)
    lower_wick = min(close_p, open_p) - low

    if is_long:
        # Perfect: bullish rejection candle (long lower wick, small upper wick)
        if lower_wick > candle_range * 0.5 and close_p > open_p:
            return "perfect", 10.0
        # Good: bullish candle with strong body
        elif close_p > open_p and body_ratio > 0.6:
            return "good", 5.0
        # Bad: bearish candle with long upper wick (rejection from above)
        elif close_p < open_p and upper_wick > candle_range * 0.5:
            return "bad", -8.0
        else:
            return "neutral", 0.0
    else:
        # Perfect: bearish rejection candle (long upper wick, small lower wick)
        if upper_wick > candle_range * 0.5 and close_p < open_p:
            return "perfect", 10.0
        # Good: bearish candle with strong body
        elif close_p < open_p and body_ratio > 0.6:
            return "good", 5.0
        # Bad: bullish candle with long lower wick (rejection from below)
        elif close_p > open_p and lower_wick > candle_range * 0.5:
            return "bad", -8.0
        else:
            return "neutral", 0.0


def _analyze_pullback(
    df: pd.DataFrame,
    current_price: float,
    is_long: bool,
) -> tuple[bool, float, float]:
    """Determine if we should wait for a pullback before entering.

    Returns (should_wait, pullback_target_price, score_adjustment)
    """
    if len(df) < 15:
        return False, current_price, 0.0

    atr_series = calculate_atr(df)
    atr = float(atr_series.iloc[-1]) if not pd.isna(atr_series.iloc[-1]) else 0.0
    if atr <= 0:
        return False, current_price, 0.0

    closes = df["close"].values

    # Check if price just made a sharp move (overextended)
    recent_move = abs(closes[-1] - closes[-5]) / atr if atr > 0 else 0

    if recent_move > 2.5:
        # Price overextended - wait for pullback
        pullback_amount = atr * 0.3  # Expect ~30% ATR pullback
        if is_long:
            pullback_level = current_price - pullback_amount
        else:
            pullback_level = current_price + pullback_amount
        return True, pullback_level, -10.0  # Penalize but don't block

    if recent_move > 1.5:
        # Moderately extended
        return False, current_price, -3.0

    return False, current_price, 2.0  # Price is in a good position


def _evaluate_spread_impact(
    spread_pips: float,
    tp_price: float,
    sl_price: float,
    current_price: float,
    is_long: bool,
    symbol: str | None = None,
) -> float:
    """Evaluate how much spread impacts the trade's profitability."""
    if is_long:
        tp_distance = tp_price - current_price
        sl_distance = current_price - sl_price
    else:
        tp_distance = current_price - tp_price
        sl_distance = sl_price - current_price

    # Convert spread to price using centralized symbol pip size
    spread_price = spread_pips * pip_value_for_symbol(symbol)

    if tp_distance <= 0 or sl_distance <= 0:
        return -10.0

    # Spread as percentage of TP distance
    spread_tp_ratio = spread_price / tp_distance

    if spread_tp_ratio < 0.02:  # Spread < 2% of TP
        return 5.0
    elif spread_tp_ratio < 0.05:  # Spread < 5% of TP
        return 0.0
    elif spread_tp_ratio < 0.10:
        return -5.0
    else:
        return -15.0  # Spread eating too much of profit


def _analyze_micro_structure(df: pd.DataFrame, is_long: bool) -> float:
    """Analyze microstructure of recent candles for hidden signals.

    Looks for:
    - Order block candles (last bearish before bullish move, or vice versa)
    - Consolidation after impulse (healthy, ready for continuation)
    - Decreasing range (coiling for breakout)
    """
    if len(df) < 8:
        return 0.0

    score = 0.0
    closes = df["close"].values
    opens = df["open"].values
    highs = df["high"].values
    lows = df["low"].values

    # Check for consolidation after impulse
    ranges = highs[-5:] - lows[-5:]
    if len(ranges) >= 5:
        earlier_range = np.mean(ranges[:2])
        later_range = np.mean(ranges[2:])
        if earlier_range > 0 and later_range < earlier_range * 0.6:
            score += 5.0  # Narrowing range after move = continuation likely

    # Check for order block
    if is_long:
        # Last bearish candle before current bullish sequence
        for i in range(-5, -1):
            if closes[i] < opens[i] and closes[i + 1] > opens[i + 1]:
                # Bearish followed by bullish = potential order block
                if closes[-1] > highs[i]:  # Price broke above it
                    score += 3.0
                    break
    else:
        for i in range(-5, -1):
            if closes[i] > opens[i] and closes[i + 1] < opens[i + 1]:
                if closes[-1] < lows[i]:
                    score += 3.0
                    break

    return score


def _check_momentum_exhaustion(df: pd.DataFrame, is_long: bool) -> float:
    """Detect if momentum is exhausting before entry.

    Signs of exhaustion:
    - Decreasing candle bodies in the direction of trade
    - Increasing wicks against the direction
    - Volume declining on last candles
    """
    if len(df) < 8:
        return 0.0

    closes = df["close"].values
    opens = df["open"].values
    highs = df["high"].values
    lows = df["low"].values

    score = 0.0

    # Check last 5 candle bodies - are they getting smaller?
    bodies = []
    for i in range(-5, 0):
        body = abs(closes[i] - opens[i])
        candle_range = highs[i] - lows[i]
        if candle_range > 0:
            bodies.append(body / candle_range)

    if len(bodies) >= 4:
        # Check if bodies are shrinking (momentum fading)
        early_avg = sum(bodies[:2]) / 2
        late_avg = sum(bodies[2:]) / len(bodies[2:])
        if early_avg > 0 and late_avg < early_avg * 0.5:
            score -= 8.0  # Bodies shrinking significantly

    # Check for increasing rejection wicks against our direction
    rejection_count = 0
    for i in range(-3, 0):
        candle_range = highs[i] - lows[i]
        if candle_range <= 0:
            continue
        if is_long:
            upper_wick = highs[i] - max(closes[i], opens[i])
            if upper_wick > candle_range * 0.5:
                rejection_count += 1
        else:
            lower_wick = min(closes[i], opens[i]) - lows[i]
            if lower_wick > candle_range * 0.5:
                rejection_count += 1

    if rejection_count >= 2:
        score -= 7.0  # Multiple rejection wicks

    # Volume declining check
    if "tick_volume" in df.columns and len(df) >= 6:
        volumes = df["tick_volume"].values
        vol_early = float(np.mean(volumes[-6:-3]))
        vol_late = float(np.mean(volumes[-3:]))
        if vol_early > 0 and vol_late < vol_early * 0.6:
            score -= 5.0  # Volume declining significantly

    return max(-15.0, score)


def _detect_squeeze_entry(df: pd.DataFrame, is_long: bool) -> float:
    """Detect Bollinger Band squeeze breakout - excellent entry opportunity.

    A squeeze occurs when Bollinger Bands narrow significantly,
    indicating low volatility about to expand. Entering on the breakout
    direction captures the initial move.
    """
    if len(df) < 25:
        return 0.0

    closes = df["close"].values
    score = 0.0

    # Calculate Bollinger Band width
    window = 20
    recent_closes = closes[-window:]
    mean = float(np.mean(recent_closes))
    std = float(np.std(recent_closes))

    if mean <= 0 or std <= 0:
        return 0.0

    bb_width = (std * 2) / mean * 100  # Bandwidth as percentage

    # Calculate historical bandwidth for comparison
    prev_closes = closes[-window - 10:-10]
    if len(prev_closes) >= window:
        prev_std = float(np.std(prev_closes[-window:]))
        prev_mean = float(np.mean(prev_closes[-window:]))
        if prev_mean > 0 and prev_std > 0:
            prev_bb_width = (prev_std * 2) / prev_mean * 100

            # Squeeze detected: current width < 60% of previous width
            if bb_width < prev_bb_width * 0.6:
                # Check if breakout is happening now
                last_close = closes[-1]
                upper_band = mean + std * 2
                lower_band = mean - std * 2

                if is_long and last_close > upper_band:
                    score += 10.0  # Bullish squeeze breakout
                elif not is_long and last_close < lower_band:
                    score += 10.0  # Bearish squeeze breakout
                elif bb_width < prev_bb_width * 0.4:
                    score += 3.0  # Very tight squeeze, breakout imminent

    return score
