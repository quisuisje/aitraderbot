"""
BotState – thread-safe singleton that bridges TradeManager Qt signals
to the FastAPI web server running in a separate asyncio thread.
"""
from __future__ import annotations

import math
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

try:
    import MetaTrader5 as _mt5_lib
    _MT5_LIB_AVAILABLE = True
except ImportError:
    _mt5_lib = None
    _MT5_LIB_AVAILABLE = False


def sanitize(obj):
    """Recursively replace NaN/Infinity float values with 0.0 for JSON safety."""
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [sanitize(i) for i in obj]
    elif isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return 0.0
        return obj
    return obj


class BotState:
    """
    Singleton shared state.

    Updated from:
      - TradeManager Qt signals (via MainWindow adaptor)

    Read from:
      - FastAPI web server (any thread)

    Control callbacks are registered by MainWindow and called by the web server.
    """

    _instance: Optional["BotState"] = None
    _class_lock = threading.Lock()

    def __init__(self):
        self._lock = threading.Lock()

        # ------------------------------------------------------------------
        # Live state
        # ------------------------------------------------------------------
        self.is_running: bool = False
        self.is_connected: bool = False
        self.balance: float = 0.0
        self.equity: float = 0.0
        self.margin: float = 0.0
        self.free_margin: float = 0.0
        self.current_price: float = 0.0
        self.bid: float = 0.0
        self.ask: float = 0.0
        self.spread: float = 0.0
        self.daily_pnl: float = 0.0
        self.open_positions: List[Dict[str, Any]] = []
        self.last_signal: Dict[str, Any] = {}
        self.chart_data: Dict[str, Any] = {}

        # Rolling log buffer (last 500 entries)
        self.logs: List[Dict[str, str]] = []

        # Current config snapshot (updated on save)
        self.config: Dict[str, Any] = {}

        # Chart timeframe preference (set by web UI)
        self.chart_timeframe: str = "M5"

        # ------------------------------------------------------------------
        # Peak / Bottom detection state (updated by strategy analyze_slow)
        # ------------------------------------------------------------------
        self.potential_top: bool = False
        self.potential_bottom: bool = False
        self.trend_box: str = "RANGE"       # "UP" | "DOWN" | "RANGE"
        self.hma_direction: str = "NONE"    # "UP" | "DOWN" | "FLAT" | "NONE"
        self.hma_value: float = 0.0

        # ------------------------------------------------------------------
        # Config hot-reload flag (set by web server, consumed by trade loop)
        self.config_updated: bool = False

        # ------------------------------------------------------------------
        # Control callbacks – set by MainWindow
        # ------------------------------------------------------------------
        self.start_bot_fn = None          # callable()
        self.stop_bot_fn = None           # callable()
        self.close_all_fn = None          # callable()
        self.save_config_fn = None        # callable(new_config: dict)
        self.reload_config_fn = None      # callable(new_config: dict)

    # ------------------------------------------------------------------
    # Singleton accessor
    # ------------------------------------------------------------------

    @classmethod
    def get(cls) -> "BotState":
        if cls._instance is None:
            with cls._class_lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    # ------------------------------------------------------------------
    # Update methods (called from Qt signals via lambda/slot)
    # ------------------------------------------------------------------

    def update_status(self, data: Dict[str, Any]):
        with self._lock:
            self.balance = data.get("balance", self.balance)
            self.equity = data.get("equity", self.equity)
            self.margin = data.get("margin", self.margin)
            self.free_margin = data.get("free_margin", self.free_margin)
            self.current_price = data.get("current_price", self.current_price)
            self.bid = data.get("bid", self.bid)
            self.ask = data.get("ask", self.ask)
            self.spread = data.get("spread", self.spread)
            self.daily_pnl = data.get("daily_pnl", self.daily_pnl)
            self.open_positions = data.get("open_positions", self.open_positions)

    def update_signal(self, data: Dict[str, Any]):
        with self._lock:
            self.last_signal = data

    def update_chart_data(self, data: Dict[str, Any]):
        with self._lock:
            self.chart_data = data

    def update_peak_detection(self, data: Dict[str, Any]):
        """Peak/bottom detection state'ini güncelle (strategy analyze_slow tarafından çağrılır)."""
        with self._lock:
            self.potential_top    = bool(data.get("potential_top",    self.potential_top))
            self.potential_bottom = bool(data.get("potential_bottom", self.potential_bottom))
            self.trend_box        = str(data.get("trend_box",        self.trend_box))
            self.hma_direction    = str(data.get("hma_direction",    self.hma_direction))
            self.hma_value        = float(data.get("hma_value",      self.hma_value))

    def update_connection(self, connected: bool):
        with self._lock:
            self.is_connected = connected

    def set_running(self, running: bool):
        with self._lock:
            self.is_running = running

    def add_log(self, level: str, message: str):
        with self._lock:
            self.logs.append({
                "time": datetime.now().isoformat(),
                "level": level,
                "message": message,
            })
            if len(self.logs) > 500:
                self.logs = self.logs[-500:]

    def update_config(self, cfg: Dict[str, Any]):
        with self._lock:
            self.config = cfg

    def set_config_updated(self):
        """Signal that config was updated — trade loop will reload on next tick."""
        with self._lock:
            self.config_updated = True

    def check_and_clear_config_updated(self) -> bool:
        """Return True (and clear the flag) if config was updated since last check."""
        with self._lock:
            if self.config_updated:
                self.config_updated = False
                return True
            return False

    def set_chart_timeframe(self, tf: str):
        valid = {"M1", "M5", "M15", "M30", "H1", "H4", "D1"}
        with self._lock:
            self.chart_timeframe = tf if tf in valid else "M5"

    def get_chart_timeframe(self) -> str:
        with self._lock:
            return self.chart_timeframe

    # ------------------------------------------------------------------
    # Read methods (called from FastAPI handlers)
    # ------------------------------------------------------------------

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return sanitize({
                "is_running": self.is_running,
                "is_connected": self.is_connected,
                "balance": self.balance,
                "equity": self.equity,
                "margin": self.margin,
                "free_margin": self.free_margin,
                "current_price": self.current_price,
                "bid": self.bid,
                "ask": self.ask,
                "spread": self.spread,
                "daily_pnl": self.daily_pnl,
                # Peak / Bottom detection
                "potential_top":    self.potential_top,
                "potential_bottom": self.potential_bottom,
                "trend_box":        self.trend_box,
                "hma_direction":    self.hma_direction,
                "hma_value":        self.hma_value,
            })

    def get_chart_data(self) -> Dict[str, Any]:
        with self._lock:
            return sanitize(dict(self.chart_data))

    def _get_symbol(self) -> str:
        """Config'den sembol adını oku; config henüz yüklenmemişse 'GOLD' döner."""
        with self._lock:
            return str(self.config.get("trading", {}).get("symbol", "GOLD"))

    def get_positions(self) -> List[Dict[str, Any]]:
        """Her seferinde MT5'ten taze pozisyon verisi döndür."""
        if _MT5_LIB_AVAILABLE and _mt5_lib is not None:
            try:
                with self._lock:
                    connected = self.is_connected
                if not connected:
                    return []
                sym = self._get_symbol()
                positions = _mt5_lib.positions_get(symbol=sym)
                if positions is None:
                    return []
                result = [p._asdict() for p in positions]
                return sanitize(result)
            except Exception:
                pass
        with self._lock:
            return sanitize(list(self.open_positions))

    def get_positions_total(self) -> int:
        """MT5'ten gerçek açık pozisyon sayısını döndür."""
        if _MT5_LIB_AVAILABLE and _mt5_lib is not None:
            try:
                with self._lock:
                    connected = self.is_connected
                if not connected:
                    return 0
                sym = self._get_symbol()
                positions = _mt5_lib.positions_get(symbol=sym)
                return len(positions) if positions else 0
            except Exception:
                pass
        with self._lock:
            return len(self.open_positions)

    def get_signal(self) -> Dict[str, Any]:
        with self._lock:
            return sanitize(dict(self.last_signal))

    def get_logs(self, limit: int = 100) -> List[Dict[str, str]]:
        with self._lock:
            return list(self.logs[-limit:])

    def get_config(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self.config)

    # ------------------------------------------------------------------
    # Callback accessors (thread-safe reads)
    # ------------------------------------------------------------------

    def get_start_bot_fn(self):
        with self._lock:
            return self.start_bot_fn

    def get_stop_bot_fn(self):
        with self._lock:
            return self.stop_bot_fn

    def get_close_all_fn(self):
        with self._lock:
            return self.close_all_fn

    def get_save_config_fn(self):
        with self._lock:
            return self.save_config_fn

    def get_reload_config_fn(self):
        with self._lock:
            return self.reload_config_fn

    def set_callbacks(self, start_fn=None, stop_fn=None,
                      close_all_fn=None, save_config_fn=None, reload_config_fn=None):
        """Callback'leri thread-safe şekilde kaydet."""
        with self._lock:
            if start_fn is not None:
                self.start_bot_fn = start_fn
            if stop_fn is not None:
                self.stop_bot_fn = stop_fn
            if close_all_fn is not None:
                self.close_all_fn = close_all_fn
            if save_config_fn is not None:
                self.save_config_fn = save_config_fn
            if reload_config_fn is not None:
                self.reload_config_fn = reload_config_fn
