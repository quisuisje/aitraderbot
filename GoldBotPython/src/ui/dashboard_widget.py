"""
Dashboard widget – the main trading view.

Displays:
- XAUUSD live price  (large gold font, blinks on tick change)
- Account info: balance, equity, margin, free margin, daily PnL, open positions
- Bot control buttons  (Start / Stop / Emergency Close All)
- Multi-timeframe score panel  (H1 / M15 / M5 / M1 with progress bars)
- Active signal panel (H1 Trend, M15 Yapısı, ATR Durumu, Supertrend, Likidite Sweep)
- Candlestick chart with EMA50/EMA200/Supertrend/swings (pyqtgraph)
- Open positions table
- MT5 connection status + session / scalping boost indicators
"""
from __future__ import annotations

import math
from typing import List, Dict, Any

from PyQt5.QtCore import Qt, pyqtSlot, QTimer

try:
    import MetaTrader5 as _mt5_lib
    _MT5_LIB_AVAILABLE = True
except ImportError:
    _mt5_lib = None
    _MT5_LIB_AVAILABLE = False
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QGroupBox, QProgressBar,
    QGridLayout, QFrame, QSizePolicy, QScrollArea, QHeaderView,
)

from .styles import (
    COLOR_PROFIT, COLOR_LOSS, COLOR_NEUTRAL, COLOR_ACCENT,
    COLOR_TF_H1, COLOR_TF_M15, COLOR_TF_M5, COLOR_TF_M1,
    COLOR_BG_WIDGET, COLOR_BORDER,
)


# ---------------------------------------------------------------------------
# Signal badge
# ---------------------------------------------------------------------------

class SignalBadge(QLabel):
    """Coloured indicator badge for a single signal name."""

    _STYLE_INACTIVE = (
        "background-color:#1c2545; color:#8ea0c8; "
        "border:1px solid #2a3050; border-radius:4px; "
        "padding:2px 5px; font-size:11px;"
    )
    _STYLE_BUY = (
        "background-color:#0e3520; color:#27ae60; "
        "border:1px solid #27ae60; border-radius:4px; "
        "padding:2px 5px; font-size:11px; font-weight:bold;"
    )
    _STYLE_SELL = (
        "background-color:#3a0c0c; color:#e74c3c; "
        "border:1px solid #e74c3c; border-radius:4px; "
        "padding:2px 5px; font-size:11px; font-weight:bold;"
    )

    def __init__(self, name: str, parent=None):
        super().__init__(name, parent)
        self.setAlignment(Qt.AlignCenter)
        self.setFixedHeight(24)
        self.setMinimumWidth(90)
        self.setStyleSheet(self._STYLE_INACTIVE)

    def set_active(self, direction: str = ""):
        if direction == "BUY":
            self.setStyleSheet(self._STYLE_BUY)
        elif direction == "SELL":
            self.setStyleSheet(self._STYLE_SELL)
        else:
            self.setStyleSheet(self._STYLE_INACTIVE)


# ---------------------------------------------------------------------------
# Timeframe score bar
# ---------------------------------------------------------------------------

class TFScoreBar(QWidget):
    """Single row: label + progress bar + score label for one timeframe."""

    def __init__(self, tf_label: str, max_pts: int, color: str, parent=None):
        super().__init__(parent)
        self._max = max_pts
        self._color = color

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        lbl = QLabel(tf_label)
        lbl.setFixedWidth(32)
        lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lbl.setStyleSheet(f"color:{color}; font-weight:bold; font-size:11px;")
        layout.addWidget(lbl)

        self._bar = QProgressBar()
        self._bar.setRange(0, max_pts)
        self._bar.setValue(0)
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(14)
        self._bar.setStyleSheet(
            f"QProgressBar {{ background-color:#0a1525; border:1px solid #2a3050; "
            f"border-radius:3px; }}"
            f"QProgressBar::chunk {{ background-color:{color}; border-radius:2px; }}"
        )
        layout.addWidget(self._bar, stretch=1)

        self._score_lbl = QLabel(f"0/{max_pts}")
        self._score_lbl.setFixedWidth(64)
        self._score_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._score_lbl.setStyleSheet("color:#8090a8; font-size:11px;")
        layout.addWidget(self._score_lbl)

    def set_score(self, score: float):
        import math
        if math.isnan(score) or math.isinf(score):
            score = 0.0
        val = max(0, min(self._max, int(round(score))))
        self._bar.setValue(val)
        self._score_lbl.setText(f"{score:.1f}/{self._max}")
        # Highlight when score > 50 % of max
        if score >= self._max * 0.5:
            self._score_lbl.setStyleSheet(
                f"color:{self._color}; font-size:11px; font-weight:bold;")
        else:
            self._score_lbl.setStyleSheet("color:#8090a8; font-size:11px;")


# ---------------------------------------------------------------------------
# Main dashboard
# ---------------------------------------------------------------------------

class DashboardWidget(QWidget):
    """Primary trading dashboard panel."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()
        self._blink_timer = QTimer(self)
        self._blink_timer.timeout.connect(self._blink_price)
        self._blink_state = True
        self._last_price: float = 0.0

        # Her 2 saniyede bir MT5'ten pozisyonları çek ve tabloyu güncelle
        self._mt5_positions_timer = QTimer(self)
        self._mt5_positions_timer.timeout.connect(self._refresh_positions_from_mt5)
        self._mt5_positions_timer.start(2000)

        # Her 3 saniyede bir grafiği güncelle
        self._chart_timer = QTimer(self)
        self._chart_timer.timeout.connect(self._refresh_chart)
        self._chart_timer.start(3000)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        # Wrap everything in a scroll area so it never clips on small windows
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        outer.addWidget(scroll)

        container = QWidget()
        scroll.setWidget(container)

        root = QVBoxLayout(container)
        root.setSpacing(8)
        root.setContentsMargins(10, 10, 10, 10)

        # ── Top row: price + connection ──────────────────────────────
        top = QHBoxLayout()
        top.setSpacing(12)

        self.lbl_price = QLabel("-----.-")
        self.lbl_price.setObjectName("price_label")
        self.lbl_price.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.lbl_price.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        top.addWidget(self.lbl_price, stretch=1)

        self.lbl_trade_bias = QLabel("YÖN: NÖTR")
        self.lbl_trade_bias.setAlignment(Qt.AlignCenter)
        self.lbl_trade_bias.setFixedHeight(40)
        self.lbl_trade_bias.setMinimumWidth(140)
        self.lbl_trade_bias.setStyleSheet(
            "background-color:#111827; color:#9ca3af; border:1px solid #374151; "
            "border-radius:6px; padding:4px 10px; font-size:13px; font-weight:bold;"
        )
        top.addWidget(self.lbl_trade_bias)

        # Session / scalping boost indicators
        badge_row = QHBoxLayout()
        badge_row.setSpacing(6)
        self.lbl_session_boost = QLabel("SESSION BOOST")
        self.lbl_session_boost.setStyleSheet(
            "background-color:#2a1a00; color:#c08020; border:1px solid #c08020; "
            "border-radius:4px; padding:2px 7px; font-size:11px; font-weight:bold;"
        )
        self.lbl_session_boost.hide()
        badge_row.addWidget(self.lbl_session_boost)

        self.lbl_scalping = QLabel("SCALPING")
        self.lbl_scalping.setStyleSheet(
            "background-color:#001a2a; color:#20a0d0; border:1px solid #20a0d0; "
            "border-radius:4px; padding:2px 7px; font-size:11px; font-weight:bold;"
        )
        self.lbl_scalping.hide()
        badge_row.addWidget(self.lbl_scalping)
        badge_row.addStretch()
        top.addLayout(badge_row)

        # Connection status box
        conn_box = QFrame()
        conn_box.setFixedSize(170, 48)
        conn_box.setStyleSheet(
            "background-color:#0a1525; border:1px solid #2a3050; border-radius:5px;"
        )
        cl = QVBoxLayout(conn_box)
        cl.setContentsMargins(8, 4, 8, 4)
        cl.setSpacing(2)
        self.lbl_conn_status = QLabel("● DISCONNECTED")
        self.lbl_conn_status.setStyleSheet(
            f"color:{COLOR_LOSS}; font-weight:bold; font-size:11px; "
            "background-color:transparent; border:none;")
        self.lbl_conn_symbol = QLabel("XAUUSD  M1·M5·M15·H1")
        self.lbl_conn_symbol.setStyleSheet(
            "color:#404868; font-size:10px; background-color:transparent; border:none;")
        cl.addWidget(self.lbl_conn_status)
        cl.addWidget(self.lbl_conn_symbol)
        top.addWidget(conn_box)

        root.addLayout(top)
        root.addWidget(self._make_divider())

        # ── Account info grid ────────────────────────────────────────
        acc_group = QGroupBox("Hesap Bilgileri")
        acc_grid = QGridLayout(acc_group)
        acc_grid.setSpacing(6)
        acc_grid.setContentsMargins(10, 14, 10, 8)

        acc_fields = [
            ("Bakiye",           "Balance"),
            ("Öz Sermaye",       "Equity"),
            ("Marjin",           "Margin"),
            ("Serbest Marjin",   "Free Margin"),
            ("Günlük PnL",       "Daily PnL"),
            ("Açık Pozisyon",    "Open Positions"),
        ]
        self._acc_values: Dict[str, QLabel] = {}
        for i, (tr_name, key) in enumerate(acc_fields):
            row, col = divmod(i, 3)
            name_lbl = QLabel(f"{tr_name}:")
            name_lbl.setStyleSheet("color:#8ea0c8; font-size:11px;")
            name_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            val_lbl = QLabel("---")
            val_lbl.setStyleSheet("font-weight:bold; font-size:14px; color:#d8dde8;")
            val_lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self._acc_values[key] = val_lbl
            acc_grid.addWidget(name_lbl, row, col * 2)
            acc_grid.addWidget(val_lbl,  row, col * 2 + 1)

        # Stretch last column
        for c in range(6):
            acc_grid.setColumnStretch(c, 1 if c % 2 == 1 else 0)

        root.addWidget(acc_group)

        # ── Control buttons ──────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.btn_start = QPushButton("▶  BOTU BAŞLAT")
        self.btn_start.setObjectName("btn_start")
        self.btn_start.setMinimumHeight(42)
        self.btn_start.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.btn_stop = QPushButton("■  BOTU DURDUR")
        self.btn_stop.setObjectName("btn_stop")
        self.btn_stop.setMinimumHeight(42)
        self.btn_stop.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.btn_stop.setEnabled(False)

        self.btn_emergency = QPushButton("⚠  ACİL KAPAT")
        self.btn_emergency.setObjectName("btn_emergency")
        self.btn_emergency.setMinimumHeight(42)
        self.btn_emergency.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        btn_row.addWidget(self.btn_start)
        btn_row.addWidget(self.btn_stop)
        btn_row.addWidget(self.btn_emergency)
        root.addLayout(btn_row)

        # ── Multi-timeframe score panel ──────────────────────────────
        mtf_group = QGroupBox("Çoklu Zaman Dilimi Puanı  (maks. 100)")
        mtf_outer = QVBoxLayout(mtf_group)
        mtf_outer.setSpacing(5)
        mtf_outer.setContentsMargins(10, 14, 10, 8)

        # Total score row
        total_row = QHBoxLayout()
        total_lbl = QLabel("Toplam:")
        total_lbl.setStyleSheet("color:#8090a8; font-size:11px;")
        total_row.addWidget(total_lbl)

        self.total_score_bar = QProgressBar()
        self.total_score_bar.setRange(0, 100)
        self.total_score_bar.setValue(0)
        self.total_score_bar.setTextVisible(False)
        self.total_score_bar.setFixedHeight(16)
        total_row.addWidget(self.total_score_bar, stretch=1)

        self.lbl_total_score = QLabel("0 / 100")
        self.lbl_total_score.setFixedWidth(64)
        self.lbl_total_score.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.lbl_total_score.setStyleSheet("color:#8090a8; font-size:11px;")
        total_row.addWidget(self.lbl_total_score)

        self.lbl_signal_dir = QLabel("--")
        self.lbl_signal_dir.setFixedWidth(62)
        self.lbl_signal_dir.setAlignment(Qt.AlignCenter)
        self.lbl_signal_dir.setStyleSheet(
            "border:1px solid #2a3050; border-radius:4px; padding:2px 4px; "
            "font-weight:bold; font-size:11px; color:#8090a8;")
        total_row.addWidget(self.lbl_signal_dir)
        mtf_outer.addLayout(total_row)

        # Per-TF bars
        tf_grid = QGridLayout()
        tf_grid.setSpacing(4)
        self._tf_bars: Dict[str, TFScoreBar] = {
            "H1":  TFScoreBar("H1",  40, COLOR_TF_H1),
            "M15": TFScoreBar("M15", 30, COLOR_TF_M15),
            "M5":  TFScoreBar("M5",  20, COLOR_TF_M5),
            "M1":  TFScoreBar("M1",  10, COLOR_TF_M1),
        }
        for i, (tf_key, bar) in enumerate(self._tf_bars.items()):
            row, col = divmod(i, 2)
            tf_grid.addWidget(bar, row, col)
        mtf_outer.addLayout(tf_grid)

        root.addWidget(mtf_group)

        # ── Active signal panel (5 strategy signals) ────────────────
        sig_group = QGroupBox("Aktif Sinyal Paneli")
        sig_outer = QVBoxLayout(sig_group)
        sig_outer.setContentsMargins(8, 14, 8, 8)
        sig_outer.setSpacing(4)

        badge_grid = QGridLayout()
        badge_grid.setSpacing(6)

        _signal_defs = [
            ("H1 Trend",       "H1 Trend"),
            ("M15 Yapısı",     "M15 Yapısı"),
            ("ATR Durumu",     "ATR Durumu"),
            ("Supertrend",     "Supertrend"),
            ("Likidite Sweep", "Likidite Sweep"),
        ]
        self._signal_labels: Dict[str, QLabel] = {}
        for col, (label, key) in enumerate(_signal_defs):
            title_lbl = QLabel(label)
            title_lbl.setAlignment(Qt.AlignCenter)
            title_lbl.setStyleSheet("color:#8ea0c8; font-size:10px;")
            badge_grid.addWidget(title_lbl, 0, col)

            val_lbl = QLabel("---")
            val_lbl.setAlignment(Qt.AlignCenter)
            val_lbl.setFixedHeight(28)
            val_lbl.setStyleSheet(
                "background-color:#1c2545; color:#8ea0c8; "
                "border:1px solid #2a3050; border-radius:4px; "
                "padding:2px 5px; font-size:12px;"
            )
            badge_grid.addWidget(val_lbl, 1, col)
            badge_grid.setColumnStretch(col, 1)
            self._signal_labels[key] = val_lbl

        sig_outer.addLayout(badge_grid)
        root.addWidget(sig_group)

        # ── Chart + Indicator panel ──────────────────────────────────
        ind_group = QGroupBox("İndikatör Durumu")
        ind_layout = QVBoxLayout(ind_group)
        ind_layout.setContentsMargins(6, 14, 6, 6)
        ind_layout.setSpacing(4)

        try:
            import pyqtgraph as pg
            pg.setConfigOptions(antialias=True)
            self._chart_plot = pg.PlotWidget()
            self._chart_plot.setFixedHeight(300)
            self._chart_plot.setBackground("#080e18")
            self._chart_plot.showGrid(x=False, y=True, alpha=0.25)
            self._chart_plot.getAxis("left").setPen(pg.mkPen(color="#2a3050"))
            self._chart_plot.getAxis("left").setTextPen(pg.mkPen(color="#6070a0"))
            self._chart_plot.getAxis("bottom").setStyle(showValues=False)
            self._chart_available = True
            ind_layout.addWidget(self._chart_plot)
        except Exception:
            self._chart_available = False
            _no_chart = QLabel("pyqtgraph kullanılamıyor — grafik devre dışı")
            _no_chart.setAlignment(Qt.AlignCenter)
            _no_chart.setFixedHeight(300)
            _no_chart.setStyleSheet("color:#505870; font-size:11px;")
            ind_layout.addWidget(_no_chart)

        self.lbl_chart_info = QLabel("H1 EMA50=---  EMA200=---  Supertrend=---  ATR=---")
        self.lbl_chart_info.setStyleSheet(
            "color:#8090a8; font-size:10px; padding:2px 4px; "
            "background-color:#0a1525; border:1px solid #2a3050; border-radius:3px;"
        )
        ind_layout.addWidget(self.lbl_chart_info)

        root.addWidget(ind_group)

        # ── Open positions table ─────────────────────────────────────
        pos_group = QGroupBox("Açık Pozisyonlar")
        pos_layout = QVBoxLayout(pos_group)
        pos_layout.setContentsMargins(6, 14, 6, 6)

        self.tbl_positions = QTableWidget(0, 8)
        self.tbl_positions.setHorizontalHeaderLabels(
            ["Ticket", "Tip", "Lot", "Giriş", "SL", "TP", "Kâr/Zarar", "Sinyal Skoru"]
        )
        hh = self.tbl_positions.horizontalHeader()
        hh.setStretchLastSection(True)
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tbl_positions.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_positions.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_positions.setAlternatingRowColors(True)
        self.tbl_positions.verticalHeader().setVisible(False)
        self.tbl_positions.setMinimumHeight(120)
        self.tbl_positions.setMaximumHeight(200)

        pos_layout.addWidget(self.tbl_positions)
        root.addWidget(pos_group)

        # ── Bottom status bar ────────────────────────────────────────
        status_bar = QHBoxLayout()
        status_bar.setSpacing(12)

        self.lbl_session_status = QLabel("Seans: --")
        self.lbl_session_status.setStyleSheet(
            "background-color:#0a1525; color:#8090a8; border:1px solid #2a3050; "
            "border-radius:4px; padding:3px 8px; font-size:11px;")

        self.lbl_cooldown_status = QLabel("Cooldown: Yok")
        self.lbl_cooldown_status.setStyleSheet(
            "background-color:#0a1525; color:#8090a8; border:1px solid #2a3050; "
            "border-radius:4px; padding:3px 8px; font-size:11px;")

        status_bar.addWidget(self.lbl_session_status)
        status_bar.addWidget(self.lbl_cooldown_status)
        status_bar.addStretch()
        root.addLayout(status_bar)
        root.addStretch()

    # ------------------------------------------------------------------
    # Public update slots
    # ------------------------------------------------------------------

    @pyqtSlot(dict)
    def update_status(self, data: dict):
        if not isinstance(data, dict):
            return
        try:
            price = float(data.get("current_price") or 0.0)
        except (TypeError, ValueError):
            price = 0.0
        if price != self._last_price and price > 0:
            self._last_price = price
            self._blink_timer.start(300)
            QTimer.singleShot(600, self._stop_blink)
        self.lbl_price.setText(f"{price:,.2f}" if price > 0 else "-----.-")

        def _safe_float(v, default=0.0):
            try:
                return float(v or default)
            except (TypeError, ValueError):
                return default

        self._set_acc("Balance",      f"${_safe_float(data.get('balance')):,.2f}")
        self._set_acc("Equity",       f"${_safe_float(data.get('equity')):,.2f}")
        self._set_acc("Margin",       f"${_safe_float(data.get('margin')):,.2f}")
        self._set_acc("Free Margin",  f"${_safe_float(data.get('free_margin')):,.2f}")

        try:
            daily = float(data.get("daily_pnl") or 0.0)
        except (TypeError, ValueError):
            daily = 0.0
        lbl   = self._acc_values.get("Daily PnL")
        if lbl:
            lbl.setText(f"${daily:+,.2f}")
            color = COLOR_PROFIT if daily >= 0 else COLOR_LOSS
            lbl.setStyleSheet(f"font-weight:bold; font-size:14px; color:{color};")

        positions = data.get("open_positions", [])
        self._set_acc("Open Positions", str(len(positions)))
        self._update_positions_table(positions)

    @pyqtSlot(dict)
    def update_signal(self, data: dict):
        if not isinstance(data, dict):
            return
        try:
            total_score = float(data.get("total_score") or data.get("strength") or 0)
        except (TypeError, ValueError):
            total_score = 0.0
        direction   = data.get("direction") or ""
        active      = data.get("active_signals", [])
        tf_scores   = data.get("timeframe_scores", {})
        session_boost  = bool(data.get("session_boost", False))
        scalping_signal = bool(data.get("scalping_signal", False))

        # Total score bar — clamp to 0-100
        total_score_clamped = max(0.0, min(100.0, total_score))
        self.total_score_bar.setValue(int(total_score_clamped))
        self.lbl_total_score.setText(f"{total_score_clamped:.1f}/100")
        self.lbl_signal_dir.setText(direction or "--")

        color = COLOR_NEUTRAL
        bias_text = "YÖN: NÖTR"
        if direction == "BUY":
            color = COLOR_PROFIT
            bias_text = "YÖN: BUY ▲"
        elif direction == "SELL":
            color = COLOR_LOSS
            bias_text = "YÖN: SELL ▼"
        self.lbl_signal_dir.setStyleSheet(
            f"border:1px solid {color}; border-radius:4px; padding:2px 4px; "
            f"font-weight:bold; font-size:11px; color:{color};"
        )
        self.lbl_trade_bias.setText(bias_text)
        self.lbl_trade_bias.setStyleSheet(
            f"background-color:#111827; color:{color}; border:1px solid {color}; "
            "border-radius:6px; padding:4px 10px; font-size:13px; font-weight:bold;"
        )

        # Per-TF bars — clamp scores to valid range
        for tf_key, bar in self._tf_bars.items():
            raw_score = float(tf_scores.get(tf_key, 0.0))
            clamped = max(0.0, min(bar._max, raw_score))
            bar.set_score(clamped)

        # Session/scalping badges
        self.lbl_session_boost.setVisible(session_boost)
        self.lbl_scalping.setVisible(scalping_signal)

        # 5-signal panel from strategy details
        details = data.get("details", {})
        if isinstance(details, dict):
            self._update_signal_panel(details)

    @pyqtSlot(bool)
    def update_connection(self, connected: bool):
        if connected:
            self.lbl_conn_status.setText("● CONNECTED")
            self.lbl_conn_status.setStyleSheet(
                f"color:{COLOR_PROFIT}; font-weight:bold; font-size:11px; "
                "background-color:transparent; border:none;")
        else:
            self.lbl_conn_status.setText("● DISCONNECTED")
            self.lbl_conn_status.setStyleSheet(
                f"color:{COLOR_LOSS}; font-weight:bold; font-size:11px; "
                "background-color:transparent; border:none;")

    @pyqtSlot(bool)
    def set_bot_running(self, running: bool):
        self.btn_start.setEnabled(not running)
        self.btn_stop.setEnabled(running)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _set_acc(self, key: str, value: str):
        lbl = self._acc_values.get(key)
        if lbl:
            lbl.setText(value)

    _BADGE_BUY  = ("background-color:#0e3520; color:#27ae60; border:1px solid #27ae60; "
                   "border-radius:4px; padding:2px 5px; font-size:12px; font-weight:bold;")
    _BADGE_SELL = ("background-color:#3a0c0c; color:#e74c3c; border:1px solid #e74c3c; "
                   "border-radius:4px; padding:2px 5px; font-size:12px; font-weight:bold;")
    _BADGE_WARN = ("background-color:#2a1a00; color:#ffaa00; border:1px solid #ffaa00; "
                   "border-radius:4px; padding:2px 5px; font-size:12px; font-weight:bold;")
    _BADGE_OFF  = ("background-color:#1c2545; color:#8ea0c8; border:1px solid #2a3050; "
                   "border-radius:4px; padding:2px 5px; font-size:12px;")

    def _update_signal_panel(self, details: dict):
        """Update the 5-signal panel widgets from strategy signal details."""
        def _set(key: str, text: str, style: str):
            lbl = self._signal_labels.get(key)
            if lbl:
                lbl.setText(text)
                lbl.setStyleSheet(style)

        # H1 Trend
        h1 = str(details.get("h1_trend") or "NONE")
        _set("H1 Trend", h1,
             self._BADGE_BUY if h1 == "BUY" else
             self._BADGE_SELL if h1 == "SELL" else self._BADGE_OFF)

        # M15 Yapısı
        m15 = str(details.get("m15_structure") or "NONE")
        _set("M15 Yapısı", m15,
             self._BADGE_BUY if m15 == "HH-HL" else
             self._BADGE_SELL if m15 == "LH-LL" else self._BADGE_OFF)

        # ATR Durumu
        atr_st = str(details.get("atr_status") or "NORMAL")
        atr_disp = {"NORMAL": "NORMAL", "HIGH": "YÜKSEK", "LOW": "DÜŞÜK"}.get(atr_st, atr_st)
        _set("ATR Durumu", atr_disp,
             self._BADGE_BUY if atr_st == "NORMAL" else
             self._BADGE_SELL if atr_st == "HIGH" else self._BADGE_WARN)

        # Supertrend (M5)
        st = str(details.get("supertrend") or "NONE")
        _set("Supertrend", st,
             self._BADGE_BUY if st == "BUY" else
             self._BADGE_SELL if st == "SELL" else self._BADGE_OFF)

        # Likidite Sweep
        has_sweep = bool(details.get("liquidity_sweep_detected") or details.get("liquidity_sweep"))
        _set("Likidite Sweep", "VAR" if has_sweep else "YOK",
             self._BADGE_WARN if has_sweep else self._BADGE_OFF)

    # ------------------------------------------------------------------
    # Chart refresh (every 3 s)
    # ------------------------------------------------------------------

    def _refresh_chart(self):
        """M5 son 100 mum candlestick grafiğini BotState'den çekip güncelle."""
        if not self._chart_available:
            return
        try:
            import pyqtgraph as pg
            import numpy as np
            import pandas as pd
            from ..bot_state import BotState

            chart_data = BotState.get().get_chart_data()
            if not chart_data or not chart_data.get("candles"):
                return

            candles = chart_data["candles"][-100:]
            n = len(candles)
            if n < 5:
                return

            xs      = list(range(n))
            opens   = np.array([float(c[1]) for c in candles])
            highs   = np.array([float(c[2]) for c in candles])
            lows    = np.array([float(c[3]) for c in candles])
            closes  = np.array([float(c[4]) for c in candles])

            self._chart_plot.clear()
            pw = self._chart_plot

            # ── Candlestick bars ──────────────────────────────────────
            bull_mask = closes >= opens
            bear_mask = ~bull_mask
            width = 0.6

            for mask, body_color, wick_color in (
                (bull_mask, "#27ae60", "#1e8449"),
                (bear_mask, "#e74c3c", "#c0392b"),
            ):
                if not mask.any():
                    continue
                idx_arr = np.where(mask)[0]
                o = opens[mask]; c = closes[mask]
                h = highs[mask]; lo = lows[mask]
                body_h = np.abs(c - o)
                body_y0 = np.minimum(o, c)
                pw.addItem(pg.BarGraphItem(
                    x=idx_arr, height=body_h, y0=body_y0,
                    width=width, brush=body_color,
                    pen=pg.mkPen(wick_color, width=1),
                ))
                for i, bx in enumerate(idx_arr):
                    pw.addItem(pg.PlotDataItem(
                        x=[bx, bx], y=[float(lo[i]), float(h[i])],
                        pen=pg.mkPen(wick_color, width=1),
                    ))

            # ── EMA50 (yellow) from chart_data ────────────────────────
            ema50_raw = chart_data.get("ema50", [])
            ema50_arr = np.array([
                v if (v is not None and not (isinstance(v, float) and math.isnan(v))) else float("nan")
                for v in ema50_raw[-n:]
            ])
            if not np.all(np.isnan(ema50_arr)):
                pw.addItem(pg.PlotDataItem(
                    x=xs, y=ema50_arr,
                    pen=pg.mkPen("#f0c040", width=1.5), name="EMA50",
                ))

            # ── EMA200 (white) — computed locally ─────────────────────
            if n >= 20:
                close_s = pd.Series(closes)
                ema200_arr = close_s.ewm(span=200, adjust=False).mean().values
                pw.addItem(pg.PlotDataItem(
                    x=xs, y=ema200_arr,
                    pen=pg.mkPen("#ffffff", width=1.5), name="EMA200",
                ))

            # ── Supertrend line (green=BUY, red=SELL) ─────────────────
            if n >= 30:
                try:
                    df_local = pd.DataFrame({
                        "open": opens, "high": highs, "low": lows, "close": closes
                    })
                    _atr_period = 10
                    _mult = 3.0
                    hl2 = (df_local["high"] + df_local["low"]) / 2.0
                    _hi  = df_local["high"]; _lo = df_local["low"]; _cl = df_local["close"]
                    _pc  = _cl.shift(1)
                    tr   = pd.concat([_hi - _lo, (_hi - _pc).abs(), (_lo - _pc).abs()], axis=1).max(axis=1)
                    atr_s = tr.ewm(alpha=1 / _atr_period, adjust=False).mean()
                    raw_upper = hl2 + _mult * atr_s
                    raw_lower = hl2 - _mult * atr_s
                    upper = raw_upper.copy(); lower = raw_lower.copy()
                    trend_dir = ["BUY"] * n
                    for i in range(1, n):
                        upper.iat[i] = (raw_upper.iloc[i]
                                        if raw_upper.iloc[i] < upper.iat[i - 1]
                                        or closes[i - 1] > upper.iat[i - 1]
                                        else upper.iat[i - 1])
                        lower.iat[i] = (raw_lower.iloc[i]
                                        if raw_lower.iloc[i] > lower.iat[i - 1]
                                        or closes[i - 1] < lower.iat[i - 1]
                                        else lower.iat[i - 1])
                        prev = trend_dir[i - 1]
                        if prev == "SELL" and closes[i] > upper.iat[i]:
                            trend_dir[i] = "BUY"
                        elif prev == "BUY" and closes[i] < lower.iat[i]:
                            trend_dir[i] = "SELL"
                        else:
                            trend_dir[i] = prev
                    st_line = np.where(
                        np.array(trend_dir) == "BUY",
                        lower.values, upper.values,
                    )
                    # Split into BUY/SELL segments for coloring
                    prev_dir = trend_dir[0]
                    seg_start = 0
                    for i in range(1, n + 1):
                        cur_dir = trend_dir[i] if i < n else None
                        if cur_dir != prev_dir or i == n:
                            color = "#27ae60" if prev_dir == "BUY" else "#e74c3c"
                            pw.addItem(pg.PlotDataItem(
                                x=list(range(seg_start, i)),
                                y=st_line[seg_start:i].tolist(),
                                pen=pg.mkPen(color, width=2),
                            ))
                            seg_start = i
                            prev_dir = cur_dir
                except Exception:
                    pass

            # ── Swing highs (red ▼) and swing lows (green ▲) ──────────
            if n >= 5:
                swing_h_xs, swing_h_ys = [], []
                swing_l_xs, swing_l_ys = [], []
                for i in range(1, n - 1):
                    if highs[i] > highs[i - 1] and highs[i] > highs[i + 1]:
                        swing_h_xs.append(i)
                        swing_h_ys.append(float(highs[i]))
                    if lows[i] < lows[i - 1] and lows[i] < lows[i + 1]:
                        swing_l_xs.append(i)
                        swing_l_ys.append(float(lows[i]))
                if swing_h_xs:
                    pw.addItem(pg.ScatterPlotItem(
                        x=swing_h_xs, y=swing_h_ys,
                        symbol="t1", size=8, brush="#e74c3c", pen=pg.mkPen(None),
                    ))
                if swing_l_xs:
                    pw.addItem(pg.ScatterPlotItem(
                        x=swing_l_xs, y=swing_l_ys,
                        symbol="t", size=8, brush="#27ae60", pen=pg.mkPen(None),
                    ))

            # ── Open position entry price line ────────────────────────
            positions_data = chart_data.get("positions", [])
            for pos in positions_data:
                ep = pos.get("price_open")
                if ep and float(ep) > 0:
                    pos_color = "#27ae60" if pos.get("type") == 0 else "#e74c3c"
                    line = pg.InfiniteLine(
                        pos=float(ep), angle=0,
                        pen=pg.mkPen(pos_color, width=1, style=Qt.DashLine),
                    )
                    pw.addItem(line)

            # ── Info line below chart ─────────────────────────────────
            last_signal = BotState.get().get_signal()
            sig_details = last_signal.get("details", {}) if isinstance(last_signal, dict) else {}
            h1_ema50_val = sig_details.get("h1_ema50") or ""
            ema200_val   = sig_details.get("ema200") or ""
            st_val       = sig_details.get("supertrend") or "---"
            atr_val      = last_signal.get("atr", "") if isinstance(last_signal, dict) else ""

            ema50_str  = f"{float(h1_ema50_val):.2f}" if h1_ema50_val else (
                f"{float(ema50_arr[-1]):.2f}" if not np.all(np.isnan(ema50_arr)) else "---")
            ema200_str = f"{float(ema200_val):.2f}" if ema200_val else (
                f"{float(ema200_arr[-1]):.2f}" if n >= 20 else "---")
            atr_str    = f"{float(atr_val):.4f}" if atr_val else "---"
            self.lbl_chart_info.setText(
                f"EMA50={ema50_str}  EMA200={ema200_str}  Supertrend={st_val}  ATR={atr_str}"
            )

        except Exception:
            pass

    def _update_positions_table(self, positions: List[Dict[str, Any]]):
        # Preserve scroll position during update
        vbar = self.tbl_positions.verticalScrollBar()
        scroll_val = vbar.value() if vbar else 0

        self.tbl_positions.setRowCount(0)
        for pos in positions:
            row = self.tbl_positions.rowCount()
            self.tbl_positions.insertRow(row)
            profit = pos.get("profit", 0.0)
            items = [
                str(pos.get("ticket", "")),
                "BUY" if pos.get("type") == 0 else "SELL",
                f"{pos.get('volume', 0):.2f}",
                f"{pos.get('price_open', 0):.2f}",
                f"{pos.get('sl', 0):.2f}",
                f"{pos.get('tp', 0):.2f}",
                f"{profit:+.2f}",
                "",
            ]
            for col, text in enumerate(items):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                if col == 6:
                    item.setForeground(
                        QColor(COLOR_PROFIT if profit >= 0 else COLOR_LOSS))
                self.tbl_positions.setItem(row, col, item)

        # Restore scroll position
        if not positions:
            self.tbl_positions.setRowCount(1)
            self.tbl_positions.setSpan(0, 0, 1, self.tbl_positions.columnCount())
            no_pos_item = QTableWidgetItem("Açık pozisyon yok")
            no_pos_item.setTextAlignment(Qt.AlignCenter)
            no_pos_item.setForeground(QColor("#8090a8"))
            self.tbl_positions.setItem(0, 0, no_pos_item)

        if vbar:
            vbar.setValue(scroll_val)

    def _refresh_positions_from_mt5(self):
        """Her 2 saniyede bir MT5'ten gerçek açık pozisyonları çek ve tabloyu güncelle."""
        if not (_MT5_LIB_AVAILABLE and _mt5_lib is not None):
            return
        try:
            raw = _mt5_lib.positions_get(symbol='GOLD')
            if raw is None:
                positions = []
            else:
                positions = [p._asdict() for p in raw]
            # Tablo satır sayısını ve içeriğini MT5 verisine göre güncelle
            self._sync_positions_table(positions)
            # Açık pozisyon sayısını da güncelle
            self._set_acc("Open Positions", str(len(positions)))
        except Exception:
            pass

    def _sync_positions_table(self, positions: List[Dict[str, Any]]):
        """
        Tablodaki satırları MT5'ten gelen listeyle senkronize et:
        - Tabloda olmayan ticket'ları tablodan sil
        - Tabloya yeni gelen ticket'ları ekle
        """
        # Mevcut tablodaki ticketları topla
        current_tickets: Dict[int, int] = {}  # ticket → row
        for row in range(self.tbl_positions.rowCount()):
            item = self.tbl_positions.item(row, 0)
            if item is None:
                continue
            try:
                ticket = int(item.text())
                current_tickets[ticket] = row
            except (ValueError, TypeError):
                pass

        mt5_tickets = {int(p["ticket"]): p for p in positions if p and "ticket" in p}

        # Tabloda olup MT5'te olmayan satırları kaldır (sondan başa doğru sil)
        rows_to_remove = sorted(
            [row for ticket, row in current_tickets.items() if ticket not in mt5_tickets],
            reverse=True
        )
        for row in rows_to_remove:
            self.tbl_positions.removeRow(row)

        # Tablodaki satırları güncelle ve yeni ticket'ları ekle
        # Tablo boşsa ve pozisyon yoksa "Açık pozisyon yok" mesajı göster
        if not mt5_tickets:
            self.tbl_positions.setRowCount(0)
            self.tbl_positions.setRowCount(1)
            self.tbl_positions.setSpan(0, 0, 1, self.tbl_positions.columnCount())
            no_pos_item = QTableWidgetItem("Açık pozisyon yok")
            no_pos_item.setTextAlignment(Qt.AlignCenter)
            no_pos_item.setForeground(QColor("#8090a8"))
            self.tbl_positions.setItem(0, 0, no_pos_item)
            return

        # Span temizle (önceden span varsa)
        self.tbl_positions.clearSpans()

        # Tablodaki satır sayısı değiştiyse yeniden oluştur
        # Önce mevcut ticket'ları güncelle, sonra yeni olanları ekle
        # Güncel tablo ticketlarını yeniden topla (remove sonrası değişti)
        current_tickets_now: Dict[int, int] = {}
        for row in range(self.tbl_positions.rowCount()):
            item = self.tbl_positions.item(row, 0)
            if item is None:
                continue
            try:
                ticket = int(item.text())
                current_tickets_now[ticket] = row
            except (ValueError, TypeError):
                pass

        from PyQt5.QtGui import QColor as _QColor
        from .styles import COLOR_PROFIT as _CP, COLOR_LOSS as _CL

        for ticket, pos in mt5_tickets.items():
            profit = float(pos.get("profit", 0.0) or 0.0)
            items_text = [
                str(ticket),
                "BUY" if pos.get("type") == 0 else "SELL",
                f"{pos.get('volume', 0):.2f}",
                f"{pos.get('price_open', 0):.2f}",
                f"{pos.get('sl', 0):.2f}",
                f"{pos.get('tp', 0):.2f}",
                f"{profit:+.2f}",
                "",
            ]
            if ticket in current_tickets_now:
                row = current_tickets_now[ticket]
            else:
                row = self.tbl_positions.rowCount()
                self.tbl_positions.insertRow(row)

            for col, text in enumerate(items_text):
                cell = QTableWidgetItem(text)
                cell.setTextAlignment(Qt.AlignCenter)
                if col == 6:
                    cell.setForeground(QColor(_CP if profit >= 0 else _CL))
                self.tbl_positions.setItem(row, col, cell)

    def _make_divider(self) -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color:#2a3050; margin:2px 0;")
        return line

    def _blink_price(self):
        self._blink_state = not self._blink_state
        color = "#f0c040" if self._blink_state else "#ffffff"
        self.lbl_price.setStyleSheet(
            f"font-size:40px; font-weight:bold; color:{color}; "
            "background-color:transparent; letter-spacing:1px;")

    def _stop_blink(self):
        self._blink_timer.stop()
        self.lbl_price.setStyleSheet(
            "font-size:40px; font-weight:bold; color:#f0c040; "
            "background-color:transparent; letter-spacing:1px;")
