from __future__ import annotations

import logging

import MetaTrader5 as mt5

from bot.config import BotConfig

logger = logging.getLogger(__name__)


class MT5Client:
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        self._initialized = False
        self._logged_in = False
        self._selected_symbols: set[str] = set()

    def connect(self) -> None:
        initialized = mt5.initialize(
            path=self.config.mt5_terminal_path,
            login=self.config.mt5_login,
            password=self.config.mt5_password,
            server=self.config.mt5_server,
        )
        if not initialized:
            error = mt5.last_error()
            if self.config.dry_run:
                logger.warning(
                    "MT5 initialize failed in dry-run mode. Bot will continue in offline simulation mode. "
                    "Check MT5_TERMINAL_PATH/MT5_LOGIN/MT5_PASSWORD/MT5_SERVER. error=%s",
                    error,
                )
                return
            raise RuntimeError(f"MT5 initialize failed: {error}")
        self._initialized = True

        logged_in = mt5.login(
            login=self.config.mt5_login,
            password=self.config.mt5_password,
            server=self.config.mt5_server,
        )
        if not logged_in:
            error = mt5.last_error()
            if self.config.dry_run:
                logger.warning(
                    "MT5 login failed in dry-run mode. Continuing without authenticated session. "
                    "Check MT5_LOGIN/MT5_PASSWORD/MT5_SERVER if live market data is required. error=%s",
                    error,
                )
                return
            raise RuntimeError(f"MT5 login failed: {error}")

        self._logged_in = True

        account = mt5.account_info()
        if account is None:
            raise RuntimeError(f"MT5 account_info unavailable: {mt5.last_error()}")

        logger.info(
            "Connected to MT5 account=%s server=%s balance=%s",
            account.login,
            account.server,
            account.balance,
        )

    def shutdown(self) -> None:
        if not self._initialized:
            return
        mt5.shutdown()
        self._initialized = False
        self._logged_in = False
        self._selected_symbols.clear()
        logger.info("MT5 shutdown completed.")

    def symbol_info_tick(self, symbol: str):
        if symbol not in self._selected_symbols:
            selected = mt5.symbol_select(symbol, True)
            if selected:
                self._selected_symbols.add(symbol)
            else:
                logger.warning("MT5 symbol_select failed for symbol=%s error=%s", symbol, mt5.last_error())
        return mt5.symbol_info_tick(symbol)

    def symbol_info(self, symbol: str):
        if symbol not in self._selected_symbols:
            selected = mt5.symbol_select(symbol, True)
            if selected:
                self._selected_symbols.add(symbol)
            else:
                logger.warning("MT5 symbol_select failed for symbol=%s error=%s", symbol, mt5.last_error())
        return mt5.symbol_info(symbol)

    def last_error(self):
        return mt5.last_error()

    def positions_total(self) -> int:
        total = mt5.positions_total()
        if total is None:
            return 0
        return int(total)

    def positions_get(self, symbol: str | None = None):
        if symbol:
            positions = mt5.positions_get(symbol=symbol)
        else:
            positions = mt5.positions_get()
        if positions is None:
            return []
        return list(positions)

    def rates_from_pos(self, symbol: str, timeframe: int, start_pos: int, count: int):
        rates = mt5.copy_rates_from_pos(symbol, timeframe, start_pos, count)
        if rates is None or len(rates) == 0:
            return None
        return rates

    def last_bar(self, symbol: str, timeframe: int):
        rates = self.rates_from_pos(symbol=symbol, timeframe=timeframe, start_pos=0, count=1)
        if rates is None:
            return None
        return rates[0]
