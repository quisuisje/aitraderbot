"""
Trade manager for GoldBotPython.

Runs in a QThread and orchestrates the full trading loop:
1. Connect to MT5
2. Fetch M1, M5, M15, H1 OHLCV data every 30 seconds
3. Run multi-timeframe strategy
4. Apply risk checks
5. Place / manage orders  (including position pyramiding)
6. Persist results to DB
7. Emit Qt signals for UI updates

Bug fixes:
- None checks throughout
- MT5 data fetch errors: log and continue, no crash
- Thread safety: order placement uses mutex lock
- WebSocket OSError WinError 121: silently handled
- Config missing keys: use default values
- Partial TP: tracking set prevents double-application
- Clean thread shutdown on app close
"""
from __future__ import annotations

import time
import traceback
import threading
from datetime import datetime
from typing import Optional, Dict, Any, Set

import numpy as np

from PyQt5.QtCore import QThread, pyqtSignal, QMutex, QMutexLocker

try:
    import MetaTrader5 as _mt5_lib
    _MT5_LIB_AVAILABLE = True
except ImportError:
    _mt5_lib = None
    _MT5_LIB_AVAILABLE = False

from .mt5_connector import MT5Connector
from .strategy import GoldStrategy, SignalResult, _ema, _rsi, _atr
from .risk_manager import RiskManager
from .database import Database
from .bot_state import BotState
from .logger import setup_logger, set_ui_log_callback

log = setup_logger("TradeManager")


def _safe_get(d: dict, *keys, default=None):
    """Safely traverse nested dict with default fallback."""
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(k, default)
        if cur is None:
            return default
    return cur


class TradeManager(QThread):
    """
    Worker thread that runs the trading loop.

    Qt Signals emitted to the UI:
    - status_update(dict)    : periodic account / position snapshot
    - signal_detected(dict)  : strategy signal (may or may not trade)
    - trade_opened(dict)     : new position opened
    - trade_closed(dict)     : position closed
    - error_occurred(str)    : error message
    - log_message(str, str)  : (level, message) for the log panel
    - connected(bool)        : MT5 connection state change
    """

    status_update   = pyqtSignal(dict)
    signal_detected = pyqtSignal(dict)
    trade_opened    = pyqtSignal(dict)
    trade_closed    = pyqtSignal(dict)
    error_occurred  = pyqtSignal(str)
    log_message     = pyqtSignal(str, str)
    connected       = pyqtSignal(bool)

    # Varsayılan değerler — __init__ içinde config'den override edilir
    POLL_SECONDS = 1
    STRATEGY_SECONDS = 3

    def __init__(self, config: dict, db: Database):
        super().__init__()
        self.config = config if config else {}
        self.db = db
        self._running = False
        self._mutex = QMutex()
        self._order_mutex = QMutex()  # separate lock for order execution

        self.mt5      = MT5Connector(config)
        self.strategy = GoldStrategy(config)
        self.risk     = RiskManager(config)

        # Config'den sistem parametrelerini oku
        _sys_cfg = self.config.get("system", {})
        _strat_cfg = self.config.get("strategy", {})
        self.POLL_SECONDS     = int(_sys_cfg.get("poll_seconds", 1))
        self.STRATEGY_SECONDS = int(_strat_cfg.get("strategy_interval_seconds", 3))

        trading = self.config.get("trading", {})

        self._symbol  = trading.get("symbol", "XAUUSD")
        self._magic   = int(trading.get("magic_number", 20240101))

        # Pyramid settings
        risk_cfg = self.config.get("risk", {})
        self._pyramiding_enabled  = bool(risk_cfg.get("pyramiding_enabled", True))
        self._pyramid_max_adds    = int(risk_cfg.get("pyramiding_max_additions", 2))
        self._pyramid_score_min   = float(risk_cfg.get("pyramiding_min_score", 70.0))

        self._last_bar_time: Optional[datetime] = None
        self._open_trades: Dict[int, Dict[str, Any]] = {}   # ticket → meta (bot açtığı işlemler)
        self._open_positions: Dict[int, Dict[str, Any]] = {}  # ticket → MT5 pozisyon (gerçek durum)
        self._pyramid_counts: Dict[int, int] = {}            # ticket → times pyramided
        self._pyramided_tickets: Set[int] = set()            # sub-position tickets opened by pyramiding
        # Time exit tracking
        self._open_times: Dict[int, datetime] = {}           # ticket → open datetime
        self._time_exit_applied: Set[int] = set()            # tickets that have had TP reduced
        self._time_exit_enabled = bool(risk_cfg.get("time_exit_enabled", True))
        self._time_exit_minutes = int(risk_cfg.get("time_exit_minutes", 5))
        # After time_exit_minutes, close the position as soon as price has moved
        # at least `time_exit_tp_percent` of the TP distance in our favour.
        self._time_exit_tp_pct  = float(risk_cfg.get("time_exit_tp_percent", 30.0))
        # Emergency close flag — set from main thread, consumed in run loop
        self._emergency_event = threading.Event()
        # Strategy timing
        self._last_strategy_time: float = 0.0
        # Cooldown: config'den oku (strategy.cooldown_seconds)
        self._last_trade_time: Dict[str, float] = {}  # direction → timestamp
        self._trade_cooldown_seconds: float = float(_strat_cfg.get("cooldown_seconds", 30.0))
        # History sync timing — config'den oku (system.history_sync_interval_seconds)
        self._last_history_sync: float = 0.0
        self._history_sync_interval = float(_sys_cfg.get("history_sync_interval_seconds", 300.0))
        # Cached symbol info (refreshed each tick) — used by _manage_positions
        self._sym_info: Dict[str, Any] = {}
        # Peak/Bottom breakeven tightening — her ticket için bir kez uygula
        self._peak_be_tickets: Set[int] = set()

        # Register this instance's log_message signal as the UI log callback
        # so that log.warning()/log.error() from any module also appear in the UI
        set_ui_log_callback(self._ui_log_callback)

    # ------------------------------------------------------------------
    # Thread lifecycle
    # ------------------------------------------------------------------

    def run(self):
        self._running = True
        self._emit_log("INFO", "Trade manager started.")
        self._connect()

        # Uygulama başlarken MT5'ten tüm açık pozisyonları yükle
        if self.mt5.is_connected:
            try:
                existing = self.mt5.get_open_positions() or []
                self._open_positions = {
                    p["ticket"]: p for p in existing if p and "ticket" in p
                }
                if self._open_positions:
                    self._emit_log(
                        "INFO",
                        f"Başlangıç: {len(self._open_positions)} açık pozisyon yüklendi "
                        f"— ticketlar: {list(self._open_positions.keys())}"
                    )
            except Exception as exc:
                self._emit_log("WARNING", f"Başlangıç pozisyon yükleme hatası: {exc}")

        # Sync today's MT5 history on startup
        if self.mt5.is_connected:
            try:
                self._sync_mt5_history()
            except Exception as exc:
                self._emit_log("WARNING", f"Startup history sync failed: {exc}")

        while self._running:
            try:
                # Config updated from web — reload immediately
                if BotState.get().check_and_clear_config_updated():
                    try:
                        new_cfg = BotState.get().get_config()
                        if new_cfg:
                            self.reload_config(new_cfg)
                    except Exception as _exc:
                        self._emit_log("ERROR", f"Config auto-reload hatası: {_exc}")

                # Emergency close requested from UI thread
                if self._emergency_event.is_set():
                    self._emergency_event.clear()
                    try:
                        closed = self.mt5.close_all_positions()
                        self._emit_log("WARNING", f"Emergency close: {closed} positions closed.")
                    except Exception as exc:
                        self._emit_log("ERROR", f"Emergency close failed: {exc}")

                if not self.mt5.is_connected:
                    self._emit_log("WARNING", "MT5 disconnected, reconnecting…")
                    self.connected.emit(False)
                    time.sleep(5)
                    self._connect()
                    continue
                self._tick()
            except OSError as exc:
                # Handle Windows WinError 121 (network/pipe issues) silently
                if hasattr(exc, 'winerror') and exc.winerror == 121:
                    log.debug(f"WebSocket WinError 121 (semaphore timeout) – ignored: {exc}")
                else:
                    self._emit_log("ERROR", f"OS error in loop: {exc}")
                time.sleep(2)
            except Exception as exc:
                self._emit_log("ERROR", f"Loop error: {exc}")
                self.error_occurred.emit(str(exc))
                time.sleep(2)

            time.sleep(self.POLL_SECONDS)

        self.mt5.disconnect()
        self._emit_log("INFO", "Trade manager stopped.")

    def stop(self):
        with QMutexLocker(self._mutex):
            self._running = False

    def reload_config(self, new_config: dict):
        """Hot-reload configuration into all components (no restart required)."""
        try:
            self.config = new_config
            trading  = new_config.get("trading", {})
            risk_cfg = new_config.get("risk", {})
            sys_cfg  = new_config.get("system", {})
            strat_cfg = new_config.get("strategy", {})

            self._symbol = trading.get("symbol", self._symbol)
            self._magic  = int(trading.get("magic_number", self._magic))

            self._pyramiding_enabled = bool(risk_cfg.get("pyramiding_enabled", True))
            self._pyramid_max_adds   = int(risk_cfg.get("pyramiding_max_additions", 2))
            self._pyramid_score_min  = float(risk_cfg.get("pyramiding_min_score", 70.0))

            self._time_exit_enabled = bool(risk_cfg.get("time_exit_enabled", True))
            self._time_exit_minutes = int(risk_cfg.get("time_exit_minutes", 5))
            self._time_exit_tp_pct  = float(risk_cfg.get("time_exit_tp_percent", 30.0))

            # Sistem parametrelerini de güncelle
            self.POLL_SECONDS              = int(sys_cfg.get("poll_seconds", self.POLL_SECONDS))
            self.STRATEGY_SECONDS          = int(strat_cfg.get("strategy_interval_seconds", self.STRATEGY_SECONDS))
            self._trade_cooldown_seconds   = float(strat_cfg.get("cooldown_seconds", self._trade_cooldown_seconds))
            self._history_sync_interval    = float(sys_cfg.get("history_sync_interval_seconds", self._history_sync_interval))

            self.strategy.reload_config(new_config)
            self.risk.reload_config(new_config)

            max_positions = int(
                risk_cfg.get("max_positions", trading.get("max_open_positions", 3))
            )
            risk_pct = float(trading.get("risk_percent", 1.0))
            self._emit_log(
                "INFO",
                f"Config yeniden yüklendi: max_positions={max_positions} risk_pct={risk_pct}"
            )
        except Exception as exc:
            self._emit_log("ERROR", f"reload_config hatası: {exc}")

    def emergency_close_all(self):
        """Request emergency close from any thread; MT5 calls happen in the run loop."""
        self._emergency_event.set()
        self._emit_log("WARNING", "Emergency close requested — will execute on next loop.")

    # ------------------------------------------------------------------
    # Main trading tick
    # ------------------------------------------------------------------

    def _tick(self):
        # 1. Account snapshot
        try:
            account = self.mt5.get_account_info()
        except Exception as exc:
            self._emit_log("ERROR", f"[Tick] MT5 hesap bilgisi alınamadı: {exc}")
            account = None

        if not account:
            # Emit minimal status so UI isn't frozen when account fetch temporarily fails
            try:
                self.status_update.emit({
                    "balance": 0.0, "equity": 0.0, "margin": 0.0, "free_margin": 0.0,
                    "current_price": 0.0, "bid": 0.0, "ask": 0.0, "spread": 0.0,
                    "open_positions": [], "daily_pnl": 0.0,
                })
            except Exception as exc:
                log.debug(f"[Tick] status_update (empty) emit error: {exc}")
            return

        balance = float(account.get("balance", 0.0) or 0.0)
        equity  = float(account.get("equity", 0.0) or 0.0)

        # 2. Risk guards
        self.risk.update_peak(equity)
        try:
            halt, reason = self.risk.check_daily_loss(balance)
            if halt:
                self._emit_log("WARNING", reason)
                self.error_occurred.emit(reason)
                return
        except Exception as exc:
            self._emit_log("ERROR", f"[Tick] Risk kontrolü hatası: {exc}")

        # 3. Open positions — MT5'ten taze veri çek (config'den okunan sembolle)
        try:
            if _MT5_LIB_AVAILABLE and _mt5_lib is not None:
                _raw = _mt5_lib.positions_get(symbol=self._symbol)
                if _raw is None:
                    _raw = []
                positions = [p._asdict() for p in _raw]
            else:
                positions = self.mt5.get_open_positions() or []
        except Exception as exc:
            self._emit_log("ERROR", f"[Tick] Açık pozisyonlar alınamadı: {exc}")
            positions = []

        # 3a. Pozisyon senkronizasyonu: _open_positions'ı MT5 gerçek listesiyle güncelle,
        #     kapanan ticketları tespit edip DB'yi güncelle — her tick'in başında yapılır.
        try:
            self._detect_closed_positions(positions)
        except Exception as exc:
            self._emit_log("ERROR", f"[Tick] Pozisyon senkronizasyonu hatası: {exc}")

        try:
            tick = self.mt5.get_tick()
        except Exception as exc:
            self._emit_log("WARNING", f"[Tick] Tick verisi alınamadı: {exc}")
            tick = None

        tick_dict     = tick if isinstance(tick, dict) else (tick._asdict() if tick else {})
        bid           = float(tick_dict.get("bid", 0.0) or 0.0)
        ask           = float(tick_dict.get("ask", 0.0) or 0.0)
        current_price = bid if bid > 0 else 0.0

        # 4. Manage existing positions (trailing, BE, partial close)
        if tick and current_price > 0:
            try:
                self._manage_positions(positions, current_price)
            except Exception as exc:
                self._emit_log("ERROR", f"[Tick] Pozisyon yönetimi hatası: {exc}")

        # Get symbol info + spread for status
        try:
            sym_info = self.mt5.get_symbol_info()
            spread_pts = float(sym_info.get("spread", 0) or 0) if sym_info else 0.0
        except Exception as exc:
            log.debug(f"[Tick] get_symbol_info error: {exc}")
            sym_info = None
            spread_pts = 0.0

        # Cache sym_info for use in _manage_positions
        if sym_info:
            self._sym_info = sym_info

        # 4.5 Periodic MT5 history sync (every 5 minutes)
        now_ts = time.time()
        if now_ts - self._last_history_sync >= self._history_sync_interval:
            try:
                self._sync_mt5_history()
            except Exception as exc:
                log.debug(f"[Tick] history sync error: {exc}")

        # 5. Emit UI status — every tick (5 s)
        try:
            self.status_update.emit({
                "balance":        round(balance, 2),
                "equity":         round(equity, 2),
                "margin":         round(float(account.get("margin", 0.0) or 0.0), 2),
                "free_margin":    round(float(account.get("margin_free", 0.0) or 0.0), 2),
                "current_price":  round(current_price, 2),
                "bid":            round(bid, 2),
                "ask":            round(ask, 2),
                "spread":         round(spread_pts, 1),
                "open_positions": positions,
                "daily_pnl":      self._calc_daily_pnl(positions, balance),
            })
        except Exception as exc:
            log.debug(f"[Tick] status_update emit error: {exc}")

        # 6. Fetch M5 data (always for strategy) + chart TF data
        try:
            df_m5 = self.mt5.get_ohlcv("M5", count=300)
        except Exception as exc:
            self._emit_log("ERROR", f"[Tick] M5 veri çekme hatası: {exc}")
            df_m5 = None

        if df_m5 is None or len(df_m5) == 0:
            self._emit_log("WARNING", "[Tick] M5 verisi yok — bu tick analizi atlanıyor")
            return

        # Update chart data every tick using the requested chart timeframe
        try:
            chart_tf = BotState.get().get_chart_timeframe()
            if chart_tf == "M5":
                df_chart = df_m5
            else:
                df_chart = self.mt5.get_ohlcv(chart_tf, count=300)
                if df_chart is None or len(df_chart) == 0:
                    df_chart = df_m5
                    chart_tf = "M5"
            chart = self._compute_chart_data(df_chart)
            if chart:
                chart["timeframe"] = chart_tf
                chart["positions"] = [
                    {"price_open": p.get("price_open", 0),
                     "sl": p.get("sl", 0),
                     "tp": p.get("tp", 0),
                     "type": p.get("type", 0)}
                    for p in positions if p
                ]
                BotState.get().update_chart_data(chart)
        except Exception as exc:
            log.debug(f"[Tick] chart update error: {exc}")

        # 7. Her STRATEGY_SECONDS saniyede bir tam analiz çağır
        now_ts2 = time.time()
        _should_analyze = (now_ts2 - self._last_strategy_time) >= self.STRATEGY_SECONDS
        if not _should_analyze:
            return
        self._last_strategy_time = now_ts2

        try:
            df_h1  = self.mt5.get_ohlcv("H1",  count=250)
        except Exception as exc:
            self._emit_log("WARNING", f"[Tick] H1 veri çekme hatası: {exc}")
            df_h1 = None
        try:
            df_m15 = self.mt5.get_ohlcv("M15", count=300)
        except Exception as exc:
            self._emit_log("WARNING", f"[Tick] M15 veri çekme hatası: {exc}")
            df_m15 = None
        try:
            df_m1  = self.mt5.get_ohlcv("M1",  count=200)
        except Exception as exc:
            self._emit_log("WARNING", f"[Tick] M1 veri çekme hatası: {exc}")
            df_m1 = None
        try:
            df_d1  = self.mt5.get_ohlcv("D1",  count=10)
        except Exception as exc:
            self._emit_log("WARNING", f"[Tick] D1 veri çekme hatası: {exc}")
            df_d1 = None
        try:
            df_h4  = self.mt5.get_ohlcv("H4",  count=10)
        except Exception as exc:
            self._emit_log("WARNING", f"[Tick] H4 veri çekme hatası: {exc}")
            df_h4 = None

        # 8. analyze() — her 3 saniyede tam strateji analizi
        _strategy_start = time.time()
        try:
            signal: SignalResult = self.strategy.analyze(
                df_m5=df_m5, df_h1=df_h1, df_m1=df_m1,
                df_m15=df_m15, df_d1=df_d1, df_h4=df_h4,
                spread=spread_pts,
            )
        except Exception as exc:
            tb = traceback.format_exc()
            self._emit_log("ERROR", f"[Tick] analyze hatası: {exc}\n{tb}")
            self.error_occurred.emit(str(exc))
            return
        _signal_gen_time = time.time()
        log.info(f"[Strategy] analyze süresi: {(_signal_gen_time - _strategy_start) * 1000:.1f}ms | "
                 f"sinyal={signal.direction or 'YOK'} score={signal.total_score:.1f}")

        # Always emit signal for UI (even if no trade)
        sig_dict = {
            "direction":        signal.direction,
            "strength":         signal.strength,
            "total_score":      signal.total_score,
            "timeframe_scores": signal.timeframe_scores,
            "active_signals":   signal.active_signals,
            "entry_price":      signal.entry_price,
            "sl_price":         signal.sl_price,
            "tp_price":         signal.tp_price,
            "tp1_price":        signal.tp1_price,
            "tp2_price":        signal.tp2_price,
            "atr":              signal.atr,
            "session_boost":    signal.session_boost,
            "scalping_signal":  signal.scalping_signal,
            "details":          signal.details,
            "timestamp":        datetime.now().isoformat(),
        }
        try:
            self.signal_detected.emit(sig_dict)
        except Exception as exc:
            log.debug(f"[Tick] signal_detected emit error: {exc}")

        # Log signal to DB
        try:
            self.db.log_signal({
                "timestamp":      sig_dict["timestamp"],
                "symbol":         self._symbol,
                "direction":      signal.direction or "",
                "strength":       signal.total_score,
                "active_signals": ",".join(signal.active_signals),
                "entry_price":    signal.entry_price,
                "sl_price":       signal.sl_price,
                "tp_price":       signal.tp_price,
                "atr":            signal.atr,
                "traded":         0,
            })
        except Exception as exc:
            log.debug(f"[Tick] DB log_signal error: {exc}")

        if not signal.direction:
            return

        # 10a. Regular entry — use order mutex to prevent double opens
        # mt5.positions_total() ile gerçek MT5 pozisyon sayısını kontrol et
        if _MT5_LIB_AVAILABLE and _mt5_lib is not None:
            try:
                _real_pos_count = _mt5_lib.positions_total()
            except Exception:
                _real_pos_count = self.mt5.positions_total()
        else:
            _real_pos_count = self.mt5.positions_total()
        _trading_cfg = self.config.get("trading", {})
        _risk_cfg = self.config.get("risk", {})
        _max_positions = int(
            _risk_cfg.get("max_positions", _trading_cfg.get("max_open_positions", 3))
        )

        # Max positions hard check (config'den okunan limitin aşılıp aşılmadığını kontrol et)
        if _real_pos_count >= _max_positions:
            self._emit_log(
                "INFO",
                f"[Trade] Max pozisyon limitine ulaşıldı ({_real_pos_count}/{_max_positions})"
                f" — {signal.direction} açılmıyor"
            )
            return

        # Cooldown: aynı yönde son 30 saniye içinde işlem açıldıysa bekle
        _now_ts = time.time()
        _last_dir_time = self._last_trade_time.get(signal.direction, 0.0)
        _elapsed = _now_ts - _last_dir_time
        if _elapsed < self._trade_cooldown_seconds:
            log.debug(
                f"[Trade] Cooldown aktif: {signal.direction} yönünde "
                f"{_elapsed:.1f}s geçti ({self._trade_cooldown_seconds:.0f}s bekleniyor)"
            )
            return

        ok, msg = self.risk.can_open_new_position(_real_pos_count)
        if ok:
            with QMutexLocker(self._order_mutex):
                # Signal freshness check: reject signals older than 3 seconds
                signal_age = time.time() - _signal_gen_time
                log.info(f"[Trade] Sinyal yaşı (işlem açmadan önce): {signal_age:.3f}s")
                if signal_age > 3.0:
                    log.warning(
                        f"[Trade] Sinyal reddedildi: {signal_age:.1f}s > 3s limit — "
                        f"yeni sinyal bekleniyor"
                    )
                    return

                # Re-check inside lock to prevent race condition (mt5.positions_total ile)
                ok2, msg2 = self.risk.can_open_new_position(self.mt5.positions_total())
                if ok2:
                    log.info(f"[Trade] Placing {signal.direction} trade: "
                             f"score={signal.total_score:.1f} "
                             f"sl={signal.sl_price:.2f} tp1={signal.tp1_price:.2f} "
                             f"spread={spread_pts:.1f} signal_age={signal_age:.3f}s")
                    self._last_trade_time[signal.direction] = time.time()
                    self._place_trade(signal, balance, sym_info)
                else:
                    log.info(f"[Trade] BLOCKED (post-lock): {msg2}")
        # 10b. Pyramiding — add to existing profitable positions (skip sub-positions)
        elif self._pyramiding_enabled and not self.risk.trading_halted:
            for pos in positions:
                if not pos:
                    continue
                ticket  = pos.get("ticket")
                if ticket is None:
                    continue
                # Alt-pozisyonları (piramitleme ile açılanlar) döngüden hariç tut
                if ticket in self._pyramided_tickets:
                    continue
                meta    = self._open_trades.get(ticket, {})
                if meta.get("direction") != signal.direction:
                    continue
                adds_so_far = self._pyramid_counts.get(ticket, 0)
                if adds_so_far >= self._pyramid_max_adds:
                    continue
                profit = float(pos.get("profit", 0.0) or 0.0)
                if profit <= 0:
                    continue
                if signal.total_score < self._pyramid_score_min:
                    continue
                with QMutexLocker(self._order_mutex):
                    self._pyramid_add(signal, balance, sym_info, ticket)
        else:
            if _real_pos_count >= _max_positions:
                self._emit_log(
                    "INFO",
                    f"Max pozisyon limitine ulaşıldı: {_real_pos_count} pozisyon açık"
                )
            else:
                log.info(f"[Trade] BLOCKED: {msg}")

    # ------------------------------------------------------------------
    # Trade execution helpers
    # ------------------------------------------------------------------

    def _place_trade(self, signal: SignalResult,
                     balance: float, sym_info: Optional[dict]):
        if sym_info is None:
            sym_info = {}
        contract_size = float(sym_info.get("trade_contract_size", 100.0) or 100.0)

        # Dynamic pip_value: tick_value / tick_size * point
        tick_value = float(sym_info.get("trade_tick_value", 1.0) or 1.0)
        tick_size  = float(sym_info.get("trade_tick_size",  0.01) or 0.01)
        point      = float(sym_info.get("point",            0.01) or 0.01)
        pip_value  = (tick_value / tick_size * point) if tick_size > 0 else 1.0
        volume_min = float(sym_info.get("volume_min", 0.01) or 0.01)
        log.info(
            f"[Trade] Sembol bilgisi: tick_value={tick_value:.4f} tick_size={tick_size:.5f} "
            f"point={point:.5f} → pip_value={pip_value:.4f} volume_min={volume_min:.2f}"
        )

        # Dynamic ATR-based lot from strategy takes precedence when enabled.
        _risk_cfg = self.config.get("risk", {}) or {}
        dyn_enabled = bool(_risk_cfg.get("dynamic_lot_enabled", True))
        dyn_min = float(_risk_cfg.get("dynamic_lot_min", 0.02))
        dyn_max = float(_risk_cfg.get("dynamic_lot_max", 0.07))

        if dyn_enabled and signal.dynamic_lot and signal.dynamic_lot > 0:
            # Clamp to the configured band in case strategy used a wider one.
            lots = max(dyn_min, min(dyn_max, float(signal.dynamic_lot)))
            lots = round(lots / 0.01) * 0.01
            lots = round(lots, 2)
            log.info(
                f"[Trade] Dinamik ATR lot: {lots:.2f} "
                f"(atr={signal.atr:.3f} range=[{dyn_min:.2f}, {dyn_max:.2f}])"
            )
        else:
            lots = self.risk.calculate_lot_size(
                balance=balance,
                sl_distance_price=signal.sl_distance,
                contract_size=contract_size,
                pip_value=pip_value,
            )
            lots = max(0.01, lots)  # enforce minimum lot
        # Use TP1 as the MT5 order TP (partial TP management handled in risk manager)
        use_tp = signal.tp1_price if signal.tp1_price > 0 else signal.tp_price

        try:
            ok, result_msg, ticket = self.mt5.send_order(
                order_type=signal.direction,
                lots=lots,
                sl=signal.sl_price,
                tp=use_tp,
                comment="GoldBot",
                magic=self._magic,
            )
        except Exception as exc:
            self._emit_log("ERROR", f"Order exception: {exc}")
            return

        if ok and ticket:
            _open_dt = datetime.now()
            self._open_trades[ticket] = {
                "active_signals":  signal.active_signals,
                "signal_strength": signal.total_score,
                "open_time":       _open_dt.isoformat(),
                "direction":       signal.direction,
                "tp1_price":       signal.tp1_price,
                "tp2_price":       signal.tp2_price,
                "tp3_price":       signal.tp_price,
                "partial_tp_stage": 0,
                "original_mt5_tp": use_tp,
                "open_price":      signal.entry_price,
                "lots":            lots,
                "sl":              signal.sl_price,
                "tp":              use_tp,
            }
            self._open_times[ticket] = _open_dt
            self._pyramid_counts[ticket] = 0
            self.risk.register_position(ticket, lots)

            # _open_positions'ı hemen güncelle; kapanma tespiti bir sonraki tick'e kalmasın
            try:
                if _MT5_LIB_AVAILABLE and _mt5_lib is not None:
                    _new_raw = _mt5_lib.positions_get(ticket=ticket)
                    if _new_raw:
                        self._open_positions[ticket] = _new_raw[0]._asdict()
                    else:
                        self._open_positions[ticket] = {
                            "ticket": ticket, "volume": lots,
                            "price_open": signal.entry_price,
                            "sl": signal.sl_price, "tp": use_tp,
                            "type": 0 if signal.direction == "BUY" else 1,
                        }
                else:
                    self._open_positions[ticket] = {
                        "ticket": ticket, "volume": lots,
                        "price_open": signal.entry_price,
                        "sl": signal.sl_price, "tp": use_tp,
                        "type": 0 if signal.direction == "BUY" else 1,
                    }
            except Exception as exc:
                log.debug(f"_open_positions immediate update error ticket={ticket}: {exc}")

            # DB'ye açılış kaydı ekle
            try:
                self.db.upsert_trade_open({
                    "ticket":          ticket,
                    "symbol":          self._symbol,
                    "direction":       signal.direction,
                    "open_time":       _open_dt.isoformat(),
                    "open_price":      signal.entry_price,
                    "lots":            lots,
                    "sl":              signal.sl_price,
                    "tp":              use_tp,
                    "active_signals":  ",".join(signal.active_signals),
                    "signal_strength": signal.total_score,
                    "comment":         "GoldBot",
                    "source":          "bot",
                })
            except Exception as exc:
                log.debug(f"DB upsert_trade_open error: {exc}")

            try:
                self.trade_opened.emit({
                    "ticket":    ticket,
                    "direction": signal.direction,
                    "lots":      lots,
                    "sl":        signal.sl_price,
                    "tp":        use_tp,
                    "price":     signal.entry_price,
                    "signals":   signal.active_signals,
                    "strength":  signal.total_score,
                })
            except Exception as exc:
                log.debug(f"trade_opened emit error: {exc}")
            self._emit_log(
                "INFO",
                f"TRADE OPENED: {signal.direction} ticket={ticket} "
                f"lots={lots} sl={signal.sl_price:.2f} tp={use_tp:.2f} "
                f"score={signal.total_score:.1f}"
            )
        else:
            self._emit_log("ERROR", f"Order failed: {result_msg}")

    def _pyramid_add(self, signal: SignalResult,
                     balance: float, sym_info: Optional[dict],
                     parent_ticket: int):
        """Add a smaller lot to an already-profitable position direction."""
        if sym_info is None:
            sym_info = {}
        contract_size = float(sym_info.get("trade_contract_size", 100.0) or 100.0)

        # Dynamic pip_value
        tick_value = float(sym_info.get("trade_tick_value", 1.0) or 1.0)
        tick_size  = float(sym_info.get("trade_tick_size",  0.01) or 0.01)
        point      = float(sym_info.get("point",            0.01) or 0.01)
        pip_value  = (tick_value / tick_size * point) if tick_size > 0 else 1.0

        # Use half the normal lot size for pyramiding
        base_lots = self.risk.calculate_lot_size(
            balance=balance,
            sl_distance_price=signal.sl_distance,
            contract_size=contract_size,
            pip_value=pip_value,
        )
        lots = max(0.01, round(base_lots * 0.5, 2))

        try:
            ok, result_msg, ticket = self.mt5.send_order(
                order_type=signal.direction,
                lots=lots,
                sl=signal.sl_price,
                tp=signal.tp1_price if signal.tp1_price > 0 else signal.tp_price,
                comment=f"GoldBot_Pyr_{parent_ticket}",
                magic=self._magic,
            )
        except Exception as exc:
            self._emit_log("WARNING", f"Pyramid order exception: {exc}")
            return

        if ok and ticket:
            _open_dt = datetime.now()
            pyramid_tp = signal.tp1_price if signal.tp1_price > 0 else signal.tp_price
            self._pyramid_counts[parent_ticket] = (
                self._pyramid_counts.get(parent_ticket, 0) + 1
            )
            self._pyramided_tickets.add(ticket)
            self._open_trades[ticket] = {
                "active_signals":  signal.active_signals,
                "signal_strength": signal.total_score,
                "open_time":       _open_dt.isoformat(),
                "direction":       signal.direction,
                "tp1_price":       signal.tp1_price,
                "tp2_price":       signal.tp2_price,
                "tp3_price":       signal.tp_price,
                "partial_tp_stage": 0,
                "pyramid_parent":  parent_ticket,
                "original_mt5_tp": pyramid_tp,
                "open_price":      signal.entry_price,
                "lots":            lots,
                "sl":              signal.sl_price,
                "tp":              pyramid_tp,
            }
            self._open_times[ticket] = _open_dt
            self._pyramid_counts[ticket] = 0

            # DB'ye açılış kaydı ekle (pyramid)
            try:
                self.db.upsert_trade_open({
                    "ticket":          ticket,
                    "symbol":          self._symbol,
                    "direction":       signal.direction,
                    "open_time":       _open_dt.isoformat(),
                    "open_price":      signal.entry_price,
                    "lots":            lots,
                    "sl":              signal.sl_price,
                    "tp":              pyramid_tp,
                    "active_signals":  ",".join(signal.active_signals),
                    "signal_strength": signal.total_score,
                    "comment":         f"GoldBot_Pyr_{parent_ticket}",
                    "source":          "bot",
                })
            except Exception as exc:
                log.debug(f"DB upsert_trade_open (pyramid) error: {exc}")

            self._emit_log(
                "INFO",
                f"PYRAMID ADD: {signal.direction} ticket={ticket} "
                f"lots={lots} parent={parent_ticket} score={signal.total_score:.1f}"
            )
        else:
            self._emit_log("WARNING", f"Pyramid order failed: {result_msg}")

    # ------------------------------------------------------------------
    # Position management (trailing, BE, partial TP)
    # ------------------------------------------------------------------

    def _manage_positions(self, positions: list, current_price: float):
        """Apply trailing stop, breakeven, and partial-TP for each position."""
        atr = float(self.config.get("_last_atr", 0.0) or 0.0)
        # Get volume_min from cached symbol info
        volume_min = float(self._sym_info.get("volume_min", 0.01) or 0.01)

        # Potansiyel Tepe / Dip: mevcut pozisyonlarda breakeven'ı sıkıştır
        try:
            _bs = BotState.get()
            _peak_top    = _bs.potential_top
            _peak_bottom = _bs.potential_bottom
        except Exception:
            _peak_top = False
            _peak_bottom = False

        for pos in positions:
            if not pos:
                continue
            ticket = pos.get("ticket")
            if ticket is None:
                continue
            meta   = self._open_trades.get(ticket, {})

            # --- Potansiyel Tepe / Dip: tek seferlik breakeven sıkıştırma ---
            if ticket not in self._peak_be_tickets:
                try:
                    _pos_type = int(pos.get("type", -1))   # 0=BUY, 1=SELL
                    _entry    = float(pos.get("price_open", 0) or 0)
                    _cur_sl   = float(pos.get("sl", 0) or 0)
                    _cur_tp   = float(pos.get("tp", 0) or 0)

                    _do_tighten = False
                    if _peak_top and _pos_type == 0 and _entry > 0:
                        # BUY pozisyonunda potansiyel tepe: SL'yi entry'e çek
                        if _cur_sl < _entry:
                            _do_tighten = True
                            _new_sl = _entry
                            _dir_label = "BUY/TEPE"
                    elif _peak_bottom and _pos_type == 1 and _entry > 0:
                        # SELL pozisyonunda potansiyel dip: SL'yi entry'e çek
                        if _cur_sl == 0 or _cur_sl > _entry:
                            _do_tighten = True
                            _new_sl = _entry
                            _dir_label = "SELL/DİP"

                    if _do_tighten:
                        ok, _ = self.mt5.modify_position(ticket, sl=_new_sl, tp=_cur_tp)
                        if ok:
                            self._peak_be_tickets.add(ticket)
                            self._emit_log(
                                "WARNING",
                                f"[PeakDetect] {_dir_label} — Breakeven sıkıştırıldı: "
                                f"ticket={ticket} entry={_entry:.5f} yeni_sl={_new_sl:.5f}"
                            )
                except Exception as _be_exc:
                    log.debug(f"Peak breakeven error ticket={ticket}: {_be_exc}")

            # Trailing stop
            try:
                new_sl = self.risk.calculate_trailing_stop(pos, current_price, atr)
                if new_sl is not None:
                    ok, _ = self.mt5.modify_position(ticket, sl=new_sl,
                                                      tp=float(pos.get("tp", 0) or 0))
                    if ok:
                        self._emit_log("INFO",
                                       f"Trailing SL: ticket={ticket} sl={new_sl:.2f}")
            except Exception as exc:
                log.debug(f"Trailing stop error ticket={ticket}: {exc}")

            # Breakeven (TP %80 tetik, SL -> TP'nin %30'u)
            try:
                be_sl = self._calculate_breakeven_sl(pos, current_price)
                if be_sl is not None:
                    ok, _ = self.mt5.modify_position(
                        ticket,
                        sl=be_sl,
                        tp=float(pos.get("tp", 0) or 0)
                    )
                    if ok:
                        # RiskManager iç state'i ile uyumlu olsun diye ticket'ı işaretle
                        try:
                            self.risk._breakevenned_tickets.add(ticket)
                        except Exception:
                            pass
                        self._emit_log(
                            "INFO",
                            f"Breakeven güncellendi: ticket={ticket} yeni_sl={be_sl:.5f} TP30=%"
                        )
            except Exception as exc:
                log.debug(f"Breakeven error ticket={ticket}: {exc}")

            # Partial TP (33 / 33 / 34 stages) — tracked per ticket to prevent double-apply
            try:
                stage = meta.get("partial_tp_stage", 0)
                tp1   = float(meta.get("tp1_price", 0.0) or 0.0)
                tp2   = float(meta.get("tp2_price", 0.0) or 0.0)

                if stage == 0 and tp1 > 0:
                    close_vol = self.risk.check_partial_tp(
                        pos, current_price, tp1, stage=0, volume_min=volume_min)
                    if close_vol is not None:
                        ok, _ = self.mt5.close_position(ticket, lots=close_vol,
                                                         comment="GoldBot TP1")
                        if ok:
                            # Tracking yalnızca başarılı close sonrası güncellenir
                            self.risk.confirm_partial_tp(ticket, stage=0)
                            meta["partial_tp_stage"] = 1
                            self._emit_log("INFO",
                                           f"TP1 33%: ticket={ticket} vol={close_vol}")
                        else:
                            self._emit_log("WARNING",
                                           f"TP1 close başarısız: ticket={ticket} — sonraki tickte tekrar denenecek")
                elif stage == 1 and tp2 > 0:
                    close_vol = self.risk.check_partial_tp(
                        pos, current_price, tp2, stage=1, volume_min=volume_min)
                    if close_vol is not None:
                        ok, _ = self.mt5.close_position(ticket, lots=close_vol,
                                                         comment="GoldBot TP2")
                        if ok:
                            # Tracking yalnızca başarılı close sonrası güncellenir
                            self.risk.confirm_partial_tp(ticket, stage=1)
                            meta["partial_tp_stage"] = 2
                            self._emit_log("INFO",
                                           f"TP2 33%: ticket={ticket} vol={close_vol}")
                        else:
                            self._emit_log("WARNING",
                                           f"TP2 close başarısız: ticket={ticket} — sonraki tickte tekrar denenecek")
                # Stage 2: trailing (34 %) handled by trailing_stop above
            except Exception as exc:
                log.debug(f"Partial TP error ticket={ticket}: {exc}")

            # Time exit: after `time_exit_minutes`, close the position as soon
            # as price has travelled at least `time_exit_tp_percent` of the TP
            # distance in our favour. Spec: "5 dakikayı geçen işlemler mevcut
            # TP'nin %30'unu geçtiği an kapatılacak".
            if self._time_exit_enabled and ticket not in self._time_exit_applied:
                try:
                    open_time = self._open_times.get(ticket)
                    if open_time is not None:
                        elapsed_minutes = (datetime.now() - open_time).total_seconds() / 60.0
                        if elapsed_minutes >= self._time_exit_minutes:
                            entry_price = float(pos.get("price_open", 0.0) or 0.0)
                            tp_price    = float(pos.get("tp", 0.0) or 0.0)
                            if tp_price <= 0:
                                tp_price = float(meta.get("original_mt5_tp", 0.0) or 0.0)
                            pos_type = int(pos.get("type", -1) or -1)  # 0=BUY, 1=SELL

                            if entry_price > 0 and tp_price > 0 and pos_type in (0, 1):
                                tp_dist      = abs(tp_price - entry_price)
                                trigger_dist = tp_dist * (self._time_exit_tp_pct / 100.0)
                                traveled = (
                                    (current_price - entry_price)
                                    if pos_type == 0
                                    else (entry_price - current_price)
                                )
                                if tp_dist > 0 and traveled >= trigger_dist:
                                    ok_te, _ = self.mt5.close_position(
                                        ticket,
                                        comment=f"GoldBot TIME_{int(self._time_exit_tp_pct)}PCT",
                                    )
                                    if ok_te:
                                        self._time_exit_applied.add(ticket)
                                        self._emit_log(
                                            "WARNING",
                                            f"TIME EXIT: ticket={ticket} "
                                            f"{elapsed_minutes:.1f}dk > {self._time_exit_minutes}dk "
                                            f"ve TP'nin %{self._time_exit_tp_pct:.0f}'i geçildi "
                                            f"(traveled={traveled:.2f} >= {trigger_dist:.2f}) "
                                            f"→ pozisyon kapatıldı"
                                        )
                                    else:
                                        log.debug(
                                            f"Time exit close failed ticket={ticket} "
                                            f"— sonraki tickte tekrar denenecek"
                                        )
                except Exception as exc:
                    log.debug(f"Time exit error ticket={ticket}: {exc}")

    def _calculate_breakeven_sl(self, position: Dict[str, Any], current_price: float) -> Optional[float]:
        """
        Breakeven güncellemesi:
          - Tetik: fiyat TP mesafesinin config.risk.breakeven_trigger_percent'ine ulaşmalı
          - Yeni SL: TP mesafesinin %30'u (kâr kilidi)
              BUY  -> entry + (tp - entry) * 0.30
              SELL -> entry - (entry - tp) * 0.30
          - Yeni SL, mevcut SL'den daha kârlı tarafta olmalı.
        """
        if not bool(getattr(self.risk, "breakeven_enabled", True)):
            return None

        ticket = position.get("ticket")
        if ticket is None:
            return None
        if ticket in getattr(self.risk, "_breakevenned_tickets", set()):
            return None

        entry = float(position.get("price_open", 0.0) or 0.0)
        tp = float(position.get("tp", 0.0) or 0.0)
        current_sl = float(position.get("sl", 0.0) or 0.0)
        pos_type = int(position.get("type", -1) or -1)  # 0=BUY, 1=SELL

        if entry <= 0 or tp <= 0 or current_sl <= 0 or pos_type not in (0, 1):
            return None

        tp_dist = abs(tp - entry)
        if tp_dist <= 0:
            return None

        # Tetik yüzdesi: config'den oku (risk.breakeven_trigger_percent, varsayılan %50)
        be_trigger_pct = float(getattr(self.risk, "breakeven_trigger_pct", 50.0)) / 100.0
        trigger_dist = tp_dist * be_trigger_pct

        if pos_type == 0:  # BUY
            if current_price < entry + trigger_dist:
                return None
            new_sl = entry + (tp - entry) * 0.30
            # Daha kârlı SL kontrolü: BUY'da SL yukarı taşınmalı
            if new_sl <= current_sl:
                return None
            return round(new_sl, 5)

        # SELL
        if current_price > entry - trigger_dist:
            return None
        new_sl = entry - (entry - tp) * 0.30
        # Daha kârlı SL kontrolü: SELL'de SL aşağı çekilmeli
        if new_sl >= current_sl:
            return None
        return round(new_sl, 5)

    def _detect_closed_positions(self, current_positions: list):
        """
        Her tick'te MT5'ten gerçek açık pozisyonları çeker.
        _open_positions dict'indeki ama MT5'te olmayan ticket = kapanmış demektir.
        """
        # MT5'ten taze veri çek (config'den okunan sembolle)
        try:
            if _MT5_LIB_AVAILABLE and _mt5_lib is not None:
                _raw = _mt5_lib.positions_get(symbol=self._symbol)
                if _raw is None:
                    _raw = []
                real_tickets = {p.ticket for p in _raw}
                current_positions = [p._asdict() for p in _raw]
            else:
                if not isinstance(current_positions, list):
                    return
                real_tickets = {p["ticket"] for p in current_positions if p and "ticket" in p}
        except Exception as exc:
            log.debug(f"[DetectClosed] MT5 pozisyon çekme hatası: {exc}")
            if not isinstance(current_positions, list):
                return
            real_tickets = {p["ticket"] for p in current_positions if p and "ticket" in p}

        # Mevcut gerçek MT5 pozisyonlarını ticket → pos dict olarak oluştur
        current_dict: Dict[int, Dict[str, Any]] = {
            p["ticket"]: p for p in current_positions if p and "ticket" in p
        }

        # BotState'deki pozisyon listesini her tick MT5'ten gelen gerçek listeyle güncelle
        try:
            BotState.get().update_status({"open_positions": current_positions})
        except Exception as exc:
            log.debug(f"[DetectClosed] BotState güncelleme hatası: {exc}")

        # _open_positions'daki ama real_tickets'ta olmayan ticketlar = kapanmış
        closed_tickets = [t for t in list(self._open_positions.keys())
                          if t not in real_tickets]

        DEAL_ENTRY_OUT = 1  # MT5 DEAL_ENTRY_OUT sabit değeri

        for ticket in closed_tickets:
            # Bot'un kendi meta bilgisini al (yoksa boş dict — startup'ta yüklenen pozisyon)
            meta     = self._open_trades.pop(ticket, {})
            prev_pos = self._open_positions.get(ticket, {})

            self._pyramid_counts.pop(ticket, None)
            self._pyramided_tickets.discard(ticket)
            self._open_times.pop(ticket, None)
            self._time_exit_applied.discard(ticket)
            try:
                self.risk.remove_ticket_tracking(ticket)
            except Exception as exc:
                log.debug(f"remove_ticket_tracking error ticket={ticket}: {exc}")

            # mt5.history_deals_get ile son 24 saatteki işlemleri çek, kapanma fiyatı ve karı bul
            try:
                if _MT5_LIB_AVAILABLE and _mt5_lib is not None:
                    from datetime import datetime as _dt_mod, timezone as _tz_mod
                    _now_ts = _dt_mod.now(tz=_tz_mod.utc).timestamp()
                    _from_ts = _now_ts - 86400  # son 24 saat — yavaş tick'lerde de kapanış yakalansın
                    _raw_deals = _mt5_lib.history_deals_get(
                        _from_ts, _now_ts, group=f"*{self._symbol}*"
                    )
                    deals = [d._asdict() for d in _raw_deals] if _raw_deals else []
                else:
                    deals = self.mt5.get_deal_history(days=1) or []
                out_deals = [
                    d for d in deals
                    if d and d.get("position_id") == ticket
                    and d.get("entry") == DEAL_ENTRY_OUT
                ]
            except Exception as exc:
                log.debug(f"get_deal_history error: {exc}")
                out_deals = []

            profit     = sum(float(d.get("profit", 0.0) or 0.0)    for d in out_deals)
            swap       = sum(float(d.get("swap", 0.0) or 0.0)       for d in out_deals)
            commission = sum(float(d.get("commission", 0.0) or 0.0) for d in out_deals)
            last_deal  = out_deals[-1] if out_deals else None
            close_price = float(last_deal.get("price", 0.0) or 0.0) if last_deal else 0.0
            close_time  = last_deal.get("time", datetime.now().timestamp()) if last_deal else 0

            close_time_iso = (datetime.fromtimestamp(close_time).isoformat()
                              if isinstance(close_time, (int, float)) and close_time > 0
                              else datetime.now().isoformat())
            net_profit = profit + swap + commission

            # Kapanma nedenini deal yorumundan belirle
            if out_deals:
                last_comment = str(last_deal.get("comment", "") or "")
                if "TP" in last_comment.upper():
                    close_reason = "TP"
                elif "SL" in last_comment.upper():
                    close_reason = "SL"
                elif "TIME" in last_comment.upper():
                    close_reason = "TIME_EXIT"
                else:
                    close_reason = "MANUAL"
            else:
                close_reason = "UNKNOWN"

            # Yön bilgisi: bot meta'sından al, yoksa MT5 type'ından çıkar (0=BUY, 1=SELL)
            direction = meta.get("direction", "")
            if not direction:
                _raw_type = prev_pos.get("type")
                if _raw_type == 0:
                    direction = "BUY"
                elif _raw_type == 1:
                    direction = "SELL"
                else:
                    direction = "UNKNOWN"

            # Açılış zamanı: bot meta'sından al, yoksa MT5 pozisyon time'ından çıkar
            open_time_val = meta.get("open_time", "")
            if not open_time_val:
                raw_t = prev_pos.get("time", 0)
                try:
                    open_time_val = datetime.fromtimestamp(raw_t).isoformat() if raw_t else ""
                except Exception:
                    open_time_val = ""

            trade_record = {
                "ticket":          ticket,
                "symbol":          self._symbol,
                "direction":       direction,
                "open_time":       open_time_val,
                "close_time":      close_time_iso,
                "open_price":      float(meta.get("open_price", 0.0) or 0.0)
                                   or float(prev_pos.get("price_open", 0.0) or 0.0),
                "close_price":     close_price,
                "lots":            float(meta.get("lots", 0.0) or 0.0)
                                   or float(prev_pos.get("volume", 0.0) or 0.0),
                "sl":              float(meta.get("sl", 0.0) or 0.0)
                                   or float(prev_pos.get("sl", 0.0) or 0.0),
                "tp":              float(meta.get("tp", 0.0) or 0.0)
                                   or float(prev_pos.get("tp", 0.0) or 0.0),
                "profit":          profit,
                "swap":            swap,
                "commission":      commission,
                "net_profit":      net_profit,
                "active_signals":  ",".join(meta.get("active_signals", []) or []),
                "signal_strength": meta.get("signal_strength", 0.0),
                "comment":         f"GoldBot|{close_reason}",
                "source":          "bot",
            }

            # Database'i güncelle: close_price, close_time, profit, close_reason
            try:
                updated = self.db.close_trade(ticket, {
                    "close_time":  close_time_iso,
                    "close_price": close_price,
                    "profit":      profit,
                    "swap":        swap,
                    "commission":  commission,
                    "net_profit":  net_profit,
                    "comment":     f"GoldBot|{close_reason}",
                })
                if not updated:
                    self.db.insert_trade(trade_record)
            except Exception as exc:
                self._emit_log("ERROR", f"DB close_trade hatası ticket={ticket}: {exc}")
                try:
                    self.db.insert_trade(trade_record)
                except Exception as exc2:
                    self._emit_log("ERROR", f"DB insert_trade fallback hatası ticket={ticket}: {exc2}")

            # BotState'i güncelle: kapanan pozisyonu listeden çıkar
            try:
                state = BotState.get()
                with state._lock:
                    state.open_positions = [
                        p for p in state.open_positions
                        if p.get("ticket") != ticket
                    ]
            except Exception as exc:
                log.debug(f"BotState pozisyon güncelleme hatası ticket={ticket}: {exc}")

            # UI'ı güncelle: trade_closed sinyali pozisyonu tablodan kaldırır
            try:
                self.trade_closed.emit(trade_record)
            except Exception as exc:
                log.debug(f"trade_closed emit hatası ticket={ticket}: {exc}")

            lvl = "INFO" if net_profit >= 0 else "WARNING"
            self._emit_log(
                lvl,
                f"KAPANDI ticket={ticket} kar/zarar={net_profit:.2f} "
                f"direction={direction} reason={close_reason}"
            )

        # _open_positions'ı bu tick'in gerçek MT5 pozisyonlarıyla güncelle
        self._open_positions = current_dict

        # Kapanan pozisyonların peak_be takibini temizle
        active_tickets = set(current_dict.keys())
        self._peak_be_tickets &= active_tickets

    # ------------------------------------------------------------------
    # MT5 History Sync
    # ------------------------------------------------------------------

    def _sync_mt5_history(self):
        """Fetch today's MT5 deals and sync them into the local database."""
        if not self.mt5.is_connected:
            return
        try:
            deals = self.mt5.get_today_deals()
            if deals:
                synced = self.db.sync_mt5_deals(deals, bot_magic=self._magic)
                self._emit_log("INFO", f"MT5 geçmiş senkronizasyonu: {synced} işlem güncellendi.")
            self._last_history_sync = time.time()
        except Exception as exc:
            self._emit_log("WARNING", f"MT5 geçmiş senkronizasyonu başarısız: {exc}")
            self._last_history_sync = time.time()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _compute_chart_data(self, df: "pd.DataFrame") -> dict:
        """Compute last-100-bar OHLCV + Trendbox indicators for the chart.

        Trendbox bileşenleri: EMA(34) trend temeli, ATR kanalı (üst/alt), RSI(14).
        """
        if df is None or len(df) < 50:
            return {}
        try:
            tb = self.config.get("strategy", {}).get("trendbox", {})
            ema_period = int(tb.get("ema_period", 34))
            atr_period = int(tb.get("atr_period", 14))
            atr_mult   = float(tb.get("atr_mult", 1.6))
            rsi_period = int(tb.get("rsi_period", 14))

            # ── Tüm df üzerinden hesapla, sonra son 100 barı al ──────────
            ema_f = _ema(df["close"], ema_period)
            atr_f = _atr(df, atr_period)
            rsi_f = _rsi(df["close"], rsi_period)

            n = min(100, len(df))
            df100  = df.iloc[-n:].copy()
            ema_s  = ema_f.iloc[-n:]
            atr_s  = atr_f.iloc[-n:]
            rsi_s  = rsi_f.iloc[-n:]

            # ATR kanalı
            upper_s = ema_s + atr_s * atr_mult
            lower_s = ema_s - atr_s * atr_mult

            def to_list(series):
                return [
                    round(float(v), 5) if not (isinstance(v, float) and np.isnan(v)) else None
                    for v in series.values
                ]

            candles = []
            for idx, row in df100.iterrows():
                ts = int(idx.timestamp())
                candles.append([
                    ts,
                    round(float(row["open"]),  5),
                    round(float(row["high"]),  5),
                    round(float(row["low"]),   5),
                    round(float(row["close"]), 5),
                    int(row.get("tick_volume", 0) or 0),
                ])

            return {
                "candles":       candles,
                "ema34":         to_list(ema_s),
                "atr_upper":     to_list(upper_s),
                "atr_lower":     to_list(lower_s),
                "rsi":           to_list(rsi_s),
                "atr":           to_list(atr_s),
            }
        except Exception as exc:
            log.debug(f"Chart data error: {exc}")
            return {}

    def _calc_daily_pnl(self, positions: list, balance: float) -> float:
        try:
            today_trades = self.db.get_daily_trades() or []
            closed_pnl   = sum(float(t.get("net_profit", 0.0) or 0.0) for t in today_trades if t)
            floating     = sum(float(p.get("profit", 0.0) or 0.0) for p in positions if p)
            return round(closed_pnl + floating, 2)
        except Exception as exc:
            log.debug(f"_calc_daily_pnl error: {exc}")
            return 0.0

    def _connect(self):
        try:
            ok, msg = self.mt5.connect()
        except Exception as exc:
            ok, msg = False, str(exc)

        if ok:
            try:
                account = self.mt5.get_account_info()
                if account:
                    self.risk.reset_daily(float(account.get("balance", 0.0) or 0.0))
            except Exception as exc:
                self._emit_log("WARNING", f"Bağlantı sonrası hesap bilgisi alınamadı: {exc}")
            self.connected.emit(True)
            self._emit_log("INFO", f"MT5 connected: {msg}")
        else:
            self.connected.emit(False)
            self._emit_log("ERROR", f"MT5 connection failed: {msg}")
            self.error_occurred.emit(msg)

    def _ui_log_callback(self, level: str, message: str):
        """Callback registered with logger.py so that log.error()/log.warning()
        from any module (e.g. strategy.py) also appear in the UI log panel.
        Avoids duplicating messages that already went through _emit_log().
        """
        # _emit_log already calls log.log() which would re-trigger this callback
        # for messages it emits itself, so skip those by checking the call origin.
        # We only forward here; _emit_log handles its own UI emit directly.
        try:
            self.log_message.emit(level, message)
        except Exception as exc:
            # Sinyal bağlantısı kopuksa veya Qt nesnesi silinmişse sessizce geç;
            # burada log yazmak döngüye girer.
            log.debug(f"_ui_log_callback emit hatası: {exc}")

    def _emit_log(self, level: str, message: str):
        log.log(
            {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40}.get(level, 20),
            message,
        )
        try:
            self.log_message.emit(level, message)
        except Exception as exc:
            # Qt sinyal emit hatası — dosyaya debug olarak kaydet, döngü yaratmamak için pass
            log.debug(f"_emit_log signal emit hatası: {exc}")
