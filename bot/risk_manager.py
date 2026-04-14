from __future__ import annotations

from bot.config import BotConfig
from bot.mt5_client import MT5Client


class RiskManager:
    """Template risk checks. Strategy-independent and extensible."""

    def __init__(self, config: BotConfig, mt5_client: MT5Client) -> None:
        self.config = config
        self.mt5_client = mt5_client

    def can_trade(self) -> bool:
        tick = self.mt5_client.symbol_info_tick(self.config.symbol)
        if tick is None:
            return False

        spread_points = int((tick.ask - tick.bid) / 0.00001)
        if spread_points > self.config.max_spread_points:
            return False

        if self.mt5_client.positions_total() >= self.config.max_open_trades:
            return False

        # Daily loss control is intentionally left as template.
        return True
