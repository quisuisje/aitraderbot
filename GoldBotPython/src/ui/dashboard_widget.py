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

import logging
_logger = logging.getLogger(__name__)

try:
    import pyqtgraph as pg
    PYQTGRAPH_OK = True
except ImportError:
    pg = None  # type: ignore
    PYQTGRAPH_OK = False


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

        # ── Chart + Indicator panel ──────────────────────────────
        ind_group = QGroupBox("İndikatör Durumu")
        ind_layout = QVBoxLayout(ind_group)
        ind_layout.setContentsMargins(6, 14, 6, 6)
        ind_layout.setSpacing(4)

        # Crosshair state – populated on first _refresh_chart call
        self._crosshair_vlines: list = []
        self._crosshair_hline = None
        self._chart_mode = "none"  # "pyqtgraph" | "matplotlib" | "label"
        self._chart_available = False

        # ── Attempt 1: pyqtgraph ────────────────────────────────
        if PYQTGRAPH_OK:
            try:
                pg.setConfigOptions(antialias=True)

                # Debug: test bare PlotWidget creation to catch runtime errors early
                try:
                    _test_pw = pg.PlotWidget()
                    _test_pw.deleteLater()
                    _logger.debug("pg.PlotWidget() testi başarılı")
                except Exception as _e:
                    _logger.error("pg.PlotWidget() oluşturma hatası: %s", _e, exc_info=True)
                    raise

                self._chart_widget = pg.GraphicsLayoutWidget()
                self._chart_widget.setBackground("#0d1117")
                self._chart_widget.setMinimumHeight(540)

                # Title row
                self._chart_title = self._chart_widget.addLabel(
                    "GOLD M5  |  Loading...", row=0, col=0,
                    color="#f0c040", size="11pt", bold=True,
                )

                # Three stacked plots: main (price) / RSI / MACD
                self._plot_main = self._chart_widget.addPlot(row=1, col=0)
                self._plot_rsi  = self._chart_widget.addPlot(row=2, col=0)
                self._plot_macd = self._chart_widget.addPlot(row=3, col=0)

                # Vertical stretch 60 / 20 / 20
                self._chart_widget.ci.layout.setRowStretchFactor(0, 0)
                self._chart_widget.ci.layout.setRowStretchFactor(1, 3)
                self._chart_widget.ci.layout.setRowStretchFactor(2, 1)
                self._chart_widget.ci.layout.setRowStretchFactor(3, 1)

                # Set background on the container widget (PlotItem has no setBackground)
                self._chart_widget.setBackground("#0d1117")

                # Common styling for all panels
                for _plt in [self._plot_main, self._plot_rsi, self._plot_macd]:
                    _plt.showGrid(x=True, y=True, alpha=0.07)
                    _plt.hideAxis("left")
                    _plt.showAxis("right")
                    _plt.getAxis("right").setPen(pg.mkPen(color="#2a3050"))
                    _plt.getAxis("right").setTextPen(pg.mkPen(color="#6070a0"))
                    _plt.getAxis("bottom").setPen(pg.mkPen(color="#2a3050"))
                    _plt.getAxis("bottom").setTextPen(pg.mkPen(color="#6070a0"))
                    _plt.setContentsMargins(0, 0, 0, 0)

                # Only MACD panel shows time on X axis
                self._plot_main.getAxis("bottom").setStyle(showValues=False)
                self._plot_rsi.getAxis("bottom").setStyle(showValues=False)

                # Link X axes so all panels pan/zoom together
                self._plot_rsi.setXLink(self._plot_main)
                self._plot_macd.setXLink(self._plot_main)

                # Scene-wide mouse proxy for crosshair
                self._chart_proxy = pg.SignalProxy(
                    self._chart_widget.scene().sigMouseMoved,
                    rateLimit=60, slot=self._on_chart_mouse_moved,
                )

                self._chart_available = True
                self._chart_mode = "pyqtgraph"
                ind_layout.addWidget(self._chart_widget)
                _logger.info("pyqtgraph grafik başarıyla oluşturuldu")

            except Exception as _e:
                _logger.error("pyqtgraph grafik oluşturulamadı: %s", _e, exc_info=True)

        # ── Attempt 2: matplotlib fallback ──────────────────────
        if self._chart_mode == "none":
            try:
                import matplotlib
                matplotlib.use("Qt5Agg")
                from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
                from matplotlib.figure import Figure

                self._mpl_figure = Figure(facecolor="#0d1117", figsize=(8, 4))
                self._mpl_canvas = FigureCanvas(self._mpl_figure)
                self._mpl_canvas.setMinimumHeight(300)
                self._chart_available = True
                self._chart_mode = "matplotlib"
                ind_layout.addWidget(self._mpl_canvas)
                _logger.info("matplotlib grafik yedek olarak kullanılıyor")
            except Exception as _e:
                _logger.error("matplotlib grafik oluşturulamadı: %s", _e, exc_info=True)

        # ── Attempt 3: QLabel fallback ──────────────────────────
        if self._chart_mode == "none":
            self._chart_label = QLabel(
                "Grafik kütüphanesi yüklenemedi\n"
                "(pyqtgraph / matplotlib mevcut değil)\n\n"
                "EMA50=---  EMA200=---  RSI=---  MACD=---"
            )
            self._chart_label.setAlignment(Qt.AlignCenter)
            self._chart_label.setMinimumHeight(200)
            self._chart_label.setStyleSheet(
                "color:#8090a8; font-size:13px; "
                "background-color:#0d1117; border:1px solid #2a3050; border-radius:4px;"
            )
            ind_layout.addWidget(self._chart_label)
            self._chart_mode = "label"
            _logger.warning("Grafik kütüphanesi bulunamadı, QLabel modu kullanılıyor")

        self.lbl_chart_info = QLabel("GOLD M5  |  EMA50=---  EMA200=---  ST=---  RSI=---  MACD=---")
        self.lbl_chart_info.setStyleSheet(
            "color:#8090a8; font-size:10px; padding:2px 4px; "
            "background-color:#0a1525; border:1px solid #2a3050; border-radius:3px;"
        )
        ind_layout.addWidget(self.lbl_chart_info)

        extra_grid = QGridLayout()
        extra_grid.setHorizontalSpacing(10)
        extra_grid.setVerticalSpacing(4)

        def _make_row(row: int, title: str):
            name = QLabel(title)
            name.setStyleSheet("color:#8ea0c8; font-size:11px;")
            val = QLabel("---")
            val.setStyleSheet("color:#d8dde8; font-size:11px; font-weight:bold;")
            extra_grid.addWidget(name, row, 0)
            extra_grid.addWidget(val, row, 1)
            return val

        self.lbl_hma_direction = _make_row(0, "HMA Yönü")
        self.lbl_trend_box = _make_row(1, "Trend Kutusu")
        self.lbl_potential_top = _make_row(2, "Potansiyel Tepe")
        self.lbl_potential_bottom = _make_row(3, "Potansiyel Dip")
        self.lbl_pivot_high = _make_row(4, "Pivot High")
        self.lbl_pivot_low = _make_row(5, "Pivot Low")

        ind_layout.addLayout(extra_grid)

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
        self._update_indicator_status(data, details if isinstance(details, dict) else {})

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

    def _update_indicator_status(self, data: dict, details: dict):
        def _pick(key: str, alt: str = ""):
            if key in details:
                return details.get(key)
            if alt and alt in details:
                return details.get(alt)
            if key in data:
                return data.get(key)
            if alt and alt in data:
                return data.get(alt)
            return None

        hma = str(_pick("hma_direction", "hma_dir") or "NÖTR").upper()
        if hma in ("UP", "BUY"):
            self.lbl_hma_direction.setText("UP")
            self.lbl_hma_direction.setStyleSheet("color:#27ae60; font-size:11px; font-weight:bold;")
        elif hma in ("DOWN", "SELL"):
            self.lbl_hma_direction.setText("DOWN")
            self.lbl_hma_direction.setStyleSheet("color:#e74c3c; font-size:11px; font-weight:bold;")
        else:
            self.lbl_hma_direction.setText("NÖTR")
            self.lbl_hma_direction.setStyleSheet("color:#8ea0c8; font-size:11px; font-weight:bold;")

        trend_box = str(_pick("trend_box", "trend_zone") or "RANGE").upper()
        if trend_box in ("UP TREND", "UP_TREND", "UP"):
            self.lbl_trend_box.setText("UP TREND")
            self.lbl_trend_box.setStyleSheet("color:#27ae60; font-size:11px; font-weight:bold;")
        elif trend_box in ("DOWN TREND", "DOWN_TREND", "DOWN"):
            self.lbl_trend_box.setText("DOWN TREND")
            self.lbl_trend_box.setStyleSheet("color:#e74c3c; font-size:11px; font-weight:bold;")
        else:
            self.lbl_trend_box.setText("RANGE")
            self.lbl_trend_box.setStyleSheet("color:#8ea0c8; font-size:11px; font-weight:bold;")

        pot_top = bool(_pick("potential_top", "is_potential_top"))
        self.lbl_potential_top.setText("VAR" if pot_top else "YOK")
        self.lbl_potential_top.setStyleSheet(
            "color:#e74c3c; font-size:11px; font-weight:bold;" if pot_top
            else "color:#8ea0c8; font-size:11px; font-weight:bold;"
        )

        pot_bottom = bool(_pick("potential_bottom", "is_potential_bottom"))
        self.lbl_potential_bottom.setText("VAR" if pot_bottom else "YOK")
        self.lbl_potential_bottom.setStyleSheet(
            "color:#27ae60; font-size:11px; font-weight:bold;" if pot_bottom
            else "color:#8ea0c8; font-size:11px; font-weight:bold;"
        )

        def _fmt_price(v) -> str:
            try:
                fv = float(v)
                return f"{fv:,.2f}"
            except (TypeError, ValueError):
                return "---"

        self.lbl_pivot_high.setText(_fmt_price(_pick("pivot_high", "last_pivot_high")))
        self.lbl_pivot_low.setText(_fmt_price(_pick("pivot_low", "last_pivot_low")))

    # ------------------------------------------------------------------
    # Chart refresh (every 3 s)
    # ------------------------------------------------------------------

    def _refresh_chart(self):
        """M5 son 100 mum: Candlestick + EMA + Supertrend + BB / RSI / MACD. Her 3 sn."""
        if self._chart_mode == "pyqtgraph":
            self._refresh_chart_pyqtgraph()
        elif self._chart_mode == "matplotlib":
            self._refresh_chart_matplotlib()
        elif self._chart_mode == "label":
            self._refresh_chart_label()

    def _refresh_chart_pyqtgraph(self):
        """pyqtgraph modu: tam interaktif grafik."""
        try:
            import numpy as np
            import pandas as pd
            from datetime import datetime
            from ..bot_state import BotState

            chart_data = BotState.get().get_chart_data()
            if not chart_data or not chart_data.get("candles"):
                return

            candles = chart_data["candles"][-100:]
            n = len(candles)
            if n < 5:
                return

            xs     = np.arange(n, dtype=float)
            times  = [c[0] for c in candles]
            opens  = np.array([float(c[1]) for c in candles])
            highs  = np.array([float(c[2]) for c in candles])
            lows   = np.array([float(c[3]) for c in candles])
            closes = np.array([float(c[4]) for c in candles])

            # ── Direction / title ─────────────────────────────────────
            last_signal = BotState.get().get_signal()
            direction   = ""
            if isinstance(last_signal, dict):
                direction = last_signal.get("direction") or ""
            last_close  = closes[-1]
            dir_str = "\u25b2 BUY" if direction == "BUY" else ("\u25bc SELL" if direction == "SELL" else "N\u00d6TR")
            self._chart_title.setText(f"GOLD M5  |  {last_close:.2f}  |  {dir_str}")

            # ── Indicator calculations ────────────────────────────────
            close_s = pd.Series(closes)

            # EMA50
            ema50_raw = chart_data.get("ema50", [])
            if ema50_raw and len(ema50_raw) >= n:
                ema50 = np.array([
                    v if (v is not None and not (isinstance(v, float) and math.isnan(v))) else float("nan")
                    for v in ema50_raw[-n:]
                ], dtype=float)
            else:
                ema50 = close_s.ewm(span=50, adjust=False).mean().values

            # EMA200
            ema200 = close_s.ewm(span=200, adjust=False).mean().values

            # Bollinger Bands (20, 2σ)
            bb_mid   = close_s.rolling(20).mean()
            bb_std   = close_s.rolling(20).std()
            bb_upper = (bb_mid + 2.0 * bb_std).values
            bb_lower = (bb_mid - 2.0 * bb_std).values

            # RSI (14)
            delta    = close_s.diff()
            avg_gain = delta.clip(lower=0).ewm(com=13, adjust=False).mean()
            avg_loss = (-delta).clip(lower=0).ewm(com=13, adjust=False).mean()
            rs       = avg_gain / avg_loss.replace(0, float("nan"))
            rsi      = (100 - 100 / (1 + rs)).values

            # MACD (12, 26, 9)
            ema12     = close_s.ewm(span=12, adjust=False).mean()
            ema26     = close_s.ewm(span=26, adjust=False).mean()
            macd      = (ema12 - ema26).values
            macd_sig  = pd.Series(macd).ewm(span=9, adjust=False).mean().values
            macd_hist = macd - macd_sig

            # Supertrend (ATR 10, mult 3)
            st_line   = np.full(n, float("nan"))
            trend_dir = ["NONE"] * n
            if n >= 10:
                try:
                    hl2   = (highs + lows) / 2.0
                    _hi   = pd.Series(highs); _lo = pd.Series(lows); _cl = pd.Series(closes)
                    tr    = pd.concat([_hi - _lo, (_hi - _cl.shift(1)).abs(),
                                       (_lo - _cl.shift(1)).abs()], axis=1).max(axis=1)
                    atr_s = tr.ewm(alpha=1 / 10, adjust=False).mean()
                    ru    = (hl2 + 3.0 * atr_s).copy()
                    rl    = (hl2 - 3.0 * atr_s).copy()
                    up    = ru.copy(); lo = rl.copy()
                    trend_dir[0] = "BUY"
                    for i in range(1, n):
                        up.iat[i] = ru.iloc[i] if ru.iloc[i] < up.iat[i-1] or closes[i-1] > up.iat[i-1] else up.iat[i-1]
                        lo.iat[i] = rl.iloc[i] if rl.iloc[i] > lo.iat[i-1] or closes[i-1] < lo.iat[i-1] else lo.iat[i-1]
                        prev = trend_dir[i-1]
                        if   prev == "SELL" and closes[i] > up.iat[i]:  trend_dir[i] = "BUY"
                        elif prev == "BUY"  and closes[i] < lo.iat[i]:  trend_dir[i] = "SELL"
                        else:                                             trend_dir[i] = prev
                    st_line = np.where(np.array(trend_dir) == "BUY", lo.values, up.values)
                except Exception:
                    pass

            # ── Clear all panels ──────────────────────────────────────
            self._plot_main.clear()
            self._plot_rsi.clear()
            self._plot_macd.clear()
            pm    = self._plot_main
            pr    = self._plot_rsi
            pmacd = self._plot_macd

            # ── Rebuild crosshair lines (cleared above) ───────────────
            self._crosshair_vlines = []
            for _plt in [pm, pr, pmacd]:
                _vl = pg.InfiniteLine(angle=90, movable=False,
                                      pen=pg.mkPen("#ffffff", width=1, style=Qt.DashLine))
                _plt.addItem(_vl, ignoreBounds=True)
                self._crosshair_vlines.append(_vl)
            self._crosshair_hline = pg.InfiniteLine(angle=0, movable=False,
                                                     pen=pg.mkPen("#ffffff", width=1, style=Qt.DashLine))
            pm.addItem(self._crosshair_hline, ignoreBounds=True)

            # ── Static RSI reference lines ────────────────────────────
            for _lvl, _col, _w in [(70, "#e74c3c", 1), (30, "#27ae60", 1), (50, "#ffffff", 0.5)]:
                pr.addItem(pg.InfiniteLine(pos=_lvl, angle=0, movable=False,
                                           pen=pg.mkPen(_col, width=_w, style=Qt.DashLine)))
            _rsi_rgn = pg.LinearRegionItem(
                values=(30, 70), orientation="horizontal",
                brush=pg.mkBrush(100, 100, 100, 22), movable=False,
            )
            _rsi_rgn.setZValue(-10)
            pr.addItem(_rsi_rgn)
            pr.setYRange(0, 100, padding=0.05)

            # ── Static MACD zero line ─────────────────────────────────
            pmacd.addItem(pg.InfiniteLine(pos=0, angle=0, movable=False,
                                          pen=pg.mkPen("#ffffff", width=1, style=Qt.DashLine)))

            # ── Bollinger Bands ───────────────────────────────────────
            _vbb = ~(np.isnan(bb_upper) | np.isnan(bb_lower))
            if _vbb.any():
                _bx = xs[_vbb]
                _bu_item = pg.PlotDataItem(x=_bx, y=bb_upper[_vbb])
                _bl_item = pg.PlotDataItem(x=_bx, y=bb_lower[_vbb])
                _bb_fill = pg.FillBetweenItem(_bu_item, _bl_item,
                                              brush=pg.mkBrush(30, 100, 200, 18))
                pm.addItem(_bb_fill)
                _bb_pen = pg.mkPen("#3080d0", width=1, style=Qt.DashLine)
                pm.addItem(pg.PlotDataItem(x=_bx, y=bb_upper[_vbb], pen=_bb_pen))
                pm.addItem(pg.PlotDataItem(x=_bx, y=bb_lower[_vbb], pen=_bb_pen))

            # ── EMA50 (yellow, w=2) ───────────────────────────────────
            _ve50 = ~np.isnan(ema50)
            if _ve50.any():
                pm.addItem(pg.PlotDataItem(x=xs[_ve50], y=ema50[_ve50],
                                           pen=pg.mkPen("#f0c040", width=2)))

            # ── EMA200 (white, w=2) ───────────────────────────────────
            _ve200 = ~np.isnan(ema200)
            if _ve200.any():
                pm.addItem(pg.PlotDataItem(x=xs[_ve200], y=ema200[_ve200],
                                           pen=pg.mkPen("#ffffff", width=2)))

            # ── Supertrend (green BUY / red SELL segments) ────────────
            seg_s = 0
            for i in range(1, n + 1):
                cur = trend_dir[i] if i < n else None
                if cur != trend_dir[seg_s] or i == n:
                    d = trend_dir[seg_s]
                    if d in ("BUY", "SELL"):
                        _col = "#26a69a" if d == "BUY" else "#ef5350"
                        _sy  = st_line[seg_s:i]
                        if not np.all(np.isnan(_sy)):
                            pm.addItem(pg.PlotDataItem(x=xs[seg_s:i], y=_sy,
                                                       pen=pg.mkPen(_col, width=2.5)))
                    seg_s = i

            # ── Candlestick bars (efficient pair-based wicks) ─────────
            bull = closes >= opens
            bear = ~bull
            _bw  = 0.6
            for _mask, _bcol, _wcol in (
                (bull, "#26a69a", "#26a69a"),
                (bear, "#ef5350", "#ef5350"),
            ):
                if not _mask.any():
                    continue
                _idx = xs[_mask]
                _o = opens[_mask]; _c = closes[_mask]
                _h = highs[_mask]; _l = lows[_mask]
                # Body
                pm.addItem(pg.BarGraphItem(
                    x=_idx, height=np.abs(_c - _o), y0=np.minimum(_o, _c),
                    width=_bw, brush=_bcol, pen=pg.mkPen(_wcol, width=0.5),
                ))
                # Wick (pairs: lo[i]→hi[i])
                _wn = len(_idx)
                _wx = np.repeat(_idx, 2)
                _wy = np.empty(_wn * 2)
                _wy[0::2] = _l; _wy[1::2] = _h
                pm.addItem(pg.PlotDataItem(x=_wx, y=_wy, connect="pairs",
                                           pen=pg.mkPen(_wcol, width=1)))

            # ── Current-price dashed line + tag ──────────────────────
            pm.addItem(pg.InfiniteLine(pos=last_close, angle=0, movable=False,
                                       pen=pg.mkPen("#f0c040", width=1, style=Qt.DotLine)))
            _ptag = pg.TextItem(text=f" {last_close:.2f} ", color="#000000",
                                anchor=(0.0, 0.5), fill=pg.mkBrush("#f0c040"))
            _ptag.setPos(n + 0.3, last_close)
            pm.addItem(_ptag)

            # ── Open-position entry lines ─────────────────────────────
            for pos in chart_data.get("positions", []):
                ep = pos.get("price_open")
                if ep and float(ep) > 0:
                    _pc = "#26a69a" if pos.get("type") == 0 else "#ef5350"
                    pm.addItem(pg.InfiniteLine(
                        pos=float(ep), angle=0, movable=False,
                        pen=pg.mkPen(_pc, width=1, style=Qt.DashLine),
                    ))

            # X range with right margin for price tag
            pm.setXRange(-0.5, n + 2.5, padding=0)

            # ── RSI panel data ────────────────────────────────────────
            _vr = ~np.isnan(rsi)
            if _vr.any():
                pr.addItem(pg.PlotDataItem(x=xs[_vr], y=rsi[_vr],
                                           pen=pg.mkPen("#9b59b6", width=2)))
            _rsi_now = float(rsi[-1]) if not np.isnan(rsi[-1]) else float("nan")
            _rsi_col = "#e74c3c" if _rsi_now > 70 else ("#26a69a" if _rsi_now < 30 else "#ffffff")
            _rsi_lbl = pg.TextItem(
                text=f"RSI  {_rsi_now:.1f}" if not math.isnan(_rsi_now) else "RSI  --",
                color=_rsi_col, anchor=(1, 0),
            )
            _rsi_lbl.setPos(n - 1, 97)
            pr.addItem(_rsi_lbl)
            pr.setYRange(0, 100, padding=0.05)

            # ── MACD panel data ───────────────────────────────────────
            _pos_m = macd_hist >= 0
            _neg_m = macd_hist < 0
            if _pos_m.any():
                pmacd.addItem(pg.BarGraphItem(
                    x=xs[_pos_m], height=macd_hist[_pos_m], y0=0,
                    width=0.8, brush="#26a69a", pen=pg.mkPen(None),
                ))
            if _neg_m.any():
                pmacd.addItem(pg.BarGraphItem(
                    x=xs[_neg_m], height=-macd_hist[_neg_m], y0=macd_hist[_neg_m],
                    width=0.8, brush="#ef5350", pen=pg.mkPen(None),
                ))
            _vm = ~np.isnan(macd)
            if _vm.any():
                pmacd.addItem(pg.PlotDataItem(x=xs[_vm], y=macd[_vm],
                                              pen=pg.mkPen("#2196f3", width=1.5)))
            _vs = ~np.isnan(macd_sig)
            if _vs.any():
                pmacd.addItem(pg.PlotDataItem(x=xs[_vs], y=macd_sig[_vs],
                                              pen=pg.mkPen("#ff9800", width=1.5)))

            _macd_now = float(macd[-1])    if not np.isnan(macd[-1])     else float("nan")
            _sig_now  = float(macd_sig[-1]) if not np.isnan(macd_sig[-1]) else float("nan")
            _macd_ymax = float(np.nanmax(np.abs(macd_hist))) if not np.all(np.isnan(macd_hist)) else 0.0001
            _ml = pg.TextItem(
                text=(f"MACD {_macd_now:.4f}  Sig {_sig_now:.4f}"
                      if not math.isnan(_macd_now) else "MACD  --"),
                color="#2196f3", anchor=(1, 0),
            )
            _ml.setPos(n - 1, _macd_ymax)
            pmacd.addItem(_ml)

            # ── X-axis time ticks on MACD ─────────────────────────────
            try:
                _sp = max(1, n // 8)
                _ticks = [(i, datetime.utcfromtimestamp(times[i]).strftime("%H:%M"))
                          for i in range(0, n, _sp)]
                pmacd.getAxis("bottom").setTicks([_ticks])
            except Exception:
                pass

            # ── Info bar ──────────────────────────────────────────────
            _e50_s  = f"{ema50[-1]:.2f}"  if not np.isnan(ema50[-1])  else "---"
            _e200_s = f"{ema200[-1]:.2f}" if not np.isnan(ema200[-1]) else "---"
            _st_s   = trend_dir[-1] if trend_dir[-1] != "NONE" else "---"
            _rsi_s  = f"{_rsi_now:.1f}"  if not math.isnan(_rsi_now)  else "---"
            _macd_s = f"{_macd_now:.4f}" if not math.isnan(_macd_now) else "---"
            self.lbl_chart_info.setText(
                f"GOLD M5  |  EMA50={_e50_s}  EMA200={_e200_s}  "
                f"ST={_st_s}  RSI={_rsi_s}  MACD={_macd_s}"
            )

        except Exception as _e:
            _logger.error("pyqtgraph grafik güncelleme hatası: %s", _e, exc_info=True)

    def _refresh_chart_matplotlib(self):
        """matplotlib modu: basit kapanış + EMA çizgi grafiği."""
        try:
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

            closes = np.array([float(c[4]) for c in candles])
            close_s = pd.Series(closes)
            ema50  = close_s.ewm(span=50,  adjust=False).mean().values
            ema200 = close_s.ewm(span=200, adjust=False).mean().values

            fig = self._mpl_figure
            fig.clear()
            ax = fig.add_subplot(111, facecolor="#0d1117")
            ax.plot(closes, color="#d8dde8", linewidth=1,   label="Kapanış")
            ax.plot(ema50,  color="#f0c040", linewidth=1.5, label="EMA50")
            ax.plot(ema200, color="#ffffff", linewidth=1.5, label="EMA200")
            ax.legend(loc="upper left", fontsize=8,
                      facecolor="#0d1117", edgecolor="#2a3050", labelcolor="#d8dde8")
            ax.tick_params(colors="#6070a0", labelsize=8)
            for spine in ax.spines.values():
                spine.set_edgecolor("#2a3050")
            fig.patch.set_facecolor("#0d1117")
            fig.tight_layout(pad=0.5)
            self._mpl_canvas.draw_idle()

            self.lbl_chart_info.setText(
                f"GOLD M5  |  Close={closes[-1]:.2f}  "
                f"EMA50={ema50[-1]:.2f}  EMA200={ema200[-1]:.2f}"
            )
        except Exception as _e:
            _logger.error("matplotlib grafik güncelleme hatası: %s", _e, exc_info=True)

    def _refresh_chart_label(self):
        """QLabel modu: sadece hesaplanan değerleri metin olarak göster."""
        try:
            import numpy as np
            import pandas as pd
            from ..bot_state import BotState

            chart_data = BotState.get().get_chart_data()
            if not chart_data or not chart_data.get("candles"):
                return
            candles = chart_data["candles"][-100:]
            if len(candles) < 5:
                return

            closes = np.array([float(c[4]) for c in candles])
            close_s = pd.Series(closes)
            ema50  = close_s.ewm(span=50,  adjust=False).mean().values
            ema200 = close_s.ewm(span=200, adjust=False).mean().values

            delta    = close_s.diff()
            avg_gain = delta.clip(lower=0).ewm(com=13, adjust=False).mean()
            avg_loss = (-delta).clip(lower=0).ewm(com=13, adjust=False).mean()
            rs       = avg_gain / avg_loss.replace(0, float("nan"))
            rsi      = (100 - 100 / (1 + rs)).values

            self._chart_label.setText(
                f"GOLD M5\n\n"
                f"Kapanış:  {closes[-1]:.2f}\n"
                f"EMA50:    {ema50[-1]:.2f}\n"
                f"EMA200:   {ema200[-1]:.2f}\n"
                f"RSI(14):  {rsi[-1]:.1f}"
            )
            self.lbl_chart_info.setText(
                f"GOLD M5  |  EMA50={ema50[-1]:.2f}  EMA200={ema200[-1]:.2f}  "
                f"RSI={rsi[-1]:.1f}  MACD=---"
            )
        except Exception as _e:
            _logger.error("label grafik güncelleme hatası: %s", _e, exc_info=True)

    def _on_chart_mouse_moved(self, evt):
        """Crosshair: tüm panellerde aynı anda dikey çizgi, ana panelde yatay çizgi."""
        if not self._chart_available or not self._crosshair_vlines:
            return
        pos = evt[0]
        for _plt, _vl in zip(
            [self._plot_main, self._plot_rsi, self._plot_macd],
            self._crosshair_vlines,
        ):
            if _plt.sceneBoundingRect().contains(pos):
                mp = _plt.getViewBox().mapSceneToView(pos)
                for _v in self._crosshair_vlines:
                    _v.setPos(mp.x())
                if self._crosshair_hline is not None:
                    self._crosshair_hline.setPos(mp.y())
                break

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
