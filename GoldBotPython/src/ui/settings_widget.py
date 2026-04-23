"""Settings widget for GoldBotPython — exposes every config.json option."""
from __future__ import annotations

import json
import os
from typing import Any, Callable, Dict, List, Tuple

from PyQt5.QtCore import QTimer, pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)
from PyQt5.QtCore import QTime

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "config.json")


def _load_config() -> Dict[str, Any]:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_config(cfg: Dict[str, Any]) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def _ensure(node: Dict[str, Any], key: str) -> Dict[str, Any]:
    if key not in node or not isinstance(node[key], dict):
        node[key] = {}
    return node[key]


class SettingsWidget(QWidget):
    """All config.json options exposed as form fields, organized into tabs.

    Each widget is registered via `_register(path, widget, getter, setter)`;
    _load_to_form and _save iterate the registry so adding a new option is
    one line.
    """

    settings_saved = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        try:
            self._config = _load_config()
        except Exception as exc:
            QMessageBox.warning(self, "Yapılandırma", f"config.json okunamadı:\n{exc}")
            self._config = {}

        # List of (path_tuple, widget, getter_fn, setter_fn, default_value)
        self._fields: List[Tuple[Tuple[str, ...], QWidget, Callable[[QWidget], Any],
                                 Callable[[QWidget, Any], None], Any]] = []

        # Lot mode radios — managed separately
        self.trading_lot_fixed: QRadioButton
        self.trading_lot_risk: QRadioButton

        self._build_ui()
        self._load_to_form()

    # ------------------------------------------------------------------
    # Registry / helpers
    # ------------------------------------------------------------------
    def _register(self, path: Tuple[str, ...], widget: QWidget,
                  default: Any = None) -> QWidget:
        """Register a widget bound to a nested config path.

        Automatically picks getter/setter by widget type.
        """
        if isinstance(widget, QSpinBox):
            getter = lambda w: int(w.value())
            setter = lambda w, v: w.setValue(int(v) if v is not None else 0)
        elif isinstance(widget, QDoubleSpinBox):
            getter = lambda w: float(w.value())
            setter = lambda w, v: w.setValue(float(v) if v is not None else 0.0)
        elif isinstance(widget, QCheckBox):
            getter = lambda w: bool(w.isChecked())
            setter = lambda w, v: w.setChecked(bool(v))
        elif isinstance(widget, QLineEdit):
            getter = lambda w: w.text().strip()
            setter = lambda w, v: w.setText("" if v is None else str(v))
        elif isinstance(widget, QComboBox):
            getter = lambda w: w.currentText()
            setter = lambda w, v: w.setCurrentText("" if v is None else str(v))
        elif isinstance(widget, QTimeEdit):
            getter = lambda w: w.time().toString("HH:mm")
            setter = lambda w, v: w.setTime(
                QTime.fromString(str(v or "00:00"), "HH:mm")
            )
        else:
            raise TypeError(f"Unsupported widget type: {type(widget).__name__}")

        self._fields.append((path, widget, getter, setter, default))
        return widget

    def _spin(self, minv: int, maxv: int, step: int = 1) -> QSpinBox:
        w = QSpinBox()
        w.setRange(minv, maxv)
        w.setSingleStep(step)
        return w

    def _dspin(self, minv: float, maxv: float, step: float = 0.1,
               decimals: int = 2) -> QDoubleSpinBox:
        w = QDoubleSpinBox()
        w.setRange(minv, maxv)
        w.setSingleStep(step)
        w.setDecimals(decimals)
        return w

    def _time_edit(self) -> QTimeEdit:
        w = QTimeEdit()
        w.setDisplayFormat("HH:mm")
        return w

    def _group(self, title: str) -> Tuple[QGroupBox, QFormLayout]:
        box = QGroupBox(title)
        form = QFormLayout(box)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        return box, form

    def _wrap_tab(self, *boxes: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        shell = QWidget()
        shell_lay = QVBoxLayout(shell)
        for b in boxes:
            shell_lay.addWidget(b)
        shell_lay.addStretch()
        scroll.setWidget(shell)
        return scroll

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_mt5_tab(),      "MT5")
        self.tabs.addTab(self._build_trading_tab(),  "Trading")
        self.tabs.addTab(self._build_strategy_tab(), "Strateji")
        self.tabs.addTab(self._build_risk_tab(),     "Risk")
        self.tabs.addTab(self._build_filters_tab(),  "Filtreler")
        self.tabs.addTab(self._build_web_tab(),      "Web")
        self.tabs.addTab(self._build_system_tab(),   "Sistem")
        self.tabs.addTab(self._build_logging_tab(),  "Log")
        self.tabs.addTab(self._build_analyzer_tab(), "Analyzer")
        self.tabs.addTab(self._build_updater_tab(),  "Updater")
        root.addWidget(self.tabs)

        bar = QHBoxLayout()
        bar.addStretch()
        self.btn_save = QPushButton("Kaydet")
        self.btn_save.clicked.connect(self._save)
        bar.addWidget(self.btn_save)

        self.lbl_saved = QLabel("Ayarlar kaydedildi")
        self.lbl_saved.hide()
        bar.addWidget(self.lbl_saved)
        bar.addStretch()
        root.addLayout(bar)

    def _build_mt5_tab(self) -> QWidget:
        box, form = self._group("MT5 Ayarları")
        form.addRow("Login",    self._register(("mt5", "login"),
                                               self._spin(0, 999999999), default=0))
        pwd = QLineEdit()
        pwd.setEchoMode(QLineEdit.Password)
        form.addRow("Password", self._register(("mt5", "password"), pwd, default=""))
        form.addRow("Server",   self._register(("mt5", "server"),
                                               QLineEdit(), default=""))
        form.addRow("Timeout (ms)", self._register(("mt5", "timeout"),
                                                   self._spin(1000, 600000, 500),
                                                   default=10000))
        return self._wrap_tab(box)

    def _build_trading_tab(self) -> QWidget:
        box, form = self._group("Trading")
        form.addRow("Symbol", self._register(("trading", "symbol"),
                                             QLineEdit(), default="GOLD"))
        form.addRow("Magic Number", self._register(("trading", "magic_number"),
                                                   self._spin(1, 999999999),
                                                   default=20240101))

        # Lot mode radios (not registered — handled manually)
        self.trading_lot_fixed = QRadioButton("Fixed")
        self.trading_lot_risk  = QRadioButton("Risk")
        lot_row = QWidget()
        lot_lay = QHBoxLayout(lot_row)
        lot_lay.setContentsMargins(0, 0, 0, 0)
        lot_lay.addWidget(self.trading_lot_fixed)
        lot_lay.addWidget(self.trading_lot_risk)
        lot_lay.addStretch()
        form.addRow("Lot Mode", lot_row)

        form.addRow("Fixed Lot", self._register(("trading", "fixed_lot"),
                                                self._dspin(0.01, 100.0, 0.01, 2),
                                                default=0.02))
        form.addRow("Risk %", self._register(("trading", "risk_percent"),
                                             self._dspin(0.01, 100.0, 0.1, 2),
                                             default=1.0))
        form.addRow("Max Lot", self._register(("trading", "max_lot"),
                                              self._dspin(0.01, 100.0, 0.01, 2),
                                              default=0.07))
        form.addRow("Max Open Positions", self._register(
            ("trading", "max_open_positions"),
            self._spin(1, 1000), default=1,
        ))
        return self._wrap_tab(box)

    def _build_strategy_tab(self) -> QWidget:
        box_main, form = self._group("Strateji")
        form.addRow("Strateji Aktif", self._register(("strategy", "enabled"),
                                                     QCheckBox(), default=True))
        form.addRow("Template Mode", self._register(("strategy", "template_mode"),
                                                    QCheckBox(), default=False))
        form.addRow("Tick Interval (sn)", self._register(
            ("strategy", "strategy_interval_seconds"),
            self._spin(1, 3600), default=3,
        ))
        form.addRow("Cooldown (sn)", self._register(
            ("strategy", "cooldown_seconds"),
            self._spin(0, 3600), default=30,
        ))
        form.addRow("EMA50 Periyot", self._register(("strategy", "ema50_period"),
                                                    self._spin(2, 500), default=50))
        form.addRow("ATR Periyot", self._register(("strategy", "atr_period"),
                                                  self._spin(2, 500), default=14))
        form.addRow("Swing Left", self._register(("strategy", "swing_left"),
                                                 self._spin(1, 50), default=2))
        form.addRow("Swing Right", self._register(("strategy", "swing_right"),
                                                  self._spin(1, 50), default=2))
        form.addRow("Swing Lookback", self._register(("strategy", "swing_lookback"),
                                                     self._spin(1, 200), default=5))
        form.addRow("Pullback Bars", self._register(("strategy", "pullback_bars"),
                                                    self._spin(1, 50), default=3))
        form.addRow("TP ATR Çarpan", self._register(
            ("strategy", "tp_atr_mult"),
            self._dspin(0.05, 20.0, 0.05, 2), default=0.5,
        ))
        form.addRow("SL ATR Çarpan", self._register(
            ("strategy", "sl_atr_mult"),
            self._dspin(0.05, 20.0, 0.05, 2), default=0.8,
        ))
        form.addRow("Volume MA Periyot", self._register(
            ("strategy", "volume_ma_period"),
            self._spin(2, 500), default=20,
        ))
        form.addRow("Min Volume Çarpan", self._register(
            ("strategy", "volume_min_multiplier"),
            self._dspin(0.0, 20.0, 0.05, 2), default=0.8,
        ))

        box_tb, form_tb = self._group("Trendbox")
        form_tb.addRow("EMA Periyot", self._register(
            ("strategy", "trendbox", "ema_period"),
            self._spin(2, 500), default=34,
        ))
        form_tb.addRow("ATR Periyot", self._register(
            ("strategy", "trendbox", "atr_period"),
            self._spin(2, 500), default=14,
        ))
        form_tb.addRow("ATR Çarpan", self._register(
            ("strategy", "trendbox", "atr_mult"),
            self._dspin(0.05, 20.0, 0.05, 2), default=1.6,
        ))
        form_tb.addRow("RSI Periyot", self._register(
            ("strategy", "trendbox", "rsi_period"),
            self._spin(2, 500), default=14,
        ))

        box_vf, form_vf = self._group("Volatilite Filtresi (ATR avg üzerinden)")
        form_vf.addRow("Max ATR Çarpan", self._register(
            ("strategy", "volatility_filter", "atr_max_multiplier"),
            self._dspin(0.1, 100.0, 0.1, 2), default=2.0,
        ))
        form_vf.addRow("Min ATR Çarpan", self._register(
            ("strategy", "volatility_filter", "atr_min_multiplier"),
            self._dspin(0.0, 100.0, 0.05, 2), default=0.5,
        ))
        return self._wrap_tab(box_main, box_tb, box_vf)

    def _build_risk_tab(self) -> QWidget:
        box_main, form = self._group("Temel Risk")
        form.addRow("Max Positions", self._register(("risk", "max_positions"),
                                                    self._spin(1, 1000), default=1))
        form.addRow("Günlük Zarar Limiti Aktif", self._register(
            ("risk", "daily_loss_limit_enabled"), QCheckBox(), default=True,
        ))
        form.addRow("Günlük Zarar Limiti %", self._register(
            ("risk", "daily_loss_limit_percent"),
            self._dspin(0.1, 100.0, 0.1, 2), default=3.0,
        ))

        box_te, form_te = self._group("Zaman Çıkışı")
        form_te.addRow("Aktif", self._register(("risk", "time_exit_enabled"),
                                               QCheckBox(), default=True))
        form_te.addRow("Dakika", self._register(("risk", "time_exit_minutes"),
                                                self._spin(1, 1440), default=5))
        form_te.addRow("TP Yüzdesi (%)", self._register(
            ("risk", "time_exit_tp_percent"),
            self._dspin(0.0, 100.0, 1.0, 2), default=30.0,
        ))

        box_dl, form_dl = self._group("Dinamik Lot (ATR)")
        form_dl.addRow("Aktif", self._register(("risk", "dynamic_lot_enabled"),
                                               QCheckBox(), default=True))
        form_dl.addRow("Min Lot", self._register(("risk", "dynamic_lot_min"),
                                                 self._dspin(0.01, 100.0, 0.01, 2),
                                                 default=0.02))
        form_dl.addRow("Max Lot", self._register(("risk", "dynamic_lot_max"),
                                                 self._dspin(0.01, 100.0, 0.01, 2),
                                                 default=0.07))
        form_dl.addRow("ATR Min", self._register(("risk", "dynamic_lot_atr_min"),
                                                 self._dspin(0.0, 100.0, 0.05, 2),
                                                 default=0.3))
        form_dl.addRow("ATR Max", self._register(("risk", "dynamic_lot_atr_max"),
                                                 self._dspin(0.0, 100.0, 0.05, 2),
                                                 default=3.0))

        box_ts, form_ts = self._group("Trailing Stop")
        form_ts.addRow("Aktif", self._register(("risk", "trailing_stop_enabled"),
                                               QCheckBox(), default=True))
        form_ts.addRow("ATR Çarpan", self._register(
            ("risk", "trailing_stop_atr_multiplier"),
            self._dspin(0.0, 100.0, 0.05, 2), default=1.0,
        ))

        box_be, form_be = self._group("Breakeven")
        form_be.addRow("Aktif", self._register(("risk", "breakeven_enabled"),
                                               QCheckBox(), default=True))
        form_be.addRow("Tetik Yüzdesi (%)", self._register(
            ("risk", "breakeven_trigger_percent"),
            self._dspin(0.0, 100.0, 1.0, 2), default=50.0,
        ))

        box_pc, form_pc = self._group("Kısmi Kapatma (legacy)")
        form_pc.addRow("Aktif", self._register(("risk", "partial_close_enabled"),
                                               QCheckBox(), default=False))
        form_pc.addRow("Kapatma Yüzdesi (%)", self._register(
            ("risk", "partial_close_percent"),
            self._dspin(1.0, 100.0, 1.0, 2), default=50.0,
        ))
        form_pc.addRow("Tetik Yüzdesi (%)", self._register(
            ("risk", "partial_close_trigger_percent"),
            self._dspin(1.0, 100.0, 1.0, 2), default=50.0,
        ))

        box_ptp, form_ptp = self._group("Partial TP Seviyeleri (TP1/TP2/TP3 %)")
        self._ptp_tp1 = self._register(("__ptp__", "tp1"),
                                        self._spin(1, 100), default=33)
        self._ptp_tp2 = self._register(("__ptp__", "tp2"),
                                        self._spin(1, 100), default=33)
        self._ptp_tp3 = self._register(("__ptp__", "tp3"),
                                        self._spin(1, 100), default=34)
        form_ptp.addRow("TP1 %", self._ptp_tp1)
        form_ptp.addRow("TP2 %", self._ptp_tp2)
        form_ptp.addRow("TP3 %", self._ptp_tp3)

        box_py, form_py = self._group("Piramitleme")
        form_py.addRow("Aktif", self._register(("risk", "pyramiding_enabled"),
                                               QCheckBox(), default=False))
        form_py.addRow("Max Ekleme", self._register(
            ("risk", "pyramiding_max_additions"),
            self._spin(0, 100), default=2,
        ))
        form_py.addRow("Min Sinyal Skoru", self._register(
            ("risk", "pyramiding_min_score"),
            self._dspin(0.0, 100.0, 1.0, 2), default=70.0,
        ))
        return self._wrap_tab(box_main, box_te, box_dl, box_ts, box_be,
                              box_pc, box_ptp, box_py)

    def _build_filters_tab(self) -> QWidget:
        box, form = self._group("Zaman Filtreleri (HH:mm)")
        form.addRow("Gece Filtresi Başlangıç", self._register(
            ("filters", "night_filter_start"), self._time_edit(), default="23:00",
        ))
        form.addRow("Gece Filtresi Bitiş", self._register(
            ("filters", "night_filter_end"), self._time_edit(), default="01:00",
        ))
        form.addRow("London Başlangıç", self._register(
            ("filters", "london_start"), self._time_edit(), default="08:00",
        ))
        form.addRow("London Bitiş", self._register(
            ("filters", "london_end"), self._time_edit(), default="09:00",
        ))
        form.addRow("NY Başlangıç", self._register(
            ("filters", "ny_start"), self._time_edit(), default="13:00",
        ))
        form.addRow("NY Bitiş", self._register(
            ("filters", "ny_end"), self._time_edit(), default="14:00",
        ))
        return self._wrap_tab(box)

    def _build_web_tab(self) -> QWidget:
        box, form = self._group("Web Arayüzü")
        form.addRow("Aktif", self._register(("web", "enabled"),
                                            QCheckBox(), default=True))
        form.addRow("Port", self._register(("web", "port"),
                                           self._spin(1, 65535), default=8080))
        pwd = QLineEdit()
        pwd.setEchoMode(QLineEdit.Password)
        form.addRow("Şifre", self._register(("web", "password"), pwd, default=""))
        jwt = QLineEdit()
        jwt.setEchoMode(QLineEdit.Password)
        form.addRow("JWT Secret", self._register(("web", "jwt_secret"),
                                                 jwt, default=""))
        return self._wrap_tab(box)

    def _build_system_tab(self) -> QWidget:
        box, form = self._group("Sistem")
        form.addRow("Poll (sn)", self._register(("system", "poll_seconds"),
                                                self._spin(1, 3600), default=1))
        form.addRow("History Sync (sn)", self._register(
            ("system", "history_sync_interval_seconds"),
            self._spin(10, 86400), default=300,
        ))
        form.addRow("Web Cache TTL (sn)", self._register(
            ("system", "web_cache_ttl_seconds"),
            self._dspin(0.0, 3600.0, 0.5, 2), default=5.0,
        ))
        form.addRow("DB Connection Timeout (sn)", self._register(
            ("system", "db_connection_timeout"),
            self._spin(1, 300), default=10,
        ))
        return self._wrap_tab(box)

    def _build_logging_tab(self) -> QWidget:
        box, form = self._group("Log")
        level = QComboBox()
        level.addItems(["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"])
        form.addRow("Seviye", self._register(("logging", "level"), level,
                                             default="INFO"))
        form.addRow("Dosya", self._register(("logging", "file"),
                                            QLineEdit(), default="logs/goldbot.log"))
        form.addRow("Max Boyut (MB)", self._register(
            ("logging", "max_size_mb"),
            self._spin(1, 10000), default=50,
        ))
        return self._wrap_tab(box)

    def _build_analyzer_tab(self) -> QWidget:
        box, form = self._group("Auto Analyzer")
        form.addRow("Interval (dk)", self._register(
            ("analyzer", "interval_minutes"),
            self._spin(1, 1440), default=15,
        ))
        form.addRow("Model", self._register(("analyzer", "model"),
                                            QLineEdit(),
                                            default="llama-3.3-70b-versatile"))
        form.addRow("Max Prompt Length", self._register(
            ("analyzer", "max_prompt_length"),
            self._spin(100, 100000), default=4000,
        ))
        return self._wrap_tab(box)

    def _build_updater_tab(self) -> QWidget:
        box, form = self._group("Auto Updater")
        form.addRow("Interval (dk)", self._register(
            ("updater", "interval_minutes"),
            self._spin(1, 1440), default=5,
        ))
        form.addRow("Remote", self._register(("updater", "remote"),
                                             QLineEdit(), default="origin"))
        form.addRow("Branch", self._register(("updater", "branch"),
                                             QLineEdit(), default="main"))
        return self._wrap_tab(box)

    # ------------------------------------------------------------------
    # Load / save
    # ------------------------------------------------------------------
    def _get_cfg_value(self, path: Tuple[str, ...], default: Any) -> Any:
        node: Any = self._config
        for key in path:
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return node if node is not None else default

    def _set_cfg_value(self, path: Tuple[str, ...], value: Any) -> None:
        node = self._config
        for key in path[:-1]:
            if key not in node or not isinstance(node[key], dict):
                node[key] = {}
            node = node[key]
        node[path[-1]] = value

    def _load_to_form(self) -> None:
        # Regular registered fields
        for path, widget, _getter, setter, default in self._fields:
            if path and path[0] == "__ptp__":
                continue  # partial TP levels handled below
            val = self._get_cfg_value(path, default)
            try:
                setter(widget, val)
            except Exception:
                setter(widget, default)

        # Lot mode radios
        lot_mode = str(self._get_cfg_value(("trading", "lot_mode"), "risk")).lower()
        if lot_mode == "fixed":
            self.trading_lot_fixed.setChecked(True)
        else:
            self.trading_lot_risk.setChecked(True)

        # Partial TP levels → 3 spinboxes
        levels = self._get_cfg_value(("risk", "partial_tp_levels"), [33, 33, 34])
        if not isinstance(levels, list):
            levels = [33, 33, 34]
        levels = [int(x) for x in (list(levels) + [33, 33, 34])[:3]]
        self._ptp_tp1.setValue(levels[0])
        self._ptp_tp2.setValue(levels[1])
        self._ptp_tp3.setValue(levels[2])

    def _save(self) -> None:
        # Regular registered fields
        for path, widget, getter, _setter, _default in self._fields:
            if path and path[0] == "__ptp__":
                continue
            self._set_cfg_value(path, getter(widget))

        # Lot mode
        self._set_cfg_value(
            ("trading", "lot_mode"),
            "fixed" if self.trading_lot_fixed.isChecked() else "risk",
        )

        # Partial TP levels
        self._set_cfg_value(("risk", "partial_tp_levels"), [
            int(self._ptp_tp1.value()),
            int(self._ptp_tp2.value()),
            int(self._ptp_tp3.value()),
        ])

        # Sync trading.max_open_positions ↔ risk.max_positions so both places
        # agree (various modules read one or the other as a fallback).
        risk_sec = _ensure(self._config, "risk")
        trading_sec = _ensure(self._config, "trading")
        if "max_positions" in risk_sec:
            trading_sec["max_open_positions"] = int(risk_sec["max_positions"])

        try:
            _save_config(self._config)
            self.settings_saved.emit(self._config)
            self.lbl_saved.show()
            QTimer.singleShot(2500, self.lbl_saved.hide)
        except Exception as exc:
            QMessageBox.critical(self, "Hata", f"Kaydedilemedi:\n{exc}")
