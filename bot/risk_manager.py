from __future__ import annotations

from dataclasses import dataclass

from bot.config import BotConfig
from bot.mt5_client import MT5Client


@dataclass(slots=True)
class RiskCheckResult:
    allowed: bool
    reason: str
    detail: str = ""


class RiskManager:
    """Template risk checks. Strategy-independent and extensible."""

    def __init__(self, config: BotConfig, mt5_client: MT5Client) -> None:
        self.config = config
        self.mt5_client = mt5_client

    def check_trade_permission(self) -> RiskCheckResult:
        tick = self.mt5_client.symbol_info_tick(self.config.symbol)
        if tick is None:
            return RiskCheckResult(
                False,
                "no_tick_data",
                (
                    f"symbol={self.config.symbol} "
                    f"mt5_last_error={self.mt5_client.last_error()} "
                    "possible_causes=symbol_not_visible|wrong_symbol_name|market_closed|no_live_feed"
                ),
            )

        symbol_info = self.mt5_client.symbol_info(self.config.symbol)
        point = float(getattr(symbol_info, "point", 0.0) or 0.0)
        if point <= 0:
            point = 0.00001

        spread_points = int((tick.ask - tick.bid) / point)
        if spread_points > self.config.max_spread_points:
            return RiskCheckResult(
                False,
                f"spread_too_high(spread_points={spread_points}, limit={self.config.max_spread_points})",
                (
                    f"symbol={self.config.symbol} bid={tick.bid} ask={tick.ask} "
                    f"point={point} spread_points={spread_points} max_spread_points={self.config.max_spread_points}"
                ),
            )

        positions_total = self.mt5_client.positions_total()
        if positions_total >= self.config.max_open_trades:
            return RiskCheckResult(
                False,
                f"max_open_trades_reached(limit={self.config.max_open_trades})",
                f"symbol={self.config.symbol} positions_total={positions_total} max_open_trades={self.config.max_open_trades}",
            )

        # Daily loss control is intentionally left as template.
        return RiskCheckResult(True, "ok", f"symbol={self.config.symbol}")

    def can_trade(self) -> bool:
        return self.check_trade_permission().allowed
