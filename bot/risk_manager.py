from __future__ import annotations

from dataclasses import dataclass

from bot.config import BotConfig
from bot.mt5_client import MT5Client


@dataclass(slots=True)
class RiskCheckResult:
    allowed: bool
    reason: str


class RiskManager:
    """Template risk checks. Strategy-independent and extensible."""

    def __init__(self, config: BotConfig, mt5_client: MT5Client) -> None:
        self.config = config
        self.mt5_client = mt5_client

    def check_trade_permission(self) -> RiskCheckResult:
        tick = self.mt5_client.symbol_info_tick(self.config.symbol)
        if tick is None:
            return RiskCheckResult(False, "no_tick_data")

        spread_points = int((tick.ask - tick.bid) / 0.00001)
        if spread_points > self.config.max_spread_points:
            return RiskCheckResult(
                False,
                f"spread_too_high(spread_points={spread_points}, limit={self.config.max_spread_points})",
            )

        if self.mt5_client.positions_total() >= self.config.max_open_trades:
            return RiskCheckResult(
                False,
                f"max_open_trades_reached(limit={self.config.max_open_trades})",
            )

        # Daily loss control is intentionally left as template.
        return RiskCheckResult(True, "ok")

    def can_trade(self) -> bool:
        return self.check_trade_permission().allowed
