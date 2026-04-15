"""Settings widget for GoldBotPython (template skeleton mode)."""
from __future__ import annotations

import json
import os
from typing import Any, Dict

from PyQt5.QtCore import QTimer, pyqtSignal
from PyQt5.QtWidgets import (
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
    QVBoxLayout,
    QWidget,
)

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "config.json")


def _load_config() -> Dict[str, Any]:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_config(cfg: Dict[str, Any]) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


class SettingsWidget(QWidget):
    settings_saved = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        try:
            self._config = _load_config()
        except Exception as exc:
            QMessageBox.warning(self, "Yapılandırma", f"config.json okunamadı:\n{exc}")
            self._config = {}

        self._build_ui()
        self._load_to_form()

    def _ensure_path(self, *path: str, default: Any = None) -> Any:
        node: Dict[str, Any] = self._config
        for key in path[:-1]:
            if key not in node or not isinstance(node[key], dict):
                node[key] = {}
            node = node[key]
        leaf = path[-1]
        if leaf not in node:
            node[leaf] = default
        return node[leaf]

    def _ensure_section(self, key: str) -> Dict[str, Any]:
        if key not in self._config or not isinstance(self._config[key], dict):
            self._config[key] = {}
        return self._config[key]

    def _make_spin(self, minv: int, maxv: int, step: int = 1) -> QSpinBox:
        w = QSpinBox()
        w.setRange(minv, maxv)
        w.setSingleStep(step)
        return w

    def _make_dspin(self, minv: float, maxv: float, step: float = 0.1, decimals: int = 2) -> QDoubleSpinBox:
        w = QDoubleSpinBox()
        w.setRange(minv, maxv)
        w.setSingleStep(step)
        w.setDecimals(decimals)
        return w

    def _make_group(self, title: str) -> tuple[QGroupBox, QFormLayout]:
        box = QGroupBox(title)
        form = QFormLayout(box)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        return box, form

    def _wrap_tab(self, content: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        shell = QWidget()
        shell_lay = QVBoxLayout(shell)
        shell_lay.addWidget(content)
        shell_lay.addStretch()
        scroll.setWidget(shell)
        return scroll

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_mt5_tab(), "MT5")
        self.tabs.addTab(self._build_trading_tab(), "Trading")
        self.tabs.addTab(self._build_risk_tab(), "Risk")
        self.tabs.addTab(self._build_filters_tab(), "Filtreler")
        self.tabs.addTab(self._build_web_tab(), "Web")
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
        box, form = self._make_group("MT5 Ayarları")
        self.mt5_login = QLineEdit()
        self.mt5_server = QLineEdit()
        form.addRow("Login", self.mt5_login)
        form.addRow("Server", self.mt5_server)
        return self._wrap_tab(box)

    def _build_trading_tab(self) -> QWidget:
        box, form = self._make_group("Temel Trading")
        self.mt5_symbol = QLineEdit()
        self.mt5_magic = self._make_spin(1, 999999999)

        self.trading_lot_fixed = QRadioButton("Fixed")
        self.trading_lot_risk = QRadioButton("Risk")
        lot_row = QWidget()
        lot_lay = QHBoxLayout(lot_row)
        lot_lay.setContentsMargins(0, 0, 0, 0)
        lot_lay.addWidget(self.trading_lot_fixed)
        lot_lay.addWidget(self.trading_lot_risk)
        lot_lay.addStretch()

        self.trading_fixed_lot = self._make_dspin(0.01, 100.0, 0.01, 2)
        self.trading_risk_pct = self._make_dspin(0.01, 100.0, 0.1)
        self.trading_max_lot = self._make_dspin(0.01, 100.0, 0.01, 2)

        form.addRow("Symbol", self.mt5_symbol)
        form.addRow("Magic Number", self.mt5_magic)
        form.addRow("Lot Mode", lot_row)
        form.addRow("Fixed Lot", self.trading_fixed_lot)
        form.addRow("Risk %", self.trading_risk_pct)
        form.addRow("Max Lot", self.trading_max_lot)
        return self._wrap_tab(box)

    def _build_risk_tab(self) -> QWidget:
        box, form = self._make_group("Temel Risk")
        self.risk_max_positions = self._make_spin(1, 100)
        self.risk_daily_loss_limit_percent = self._make_dspin(0.1, 100.0, 0.1)
        form.addRow("Max Positions", self.risk_max_positions)
        form.addRow("Daily Loss Limit %", self.risk_daily_loss_limit_percent)
        return self._wrap_tab(box)

    def _build_filters_tab(self) -> QWidget:
        box, form = self._make_group("Filtreler")
        self.filters_night_start = QLineEdit()
        self.filters_night_end = QLineEdit()
        form.addRow("Night Start", self.filters_night_start)
        form.addRow("Night End", self.filters_night_end)
        return self._wrap_tab(box)

    def _build_web_tab(self) -> QWidget:
        box, form = self._make_group("Web")
        self.web_port = self._make_spin(1, 65535)
        self.web_password = QLineEdit()
        form.addRow("Port", self.web_port)
        form.addRow("Password", self.web_password)
        return self._wrap_tab(box)

    def _load_to_form(self) -> None:
        self.mt5_login.setText(str(self._ensure_path("mt5", "login", default=0)))
        self.mt5_server.setText(str(self._ensure_path("mt5", "server", default="")))
        self.mt5_symbol.setText(str(self._ensure_path("trading", "symbol", default="GOLD")))
        self.mt5_magic.setValue(int(self._ensure_path("trading", "magic_number", default=20240101)))

        lot_mode = str(self._ensure_path("trading", "lot_mode", default="risk")).lower()
        if lot_mode == "fixed":
            self.trading_lot_fixed.setChecked(True)
        else:
            self.trading_lot_risk.setChecked(True)
        self.trading_fixed_lot.setValue(float(self._ensure_path("trading", "fixed_lot", default=0.01)))
        self.trading_risk_pct.setValue(float(self._ensure_path("trading", "risk_percent", default=1.0)))
        self.trading_max_lot.setValue(float(self._ensure_path("trading", "max_lot", default=5.0)))

        self.risk_max_positions.setValue(int(self._ensure_path("risk", "max_positions", default=1)))
        self.risk_daily_loss_limit_percent.setValue(float(self._ensure_path("risk", "daily_loss_limit_percent", default=3.0)))

        self.filters_night_start.setText(str(self._ensure_path("filters", "night_filter_start", default="23:00")))
        self.filters_night_end.setText(str(self._ensure_path("filters", "night_filter_end", default="01:00")))

        self.web_port.setValue(int(self._ensure_path("web", "port", default=8080)))
        self.web_password.setText(str(self._ensure_path("web", "password", default="")))

    def _save(self) -> None:
        cfg = self._config
        mt5 = self._ensure_section("mt5")
        trading = self._ensure_section("trading")
        risk = self._ensure_section("risk")
        filters = self._ensure_section("filters")
        web = self._ensure_section("web")

        mt5["login"] = int(self.mt5_login.text().strip() or 0)
        mt5["server"] = self.mt5_server.text().strip()

        trading["symbol"] = self.mt5_symbol.text().strip() or "GOLD"
        trading["magic_number"] = self.mt5_magic.value()
        trading["lot_mode"] = "fixed" if self.trading_lot_fixed.isChecked() else "risk"
        trading["fixed_lot"] = self.trading_fixed_lot.value()
        trading["risk_percent"] = self.trading_risk_pct.value()
        trading["max_lot"] = self.trading_max_lot.value()

        risk["max_positions"] = self.risk_max_positions.value()
        risk["daily_loss_limit_percent"] = self.risk_daily_loss_limit_percent.value()

        filters["night_filter_start"] = self.filters_night_start.text().strip() or "23:00"
        filters["night_filter_end"] = self.filters_night_end.text().strip() or "01:00"

        web["port"] = self.web_port.value()
        web["password"] = self.web_password.text()

        try:
            _save_config(cfg)
            self.settings_saved.emit(cfg)
            self.lbl_saved.show()
            QTimer.singleShot(2500, self.lbl_saved.hide)
        except Exception as exc:
            QMessageBox.critical(self, "Hata", f"Kaydedilemedi:\n{exc}")
