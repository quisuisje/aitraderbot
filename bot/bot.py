from __future__ import annotations

import logging
import time

from bot.config import BotConfig
from bot.execution import ExecutionService
from bot.mt5_client import MT5Client
from bot.risk_manager import RiskManager

logger = logging.getLogger(__name__)


class TraderBot:
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        self.mt5 = MT5Client(config)
        self.risk = RiskManager(config, self.mt5)
        self.execution = ExecutionService(config)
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
        if not self.risk.can_trade():
            logger.info("Risk checks blocked trading this cycle.")
            return

        # Strategy placeholder:
        # - Burada sinyal üretimi olacak.
        # - Bu template sürümünde bilinçli olarak emir üretilmez.
        logger.info("Loop tick completed. No strategy attached yet.")
