"""
Log / Analysis widget for GoldBotPython.

Panels:
1. Canlı Log — renkli, filtrelenebilir log konsolu
2. İşlem Geçmişi — bot/manuel renk ayrımlı işlem tablosu
3. İstatistikler — performans metrikleri
4. PnL Grafikleri — equity eğrisi + günlük PnL
5. Fiyat Grafiği — mum grafiği + 5 indikatör
"""
from __future__ import annotations

import gc
import logging
import os
import subprocess
import sys
from datetime import datetime
from typing import List, Dict, Any

_log = logging.getLogger("LogWidget")

from PyQt5.QtCore import Qt, pyqtSlot, QTimer, QThread, pyqtSignal
from PyQt5.QtGui import QColor, QFont
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit,
    QTableWidget, QTableWidgetItem, QGroupBox, QSplitter,
    QPushButton, QTabWidget, QGridLayout, QSizePolicy, QHeaderView,
    QFrame,
)

try:
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.figure import Figure
    import matplotlib.patches as mpatches
    import matplotlib.gridspec as gridspec
    import matplotlib.pyplot as plt
    import numpy as np
    MATPLOTLIB = True
except ImportError:
    MATPLOTLIB = False


class _CandleDataWorker(QThread):
    """Arka planda mum grafiği verisini hazırlar (UI thread'ini bloklamaz)."""
    data_ready = pyqtSignal(dict)

    def __init__(self, chart_data: dict, parent=None):
        super().__init__(parent)
        self._chart_data = chart_data

    def run(self):
        cd = self._chart_data
        candles = cd.get("candles", [])
        if len(candles) < 5:
            return
        candles = candles[-100:]
        n = len(candles)
        xs = list(range(n))

        def _to_arr(lst):
            if not lst:
                return []
            sliced = lst[-n:] if len(lst) >= n else lst
            return [
                v if (v is not None and not (isinstance(v, float) and v != v))
                else float("nan")
                for v in sliced
            ]

        processed = {
            "candles":     candles,
            "n":           n,
            "xs":          xs,
            "opens":       [c[1] for c in candles],
            "highs":       [c[2] for c in candles],
            "lows":        [c[3] for c in candles],
            "closes":      [c[4] for c in candles],
            "bb_upper":    _to_arr(cd.get("bb_upper", [])),
            "bb_mid":      _to_arr(cd.get("bb_mid",   [])),
            "bb_lower":    _to_arr(cd.get("bb_lower", [])),
            "ema9":        _to_arr(cd.get("ema9",     [])),
            "ema21":       _to_arr(cd.get("ema21",    [])),
            "ema50":       _to_arr(cd.get("ema50",    [])),
            "rsi":         _to_arr(cd.get("rsi",      [])),
            "macd_line":   _to_arr(cd.get("macd_line",   [])),
            "macd_signal": _to_arr(cd.get("macd_signal", [])),
            "macd_hist":   _to_arr(cd.get("macd_hist",   [])),
            "stoch_k":     _to_arr(cd.get("stoch_k", [])),
            "stoch_d":     _to_arr(cd.get("stoch_d", [])),
            "cci":         _to_arr(cd.get("cci",     [])),
            "atr":         _to_arr(cd.get("atr",     [])),
            "positions":   cd.get("positions", []),
            "signal":      cd.get("signal", {}),
            "timeframe":   cd.get("timeframe", ""),
        }
        self.data_ready.emit(processed)


from .styles import COLOR_PROFIT, COLOR_LOSS, COLOR_NEUTRAL, COLOR_BG_WIDGET

# Log level → (HTML color, icon)
_LEVEL_STYLE: Dict[str, tuple] = {
    "INFO":    ("#4fc3f7", "📊"),
    "WARNING": ("#ffd54f", "⚠️"),
    "ERROR":   ("#ef5350", "❌"),
    "DEBUG":   ("#78909c", "🔹"),
    "TRADE":   ("#66bb6a", "✅"),
    "TRADE_LOSS": ("#ef5350", "❌"),
}

# Log filter levels
_FILTER_ALL   = "ALL"
_FILTER_TRADE = "TRADE"
_FILTER_ERROR = "ERROR"
_FILTER_INFO  = "INFO"


class MatplotlibChart(QWidget):
    """Reusable matplotlib canvas widget."""

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        if MATPLOTLIB:
            self.fig    = Figure(figsize=(8, 4), facecolor="#080e18")
            self.fig.subplots_adjust(left=0.1, right=0.95, top=0.92, bottom=0.12)
            self.canvas = FigureCanvas(self.fig)
            self.ax     = self.fig.add_subplot(111)
            self._style_axes()
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(self.canvas)
        else:
            layout = QVBoxLayout(self)
            lbl = QLabel("matplotlib kurulu değil – grafikler kullanılamıyor")
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet("color:#505870; font-size:11px;")
            layout.addWidget(lbl)

    def _style_axes(self):
        if not MATPLOTLIB:
            return
        self.ax.set_facecolor("#080e18")
        for spine in self.ax.spines.values():
            spine.set_color("#2a3050")
        self.ax.tick_params(colors="#6070a0", labelsize=9)
        self.ax.yaxis.label.set_color("#6070a0")
        self.ax.xaxis.label.set_color("#6070a0")
        self.ax.title.set_color("#e94560")
        self.ax.title.set_fontsize(11)

    def draw_equity(self, equity_data: List[Dict[str, Any]]):
        if not MATPLOTLIB or not equity_data:
            return
        self.ax.cla()
        self._style_axes()
        times  = list(range(len(equity_data)))
        values = [d["equity"] for d in equity_data]
        color  = COLOR_PROFIT if values[-1] >= 0 else COLOR_LOSS
        self.ax.plot(times, values, color=color, linewidth=2.0)
        self.ax.fill_between(times, values, 0, color=color, alpha=0.15)
        self.ax.set_title("Equity Eğrisi", fontsize=13, fontweight="bold")
        self.ax.set_xlabel("İşlem Sayısı", fontsize=10)
        self.ax.set_ylabel("Kümülatif PnL ($)", fontsize=10)
        self.ax.axhline(0, color="#2a3050", linewidth=0.8, linestyle="--")
        self.canvas.draw()

    def draw_daily_pnl(self, pnl_data: List[Dict[str, Any]]):
        if not MATPLOTLIB or not pnl_data:
            return
        self.ax.cla()
        self._style_axes()
        pnl_data = list(reversed(pnl_data))
        days   = [d["day"][-5:] for d in pnl_data]
        values = [d["pnl"] for d in pnl_data]
        colors = [COLOR_PROFIT if v >= 0 else COLOR_LOSS for v in values]
        self.ax.bar(days, values, color=colors, width=0.65)
        self.ax.set_title("Günlük PnL (Son 30 Gün)", fontsize=13, fontweight="bold")
        self.ax.set_xlabel("Tarih", fontsize=10)
        self.ax.set_ylabel("PnL ($)", fontsize=10)
        self.ax.axhline(0, color="#2a3050", linewidth=0.8)
        self.fig.autofmt_xdate(rotation=45)
        self.canvas.draw()


class LogWidget(QWidget):
    """Kayıt ve analiz paneli."""

    MAX_LOG_LINES = 1000

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self._candle_tf = "M5"
        self._tf_btns: Dict[str, QPushButton] = {}
        self._log_filter = _FILTER_ALL
        self._log_entries: List[tuple] = []   # (level, message, html)
        self._filter_btns: Dict[str, QPushButton] = {}
        self._build_ui()

        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh_analytics)
        self._refresh_timer.start(15_000)

        self._candle_update_count = 0
        self._candle_worker = None

        self._candle_timer = QTimer(self)
        self._candle_timer.timeout.connect(self._refresh_candle_chart)
        self._candle_timer.start(15_000)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        tabs = QTabWidget()
        tabs.addTab(self._build_log_tab(),     "📋  Canlı Log")
        tabs.addTab(self._build_history_tab(), "📈  İşlem Geçmişi")
        tabs.addTab(self._build_stats_tab(),   "📊  İstatistikler")
        tabs.addTab(self._build_charts_tab(),  "📉  PnL Grafikleri")
        tabs.addTab(self._build_candle_tab(),  "🕯  Fiyat Grafiği")
        root.addWidget(tabs)

    # ── Canlı log ────────────────────────────────────────────────────

    def _build_log_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        # ── Toolbar ──
        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        # Filter buttons
        filter_label = QLabel("Filtre:")
        filter_label.setStyleSheet("color:#5a6888; font-size:11px;")
        toolbar.addWidget(filter_label)

        for filt in (_FILTER_ALL, _FILTER_TRADE, _FILTER_ERROR, _FILTER_INFO):
            btn = QPushButton(filt)
            btn.setCheckable(True)
            btn.setChecked(filt == _FILTER_ALL)
            btn.setFixedHeight(30)
            btn.setMinimumWidth(70)
            btn.setStyleSheet(self._filter_btn_style(filt == _FILTER_ALL))
            btn.clicked.connect(lambda checked, f=filt: self._set_log_filter(f))
            self._filter_btns[filt] = btn
            toolbar.addWidget(btn)

        toolbar.addStretch()

        # Open log file button
        btn_open_log = QPushButton("📂 Log Dosyası")
        btn_open_log.setFixedHeight(30)
        btn_open_log.setMinimumWidth(120)
        btn_open_log.clicked.connect(self._open_log_file)
        toolbar.addWidget(btn_open_log)

        # Clear button
        btn_clear = QPushButton("🗑 Temizle")
        btn_clear.setFixedHeight(30)
        btn_clear.setMinimumWidth(90)
        btn_clear.clicked.connect(self._clear_log)
        toolbar.addWidget(btn_clear)

        lay.addLayout(toolbar)

        # ── Log console ──
        self.log_console = QTextEdit()
        self.log_console.setReadOnly(True)
        self.log_console.setFont(QFont("Consolas", 11))
        self.log_console.setStyleSheet(
            "QTextEdit{"
            "background:#060b14; color:#b0bac8;"
            "border:1px solid #1e2a3e; border-radius:6px;"
            "padding:4px;"
            "}"
        )
        lay.addWidget(self.log_console)
        return w

    def _filter_btn_style(self, active: bool) -> str:
        if active:
            return (
                "QPushButton{background:#e94560;color:#fff;"
                "border:1px solid #e94560;border-radius:5px;"
                "font-size:11px;font-weight:bold;padding:4px 10px;}"
                "QPushButton:hover{background:#ff6080;}"
            )
        return (
            "QPushButton{background:#1c2030;color:#7888a0;"
            "border:1px solid #2a3050;border-radius:5px;"
            "font-size:11px;padding:4px 10px;}"
            "QPushButton:hover{background:#242840;color:#d8dde8;}"
            "QPushButton:checked{background:#e94560;color:#fff;border-color:#e94560;}"
        )

    # ── İşlem geçmişi ────────────────────────────────────────────────

    def _build_history_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        # Legend row
        legend = QHBoxLayout()
        lbl_bot = QLabel("🤖 Bot İşlemi")
        lbl_bot.setStyleSheet(
            "color:#4fc3f7; font-size:11px; background:#0a1525;"
            "border:1px solid #1e3050; border-radius:4px; padding:3px 8px;"
        )
        lbl_manual = QLabel("👤 Manuel İşlem")
        lbl_manual.setStyleSheet(
            "color:#ffd54f; font-size:11px; background:#1a1500;"
            "border:1px solid #3a3000; border-radius:4px; padding:3px 8px;"
        )
        legend.addWidget(lbl_bot)
        legend.addWidget(lbl_manual)
        legend.addStretch()

        btn_refresh = QPushButton("⟳ Yenile")
        btn_refresh.setFixedHeight(30)
        btn_refresh.setMinimumWidth(90)
        btn_refresh.clicked.connect(self._refresh_history)
        legend.addWidget(btn_refresh)
        lay.addLayout(legend)

        cols = ["Ticket", "Kaynak", "Yön", "Lot", "Açılış", "Kapanış",
                "Giriş $", "Çıkış $", "Kâr", "Net PnL", "Sinyaller"]
        self.tbl_history = QTableWidget(0, len(cols))
        self.tbl_history.setHorizontalHeaderLabels(cols)
        hh = self.tbl_history.horizontalHeader()
        hh.setStretchLastSection(True)
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tbl_history.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_history.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_history.setAlternatingRowColors(True)
        self.tbl_history.verticalHeader().setVisible(False)
        self.tbl_history.setShowGrid(True)
        self.tbl_history.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
        lay.addWidget(self.tbl_history)
        return w

    # ── İstatistikler ────────────────────────────────────────────────

    def _build_stats_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(14)

        grp = QGroupBox("Performans Metrikleri")
        grid = QGridLayout(grp)
        grid.setSpacing(14)
        grid.setContentsMargins(16, 20, 16, 16)

        metrics = [
            ("Toplam İşlem",   "lbl_total"),
            ("Kazanma Oranı",  "lbl_winrate"),
            ("Profit Factor",  "lbl_pf"),
            ("Maks. Drawdown", "lbl_maxdd"),
            ("Brüt Kâr",       "lbl_gross_profit"),
            ("Brüt Zarar",     "lbl_gross_loss"),
            ("Net Kâr",        "lbl_net_profit"),
            ("Sharpe Oranı",   "lbl_sharpe"),
        ]
        self._stat_labels: Dict[str, QLabel] = {}
        for i, (name, attr) in enumerate(metrics):
            row, col = divmod(i, 2)
            name_lbl = QLabel(f"{name}:")
            name_lbl.setStyleSheet(
                "color:#5a6888; font-size:11px; font-family:'Segoe UI';"
            )
            name_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            name_lbl.setWordWrap(True)
            val_lbl = QLabel("---")
            val_lbl.setStyleSheet(
                "font-size:15px; font-weight:bold; color:#d8dde8;"
                "font-family:'Segoe UI';"
            )
            val_lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            val_lbl.setWordWrap(True)
            self._stat_labels[attr] = val_lbl
            grid.addWidget(name_lbl, row, col * 2,     Qt.AlignRight)
            grid.addWidget(val_lbl,  row, col * 2 + 1, Qt.AlignLeft)
            grid.setColumnStretch(col * 2 + 1, 1)

        lay.addWidget(grp)

        btn_refresh = QPushButton("⟳ İstatistikleri Yenile")
        btn_refresh.setFixedHeight(36)
        btn_refresh.setMinimumWidth(180)
        btn_refresh.clicked.connect(self._refresh_stats)
        lay.addWidget(btn_refresh, alignment=Qt.AlignHCenter)
        lay.addStretch()
        return w

    # ── Grafikler ────────────────────────────────────────────────────

    def _build_charts_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        splitter = QSplitter(Qt.Vertical)
        self.equity_chart = MatplotlibChart("Equity Eğrisi")
        self.pnl_chart    = MatplotlibChart("Günlük PnL")
        splitter.addWidget(self.equity_chart)
        splitter.addWidget(self.pnl_chart)
        splitter.setSizes([400, 250])
        lay.addWidget(splitter, stretch=1)

        btn_refresh = QPushButton("⟳ Grafikleri Yenile")
        btn_refresh.setFixedHeight(34)
        btn_refresh.setMinimumWidth(160)
        btn_refresh.clicked.connect(self._refresh_charts)
        lay.addWidget(btn_refresh, alignment=Qt.AlignHCenter)
        return w

    # ── Fiyat Grafiği ────────────────────────────────────────────────

    def _build_candle_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        tf_label = QLabel("Zaman Dilimi:")
        tf_label.setStyleSheet("color:#5a6888; font-size:11px;")
        btn_row.addWidget(tf_label)
        for tf in ("M1", "M5", "M15", "H1"):
            b = QPushButton(tf)
            b.setFixedSize(44, 28)
            b.setCheckable(True)
            b.setChecked(tf == "M5")
            b.setStyleSheet(
                "QPushButton{background:#1c2030;color:#8892b0;"
                "border:1px solid #2a3050;border-radius:5px;"
                "font-size:11px;font-weight:bold;}"
                "QPushButton:checked{background:#f0b429;color:#111;"
                "border-color:#f0b429;}"
                "QPushButton:hover{background:#242840;}"
            )
            b.clicked.connect(lambda checked, t=tf: self._set_candle_tf(t))
            self._tf_btns[tf] = b
            btn_row.addWidget(b)

        btn_row.addStretch()
        btn_refresh_candle = QPushButton("⟳ Yenile")
        btn_refresh_candle.setFixedHeight(28)
        btn_refresh_candle.setMinimumWidth(80)
        btn_refresh_candle.clicked.connect(self._refresh_candle_chart)
        btn_row.addWidget(btn_refresh_candle)
        lay.addLayout(btn_row)

        if MATPLOTLIB:
            self.candle_fig = Figure(figsize=(10, 12), facecolor="#0a0d14",
                                     tight_layout=False)
            try:
                self.candle_fig.set_layout_engine("none")
            except AttributeError:
                pass
            gs = gridspec.GridSpec(6, 1,
                                   height_ratios=[4, 1.2, 1.2, 1.2, 1.2, 1.0],
                                   hspace=0.04, figure=self.candle_fig)
            self.candle_ax    = self.candle_fig.add_subplot(gs[0])
            self.candle_rsi   = self.candle_fig.add_subplot(gs[1], sharex=self.candle_ax)
            self.candle_macd  = self.candle_fig.add_subplot(gs[2], sharex=self.candle_ax)
            self.candle_stoch = self.candle_fig.add_subplot(gs[3], sharex=self.candle_ax)
            self.candle_cci   = self.candle_fig.add_subplot(gs[4], sharex=self.candle_ax)
            self.candle_atr   = self.candle_fig.add_subplot(gs[5], sharex=self.candle_ax)
            for ax in [self.candle_ax, self.candle_rsi, self.candle_macd,
                       self.candle_stoch, self.candle_cci, self.candle_atr]:
                ax.set_facecolor("#0a0d14")
                for sp in ax.spines.values():
                    sp.set_color("#1e2438")
                ax.tick_params(colors="#3a4560", labelsize=8)
            self.candle_canvas = FigureCanvas(self.candle_fig)
            lay.addWidget(self.candle_canvas, stretch=1)
        else:
            lbl = QLabel("matplotlib kurulu değil — grafik kullanılamıyor")
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet("color:#505870; font-size:11px;")
            lay.addWidget(lbl)
        return w

    def _set_candle_tf(self, tf: str):
        self._candle_tf = tf
        for t, btn in self._tf_btns.items():
            btn.setChecked(t == tf)
        try:
            from ..bot_state import BotState
            BotState.get().set_chart_timeframe(tf)
        except Exception as exc:
            _log.warning(f"set_chart_timeframe hatası ({tf}): {exc}")
        self._refresh_candle_chart()

    # ------------------------------------------------------------------
    # Public slots
    # ------------------------------------------------------------------

    @pyqtSlot(str, str)
    def append_log(self, level: str, message: str):
        """Renkli log satırı ekle, filtre uygula."""
        # Detect trade events for special banners
        level_key = level.upper()
        is_trade_open  = "TRADE OPENED" in message.upper() or (
            level_key == "INFO" and (
                "BUY AÇILDI" in message or "SELL AÇILDI" in message or
                "ORDER OPENED" in message.upper() or
                ("BUY" in message and "lots" in message and "ticket=" in message) or
                ("SELL" in message and "lots" in message and "ticket=" in message)
            )
        )
        is_trade_close = "TRADE CLOSED" in message.upper() or "TRADE KAPANDI" in message

        # Determine effective level for styling
        if is_trade_open:
            effective_level = "TRADE"
        elif is_trade_close:
            profit = 0.0
            if "profit=" in message:
                try:
                    profit = float(message.split("profit=")[-1].split()[0].rstrip(","))
                except (ValueError, IndexError):
                    pass
            elif "net=" in message:
                try:
                    profit = float(message.split("net=")[-1].split()[0].rstrip(","))
                except (ValueError, IndexError):
                    pass
            effective_level = "TRADE" if profit >= 0 else "TRADE_LOSS"
        else:
            effective_level = level_key

        timestamp = datetime.now().strftime("%H:%M:%S")
        color, icon = _LEVEL_STYLE.get(effective_level, ("#c0c8d8", "📋"))

        # Build HTML for normal log line
        if is_trade_open:
            # Extract direction and details
            direction = "BUY" if "BUY" in message else "SELL"
            lots_str = ""
            price_str = ""
            try:
                if "lots=" in message:
                    lots_str = message.split("lots=")[1].split()[0].rstrip(",")
                if "price=" in message:
                    price_str = message.split("price=")[1].split()[0].rstrip(",")
            except IndexError:
                pass
            dir_color = "#2ecc71" if direction == "BUY" else "#e74c3c"
            dir_icon  = "🟢" if direction == "BUY" else "🔴"
            banner_text = f"{dir_icon} {direction} AÇILDI"
            if lots_str:
                banner_text += f" — {lots_str} lot"
            if price_str:
                banner_text += f" @ {price_str}"
            html = (
                f'<div style="background:#0a1e0a;border-left:4px solid {dir_color};'
                f'padding:6px 10px;margin:3px 0;border-radius:4px;">'
                f'<span style="color:#363e58;">[{timestamp}]</span> '
                f'<span style="color:{dir_color};font-size:13px;font-weight:bold;">'
                f'{banner_text}</span>'
                f'<br><span style="color:#607060;font-size:10px;">{message}</span>'
                f'</div>'
            )
        elif is_trade_close:
            profit = 0.0
            if "profit=" in message:
                try:
                    profit = float(message.split("profit=")[-1].split()[0].rstrip(","))
                except (ValueError, IndexError):
                    pass
            elif "net=" in message:
                try:
                    profit = float(message.split("net=")[-1].split()[0].rstrip(","))
                except (ValueError, IndexError):
                    pass
            p_color = "#2ecc71" if profit >= 0 else "#e74c3c"
            p_icon  = "✅" if profit >= 0 else "❌"
            p_sign  = "+" if profit >= 0 else ""
            html = (
                f'<div style="background:{"#0a1e0a" if profit >= 0 else "#1e0a0a"};'
                f'border-left:4px solid {p_color};padding:6px 10px;margin:3px 0;'
                f'border-radius:4px;">'
                f'<span style="color:#363e58;">[{timestamp}]</span> '
                f'<span style="color:{p_color};font-size:14px;font-weight:bold;">'
                f'{p_icon} {p_sign}${profit:.2f}</span>'
                f'<br><span style="color:#607060;font-size:10px;">{message}</span>'
                f'</div>'
            )
        elif effective_level == "ERROR":
            # Big red banner for errors — especially [Tick] Strategy error: etc.
            html = (
                f'<div style="background:#1e0808;border-left:4px solid #ef5350;'
                f'padding:6px 10px;margin:3px 0;border-radius:4px;">'
                f'<span style="color:#555;">[{timestamp}]</span> '
                f'<span style="color:#ef5350;font-size:13px;font-weight:bold;">'
                f'❌ HATA</span> '
                f'<span style="color:#ef5350;font-size:12px;font-weight:bold;">'
                f'{message}</span>'
                f'</div>'
            )
        elif effective_level == "WARNING":
            # Yellow highlighted warning row
            html = (
                f'<div style="background:#1a1500;border-left:3px solid #ffd54f;'
                f'padding:5px 10px;margin:2px 0;border-radius:3px;">'
                f'<span style="color:#555;">[{timestamp}]</span> '
                f'<span style="color:#ffd54f;font-size:11px;font-weight:bold;">'
                f'⚠️ UYARI</span> '
                f'<span style="color:#ffd54f;">{message}</span>'
                f'</div>'
            )
        else:
            html = (
                f'<span style="color:#2a3050;">[{timestamp}]</span> '
                f'<span style="color:{color};font-size:10px;">{icon} {level_key}</span> '
                f'<span style="color:{color};">{message}</span>'
            )

        # Store entry for filter
        self._log_entries.append((effective_level, message, html))

        # Trim stored entries
        if len(self._log_entries) > self.MAX_LOG_LINES:
            self._log_entries = self._log_entries[-self.MAX_LOG_LINES:]

        # Show only if passes current filter
        if self._passes_filter(effective_level):
            self.log_console.append(html)
            # Trim visible lines
            doc = self.log_console.document()
            while doc.blockCount() > self.MAX_LOG_LINES:
                cursor = self.log_console.textCursor()
                cursor.movePosition(cursor.Start)
                cursor.select(cursor.BlockUnderCursor)
                cursor.removeSelectedText()
                cursor.deleteChar()
            # Auto-scroll
            sb = self.log_console.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _passes_filter(self, level: str) -> bool:
        if self._log_filter == _FILTER_ALL:
            return True
        if self._log_filter == _FILTER_TRADE:
            return level in ("TRADE", "TRADE_LOSS")
        if self._log_filter == _FILTER_ERROR:
            return level in ("ERROR", "CRITICAL", "WARNING")
        if self._log_filter == _FILTER_INFO:
            return level in ("INFO", "WARNING", "DEBUG")
        return True

    def _set_log_filter(self, filt: str):
        self._log_filter = filt
        # Update button styles
        for f, btn in self._filter_btns.items():
            btn.setChecked(f == filt)
            btn.setStyleSheet(self._filter_btn_style(f == filt))
        # Redraw log console with filter
        self.log_console.clear()
        for eff_level, _, html in self._log_entries:
            if self._passes_filter(eff_level):
                self.log_console.append(html)
        sb = self.log_console.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _clear_log(self):
        self.log_console.clear()
        self._log_entries.clear()

    def _open_log_file(self):
        """Open the log file in the default system text editor."""
        try:
            from ..logger import _DEFAULT_LOG_FILE
            log_path = _DEFAULT_LOG_FILE
        except ImportError:
            log_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                "logs", "goldbot.log"
            )
        if not os.path.exists(log_path):
            return
        if sys.platform.startswith("win"):
            os.startfile(log_path)
        elif sys.platform.startswith("darwin"):
            subprocess.Popen(["open", log_path])
        else:
            subprocess.Popen(["xdg-open", log_path])

    @pyqtSlot(dict)
    def on_trade_closed(self, trade: dict):
        self._refresh_history()
        self._refresh_stats()
        self._refresh_charts()

    # ------------------------------------------------------------------
    # Refresh helpers
    # ------------------------------------------------------------------

    def _refresh_analytics(self):
        self._refresh_stats()
        self._refresh_charts()

    def _refresh_history(self):
        try:
            trades = self.db.get_trades(limit=300)
        except Exception as exc:
            _log.error(f"İşlem geçmişi yüklenemedi: {exc}")
            trades = []
        self.tbl_history.setRowCount(0)
        for trade in trades:
            row = self.tbl_history.rowCount()
            self.tbl_history.insertRow(row)
            net = trade.get("net_profit", 0.0)
            direction_raw = trade.get("direction", "")
            direction_tr  = "AL" if direction_raw == "BUY" else ("SAT" if direction_raw == "SELL" else direction_raw)
            source = str(trade.get("source", "bot") or "bot").lower()
            source_label = "🤖 Bot" if source == "bot" else "👤 Manuel"
            values = [
                str(trade.get("ticket", "")),
                source_label,
                direction_tr,
                f"{trade.get('lots', 0):.2f}",
                str(trade.get("open_time",  ""))[:19],
                str(trade.get("close_time", ""))[:19],
                f"{trade.get('open_price',  0):.2f}",
                f"{trade.get('close_price', 0):.2f}",
                f"{trade.get('profit', 0):+.2f}",
                f"{net:+.2f}",
                trade.get("active_signals", ""),
            ]
            # Row background color based on source
            row_bg_bot    = QColor("#0a1020")
            row_bg_manual = QColor("#1a1500")
            row_bg = row_bg_bot if source == "bot" else row_bg_manual

            for col, text in enumerate(values):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                item.setBackground(row_bg)
                if col == 1:  # Source column
                    src_color = QColor("#4fc3f7") if source == "bot" else QColor("#ffd54f")
                    item.setForeground(src_color)
                if col == 9:  # Net PnL column
                    item.setForeground(
                        QColor(COLOR_PROFIT if net >= 0 else COLOR_LOSS))
                self.tbl_history.setItem(row, col, item)

    def _refresh_stats(self):
        try:
            stats = self.db.get_performance_stats()
        except Exception as exc:
            _log.error(f"Performans istatistikleri yüklenemedi: {exc}")
            stats = {}
        self._stat_labels["lbl_total"].setText(str(stats.get("total_trades", 0)))

        wr = stats.get("win_rate", 0.0)
        self._stat_labels["lbl_winrate"].setText(f"{wr:.1f}%")
        self._stat_labels["lbl_winrate"].setStyleSheet(
            f"font-size:15px; font-weight:bold; font-family:'Segoe UI';"
            f"color:{'#27ae60' if wr >= 50 else '#e74c3c'};"
        )

        pf = stats.get("profit_factor", 0.0)
        self._stat_labels["lbl_pf"].setText(
            f"{pf:.2f}" if pf != float("inf") else "∞"
        )
        self._stat_labels["lbl_pf"].setStyleSheet(
            f"font-size:15px; font-weight:bold; font-family:'Segoe UI';"
            f"color:{'#27ae60' if pf >= 1.5 else '#e74c3c'};"
        )

        dd = stats.get("max_drawdown", 0.0)
        self._stat_labels["lbl_maxdd"].setText(f"{dd:.2f}%")
        self._stat_labels["lbl_maxdd"].setStyleSheet(
            f"font-size:15px; font-weight:bold; font-family:'Segoe UI';"
            f"color:{'#e74c3c' if dd > 10 else '#27ae60'};"
        )

        gp = stats.get("gross_profit", 0.0)
        self._stat_labels["lbl_gross_profit"].setText(f"${gp:,.2f}")
        self._stat_labels["lbl_gross_profit"].setStyleSheet(
            "font-size:15px; font-weight:bold; font-family:'Segoe UI'; color:#27ae60;")

        gl = stats.get("gross_loss", 0.0)
        self._stat_labels["lbl_gross_loss"].setText(f"${gl:,.2f}")
        self._stat_labels["lbl_gross_loss"].setStyleSheet(
            "font-size:15px; font-weight:bold; font-family:'Segoe UI'; color:#e74c3c;")

        np_ = stats.get("net_profit", 0.0)
        self._stat_labels["lbl_net_profit"].setText(f"${np_:+,.2f}")
        self._stat_labels["lbl_net_profit"].setStyleSheet(
            f"font-size:15px; font-weight:bold; font-family:'Segoe UI';"
            f"color:{'#27ae60' if np_ >= 0 else '#e74c3c'};"
        )

        sr = stats.get("sharpe_ratio", 0.0)
        self._stat_labels["lbl_sharpe"].setText(f"{sr:.2f}")
        self._stat_labels["lbl_sharpe"].setStyleSheet(
            f"font-size:15px; font-weight:bold; font-family:'Segoe UI';"
            f"color:{'#27ae60' if sr >= 1.0 else '#a0a0c0'};"
        )

    def _refresh_charts(self):
        try:
            equity_data = self.db.get_equity_curve()
        except Exception as exc:
            _log.error(f"Equity eğrisi verisi yüklenemedi: {exc}")
            equity_data = []
        try:
            pnl_data = self.db.get_daily_pnl(days=30)
        except Exception as exc:
            _log.error(f"Günlük PnL verisi yüklenemedi: {exc}")
            pnl_data = []
        if equity_data:
            self.equity_chart.draw_equity(equity_data)
        if pnl_data:
            self.pnl_chart.draw_daily_pnl(pnl_data)

    def _refresh_candle_chart(self):
        if not MATPLOTLIB:
            return
        if self._candle_worker is not None and self._candle_worker.isRunning():
            return
        try:
            from ..bot_state import BotState
            chart_data = BotState.get().get_chart_data()
            if chart_data and chart_data.get("candles"):
                self._candle_worker = _CandleDataWorker(chart_data, self)
                self._candle_worker.data_ready.connect(self._on_candle_data_ready)
                self._candle_worker.start()
        except Exception as exc:
            _log.error(f"Mum grafiği verisi hazırlanamadı: {exc}")

    @pyqtSlot(dict)
    def _on_candle_data_ready(self, processed: dict):
        self._draw_candle_chart(processed)

    def _draw_candle_chart(self, cd: dict):
        if not MATPLOTLIB:
            return

        candles = cd.get("candles", [])
        if len(candles) < 5:
            return

        import datetime as _dt

        n        = cd.get("n",      len(candles))
        xs       = cd.get("xs",     list(range(n)))
        opens    = cd.get("opens",  [c[1] for c in candles])
        highs    = cd.get("highs",  [c[2] for c in candles])
        lows     = cd.get("lows",   [c[3] for c in candles])
        closes   = cd.get("closes", [c[4] for c in candles])

        def last_valid(arr):
            for v in reversed(arr):
                if v is not None and not (isinstance(v, float) and v != v):
                    return v
            return None

        bb_upper = cd.get("bb_upper", [])
        bb_mid   = cd.get("bb_mid",   [])
        bb_lower = cd.get("bb_lower", [])
        ema9     = cd.get("ema9",     [])
        ema21    = cd.get("ema21",    [])
        ema50    = cd.get("ema50",    [])
        rsi_vals = cd.get("rsi",      [])
        ml       = cd.get("macd_line",   [])
        ms_vals  = cd.get("macd_signal", [])
        mh       = cd.get("macd_hist",   [])
        stoch_k  = cd.get("stoch_k", [])
        stoch_d  = cd.get("stoch_d", [])
        cci_vals = cd.get("cci",     [])
        atr_vals = cd.get("atr",     [])
        positions = cd.get("positions", [])

        self._candle_update_count += 1
        if self._candle_update_count % 10 == 0:
            gc.collect()

        def _style(ax, label=None):
            ax.cla()
            ax.set_facecolor("#0a0d14")
            for sp in ax.spines.values():
                sp.set_color("#1e2438")
            ax.tick_params(colors="#3a4560", labelsize=8)
            if label:
                ax.set_ylabel(label, color="#3a4560", fontsize=8)
            ax.tick_params(labelbottom=False)

        # ─ Price chart ─
        ax = self.candle_ax
        _style(ax, "Fiyat ($)")

        if len(bb_upper) == n and len(bb_lower) == n:
            ax.fill_between(xs, bb_upper, bb_lower, color='#505aaa', alpha=0.07)
            ax.plot(xs, bb_upper, color='#6068cc', linewidth=0.8, alpha=0.7)
            ax.plot(xs, bb_mid,   color='#6068cc', linewidth=0.6, alpha=0.4, linestyle='--')
            ax.plot(xs, bb_lower, color='#6068cc', linewidth=0.8, alpha=0.7)

        if len(ema50) == n: ax.plot(xs, ema50, color='#ff9632', linewidth=1.2, alpha=0.85)
        if len(ema21) == n: ax.plot(xs, ema21, color='#64b4ff', linewidth=1.2, alpha=0.85)
        if len(ema9)  == n: ax.plot(xs, ema9,  color='#50e6b4', linewidth=1.2, alpha=0.85)

        for i in range(n):
            bull = closes[i] >= opens[i]
            col = '#2ecc71' if bull else '#e74c3c'
            ax.vlines(i, lows[i], highs[i], colors=col, linewidth=0.8)
            body_bot = min(opens[i], closes[i])
            body_h   = abs(closes[i] - opens[i])
            ax.bar(i, max(body_h, 0.001), 0.6, bottom=body_bot, color=col)

        try:
            from ..bot_state import BotState
            sig = BotState.get().get_signal()
            if sig and sig.get("direction") in ("BUY", "SELL"):
                is_buy = sig["direction"] == "BUY"
                score  = sig.get("score", 0)
                arrow_price = lows[n-1] * 0.9998 if is_buy else highs[n-1] * 1.0002
                ax.annotate(
                    f"{'▲ BUY' if is_buy else '▼ SELL'}\n{score:.0f}",
                    xy=(n-1, highs[n-1] if not is_buy else lows[n-1]),
                    xytext=(n-1, arrow_price),
                    color='#2ecc71' if is_buy else '#e74c3c',
                    fontsize=8, ha='center', fontweight='bold',
                )
        except Exception as exc:
            _log.warning(f"Sinyal ok çizimi başarısız: {exc}")

        for pos in positions:
            entry = pos.get("price_open", 0)
            sl    = pos.get("sl", 0)
            tp    = pos.get("tp", 0)
            is_buy = (pos.get("type", 0) == 0)
            base_col = '#2ecc71' if is_buy else '#e74c3c'
            if entry:
                ax.axhline(entry, color=base_col, linewidth=1.0, linestyle='-', alpha=0.7)
                ax.text(n - 1, entry, f" {'▲' if is_buy else '▼'} {entry:.2f}",
                        color=base_col, fontsize=7, va='center', ha='right')
            if sl and sl > 0:
                ax.axhline(sl, color='#e74c3c', linewidth=0.7, linestyle='--', alpha=0.5)
                ax.text(0, sl, f" SL {sl:.2f}", color='#e74c3c', fontsize=7, va='bottom')
            if tp and tp > 0:
                ax.axhline(tp, color='#2ecc71', linewidth=0.7, linestyle='--', alpha=0.5)
                ax.text(0, tp, f" TP {tp:.2f}", color='#2ecc71', fontsize=7, va='bottom')

        ax.set_xlim(-0.5, n - 0.5)
        tf_label = cd.get("timeframe", self._candle_tf)
        handles = [
            mpatches.Patch(color='#50e6b4', label='EMA9'),
            mpatches.Patch(color='#64b4ff', label='EMA21'),
            mpatches.Patch(color='#ff9632', label='EMA50'),
            mpatches.Patch(color='#6068cc', label='BB'),
        ]
        ax.set_title(f"XAUUSD {tf_label} — Son {n} Bar", color="#8892b0", fontsize=9, pad=2)
        ax.legend(handles=handles, loc='upper left', fontsize=7,
                  facecolor='#0d1220', edgecolor='#1e2438', labelcolor='white',
                  framealpha=0.8)

        # ─ RSI ─
        ax2 = self.candle_rsi
        _style(ax2)
        if len(rsi_vals) == n:
            ax2.plot(xs, rsi_vals, color='#b07aff', linewidth=1.2)
        ax2.axhline(70, color='#e74c3c', linewidth=0.5, linestyle='--', alpha=0.6)
        ax2.axhline(30, color='#2ecc71', linewidth=0.5, linestyle='--', alpha=0.6)
        ax2.axhline(50, color='#404060', linewidth=0.4, linestyle='--', alpha=0.4)
        ax2.set_ylim(0, 100)
        cur = last_valid(rsi_vals)
        ax2.set_ylabel(f"RSI {'%.1f' % cur if cur is not None else ''}", color="#b07aff", fontsize=8)

        # ─ MACD ─
        ax3 = self.candle_macd
        _style(ax3)
        if len(mh) == n:
            colors_h = ['#2ecc71' if (v == v and v >= 0) else '#e74c3c' for v in mh]
            ax3.bar(xs, mh, color=colors_h, alpha=0.6, width=0.7)
        if len(ml) == n: ax3.plot(xs, ml, color='#3b82f6', linewidth=1.2)
        if len(ms_vals) == n: ax3.plot(xs, ms_vals, color='#f97316', linewidth=0.9)
        ax3.axhline(0, color='#404060', linewidth=0.4)
        cur = last_valid(mh)
        ax3.set_ylabel(f"MACD {'%.4f' % cur if cur is not None else ''}", color="#3b82f6", fontsize=8)

        # ─ Stochastic ─
        ax4 = self.candle_stoch
        _style(ax4)
        if len(stoch_k) == n:
            ax4.plot(xs, stoch_k, color='#f0b429', linewidth=1.2)
        if len(stoch_d) == n:
            ax4.plot(xs, stoch_d, color='#ff6b6b', linewidth=0.9)
        ax4.axhline(80, color='#e74c3c', linewidth=0.5, linestyle='--', alpha=0.5)
        ax4.axhline(20, color='#2ecc71', linewidth=0.5, linestyle='--', alpha=0.5)
        ax4.axhline(50, color='#404060', linewidth=0.4, linestyle='--', alpha=0.3)
        ax4.set_ylim(0, 100)
        curK = last_valid(stoch_k); curD = last_valid(stoch_d)
        lbl_s = "Stoch"
        if curK is not None: lbl_s += f" K:{curK:.1f}"
        if curD is not None: lbl_s += f" D:{curD:.1f}"
        ax4.set_ylabel(lbl_s, color="#f0b429", fontsize=8)

        # ─ CCI ─
        ax5 = self.candle_cci
        _style(ax5)
        if len(cci_vals) == n:
            ax5.plot(xs, cci_vals, color='#64d8ff', linewidth=1.2)
        ax5.axhline(100,  color='#e74c3c', linewidth=0.5, linestyle='--', alpha=0.5)
        ax5.axhline(-100, color='#2ecc71', linewidth=0.5, linestyle='--', alpha=0.5)
        ax5.axhline(0,    color='#404060', linewidth=0.4, linestyle='--', alpha=0.4)
        cur = last_valid(cci_vals)
        ax5.set_ylabel(f"CCI {'%.0f' % cur if cur is not None else ''}", color="#64d8ff", fontsize=8)

        # ─ ATR ─
        ax6 = self.candle_atr
        _style(ax6)
        ax6.tick_params(labelbottom=True)
        if len(atr_vals) == n:
            atr_valid = [v if v == v else 0 for v in atr_vals]
            ax6.fill_between(xs, atr_valid, 0, color='#f0b429', alpha=0.15)
            ax6.plot(xs, atr_vals, color='#f0b429', linewidth=1.2)
        cur = last_valid(atr_vals)
        ax6.set_ylabel(f"ATR {'%.2f' % cur if cur is not None else ''}", color="#f0b429", fontsize=8)
        ax6.set_ylim(bottom=0)

        step = max(1, n // 8)
        tick_pos    = list(range(0, n, step))
        tick_labels = []
        for i in tick_pos:
            t = _dt.datetime.fromtimestamp(candles[i][0])
            tick_labels.append(t.strftime("%H:%M"))
        ax6.set_xticks(tick_pos)
        ax6.set_xticklabels(tick_labels, color="#3a4560", fontsize=7)

        self.candle_fig.subplots_adjust(left=0.07, right=0.98, top=0.96, bottom=0.05, hspace=0.3)
        try:
            self.candle_canvas.draw()
        except MemoryError:
            _log.warning("Grafik güncellenemedi: MemoryError — atlanıyor.")
        except Exception as _draw_exc:
            _log.warning(f"Grafik güncellenemedi: {_draw_exc} — atlanıyor.")

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def closeEvent(self, event):
        self._refresh_timer.stop()
        self._candle_timer.stop()
        if self._candle_worker is not None and self._candle_worker.isRunning():
            self._candle_worker.quit()
            self._candle_worker.wait()
        if MATPLOTLIB:
            plt.close("all")
        gc.collect()
        super().closeEvent(event)
