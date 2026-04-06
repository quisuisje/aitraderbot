"""
Dashboard widget – the main trading view.

Displays:
- XAUUSD live price  (large gold font, blinks on tick change)
- Account info: balance, equity, margin, free margin, daily PnL, open positions
- Bot control buttons  (Start / Stop / Emergency Close All)
- Multi-timeframe score panel  (H1 / M15 / M5 / M1 with progress bars)
- Active signal badges  (grouped in a 2-row grid)
- Open positions table
- MT5 connection status + session / scalping boost indicators
"""
from __future__ import annotations

from typing import List, Dict, Any, Set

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

    # All possible signal names (without TF prefix — displayed after stripping)
    ALL_SIGNALS = [
        "BB_Breakout", "EMA_Cross", "RSI_Oversold", "RSI_Overbought",
        "RSI_Divergence", "MACD_Cross", "Stoch_Cross", "CCI",
        "Volume_Spike", "PinBar_Bull", "PinBar_Bear",
        "Engulfing_Bull", "Engulfing_Bear", "Trend_Break_Bull",
        "Trend_Break_Bear", "Scalping",
    ]
    _TF_PREFIXES = ("H1", "M15", "M5", "M1")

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

        # ── Signal badge panel ───────────────────────────────────────
        sig_group = QGroupBox("Aktif Sinyal Paneli")
        sig_outer = QVBoxLayout(sig_group)
        sig_outer.setContentsMargins(8, 14, 8, 8)
        sig_outer.setSpacing(4)

        badge_grid = QGridLayout()
        badge_grid.setSpacing(4)
        self._badges: Dict[str, SignalBadge] = {}
        cols_per_row = 3
        for idx, name in enumerate(self.ALL_SIGNALS):
            row, col = divmod(idx, cols_per_row)
            badge = SignalBadge(name)
            self._badges[name] = badge
            badge_grid.addWidget(badge, row, col)
        for col in range(cols_per_row):
            badge_grid.setColumnStretch(col, 1)

        # Fill remaining cells so grid stays stable
        total_badges = len(self.ALL_SIGNALS)
        remainder = total_badges % cols_per_row
        if remainder:
            for filler in range(cols_per_row - remainder):
                blank = QWidget()
                blank.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                badge_grid.addWidget(blank, total_badges // cols_per_row,
                                     remainder + filler)

        sig_outer.addLayout(badge_grid)
        root.addWidget(sig_group)

        # ── Extended indicator panel ─────────────────────────────────
        ind_group = QGroupBox("İndikatör Durumu")
        ind_grid  = QGridLayout(ind_group)
        ind_grid.setSpacing(8)
        ind_grid.setContentsMargins(10, 14, 10, 8)

        def _make_ind_row(label_text: str):
            lbl = QLabel(f"{label_text}:")
            lbl.setStyleSheet("color:#8ea0c8; font-size:11px;")
            lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            val = QLabel("---")
            val.setStyleSheet("font-weight:bold; font-size:13px; color:#d8dde8;")
            val.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            return lbl, val

        lbl_h1ema50,   self.lbl_h1ema50   = _make_ind_row("H1 EMA50")
        lbl_h1ema200,  self.lbl_h1ema200  = _make_ind_row("H1 EMA200")
        lbl_st,        self.lbl_supertrend = _make_ind_row("Supertrend")
        lbl_m15,       self.lbl_m15struct  = _make_ind_row("M15 Yapısı")
        lbl_atr,       self.lbl_atr_status = _make_ind_row("ATR Durumu")
        lbl_liq,       self.lbl_liquidity  = _make_ind_row("Likidite Sweep")

        rows_def = [
            (lbl_h1ema50,  self.lbl_h1ema50,  0),
            (lbl_h1ema200, self.lbl_h1ema200, 1),
            (lbl_st,       self.lbl_supertrend, 2),
            (lbl_m15,      self.lbl_m15struct,  3),
            (lbl_atr,      self.lbl_atr_status, 4),
            (lbl_liq,      self.lbl_liquidity,  5),
        ]
        for (lbl, val, r) in rows_def:
            c_off = (r % 2) * 2
            row_n  = r // 2
            ind_grid.addWidget(lbl, row_n, c_off)
            ind_grid.addWidget(val, row_n, c_off + 1)
        for c in range(4):
            ind_grid.setColumnStretch(c, 1 if c % 2 == 1 else 0)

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
    def update_extended_status(self, data: dict):
        """Update extended indicator labels from /status extended fields."""
        if not isinstance(data, dict):
            return
        try:
            # H1 EMA50
            ema50 = data.get("h1_ema50")
            self.lbl_h1ema50.setText(f"{ema50:.2f}" if ema50 is not None else "---")

            # H1 EMA200
            ema200 = data.get("ema200")
            self.lbl_h1ema200.setText(f"{ema200:.2f}" if ema200 is not None else "---")

            # Supertrend
            st_dir = str(data.get("supertrend_direction", "NONE"))
            st_color = COLOR_PROFIT if st_dir == "BUY" else (COLOR_LOSS if st_dir == "SELL" else COLOR_NEUTRAL)
            self.lbl_supertrend.setText(st_dir)
            self.lbl_supertrend.setStyleSheet(f"font-weight:bold; font-size:13px; color:{st_color};")

            # M15 structure
            m15 = str(data.get("m15_structure", "NONE"))
            m15_color = COLOR_PROFIT if m15 == "HH_HL" else (COLOR_LOSS if m15 == "LH_LL" else COLOR_NEUTRAL)
            self.lbl_m15struct.setText(m15)
            self.lbl_m15struct.setStyleSheet(f"font-weight:bold; font-size:13px; color:{m15_color};")

            # ATR status
            atr_st = str(data.get("atr_status", "NORMAL"))
            atr_cur = data.get("atr_current")
            atr_avg = data.get("atr_average")
            atr_color = COLOR_PROFIT if atr_st == "NORMAL" else (COLOR_LOSS if atr_st == "HIGH" else "#ffaa00")
            atr_text = atr_st
            if atr_cur is not None and atr_avg is not None:
                atr_text += f"  cur:{atr_cur:.4f}  avg:{atr_avg:.4f}"
            self.lbl_atr_status.setText(atr_text)
            self.lbl_atr_status.setStyleSheet(f"font-weight:bold; font-size:11px; color:{atr_color};")

            # Liquidity sweep
            sweep = data.get("liquidity_sweep", {})
            if isinstance(sweep, dict) and sweep.get("detected"):
                sw_dir = sweep.get("direction", "?")
                sw_lvl = sweep.get("level")
                sw_text = f"DETECTED  {sw_dir}"
                if sw_lvl is not None:
                    sw_text += f"  @ {sw_lvl:.2f}"
                self.lbl_liquidity.setText(sw_text)
                self.lbl_liquidity.setStyleSheet(f"font-weight:bold; font-size:11px; color:#ffaa00;")
            else:
                self.lbl_liquidity.setText("Yok")
                self.lbl_liquidity.setStyleSheet("font-weight:bold; font-size:13px; color:#8090a8;")

            # Session / cooldown status bar
            session_active = bool(data.get("session_active", False))
            cooldown_active = bool(data.get("cooldown_active", False))
            if session_active:
                self.lbl_session_status.setText("Seans: AKTİF")
                self.lbl_session_status.setStyleSheet(
                    "background-color:#0e3520; color:#27ae60; border:1px solid #27ae60; "
                    "border-radius:4px; padding:3px 8px; font-size:11px; font-weight:bold;")
            else:
                self.lbl_session_status.setText("Seans: Dışı")
                self.lbl_session_status.setStyleSheet(
                    "background-color:#0a1525; color:#8090a8; border:1px solid #2a3050; "
                    "border-radius:4px; padding:3px 8px; font-size:11px;")
            if cooldown_active:
                self.lbl_cooldown_status.setText("Cooldown: AKTİF")
                self.lbl_cooldown_status.setStyleSheet(
                    "background-color:#3a1a00; color:#ffaa00; border:1px solid #ffaa00; "
                    "border-radius:4px; padding:3px 8px; font-size:11px; font-weight:bold;")
            else:
                self.lbl_cooldown_status.setText("Cooldown: Yok")
                self.lbl_cooldown_status.setStyleSheet(
                    "background-color:#0a1525; color:#8090a8; border:1px solid #2a3050; "
                    "border-radius:4px; padding:3px 8px; font-size:11px;")
        except Exception:
            pass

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

        # Signal badges — normalize strategy labels to canonical dashboard names.
        # Strategy emits both canonical names (e.g. "M1_Scalping") and descriptive
        # labels (e.g. "EMA9(4520.1)>EMA21(4518.7)"), so we map both formats.
        active_names = self._normalize_active_signal_names(active)
        badge_dir = self._infer_badge_direction(direction)
        for name, badge in self._badges.items():
            badge.set_active(badge_dir if name in active_names else "")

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

    def _normalize_active_signal_names(self, active_signals: Any) -> Set[str]:
        """Map strategy output labels to known dashboard badge names."""
        if not isinstance(active_signals, (list, tuple)):
            return set()

        normalized: Set[str] = set()
        for raw_sig in active_signals:
            if isinstance(raw_sig, dict):
                sig = str(raw_sig.get("name", "")).strip()
            else:
                sig = str(raw_sig).strip()
            if not sig:
                continue

            # Strip TF prefix if present: "H1_Foo" -> "Foo"
            parts = sig.split("_", 1)
            base = parts[1] if len(parts) == 2 and parts[0] in self._TF_PREFIXES else sig

            # Direct match
            if base in self._badges:
                normalized.add(base)
                continue

            # Strategy descriptive labels -> dashboard badge mapping
            if "RSI(" in sig and ">" in sig:
                normalized.add("RSI_Oversold")
            if "RSI(" in sig and "<" in sig:
                normalized.add("RSI_Overbought")
            if "MACD_hist" in sig:
                normalized.add("MACD_Cross")
            if "EMA9(" in sig and "EMA21(" in sig:
                normalized.add("EMA_Cross")
            if "BB_mid" in sig or "BB_Squeeze" in sig:
                normalized.add("BB_Breakout")
            if "M1_Trigger" in sig:
                normalized.add("Scalping")

        return normalized

    @staticmethod
    def _infer_badge_direction(direction: str) -> str:
        if direction in ("BUY", "SELL"):
            return direction
        return "BUY"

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
