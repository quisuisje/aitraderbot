from __future__ import annotations

import logging
from dataclasses import dataclass

import MetaTrader5 as mt5

from bot.config import BotConfig
from bot.mt5_client import MT5Client

logger = logging.getLogger(__name__)


def _timeframe_to_mt5(timeframe: str) -> int:
    mapping = {
        "M1": mt5.TIMEFRAME_M1,
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "M30": mt5.TIMEFRAME_M30,
        "H1": mt5.TIMEFRAME_H1,
        "H4": mt5.TIMEFRAME_H4,
        "D1": mt5.TIMEFRAME_D1,
    }
    tf = timeframe.strip().upper()
    if tf not in mapping:
        raise ValueError(f"Unsupported timeframe: {timeframe}")
    return mapping[tf]


@dataclass(frozen=True, slots=True)
class VolumeSnapshot:
    timeframe: str
    tick_volume: int


class VolumeIndicator:
    """Fetches latest tick-volume value for configured timeframes."""

    def __init__(self, mt5_client: MT5Client, timeframes: list[str]) -> None:
        self.mt5_client = mt5_client
        self.timeframes = [tf.strip().upper() for tf in timeframes if tf.strip()]

    def read(self, symbol: str) -> list[VolumeSnapshot]:
        snapshots: list[VolumeSnapshot] = []
        for tf_name in self.timeframes:
            tf_value = _timeframe_to_mt5(tf_name)
            bar = self.mt5_client.last_bar(symbol=symbol, timeframe=tf_value)
            if bar is None:
                logger.warning("Volume data unavailable for symbol=%s timeframe=%s", symbol, tf_name)
                continue

            snapshots.append(VolumeSnapshot(timeframe=tf_name, tick_volume=int(bar["tick_volume"])))

        return snapshots


@dataclass(frozen=True, slots=True)
class StrategySnapshot:
    ema50_timeframe: str
    ema50: float
    structure_timeframe: str
    hh: float
    ll: float


@dataclass(frozen=True, slots=True)
class StrategyDecision:
    side: str
    reason: str
    entry_bar_time: int


class StrategyIndicator:
    """EMA + HH/LL snapshot producer with env-driven settings."""

    def __init__(self, mt5_client: MT5Client, config: BotConfig) -> None:
        self.mt5_client = mt5_client
        self.ema_period = config.ema_period
        self.ema_timeframe = config.ema_timeframe
        self.structure_lookback = config.structure_lookback
        self.structure_timeframe = config.structure_timeframe
        self.entry_timeframe = config.timeframe

    @staticmethod
    def _ema(values: list[float], period: int) -> float:
        if len(values) < period:
            raise ValueError("Not enough values for EMA")

        seed = sum(values[:period]) / period
        multiplier = 2.0 / (period + 1.0)
        ema_val = seed
        for price in values[period:]:
            ema_val = (price * multiplier) + (ema_val * (1.0 - multiplier))
        return float(ema_val)

    def read(self, symbol: str) -> StrategySnapshot | None:
        ema_tf_value = _timeframe_to_mt5(self.ema_timeframe)
        ema_fetch_count = max(self.ema_period * 2, self.ema_period + 20)
        ema_bars = self.mt5_client.rates_from_pos(
            symbol=symbol,
            timeframe=ema_tf_value,
            start_pos=1,
            count=ema_fetch_count,
        )
        if ema_bars is None or len(ema_bars) < self.ema_period:
            logger.warning("EMA data unavailable for symbol=%s timeframe=%s", symbol, self.ema_timeframe)
            return None

        ema = self._ema([float(bar["close"]) for bar in ema_bars[::-1]], self.ema_period)

        structure_tf_value = _timeframe_to_mt5(self.structure_timeframe)
        structure_bars = self.mt5_client.rates_from_pos(
            symbol=symbol,
            timeframe=structure_tf_value,
            start_pos=1,
            count=self.structure_lookback,
        )
        if structure_bars is None or len(structure_bars) < self.structure_lookback:
            logger.warning("HH/LL data unavailable for symbol=%s timeframe=%s", symbol, self.structure_timeframe)
            return None

        hh = float(max(bar["high"] for bar in structure_bars))
        ll = float(min(bar["low"] for bar in structure_bars))

        return StrategySnapshot(
            ema50_timeframe=self.ema_timeframe,
            ema50=ema,
            structure_timeframe=self.structure_timeframe,
            hh=hh,
            ll=ll,
        )

    def _trend_side(self, symbol: str) -> str | None:
        ema_tf_value = _timeframe_to_mt5(self.ema_timeframe)
        count = max(self.ema_period + 20, 70)
        bars = self.mt5_client.rates_from_pos(symbol=symbol, timeframe=ema_tf_value, start_pos=1, count=count)
        if bars is None or len(bars) < self.ema_period:
            return None

        closes = [float(bar["close"]) for bar in bars[::-1]]
        ema50 = self._ema(closes, self.ema_period)
        last_close = closes[-1]
        if last_close > ema50:
            return "buy"
        if last_close < ema50:
            return "sell"
        return None

    def _structure_side(self, symbol: str) -> str | None:
        structure_tf_value = _timeframe_to_mt5(self.structure_timeframe)
        bars = self.mt5_client.rates_from_pos(symbol=symbol, timeframe=structure_tf_value, start_pos=1, count=5)
        if bars is None or len(bars) < 5:
            return None

        ordered = list(bars[::-1])  # oldest -> newest
        highs = [float(bar["high"]) for bar in ordered[-3:]]
        lows = [float(bar["low"]) for bar in ordered[-3:]]

        if highs[0] < highs[1] < highs[2] and lows[0] < lows[1] < lows[2]:
            return "buy"
        if highs[0] > highs[1] > highs[2] and lows[0] > lows[1] > lows[2]:
            return "sell"
        return None

    def _entry_trigger(self, symbol: str, side: str) -> int | None:
        entry_tf_value = _timeframe_to_mt5(self.entry_timeframe)
        bars = self.mt5_client.rates_from_pos(symbol=symbol, timeframe=entry_tf_value, start_pos=1, count=4)
        if bars is None or len(bars) < 4:
            return None

        ordered = list(bars[::-1])  # oldest -> newest
        prev = ordered[-2]
        last = ordered[-1]

        last_bullish = float(last["close"]) > float(last["open"])
        last_bearish = float(last["close"]) < float(last["open"])
        prev_bullish = float(prev["close"]) > float(prev["open"])
        prev_bearish = float(prev["close"]) < float(prev["open"])

        if side == "buy" and prev_bearish and last_bullish:
            return int(last["time"])
        if side == "sell" and prev_bullish and last_bearish:
            return int(last["time"])
        return None

    def decision(self, symbol: str) -> StrategyDecision | None:
        trend_side = self._trend_side(symbol)
        if trend_side is None:
            return None

        structure_side = self._structure_side(symbol)
        if structure_side is None or structure_side != trend_side:
            return None

        trigger_time = self._entry_trigger(symbol, trend_side)
        if trigger_time is None:
            return None

        return StrategyDecision(
            side=trend_side,
            reason=f"{self.ema_timeframe} EMA trend + {self.structure_timeframe} structure + {self.entry_timeframe} trigger aligned",
            entry_bar_time=trigger_time,
        )
