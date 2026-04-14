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


class StrategyIndicator:
    """EMA + HH/LL snapshot producer with env-driven settings."""

    def __init__(self, mt5_client: MT5Client, config: BotConfig) -> None:
        self.mt5_client = mt5_client
        self.ema_period = config.ema_period
        self.ema_timeframe = config.ema_timeframe
        self.structure_lookback = config.structure_lookback
        self.structure_timeframe = config.structure_timeframe

    def read(self, symbol: str) -> StrategySnapshot | None:
        ema_tf_value = _timeframe_to_mt5(self.ema_timeframe)
        ema_bars = self.mt5_client.rates_from_pos(
            symbol=symbol,
            timeframe=ema_tf_value,
            start_pos=0,
            count=self.ema_period,
        )
        if ema_bars is None or len(ema_bars) < self.ema_period:
            logger.warning("EMA data unavailable for symbol=%s timeframe=%s", symbol, self.ema_timeframe)
            return None

        ema = float(sum(bar["close"] for bar in ema_bars) / self.ema_period)

        structure_tf_value = _timeframe_to_mt5(self.structure_timeframe)
        structure_bars = self.mt5_client.rates_from_pos(
            symbol=symbol,
            timeframe=structure_tf_value,
            start_pos=0,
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
