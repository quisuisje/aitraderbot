"""
MetaTrader 5 connector for GoldBotPython.
Handles all MT5 communication: connection, data fetching, order management.
All blocking calls are designed to be run from a worker thread (QThread).

Bug fixes:
- All methods wrapped with try/except to prevent crashes
- None checks for MT5 return values
- WinError 121 (semaphore timeout) handled gracefully
"""
import time
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any, Tuple

import numpy as np
import pandas as pd

try:
    import MetaTrader5 as mt5
    MT5_AVAILABLE = True
except ImportError:
    MT5_AVAILABLE = False
    mt5 = None

from .logger import setup_logger

log = setup_logger("MT5Connector")

# filling_mode bitmask values (symbol_info.filling_mode)
_FILL_BIT_FOK    = 1   # bit 0 → ORDER_FILLING_FOK
_FILL_BIT_IOC    = 2   # bit 1 → ORDER_FILLING_IOC
_FILL_BIT_RETURN = 4   # bit 2 → ORDER_FILLING_RETURN


def _filling_modes_to_try(filling_mask: int) -> list:
    """Return ORDER_FILLING_* values to attempt, ordered RETURN > IOC > FOK.

    The symbol_info.filling_mode bitmask uses:
      1 = FOK supported, 2 = IOC supported, 4 = RETURN supported
    These are different from the ORDER_FILLING_* enum values (0, 1, 2).
    If the mask is 0 or unknown, try all three modes.
    """
    if not MT5_AVAILABLE:
        return []
    modes = []
    if filling_mask & _FILL_BIT_RETURN:
        modes.append(mt5.ORDER_FILLING_RETURN)
    if filling_mask & _FILL_BIT_IOC:
        modes.append(mt5.ORDER_FILLING_IOC)
    if filling_mask & _FILL_BIT_FOK:
        modes.append(mt5.ORDER_FILLING_FOK)
    if not modes:
        # Mask is 0 or unrecognised – try all in priority order
        modes = [mt5.ORDER_FILLING_RETURN, mt5.ORDER_FILLING_IOC, mt5.ORDER_FILLING_FOK]
    return modes

# Timeframe mapping: string -> MT5 constant
if MT5_AVAILABLE:
    TIMEFRAME_MAP = {
        "M1":  mt5.TIMEFRAME_M1,
        "M5":  mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "M30": mt5.TIMEFRAME_M30,
        "H1":  mt5.TIMEFRAME_H1,
        "H4":  mt5.TIMEFRAME_H4,
        "D1":  mt5.TIMEFRAME_D1,
    }
else:
    TIMEFRAME_MAP = {
        "M1": 1, "M5": 5, "M15": 15, "M30": 30,
        "H1": 60, "H4": 240, "D1": 1440,
    }


class MT5Connector:
    """Manages the MetaTrader 5 connection and all trading operations."""

    def __init__(self, config: dict):
        self.config = config if config else {}
        self.mt5_cfg = self.config.get("mt5", {})
        self.symbol = self.config.get("trading", {}).get("symbol", "GOLD")
        self._connected = False
        self._account_info: Optional[Dict[str, Any]] = None

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------

    def connect(self) -> Tuple[bool, str]:
        """
        Initialize MT5 and log in with configured credentials.
        Returns: (success, message) tuple
        """
        if not MT5_AVAILABLE:
            return False, "MetaTrader5 package not installed."

        try:
            login = int(self.mt5_cfg.get("login", 0) or 0)
            password = str(self.mt5_cfg.get("password", "") or "")
            server = str(self.mt5_cfg.get("server", "") or "")
            timeout = int(self.mt5_cfg.get("timeout", 10000) or 10000)

            if not mt5.initialize(login=login, password=password,
                                   server=server, timeout=timeout):
                err = mt5.last_error()
                msg = f"MT5 initialize failed: {err}"
                log.error(msg)
                return False, msg

            # Verify symbol exists
            if not mt5.symbol_select(self.symbol, True):
                err = mt5.last_error()
                msg = f"Symbol {self.symbol} not available: {err}"
                log.error(msg)
                mt5.shutdown()
                return False, msg

            self._connected = True
            info = mt5.account_info()
            if info:
                self._account_info = info._asdict()
                log.info(f"Connected: login={info.login} server={info.server} "
                         f"balance={info.balance:.2f} {info.currency}")

            return True, "Connected successfully."
        except OSError as exc:
            if hasattr(exc, 'winerror') and exc.winerror == 121:
                log.debug(f"Connect WinError 121: {exc}")
                return False, "Network timeout (WinError 121)"
            log.error(f"Connect OS error: {exc}")
            return False, str(exc)
        except Exception as exc:
            log.error(f"Connect error: {exc}")
            return False, str(exc)

    def disconnect(self):
        """Shut down the MT5 connection."""
        if MT5_AVAILABLE and self._connected:
            try:
                mt5.shutdown()
            except Exception as exc:
                log.debug(f"Disconnect error: {exc}")
            finally:
                self._connected = False
            log.info("MT5 disconnected.")

    @property
    def is_connected(self) -> bool:
        if not MT5_AVAILABLE or not self._connected:
            return False
        try:
            return mt5.terminal_info() is not None
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Account & Market Data
    # ------------------------------------------------------------------

    def get_account_info(self) -> Optional[Dict[str, Any]]:
        """Return current account info as a dict."""
        if not self.is_connected:
            return None
        try:
            info = mt5.account_info()
            if info:
                self._account_info = info._asdict()
                return self._account_info
        except Exception as exc:
            log.warning(f"get_account_info error: {exc}")
        return None

    def get_tick(self, symbol: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Return latest tick for *symbol* (defaults to GOLD)."""
        if not self.is_connected:
            return None
        sym = symbol or self.symbol
        try:
            tick = mt5.symbol_info_tick(sym)
            if tick:
                return tick._asdict()
        except Exception as exc:
            log.warning(f"get_tick error: {exc}")
        return None

    def get_ohlcv(self, timeframe: str = "M5", count: int = 500,
                  symbol: Optional[str] = None) -> Optional[pd.DataFrame]:
        """
        Fetch OHLCV bars from MT5 and return as a DataFrame.
        Returns None on any error (logged but not raised).
        """
        if not self.is_connected:
            return None
        sym = symbol or self.symbol
        tf = TIMEFRAME_MAP.get(timeframe, TIMEFRAME_MAP.get("M5", 5))
        try:
            mt5.symbol_select(sym, True)
            rates = mt5.copy_rates_from_pos(sym, tf, 0, count)
            if rates is None or len(rates) == 0:
                log.warning(f"No rates returned for {sym} {timeframe}")
                return None
            df = pd.DataFrame(rates)
            df["time"] = pd.to_datetime(df["time"], unit="s")
            df.set_index("time", inplace=True)
            return df
        except OSError as exc:
            if hasattr(exc, 'winerror') and exc.winerror == 121:
                log.debug(f"get_ohlcv WinError 121 for {sym} {timeframe}: {exc}")
            else:
                log.warning(f"get_ohlcv OS error for {sym} {timeframe}: {exc}")
            return None
        except Exception as exc:
            log.warning(f"get_ohlcv error for {sym} {timeframe}: {exc}")
            return None

    def get_symbol_info(self, symbol: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Return symbol specification."""
        if not self.is_connected:
            return None
        sym = symbol or self.symbol
        try:
            info = mt5.symbol_info(sym)
            if info:
                return info._asdict()
        except Exception as exc:
            log.warning(f"get_symbol_info error: {exc}")
        return None

    # ------------------------------------------------------------------
    # Open Positions
    # ------------------------------------------------------------------

    def get_open_positions(self, symbol: Optional[str] = None) -> List[Dict[str, Any]]:
        """Return list of open positions for *symbol*."""
        if not self.is_connected:
            return []
        sym = symbol or self.symbol
        try:
            positions = mt5.positions_get(symbol=sym)
            if positions is None:
                return []
            return [p._asdict() for p in positions if p is not None]
        except Exception as exc:
            log.warning(f"get_open_positions error: {exc}")
            return []

    def positions_total(self, symbol: Optional[str] = None) -> int:
        """Return the total number of open positions for *symbol* via MT5."""
        if not self.is_connected:
            return 0
        sym = symbol or self.symbol
        try:
            positions = mt5.positions_get(symbol=sym)
            return len(positions) if positions else 0
        except Exception as exc:
            log.warning(f"positions_total error: {exc}")
            return 0

    def get_position_by_ticket(self, ticket: int) -> Optional[Dict[str, Any]]:
        """Return a single position by ticket number."""
        if not self.is_connected:
            return None
        try:
            positions = mt5.positions_get(ticket=ticket)
            if positions:
                return positions[0]._asdict()
        except Exception as exc:
            log.warning(f"get_position_by_ticket error: {exc}")
        return None

    # ------------------------------------------------------------------
    # Order Execution
    # ------------------------------------------------------------------

    def send_order(self, order_type: str, lots: float,
                   sl: float, tp: float, comment: str = "GoldBot",
                   magic: int = 20240101) -> Tuple[bool, str, Optional[int]]:
        """
        Place a market order.
        Returns: (success, message, ticket) tuple
        """
        if not self.is_connected:
            return False, "Not connected to MT5.", None

        try:
            tick = mt5.symbol_info_tick(self.symbol)
            if tick is None:
                return False, "Failed to get tick.", None

            sym_info = mt5.symbol_info(self.symbol)
            if sym_info is None:
                return False, "Failed to get symbol info.", None

            filling = sym_info.filling_mode
            if MT5_AVAILABLE:
                if order_type.upper() == "BUY":
                    price = tick.ask
                    action_type = mt5.ORDER_TYPE_BUY
                else:
                    price = tick.bid
                    action_type = mt5.ORDER_TYPE_SELL

                fill_modes = _filling_modes_to_try(filling)
                result = None
                for fill_mode in fill_modes:
                    request = {
                        "action":       mt5.TRADE_ACTION_DEAL,
                        "symbol":       self.symbol,
                        "volume":       lots,
                        "type":         action_type,
                        "price":        price,
                        "sl":           sl,
                        "tp":           tp,
                        "deviation":    10,
                        "magic":        magic,
                        "comment":      comment,
                        "type_time":    mt5.ORDER_TIME_GTC,
                        "type_filling": fill_mode,
                    }
                    result = mt5.order_send(request)
                    if result is None:
                        err = mt5.last_error()
                        msg = f"order_send returned None: {err}"
                        log.error(msg)
                        return False, msg, None
                    if result.retcode == mt5.TRADE_RETCODE_DONE:
                        log.info(f"Order opened: ticket={result.order} type={order_type} "
                                 f"lots={lots} price={price:.2f} sl={sl:.2f} tp={tp:.2f} "
                                 f"filling={fill_mode}")
                        return True, "Order placed successfully.", result.order
                    if result.retcode != 10030:
                        # Non-filling error – no point retrying with other modes
                        break
                    log.warning(f"Filling mode {fill_mode} rejected (10030), trying next…")

                if result is None:
                    return False, "No filling mode available for this symbol", None
                msg = f"Order failed: retcode={result.retcode} comment={result.comment}"
                log.error(msg)
                return False, msg, None
            else:
                return False, "MT5 not available", None
        except OSError as exc:
            if hasattr(exc, 'winerror') and exc.winerror == 121:
                log.debug(f"send_order WinError 121: {exc}")
                return False, "Network timeout (WinError 121)", None
            log.error(f"send_order OS error: {exc}")
            return False, str(exc), None
        except Exception as exc:
            log.error(f"send_order error: {exc}")
            return False, str(exc), None

    def close_position(self, ticket: int, lots: Optional[float] = None,
                       comment: str = "GoldBot Close") -> Tuple[bool, str]:
        """
        Close a position (fully or partially).
        Returns: (success, message) tuple
        """
        if not self.is_connected:
            return False, "Not connected to MT5."

        try:
            position = self.get_position_by_ticket(ticket)
            if not position:
                return False, f"Position {ticket} not found."

            close_lots = lots if lots is not None else float(position.get("volume", 0) or 0)
            if close_lots <= 0:
                return False, f"Invalid volume for position {ticket}"
            pos_type = position.get("type", 0)

            tick = mt5.symbol_info_tick(self.symbol)
            if tick is None:
                return False, "Failed to get tick."

            sym_info = mt5.symbol_info(self.symbol)
            filling = (sym_info.filling_mode if sym_info else 0) or 0
            if MT5_AVAILABLE:
                if pos_type == mt5.ORDER_TYPE_BUY:
                    close_type = mt5.ORDER_TYPE_SELL
                    price = tick.bid
                else:
                    close_type = mt5.ORDER_TYPE_BUY
                    price = tick.ask

                fill_modes = _filling_modes_to_try(filling)
                result = None
                for fill_mode in fill_modes:
                    request = {
                        "action":       mt5.TRADE_ACTION_DEAL,
                        "symbol":       self.symbol,
                        "volume":       close_lots,
                        "type":         close_type,
                        "position":     ticket,
                        "price":        price,
                        "deviation":    10,
                        "magic":        int(position.get("magic", 20240101) or 20240101),
                        "comment":      comment,
                        "type_time":    mt5.ORDER_TIME_GTC,
                        "type_filling": fill_mode,
                    }
                    result = mt5.order_send(request)
                    if result is None:
                        err = mt5.last_error()
                        msg = f"close_position returned None: {err}"
                        log.error(msg)
                        return False, msg
                    if result.retcode == mt5.TRADE_RETCODE_DONE:
                        log.info(f"Position closed: ticket={ticket} lots={close_lots} "
                                 f"filling={fill_mode}")
                        return True, "Position closed."
                    if result.retcode != 10030:
                        break
                    log.warning(f"Filling mode {fill_mode} rejected (10030), trying next…")

                if result is None:
                    return False, "No filling mode available for this symbol"
                msg = f"Close failed: retcode={result.retcode} comment={result.comment}"
                log.error(msg)
                return False, msg
            else:
                return False, "MT5 not available"
        except OSError as exc:
            if hasattr(exc, 'winerror') and exc.winerror == 121:
                log.debug(f"close_position WinError 121: {exc}")
                return False, "Network timeout (WinError 121)"
            log.error(f"close_position OS error: {exc}")
            return False, str(exc)
        except Exception as exc:
            log.error(f"close_position error: {exc}")
            return False, str(exc)

    def modify_position(self, ticket: int, sl: float,
                        tp: float) -> Tuple[bool, str]:
        """
        Modify SL/TP of an existing position.
        Returns: (success, message) tuple
        """
        if not self.is_connected:
            return False, "Not connected to MT5."

        try:
            if not MT5_AVAILABLE:
                return False, "MT5 not available"

            request = {
                "action":   mt5.TRADE_ACTION_SLTP,
                "symbol":   self.symbol,
                "position": ticket,
                "sl":       sl,
                "tp":       tp,
            }
            result = mt5.order_send(request)
            if result and result.retcode == mt5.TRADE_RETCODE_DONE:
                log.info(f"Position modified: ticket={ticket} sl={sl:.2f} tp={tp:.2f}")
                return True, "Position modified."

            err = result.comment if result else mt5.last_error()
            msg = f"Modify failed: {err}"
            log.error(msg)
            return False, msg
        except Exception as exc:
            log.warning(f"modify_position error: {exc}")
            return False, str(exc)

    def close_all_positions(self) -> int:
        """Close all open positions for GOLD. Returns number closed."""
        try:
            positions = self.get_open_positions()
            closed = 0
            for pos in positions:
                if not pos:
                    continue
                ticket = pos.get("ticket")
                if ticket is None:
                    continue
                ok, _ = self.close_position(ticket)
                if ok:
                    closed += 1
            return closed
        except Exception as exc:
            log.error(f"close_all_positions error: {exc}")
            return 0

    # ------------------------------------------------------------------
    # Deal History
    # ------------------------------------------------------------------

    def get_deal_history(self, days: int = 30) -> List[Dict[str, Any]]:
        """Return closed deals from the last *days* days."""
        if not self.is_connected:
            return []
        try:
            now_ts = datetime.now(tz=timezone.utc).timestamp()
            from_date = now_ts - days * 86400
            deals = mt5.history_deals_get(from_date, now_ts,
                                          group=f"*{self.symbol}*")
            if deals is None:
                return []
            return [d._asdict() for d in deals if d is not None]
        except Exception as exc:
            log.warning(f"get_deal_history error: {exc}")
            return []

    def get_today_deals(self) -> List[Dict[str, Any]]:
        """Return ALL deals for today (since 00:00 UTC) — includes manual trades."""
        if not self.is_connected:
            return []
        try:
            now = datetime.now(tz=timezone.utc)
            day_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
            from_ts = day_start.timestamp()
            to_ts   = now.timestamp() + 1
            deals = mt5.history_deals_get(from_ts, to_ts)
            if deals is None:
                return []
            sym = self.symbol
            result = []
            for d in deals:
                if d is None:
                    continue
                d_dict = d._asdict()
                if sym.lower() in str(d_dict.get("symbol", "")).lower():
                    result.append(d_dict)
            log.debug(f"get_today_deals: {len(result)} deals for {sym} today.")
            return result
        except Exception as exc:
            log.warning(f"get_today_deals error: {exc}")
            return []
