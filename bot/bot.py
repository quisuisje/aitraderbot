from __future__ import annotations

import logging
import time

from bot.config import BotConfig
from bot.execution import ExecutionService
from bot.indicators import StrategyDecision, StrategyIndicator, VolumeIndicator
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
        self._last_entry_bar_time: int | None = None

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

        decision = self.strategy_indicator.decision(symbol=self.config.symbol)
        if decision is None:
            logger.info("No entry trigger this cycle.")
            return

        self._execute_decision(decision, suggested_lot)

    def _execute_decision(self, decision: StrategyDecision, suggested_lot: float) -> None:
        if self._last_entry_bar_time == decision.entry_bar_time:
            logger.info("Signal already processed for entry_bar_time=%s", decision.entry_bar_time)
            return

        side = "buy" if decision.side == "buy" else "sell"
        result = self.execution.place_market_order(
            symbol=self.config.symbol,
            side=side,
            lot=suggested_lot,
        )
        self._last_entry_bar_time = decision.entry_bar_time
        logger.info("Order sent side=%s lot=%.2f reason=%s result=%s", side, suggested_lot, decision.reason, result)
