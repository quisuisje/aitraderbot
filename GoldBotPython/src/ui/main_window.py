"""
Main application window for GoldBotPython.

Hosts the tab widget containing:
  Tab 0: Dashboard (DashboardWidget)
  Tab 1: Settings  (SettingsWidget)
  Tab 2: Log / Analytics (LogWidget)

Manages the TradeManager QThread lifecycle.
"""
from __future__ import annotations

import json
import os

from PyQt5.QtCore import Qt, pyqtSlot, QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QTabWidget, QVBoxLayout,
    QStatusBar, QLabel, QMessageBox,
)

from .dashboard_widget import DashboardWidget
from .settings_widget import SettingsWidget
from .log_widget import LogWidget
from .styles import DARK_STYLE

from ..database import Database
from ..trade_manager import TradeManager
from ..logger import setup_logger
from ..bot_state import BotState

log = setup_logger("MainWindow")

CONFIG_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "config.json"
)


def _load_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


class MainWindow(QMainWindow):
    """Root application window."""

    def __init__(self, db: Database | None = None):
        super().__init__()
        try:
            self.config = _load_config()
        except FileNotFoundError:
            from PyQt5.QtWidgets import QMessageBox
            QMessageBox.critical(None, "Yapılandırma Hatası",
                                 f"config.json bulunamadı:\n{CONFIG_PATH}\n\n"
                                 "Lütfen config.json dosyasını proje dizinine koyun.")
            raise SystemExit(1)
        except Exception as exc:
            from PyQt5.QtWidgets import QMessageBox
            QMessageBox.critical(None, "Yapılandırma Hatası",
                                 f"config.json okunamadı:\n{exc}")
            raise SystemExit(1)
        self.db = db if db is not None else Database()
        self._trade_manager: TradeManager | None = None

        # Register BotState control callbacks for web server
        _bot_state = BotState.get()
        _bot_state.update_config(self.config)
        _bot_state.start_bot_fn = self._start_bot
        _bot_state.stop_bot_fn = self._stop_bot
        _bot_state.close_all_fn = self._web_close_all
        _bot_state.save_config_fn = self._save_config_from_web

        self.setWindowTitle("GoldBot  –  XAUUSD Çoklu Zaman Dilimi Scalping Botu")
        self.setMinimumSize(1200, 800)
        self.resize(1400, 920)

        self._build_ui()
        self.setStyleSheet(DARK_STYLE)
        self._connect_settings_signals()

        log.info("GoldBot UI başlatıldı.")

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.tabs = QTabWidget()
        self.tabs.setTabPosition(QTabWidget.North)
        self.tabs.setDocumentMode(False)

        self.dashboard = DashboardWidget()
        self.settings  = SettingsWidget()
        self.log_panel = LogWidget(self.db)

        self.tabs.addTab(self.dashboard,  "📊  Dashboard")
        self.tabs.addTab(self.settings,   "⚙️   Ayarlar")
        self.tabs.addTab(self.log_panel,  "📋  Log & Analiz")

        layout.addWidget(self.tabs)

        # Status bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        self.lbl_status = QLabel("Hazır  |  MT5: Bağlantı Yok")
        self.lbl_status.setStyleSheet("color:#6a7898; padding:2px 10px;")
        self.status_bar.addWidget(self.lbl_status)

        self.lbl_version = QLabel("GoldBot v2.0  |  MTF Engine")
        self.lbl_version.setStyleSheet("color:#364060; padding:2px 10px;")
        self.status_bar.addPermanentWidget(self.lbl_version)

        # Wire buttons
        self.dashboard.btn_start.clicked.connect(self._start_bot)
        self.dashboard.btn_stop.clicked.connect(self._stop_bot)
        self.dashboard.btn_emergency.clicked.connect(self._emergency_close)

        # Force UI repaint every 2 seconds so dashboard never goes stale
        self._ui_refresh_timer = QTimer(self)
        self._ui_refresh_timer.setInterval(2000)
        self._ui_refresh_timer.timeout.connect(self.dashboard.update)
        self._ui_refresh_timer.start()

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    def _connect_settings_signals(self):
        self.settings.settings_saved.connect(self._on_settings_saved)

    @pyqtSlot(dict)
    def _on_settings_saved(self, new_config: dict):
        self.config = new_config
        BotState.get().update_config(new_config)
        self.lbl_status.setStyleSheet("color:#6a7898; padding:2px 10px;")
        if self._trade_manager and self._trade_manager.isRunning():
            self._trade_manager.reload_config(new_config)
            self.lbl_status.setText("Ayarlar kaydedildi ve bota uygulandı  ✓")
        else:
            self.lbl_status.setText("Ayarlar kaydedildi  ✓")

    # ------------------------------------------------------------------
    # Bot lifecycle
    # ------------------------------------------------------------------

    @pyqtSlot()
    def _start_bot(self):
        if self._trade_manager and self._trade_manager.isRunning():
            return
        try:
            self.config = _load_config()
        except Exception as exc:
            QMessageBox.critical(self, "Yapılandırma Hatası",
                                 f"config.json yüklenemedi:\n{exc}")
            return

        self._trade_manager = TradeManager(self.config, self.db)
        self._wire_trade_manager()
        self._trade_manager.start()

        self.dashboard.set_bot_running(True)
        self.lbl_status.setStyleSheet("color:#6a7898; padding:2px 10px;")
        self.lbl_status.setText("Bot çalışıyor  |  MT5'e bağlanılıyor…")
        BotState.get().set_running(True)
        log.info("Bot başlatıldı.")

    @pyqtSlot()
    def _stop_bot(self):
        if self._trade_manager:
            self._trade_manager.stop()
            if not self._trade_manager.wait(10000):
                log.warning("TradeManager thread did not stop in 10 s; forcing termination.")
                self._trade_manager.terminate()
                self._trade_manager.wait(3000)
            self._trade_manager = None

        self.dashboard.set_bot_running(False)
        self.dashboard.update_connection(False)
        self.lbl_status.setStyleSheet("color:#6a7898; padding:2px 10px;")
        self.lbl_status.setText("Bot durduruldu  |  MT5: Bağlantı Yok")
        BotState.get().set_running(False)
        BotState.get().update_connection(False)
        log.info("Bot durduruldu.")

    @pyqtSlot()
    def _emergency_close(self):
        reply = QMessageBox.question(
            self, "Acil Kapat",
            "⚠ Tüm açık XAUUSD pozisyonları hemen kapatılsın mı?\n"
            "Bu işlem geri alınamaz.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return

        if self._trade_manager and self._trade_manager.isRunning():
            self._trade_manager.emergency_close_all()
        else:
            from ..mt5_connector import MT5Connector
            connector = MT5Connector(self.config)
            ok, msg = connector.connect()
            if ok:
                closed = connector.close_all_positions()
                connector.disconnect()
                QMessageBox.information(
                    self, "Acil Kapat",
                    f"{closed} pozisyon kapatıldı."
                )
            else:
                QMessageBox.warning(self, "Acil Kapat",
                                    f"MT5 bağlantısı başarısız:\n{msg}")

    # ------------------------------------------------------------------
    # Trade manager wiring
    # ------------------------------------------------------------------

    def _wire_trade_manager(self):
        tm = self._trade_manager
        tm.status_update.connect(self.dashboard.update_status)
        tm.signal_detected.connect(self.dashboard.update_signal)
        tm.connected.connect(self.dashboard.update_connection)
        tm.connected.connect(self._on_connected)
        tm.log_message.connect(self.log_panel.append_log)
        tm.trade_closed.connect(self.log_panel.on_trade_closed)
        tm.error_occurred.connect(self._on_error)

        # Bridge Qt signals → BotState (for web server)
        _bs = BotState.get()
        tm.status_update.connect(_bs.update_status)
        tm.signal_detected.connect(_bs.update_signal)
        tm.connected.connect(_bs.update_connection)
        tm.log_message.connect(_bs.add_log)
        # Register reload_config callback so web server can trigger hot-reload
        _bs.set_callbacks(reload_config_fn=tm.reload_config)

    # ------------------------------------------------------------------
    # Web server helpers (thread-safe, no Qt dialog)
    # ------------------------------------------------------------------

    def _web_close_all(self):
        """Called from web server thread — no Qt dialog, direct close."""
        if self._trade_manager and self._trade_manager.isRunning():
            self._trade_manager.emergency_close_all()

    def _save_config_from_web(self, new_config: dict):
        """Save config received from web API and hot-reload running bot."""
        import json as _json
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            _json.dump(new_config, f, indent=2, ensure_ascii=False)
        self.config = new_config
        BotState.get().update_config(new_config)
        if self._trade_manager and self._trade_manager.isRunning():
            self._trade_manager.reload_config(new_config)

    @pyqtSlot(bool)
    def _on_connected(self, connected: bool):
        self.lbl_status.setStyleSheet("color:#6a7898; padding:2px 10px;")
        if connected:
            self.lbl_status.setText("Bot çalışıyor  |  MT5: Bağlı  ✓")
        else:
            self.lbl_status.setText("Bot çalışıyor  |  MT5: Bağlantı Yok  ✗")

    @pyqtSlot(str)
    def _on_error(self, message: str):
        if isinstance(message, str) and message.startswith("Drawdown protection:"):
            # Drawdown protection is a warning state, not an application error.
            try:
                pct_text = message.split(":", 1)[1].split("%", 1)[0].strip()
                pct_val = float(pct_text)
                self.lbl_status.setText(f"Drawdown koruması aktif: %{pct_val:.2f}")
            except (ValueError, IndexError):
                self.lbl_status.setText("Drawdown koruması aktif")
            self.lbl_status.setStyleSheet("color:#f1c40f; padding:2px 10px;")
            return
        self.lbl_status.setText(f"Hata: {message[:90]}")
        self.lbl_status.setStyleSheet("color:#6a7898; padding:2px 10px;")

    # ------------------------------------------------------------------
    # Clean shutdown
    # ------------------------------------------------------------------

    def closeEvent(self, event):
        if self._trade_manager and self._trade_manager.isRunning():
            reply = QMessageBox.question(
                self, "Çıkış",
                "Bot hâlâ çalışıyor.\nDurdurup çıkılsın mı?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                event.ignore()
                return
            self._stop_bot()
        event.accept()
