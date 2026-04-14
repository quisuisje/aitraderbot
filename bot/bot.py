from __future__ import annotations

import logging
import time

from bot.config import BotConfig
from bot.execution import ExecutionService
from bot.indicators import StrategyIndicator, VolumeIndicator
from bot.mt5_client import MT5Client
from bot.risk_manager import RiskManager

logger = logging.getLogger(__name__)


class TraderBot:
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        self.mt5 = MT5Client(config)
        self.risk = RiskManager(config, self.mt5)
        self.execution = ExecutionService(config)
        self.volume_indicator = VolumeIndicator(self.mt5, self.config.volume_timeframes)
        self.strategy_indicator = StrategyIndicator(self.mt5, self.config)
        self._running = True

    def run(self) -> None:
        self.mt5.connect()
        logger.info("TraderBot started for symbol=%s timeframe=%s", self.config.symbol, self.config.timeframe)

        try:
            while self._running:
                self._loop_once()
                time.sleep(self.config.loop_seconds)
        finally:
            self.mt5.shutdown()

    def stop(self) -> None:
        self._running = False

    def _loop_once(self) -> None:
        self.execution.manage_open_positions(self.config.symbol)

        if not self.risk.can_trade():
            logger.info("Risk checks blocked trading this cycle.")
            return

        volumes = self.volume_indicator.read(symbol=self.config.symbol)
        if volumes:
            volume_text = ", ".join(f"{item.timeframe}={item.tick_volume}" for item in volumes)
            logger.info("Volume indicator (%s): %s", self.config.symbol, volume_text)


        suggested_lot = self.execution.suggest_lot(self.config.symbol)
        logger.info("Dynamic ATR lot (%s): %.2f", self.config.symbol, suggested_lot)

        snapshot = self.strategy_indicator.read(symbol=self.config.symbol)
        if snapshot is None:
            logger.info("EMA/HH/LL data unavailable this cycle.")
        else:
            logger.info(
                "Indicators (%s): EMA50[%s]=%.5f | HH/LL[%s]=%.5f / %.5f",
                self.config.symbol,
                snapshot.ema50_timeframe,
                snapshot.ema50,
                snapshot.structure_timeframe,
                snapshot.hh,
                snapshot.ll,
            )

        # Strategy placeholder:
        # - EMA filtresi sadece M15 EMA50 üzerinden yapılır.
        # - HH/LL yapısı sadece M5 üzerinden takip edilir.
        # - Bu template sürümünde bilinçli olarak emir üretilmez.
        logger.info("Loop tick completed. No strategy attached yet.")
