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
        self._last_risk_block_reason: str | None = None
        self._risk_block_count = 0
        self._known_open_tickets: set[int] = set()
        self._bot_closed_tickets_recent: set[int] = set()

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
        try:
            self._loop_body()
        except Exception:
            logger.exception("Unhandled exception in trading loop — skipping this cycle.")

    def _loop_body(self) -> None:
        self._track_open_positions()
        closed_by_bot = self.execution.manage_open_positions(self.config.symbol)
        self._bot_closed_tickets_recent.update(closed_by_bot)

        risk_result = self.risk.check_trade_permission()
        if not risk_result.allowed:
            self._risk_block_count += 1
            should_log = (
                risk_result.reason != self._last_risk_block_reason
                or self._risk_block_count == 1
                or self._risk_block_count % 12 == 0
            )
            if should_log:
                logger.info(
                    "Risk checks blocked trading this cycle. reason=%s detail=%s blocked_cycles=%s",
                    risk_result.reason,
                    risk_result.detail,
                    self._risk_block_count,
                )
            self._last_risk_block_reason = risk_result.reason
            return
        if self._risk_block_count > 0:
            logger.info("Risk checks passed again after %s blocked cycle(s).", self._risk_block_count)
        self._risk_block_count = 0
        self._last_risk_block_reason = None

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

    def _track_open_positions(self) -> None:
        positions = self.mt5.positions_get(symbol=self.config.symbol)
        tracked_positions = [
            pos for pos in positions if getattr(pos, "magic", 0) == self.config.magic_number
        ]
        active_tickets = {int(pos.ticket) for pos in tracked_positions}

        closed_tickets = self._known_open_tickets - active_tickets
        for ticket in sorted(closed_tickets):
            if ticket in self._bot_closed_tickets_recent:
                logger.info("Pozisyon kapandı (bot yönetimi) ticket=%s", ticket)
                self._bot_closed_tickets_recent.discard(ticket)
            else:
                logger.warning("Pozisyon kapandı (manuel/dış müdahale algılandı) ticket=%s", ticket)

        logger.info(
            "Açık işlem takibi: symbol=%s magic=%s aktif_pozisyon=%s ticketler=%s",
            self.config.symbol,
            self.config.magic_number,
            len(active_tickets),
            sorted(active_tickets),
        )

        self._known_open_tickets = active_tickets

    def _execute_decision(self, decision: StrategyDecision, suggested_lot: float) -> None:
        if self._last_entry_bar_time == decision.entry_bar_time:
            logger.info("Signal already processed for entry_bar_time=%s", decision.entry_bar_time)
            return

        side = "buy" if decision.side == "buy" else "sell"
        sl, tp = self.execution.dynamic_sl_tp_for_max_5m(self.config.symbol, side)
        result = self.execution.place_market_order(
            symbol=self.config.symbol,
            side=side,
            lot=suggested_lot,
            sl=sl,
            tp=tp,
        )
        self._last_entry_bar_time = decision.entry_bar_time
        logger.info(
            "Order sent side=%s lot=%.2f sl=%.5f tp=%.5f reason=%s result=%s",
            side,
            suggested_lot,
            sl,
            tp,
            decision.reason,
            result,
        )
