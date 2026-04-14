from __future__ import annotations

import logging
from dataclasses import dataclass

import MetaTrader5 as mt5

from bot.mt5_client import MT5Client

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class VolumeSnapshot:
    timeframe: str
    tick_volume: int


class VolumeIndicator:
    """Fetches latest tick-volume value for configured timeframes."""

    _TF_MAP = {
        "M1": mt5.TIMEFRAME_M1,
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
    }

    def __init__(self, mt5_client: MT5Client) -> None:
        self.mt5_client = mt5_client

    def read(self, symbol: str) -> list[VolumeSnapshot]:
        snapshots: list[VolumeSnapshot] = []
        for tf_name, tf_value in self._TF_MAP.items():
            bar = self.mt5_client.last_bar(symbol=symbol, timeframe=tf_value)
            if bar is None:
                logger.warning("Volume data unavailable for symbol=%s timeframe=%s", symbol, tf_name)
                continue

            snapshots.append(VolumeSnapshot(timeframe=tf_name, tick_volume=int(bar["tick_volume"])))

        return snapshots
