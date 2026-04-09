"""Settings widget for GoldBotPython."""
from __future__ import annotations

import json
import os
from typing import Any, Dict

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox,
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
        self.tabs.addTab(self._build_strategy_tab(), "Strateji")
        self.tabs.addTab(self._build_risk_tab(), "Risk")
        self.tabs.addTab(self._build_filters_tab(), "Filtreler")
        self.tabs.addTab(self._build_position_tab(), "Pozisyon Yönetimi")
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
        self.mt5_symbol = QLineEdit()
        self.mt5_magic = self._make_spin(1, 999999999)

        form.addRow("Login", self.mt5_login)
        form.addRow("Server", self.mt5_server)
        form.addRow("Symbol", self.mt5_symbol)
        form.addRow("Magic Number", self.mt5_magic)

        return self._wrap_tab(box)

    def _build_strategy_tab(self) -> QWidget:
        box, form = self._make_group("Strateji")

        self.trend_supertrend = QRadioButton("Supertrend")
        self.trend_ema50 = QRadioButton("EMA50")
        trend_row = QWidget()
        trend_lay = QHBoxLayout(trend_row)
        trend_lay.setContentsMargins(0, 0, 0, 0)
        trend_lay.addWidget(self.trend_supertrend)
        trend_lay.addWidget(self.trend_ema50)
        trend_lay.addStretch()

        self.strategy_supertrend_period = self._make_spin(1, 500)
        self.strategy_supertrend_multiplier = self._make_dspin(0.1, 20.0, 0.1)
        self.strategy_ema200_enabled = QCheckBox("EMA200 Enabled")
        self.strategy_min_score = self._make_spin(0, 100)
        self.strategy_rr_ratio = self._make_dspin(0.1, 20.0, 0.1)
        self.strategy_atr_sl_multiplier = self._make_dspin(0.1, 20.0, 0.1)
        self.strategy_min_sl_pips = self._make_dspin(0.1, 1000.0, 0.1)
        self.strategy_max_sl_pips = self._make_dspin(0.1, 1000.0, 0.1)
        self.strategy_cooldown_seconds = self._make_spin(0, 86400)
        self.strategy_bos_lookback = self._make_spin(1, 1000)
        self.strategy_hh_hl_enabled = QCheckBox("HH/HL Enabled")
        self.strategy_liquidity_sweep_enabled = QCheckBox("Liquidity Sweep Enabled")

        form.addRow("Trend Source", trend_row)
        form.addRow("Supertrend Period", self.strategy_supertrend_period)
        form.addRow("Supertrend Multiplier", self.strategy_supertrend_multiplier)
        form.addRow("EMA200", self.strategy_ema200_enabled)
        form.addRow("Min Score", self.strategy_min_score)
        form.addRow("RR Ratio", self.strategy_rr_ratio)
        form.addRow("ATR SL Multiplier", self.strategy_atr_sl_multiplier)
        form.addRow("Min SL (pips)", self.strategy_min_sl_pips)
        form.addRow("Max SL (pips)", self.strategy_max_sl_pips)
        form.addRow("Cooldown (seconds)", self.strategy_cooldown_seconds)
        form.addRow("BoS Lookback", self.strategy_bos_lookback)
        form.addRow("HH/HL", self.strategy_hh_hl_enabled)
        form.addRow("Liquidity Sweep", self.strategy_liquidity_sweep_enabled)

        return self._wrap_tab(box)

    def _build_risk_tab(self) -> QWidget:
        box, form = self._make_group("Risk")

        self.risk_lot_fixed = QRadioButton("Fixed")
        self.risk_lot_risk = QRadioButton("Risk")
        lot_row = QWidget()
        lot_lay = QHBoxLayout(lot_row)
        lot_lay.setContentsMargins(0, 0, 0, 0)
        lot_lay.addWidget(self.risk_lot_fixed)
        lot_lay.addWidget(self.risk_lot_risk)
        lot_lay.addStretch()

        self.risk_fixed_lot = self._make_dspin(0.01, 100.0, 0.01, 2)
        self.risk_pct = self._make_dspin(0.01, 100.0, 0.1)
        self.risk_max_positions = self._make_spin(1, 100)
        self.risk_max_lot = self._make_dspin(0.01, 100.0, 0.01, 2)
        self.risk_daily_loss_limit_percent = self._make_dspin(0.1, 100.0, 0.1)

        form.addRow("Lot Mode", lot_row)
        form.addRow("Fixed Lot", self.risk_fixed_lot)
        form.addRow("Risk %", self.risk_pct)
        form.addRow("Max Positions", self.risk_max_positions)
        form.addRow("Max Lot", self.risk_max_lot)
        form.addRow("Daily Loss Limit %", self.risk_daily_loss_limit_percent)

        return self._wrap_tab(box)

    def _build_filters_tab(self) -> QWidget:
        box, form = self._make_group("Filtreler")

        self.filters_max_spread_enabled = QCheckBox("Max Spread Filter Enabled")
        self.filters_max_spread_points = self._make_spin(0, 10000)
        self.filters_volatility_filter = QCheckBox("Volatility Filter")
        self.filters_atr_max_multiplier = self._make_dspin(0.1, 100.0, 0.1)
        self.filters_atr_min_multiplier = self._make_dspin(0.0, 100.0, 0.1)
        self.filters_session_filter = QCheckBox("Session Filter")
        self.filters_london_filter = QCheckBox("London Filter")
        self.filters_newyork_filter = QCheckBox("New York Filter")
        self.filters_news_filter = QCheckBox("News Filter")
        self.filters_night_filter = QCheckBox("Night Filter")
        self.filters_night_start = QLineEdit()
        self.filters_night_end = QLineEdit()

        form.addRow("Max Spread", self.filters_max_spread_points)
        form.addRow("Max Spread Filter", self.filters_max_spread_enabled)
        form.addRow("Volatility Filter", self.filters_volatility_filter)
        form.addRow("ATR Max Multiplier", self.filters_atr_max_multiplier)
        form.addRow("ATR Min Multiplier", self.filters_atr_min_multiplier)
        form.addRow("Session Filter", self.filters_session_filter)
        form.addRow("London", self.filters_london_filter)
        form.addRow("New York", self.filters_newyork_filter)
        form.addRow("News", self.filters_news_filter)
        form.addRow("Night", self.filters_night_filter)
        form.addRow("Night Start", self.filters_night_start)
        form.addRow("Night End", self.filters_night_end)

        return self._wrap_tab(box)

    def _build_position_tab(self) -> QWidget:
        box, form = self._make_group("Pozisyon Yönetimi")

        self.pos_trailing_stop = QCheckBox("Trailing Stop")
        self.pos_breakeven = QCheckBox("Breakeven")
        self.pos_breakeven_pct = self._make_dspin(0.1, 100.0, 0.1)
        self.pos_partial_tp = QCheckBox("Partial TP")
        self.pos_tp1 = self._make_spin(1, 100)
        self.pos_tp2 = self._make_spin(1, 100)
        self.pos_tp3 = self._make_spin(1, 100)
        self.pos_time_exit = QCheckBox("Time Exit")
        self.pos_time_exit_minutes = self._make_spin(1, 100000)

        form.addRow("Trailing Stop", self.pos_trailing_stop)
        form.addRow("Breakeven", self.pos_breakeven)
        form.addRow("Breakeven %", self.pos_breakeven_pct)
        form.addRow("Partial TP", self.pos_partial_tp)
        form.addRow("TP1 %", self.pos_tp1)
        form.addRow("TP2 %", self.pos_tp2)
        form.addRow("TP3 %", self.pos_tp3)
        form.addRow("Time Exit", self.pos_time_exit)
        form.addRow("Time Exit Minutes", self.pos_time_exit_minutes)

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

        trend_source = str(self._ensure_path("strategy", "trend_source", default="supertrend")).lower()
        if trend_source == "ema50":
            self.trend_ema50.setChecked(True)
        else:
            self.trend_supertrend.setChecked(True)

        self.strategy_supertrend_period.setValue(int(self._ensure_path("strategy", "supertrend_period", default=10)))
        self.strategy_supertrend_multiplier.setValue(float(self._ensure_path("strategy", "supertrend_multiplier", default=3.0)))
        self.strategy_ema200_enabled.setChecked(bool(self._ensure_path("strategy", "ema200_enabled", default=True)))
        self.strategy_min_score.setValue(int(self._ensure_path("strategy", "min_score", default=55)))
        self.strategy_rr_ratio.setValue(float(self._ensure_path("strategy", "min_rr", default=2.0)))
        self.strategy_atr_sl_multiplier.setValue(float(self._ensure_path("strategy", "atr", "sl_multiplier", default=2.2)))
        self.strategy_min_sl_pips.setValue(float(self._ensure_path("strategy", "min_sl_pips", default=5.0)))
        self.strategy_max_sl_pips.setValue(float(self._ensure_path("strategy", "max_sl_pips", default=30.0)))
        self.strategy_cooldown_seconds.setValue(int(self._ensure_path("strategy", "cooldown_seconds", default=180)))
        self.strategy_bos_lookback.setValue(int(self._ensure_path("strategy", "hh_hl_lookback", default=10)))
        self.strategy_hh_hl_enabled.setChecked(bool(self._ensure_path("strategy", "hh_hl_enabled", default=True)))
        self.strategy_liquidity_sweep_enabled.setChecked(bool(self._ensure_path("strategy", "liquidity_sweep_enabled", default=True)))

        lot_mode = str(self._ensure_path("trading", "lot_mode", default="risk")).lower()
        if lot_mode == "fixed":
            self.risk_lot_fixed.setChecked(True)
        else:
            self.risk_lot_risk.setChecked(True)

        self.risk_fixed_lot.setValue(float(self._ensure_path("trading", "fixed_lot", default=0.01)))
        self.risk_pct.setValue(float(self._ensure_path("trading", "risk_percent", default=1.0)))
        self.risk_max_positions.setValue(int(self._ensure_path("risk", "max_positions", default=1)))
        self.risk_max_lot.setValue(float(self._ensure_path("trading", "max_lot", default=5.0)))
        self.risk_daily_loss_limit_percent.setValue(float(self._ensure_path("risk", "daily_loss_limit_percent", default=3.0)))

        self.filters_max_spread_points.setValue(int(self._ensure_path("strategy", "spread_filter", "max_spread_points", default=80)))
        self.filters_max_spread_enabled.setChecked(bool(self._ensure_path("strategy", "spread_filter", "enabled", default=True)))
        self.filters_volatility_filter.setChecked(bool(self._ensure_path("strategy", "volatility_filter", "enabled", default=True)))
        self.filters_atr_max_multiplier.setValue(float(self._ensure_path("strategy", "volatility_filter", "atr_max_multiplier", default=2.0)))
        self.filters_atr_min_multiplier.setValue(float(self._ensure_path("strategy", "volatility_filter", "atr_min_multiplier", default=0.5)))
        self.filters_session_filter.setChecked(bool(self._ensure_path("filters", "session_filter_enabled", default=True)))
        self.filters_london_filter.setChecked(bool(self._ensure_path("filters", "london_filter_enabled", default=True)))
        self.filters_newyork_filter.setChecked(bool(self._ensure_path("filters", "newyork_filter_enabled", default=True)))
        self.filters_news_filter.setChecked(bool(self._ensure_path("filters", "news_filter_enabled", default=False)))
        self.filters_night_filter.setChecked(bool(self._ensure_path("filters", "night_filter_enabled", default=True)))
        self.filters_night_start.setText(str(self._ensure_path("filters", "night_filter_start", default="23:00")))
        self.filters_night_end.setText(str(self._ensure_path("filters", "night_filter_end", default="01:00")))

        self.pos_trailing_stop.setChecked(bool(self._ensure_path("risk", "trailing_stop_enabled", default=True)))
        self.pos_breakeven.setChecked(bool(self._ensure_path("risk", "breakeven_enabled", default=True)))
        self.pos_breakeven_pct.setValue(float(self._ensure_path("risk", "breakeven_trigger_percent", default=50.0)))
        self.pos_partial_tp.setChecked(bool(self._ensure_path("risk", "partial_close_enabled", default=True)))
        tp_levels = self._ensure_path("risk", "partial_tp_levels", default=[33, 33, 34])
        if not isinstance(tp_levels, list) or len(tp_levels) < 3:
            tp_levels = [33, 33, 34]
        self.pos_tp1.setValue(int(tp_levels[0]))
        self.pos_tp2.setValue(int(tp_levels[1]))
        self.pos_tp3.setValue(int(tp_levels[2]))
        self.pos_time_exit.setChecked(bool(self._ensure_path("risk", "time_exit_enabled", default=True)))
        self.pos_time_exit_minutes.setValue(int(self._ensure_path("risk", "time_exit_minutes", default=10)))

        self.web_port.setValue(int(self._ensure_path("web", "port", default=8080)))
        self.web_password.setText(str(self._ensure_path("web", "password", default="")))

    def _save(self) -> None:
        cfg = self._config

        cfg["mt5"]["login"] = int(self.mt5_login.text().strip() or 0)
        cfg["mt5"]["server"] = self.mt5_server.text().strip()
        cfg["trading"]["symbol"] = self.mt5_symbol.text().strip() or "GOLD"
        cfg["trading"]["magic_number"] = self.mt5_magic.value()

        cfg["strategy"]["trend_source"] = "ema50" if self.trend_ema50.isChecked() else "supertrend"
        cfg["strategy"]["supertrend_period"] = self.strategy_supertrend_period.value()
        cfg["strategy"]["supertrend_multiplier"] = self.strategy_supertrend_multiplier.value()
        cfg["strategy"]["ema200_enabled"] = self.strategy_ema200_enabled.isChecked()
        cfg["strategy"]["min_score"] = self.strategy_min_score.value()
        cfg["strategy"]["min_rr"] = self.strategy_rr_ratio.value()
        cfg["strategy"]["atr"]["sl_multiplier"] = self.strategy_atr_sl_multiplier.value()
        cfg["strategy"]["min_sl_pips"] = self.strategy_min_sl_pips.value()
        cfg["strategy"]["max_sl_pips"] = self.strategy_max_sl_pips.value()
        cfg["strategy"]["cooldown_seconds"] = self.strategy_cooldown_seconds.value()
        cfg["strategy"]["hh_hl_lookback"] = self.strategy_bos_lookback.value()
        cfg["strategy"]["hh_hl_enabled"] = self.strategy_hh_hl_enabled.isChecked()
        cfg["strategy"]["liquidity_sweep_enabled"] = self.strategy_liquidity_sweep_enabled.isChecked()

        cfg["trading"]["lot_mode"] = "fixed" if self.risk_lot_fixed.isChecked() else "risk"
        cfg["trading"]["fixed_lot"] = self.risk_fixed_lot.value()
        cfg["trading"]["risk_percent"] = self.risk_pct.value()
        cfg["risk"]["max_positions"] = self.risk_max_positions.value()
        cfg["trading"]["max_lot"] = self.risk_max_lot.value()
        cfg["risk"]["daily_loss_limit_percent"] = self.risk_daily_loss_limit_percent.value()

        cfg["strategy"]["spread_filter"]["max_spread_points"] = self.filters_max_spread_points.value()
        cfg["strategy"]["spread_filter"]["enabled"] = self.filters_max_spread_enabled.isChecked()
        cfg["strategy"]["volatility_filter"]["enabled"] = self.filters_volatility_filter.isChecked()
        cfg["strategy"]["volatility_filter"]["atr_max_multiplier"] = self.filters_atr_max_multiplier.value()
        cfg["strategy"]["volatility_filter"]["atr_min_multiplier"] = self.filters_atr_min_multiplier.value()
        cfg["filters"]["session_filter_enabled"] = self.filters_session_filter.isChecked()
        cfg["filters"]["london_filter_enabled"] = self.filters_london_filter.isChecked()
        cfg["filters"]["newyork_filter_enabled"] = self.filters_newyork_filter.isChecked()
        cfg["filters"]["news_filter_enabled"] = self.filters_news_filter.isChecked()
        cfg["filters"]["night_filter_enabled"] = self.filters_night_filter.isChecked()
        cfg["filters"]["night_filter_start"] = self.filters_night_start.text().strip() or "23:00"
        cfg["filters"]["night_filter_end"] = self.filters_night_end.text().strip() or "01:00"

        cfg["risk"]["trailing_stop_enabled"] = self.pos_trailing_stop.isChecked()
        cfg["risk"]["breakeven_enabled"] = self.pos_breakeven.isChecked()
        cfg["risk"]["breakeven_trigger_percent"] = self.pos_breakeven_pct.value()
        cfg["risk"]["partial_close_enabled"] = self.pos_partial_tp.isChecked()
        cfg["risk"]["partial_tp_levels"] = [self.pos_tp1.value(), self.pos_tp2.value(), self.pos_tp3.value()]
        cfg["risk"]["time_exit_enabled"] = self.pos_time_exit.isChecked()
        cfg["risk"]["time_exit_minutes"] = self.pos_time_exit_minutes.value()

        cfg["web"]["port"] = self.web_port.value()
        cfg["web"]["password"] = self.web_password.text()

        try:
            _save_config(cfg)
            self.settings_saved.emit(cfg)
            self.lbl_saved.show()
            QTimer.singleShot(2500, self.lbl_saved.hide)
        except Exception as exc:
            QMessageBox.critical(self, "Hata", f"Kaydedilemedi:\n{exc}")
