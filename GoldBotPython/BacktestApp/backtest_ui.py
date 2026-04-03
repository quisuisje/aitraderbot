from __future__ import annotations

import csv
import sys
import traceback
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import pyqtgraph as pg
from PyQt5.QtCore import QDate, QObject, Qt, QThread, pyqtSignal
from PyQt5.QtGui import QColor, QBrush
from PyQt5.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDateEdit,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QRadioButton,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

# Local imports
_HERE = Path(__file__).resolve().parent
_PROJECT_ROOT = _HERE.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from BacktestApp.backtest_engine import BacktestDataLoader
from BacktestApp.backtest_metrics import BacktestMetrics
from BacktestApp.backtest_runner import BacktestRunner
from src.ui.styles import DARK_STYLE


class CandlestickItem(pg.GraphicsObject):
    def __init__(self, df: pd.DataFrame):
        super().__init__()
        self.df = df
        self.picture = None
        self.generate_picture()

    def generate_picture(self):
        picture = pg.QtGui.QPicture()
        painter = pg.QtGui.QPainter(picture)
        w = 0.35
        for i, row in self.df.reset_index(drop=True).iterrows():
            open_p, close_p = float(row["open"]), float(row["close"])
            low_p, high_p = float(row["low"]), float(row["high"])
            up = close_p >= open_p
            color = pg.mkColor("#27ae60" if up else "#e74c3c")
            painter.setPen(pg.mkPen(color, width=1))
            painter.drawLine(pg.QtCore.QPointF(i, low_p), pg.QtCore.QPointF(i, high_p))
            painter.setBrush(pg.mkBrush(color))
            top = max(open_p, close_p)
            bottom = min(open_p, close_p)
            painter.drawRect(pg.QtCore.QRectF(i - w, bottom, 2 * w, max(0.0001, top - bottom)))
        painter.end()
        self.picture = picture

    def paint(self, painter, *_):
        painter.drawPicture(0, 0, self.picture)

    def boundingRect(self):
        return pg.QtCore.QRectF(self.picture.boundingRect())


class BacktestWorker(QObject):
    progress = pyqtSignal(int, str)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, params: dict):
        super().__init__()
        self.params = params
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            if self._stop:
                return
            self.progress.emit(10, "Veriler yükleniyor")
            loader = BacktestDataLoader()
            data = loader.load_all_timeframes(
                symbol=self.params["symbol"],
                start_date=self.params["start_date"],
                end_date=self.params["end_date"],
            )
            if self._stop:
                return

            self.progress.emit(45, "Backtest çalışıyor")
            strategy_config = {
                "strategy": {
                    "atr": {"sl_multiplier": self.params["atr_multiplier"]},
                    "min_rr": self.params["rr_ratio"],
                    "spread_filter": {"max_spread_points": self.params["max_spread"]},
                }
            }

            run_config = {
                "symbol": self.params["symbol"],
                "lot": self.params["fixed_lot"],
                "spread": self.params["max_spread"],
                "commission": self.params["commission_per_lot"],
            }
            runner = BacktestRunner(config=run_config, strategy_config=strategy_config)
            trades = runner.run(data)
            if self._stop:
                return

            self.progress.emit(80, "Metrikler hesaplanıyor")
            metrics = BacktestMetrics(initial_balance=self.params["initial_balance"]).calculate(trades)

            self.progress.emit(100, "Tamamlandı")
            payload = {
                "params": self.params,
                "data": data,
                "trades": [asdict(t) for t in trades],
                "metrics": asdict(metrics),
            }
            self.finished.emit(payload)
        except Exception as exc:
            self.error.emit(f"{exc}\n\n{traceback.format_exc()}")


class GoldBacktestWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GoldBot Backtest")
        self.resize(1400, 900)
        self.setStyleSheet(DARK_STYLE + self._extra_style())

        self.last_payload: Optional[dict] = None
        self.thread: Optional[QThread] = None
        self.worker: Optional[BacktestWorker] = None

        self._build_ui()

    def _extra_style(self) -> str:
        return """
        QLabel#metric_card {
            background-color: #0d1b2a;
            border: 1px solid #2a3050;
            border-radius: 8px;
            padding: 10px;
            min-height: 58px;
        }
        QPushButton#btn_run { background-color: #1a5c34; border: 1px solid #27ae60; min-height: 48px; font-size: 13px; font-weight: bold; }
        QPushButton#btn_run:hover { background-color: #27ae60; }
        QPushButton#btn_stop_run { background-color: #6b0f0f; border: 1px solid #e74c3c; min-height: 48px; font-size: 13px; font-weight: bold; }
        QPushButton#btn_stop_run:hover { background-color: #e74c3c; }
        """

    def _build_ui(self):
        central = QWidget()
        root = QHBoxLayout(central)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self._build_left_panel())
        splitter.addWidget(self._build_right_panel())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([380, 1000])

        root.addWidget(splitter)
        self.setCentralWidget(central)

    def _build_left_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)

        title = QLabel("Ayarlar")
        title.setObjectName("section_title")
        layout.addWidget(title)

        form_box = QGroupBox("Backtest Parametreleri")
        form = QFormLayout(form_box)

        self.symbol_label = QLabel("GOLD")
        form.addRow("Sembol:", self.symbol_label)

        self.start_date = QDateEdit()
        self.start_date.setCalendarPopup(True)
        self.start_date.setDate(QDate.currentDate().addMonths(-3))
        form.addRow("Başlangıç tarihi:", self.start_date)

        self.end_date = QDateEdit()
        self.end_date.setCalendarPopup(True)
        self.end_date.setDate(QDate.currentDate())
        form.addRow("Bitiş tarihi:", self.end_date)

        self.initial_balance = self._money_input(1000.0, 0)
        form.addRow("Başlangıç bakiyesi:", self.initial_balance)

        lot_box = QWidget()
        lot_layout = QHBoxLayout(lot_box)
        lot_layout.setContentsMargins(0, 0, 0, 0)
        self.fixed_radio = QRadioButton("Fixed")
        self.risk_radio = QRadioButton("Risk")
        self.fixed_radio.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.fixed_radio)
        group.addButton(self.risk_radio)
        lot_layout.addWidget(self.fixed_radio)
        lot_layout.addWidget(self.risk_radio)
        form.addRow("Lot modu:", lot_box)

        self.fixed_lot = self._number_input(0.01, 3, 0.0, 100.0)
        form.addRow("Sabit lot:", self.fixed_lot)

        self.risk_percent = self._number_input(1.0, 2, 0.01, 100.0)
        form.addRow("Risk %:", self.risk_percent)

        self.atr_multiplier = self._number_input(2.2, 2, 0.1, 20.0)
        form.addRow("ATR SL çarpanı:", self.atr_multiplier)

        self.rr_ratio = self._number_input(2.0, 2, 0.1, 20.0)
        form.addRow("RR oranı:", self.rr_ratio)

        self.max_spread = self._number_input(35.0, 1, 1.0, 300.0)
        form.addRow("Max spread:", self.max_spread)

        self.commission = self._money_input(0.0, 2)
        form.addRow("Komisyon (per lot):", self.commission)

        layout.addWidget(form_box)

        self.btn_run = QPushButton("BACKTEST BAŞLAT")
        self.btn_run.setObjectName("btn_run")
        self.btn_stop = QPushButton("DURDUR")
        self.btn_stop.setObjectName("btn_stop_run")
        self.btn_stop.setEnabled(False)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFormat("Hazır")

        self.btn_run.clicked.connect(self.start_backtest)
        self.btn_stop.clicked.connect(self.stop_backtest)

        layout.addWidget(self.btn_run)
        layout.addWidget(self.btn_stop)
        layout.addWidget(self.progress)
        layout.addStretch(1)
        return panel

    def _build_right_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_summary_tab(), "Özet")
        self.tabs.addTab(self._build_equity_tab(), "Equity Curve")
        self.tabs.addTab(self._build_trades_tab(), "İşlemler")
        self.tabs.addTab(self._build_indicators_tab(), "İndikatörler")
        self.tabs.addTab(self._build_optimization_tab(), "Optimizasyon")

        layout.addWidget(self.tabs)
        return panel

    def _build_summary_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        grid = QGridLayout()
        self.metric_cards = {}
        keys = [
            ("Toplam işlem", "total_trades"),
            ("Win rate", "win_rate"),
            ("Toplam PnL", "total_pnl"),
            ("Max Drawdown", "max_drawdown"),
            ("Sharpe Ratio", "sharpe_ratio"),
            ("Profit Factor", "profit_factor"),
            ("Kazanç serisi", "max_win_streak"),
            ("Kayıp serisi", "max_loss_streak"),
            ("Başlangıç bakiyesi", "initial_balance"),
            ("Bitiş bakiyesi", "final_balance"),
        ]
        for i, (label, key) in enumerate(keys):
            card = QLabel(f"{label}\n-", objectName="metric_card")
            card.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            grid.addWidget(card, i // 2, i % 2)
            self.metric_cards[key] = card

        layout.addLayout(grid)
        layout.addStretch(1)
        return tab

    def _build_equity_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        self.equity_plot = pg.PlotWidget(title="Equity Curve")
        self.equity_plot.showGrid(x=True, y=True, alpha=0.2)
        self.drawdown_plot = pg.PlotWidget(title="Drawdown")
        self.drawdown_plot.showGrid(x=True, y=True, alpha=0.2)

        layout.addWidget(self.equity_plot, 3)
        layout.addWidget(self.drawdown_plot, 2)
        return tab

    def _build_trades_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        self.trade_table = QTableWidget(0, 9)
        self.trade_table.setHorizontalHeaderLabels(
            ["Tarih", "Yön", "Lot", "Giriş", "Kapanış", "SL", "TP", "PnL", "Sebep"]
        )
        self.trade_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.trade_table)

        filters = QHBoxLayout()
        self.filter_all = QRadioButton("Tümü")
        self.filter_win = QRadioButton("Sadece kazananlar")
        self.filter_loss = QRadioButton("Sadece kaybedenler")
        self.filter_all.setChecked(True)
        self.filter_all.toggled.connect(self.apply_trade_filter)
        self.filter_win.toggled.connect(self.apply_trade_filter)
        self.filter_loss.toggled.connect(self.apply_trade_filter)

        self.btn_export_csv = QPushButton("CSV olarak dışa aktar")
        self.btn_export_csv.clicked.connect(self.export_trades_csv)

        filters.addWidget(self.filter_all)
        filters.addWidget(self.filter_win)
        filters.addWidget(self.filter_loss)
        filters.addStretch(1)
        filters.addWidget(self.btn_export_csv)
        layout.addLayout(filters)
        return tab

    def _build_indicators_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        self.indicator_plot = pg.PlotWidget(title="GOLD + EMA + İşlem İşaretleri")
        self.indicator_plot.showGrid(x=True, y=True, alpha=0.25)
        self.indicator_plot.addLegend()
        layout.addWidget(self.indicator_plot)
        return tab

    def _build_optimization_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        box = QGroupBox("Parametre Aralıkları")
        form = QGridLayout(box)

        self.atr_min = self._number_input(1.5, 2, 0.1, 20.0)
        self.atr_max = self._number_input(3.0, 2, 0.1, 20.0)
        self.atr_step = self._number_input(0.2, 2, 0.01, 10.0)
        self.rr_min = self._number_input(1.5, 2, 0.1, 20.0)
        self.rr_max = self._number_input(3.0, 2, 0.1, 20.0)
        self.rr_step = self._number_input(0.2, 2, 0.01, 10.0)

        form.addWidget(QLabel("ATR min"), 0, 0)
        form.addWidget(self.atr_min, 0, 1)
        form.addWidget(QLabel("ATR max"), 0, 2)
        form.addWidget(self.atr_max, 0, 3)
        form.addWidget(QLabel("ATR adım"), 0, 4)
        form.addWidget(self.atr_step, 0, 5)

        form.addWidget(QLabel("RR min"), 1, 0)
        form.addWidget(self.rr_min, 1, 1)
        form.addWidget(QLabel("RR max"), 1, 2)
        form.addWidget(self.rr_max, 1, 3)
        form.addWidget(QLabel("RR adım"), 1, 4)
        form.addWidget(self.rr_step, 1, 5)

        self.btn_optimize = QPushButton("OPTİMİZASYON BAŞLAT")
        self.btn_optimize.clicked.connect(self.run_optimization)
        self.btn_apply_best = QPushButton("Ayarlara uygula")
        self.btn_apply_best.clicked.connect(self.apply_best_settings)

        btn_row = QHBoxLayout()
        btn_row.addWidget(self.btn_optimize)
        btn_row.addWidget(self.btn_apply_best)
        btn_row.addStretch(1)

        self.opt_table = QTableWidget(0, 5)
        self.opt_table.setHorizontalHeaderLabels(["ATR", "RR", "Win Rate", "PnL", "Drawdown"])
        self.opt_table.horizontalHeader().setStretchLastSection(True)

        layout.addWidget(box)
        layout.addLayout(btn_row)
        layout.addWidget(self.opt_table)
        return tab

    def _number_input(self, default: float, decimals: int, min_val: float, max_val: float):
        w = QDoubleSpinBox()
        w.setDecimals(decimals)
        w.setMinimum(min_val)
        w.setMaximum(max_val)
        w.setValue(default)
        return w

    def _money_input(self, default: float, decimals: int):
        return self._number_input(default, decimals, 0.0, 1_000_000_000.0)

    def _collect_params(self) -> dict:
        return {
            "symbol": "GOLD",
            "start_date": datetime.combine(self.start_date.date().toPyDate(), datetime.min.time()),
            "end_date": datetime.combine(self.end_date.date().toPyDate(), datetime.max.time()),
            "initial_balance": float(self.initial_balance.value()),
            "lot_mode": "fixed" if self.fixed_radio.isChecked() else "risk",
            "fixed_lot": float(self.fixed_lot.value()),
            "risk_percent": float(self.risk_percent.value()),
            "atr_multiplier": float(self.atr_multiplier.value()),
            "rr_ratio": float(self.rr_ratio.value()),
            "max_spread": float(self.max_spread.value()),
            "commission_per_lot": float(self.commission.value()),
        }

    def start_backtest(self):
        if self.thread is not None:
            try:
                if self.thread.isRunning():
                    return
            except RuntimeError:
                self.thread = None
        params = self._collect_params()
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.progress.setValue(0)

        self.thread = QThread()
        self.worker = BacktestWorker(params)
        self.worker.moveToThread(self.thread)

        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished.connect(self.on_backtest_finished)
        self.worker.error.connect(self.on_backtest_error)

        self.worker.finished.connect(self.thread.quit)
        self.worker.error.connect(self.thread.quit)
        self.thread.finished.connect(self.thread.deleteLater)
        self.thread.finished.connect(lambda: setattr(self, "thread", None))
        self.thread.finished.connect(lambda: setattr(self, "worker", None))

        self.thread.start()

    def stop_backtest(self):
        if self.worker:
            self.worker.stop()
        self.progress.setFormat("Durduruldu")
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)

    def on_progress(self, value: int, message: str):
        self.progress.setValue(value)
        self.progress.setFormat(message)

    def on_backtest_error(self, message: str):
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        QMessageBox.critical(self, "Backtest Hatası", message)

    def on_backtest_finished(self, payload: dict):
        self.last_payload = payload
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.populate_summary(payload)
        self.populate_equity(payload)
        self.populate_trades(payload)
        self.populate_indicators(payload)
        self.progress.setFormat("Tamamlandı")

    def populate_summary(self, payload: dict):
        m = payload["metrics"]
        p = payload["params"]
        final_balance = p["initial_balance"] + m.get("total_pnl", 0.0)
        values = {
            "total_trades": str(m.get("total_trades", 0)),
            "win_rate": f"{m.get('win_rate', 0):.2f}%",
            "total_pnl": f"{m.get('total_pnl', 0):+.2f}",
            "max_drawdown": f"{m.get('max_drawdown', 0):.2f}%",
            "sharpe_ratio": f"{m.get('sharpe_ratio', 0):.3f}",
            "profit_factor": f"{m.get('profit_factor', 0):.3f}",
            "max_win_streak": str(m.get("max_win_streak", 0)),
            "max_loss_streak": str(m.get("max_loss_streak", 0)),
            "initial_balance": f"{p['initial_balance']:.2f}",
            "final_balance": f"{final_balance:.2f}",
        }

        labels = {
            "total_trades": "Toplam işlem",
            "win_rate": "Win rate",
            "total_pnl": "Toplam PnL",
            "max_drawdown": "Max Drawdown",
            "sharpe_ratio": "Sharpe Ratio",
            "profit_factor": "Profit Factor",
            "max_win_streak": "Kazanç serisi",
            "max_loss_streak": "Kayıp serisi",
            "initial_balance": "Başlangıç bakiyesi",
            "final_balance": "Bitiş bakiyesi",
        }

        for key, card in self.metric_cards.items():
            card.setText(f"{labels[key]}\n{values[key]}")

    def populate_equity(self, payload: dict):
        metrics = payload["metrics"]
        p = payload["params"]
        eq = metrics.get("equity_curve", [p["initial_balance"]])

        self.equity_plot.clear()
        self.drawdown_plot.clear()

        x = list(range(len(eq)))
        self.equity_plot.plot(x, eq, pen=pg.mkPen("#f0c040", width=2), name="Balance")

        peak = eq[0] if eq else 0
        dd = []
        for v in eq:
            peak = max(peak, v)
            dd.append(peak - v)
        self.drawdown_plot.plot(x, dd, pen=pg.mkPen("#e74c3c", width=2), name="Drawdown")

    def populate_trades(self, payload: dict):
        self._all_trades = payload.get("trades", [])
        self.apply_trade_filter()

    def apply_trade_filter(self):
        trades = getattr(self, "_all_trades", [])
        if self.filter_win.isChecked():
            filtered = [t for t in trades if t.get("pnl", 0) > 0]
        elif self.filter_loss.isChecked():
            filtered = [t for t in trades if t.get("pnl", 0) <= 0]
        else:
            filtered = trades

        self.trade_table.setRowCount(len(filtered))
        for r, t in enumerate(filtered):
            vals = [
                str(t.get("close_time", "")),
                t.get("direction", ""),
                f"{t.get('lot', 0):.2f}",
                f"{t.get('entry_price', 0):.3f}",
                f"{t.get('close_price', 0):.3f}",
                f"{t.get('sl', 0):.3f}",
                f"{t.get('tp', 0):.3f}",
                f"{t.get('pnl', 0):+.2f}",
                t.get("close_reason", ""),
            ]
            pnl = float(t.get("pnl", 0))
            color = QBrush(QColor("#1a5c34") if pnl > 0 else QColor("#6b0f0f"))
            for c, v in enumerate(vals):
                item = QTableWidgetItem(v)
                item.setBackground(color)
                self.trade_table.setItem(r, c, item)

    def export_trades_csv(self):
        trades = getattr(self, "_all_trades", [])
        if not trades:
            QMessageBox.information(self, "Bilgi", "Dışa aktarılacak işlem yok.")
            return

        path, _ = QFileDialog.getSaveFileName(self, "CSV Kaydet", "trades.csv", "CSV Files (*.csv)")
        if not path:
            return

        headers = ["date", "direction", "lot", "entry", "close", "sl", "tp", "pnl", "reason"]
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            for t in trades:
                writer.writerow([
                    t.get("close_time", ""),
                    t.get("direction", ""),
                    t.get("lot", 0),
                    t.get("entry_price", 0),
                    t.get("close_price", 0),
                    t.get("sl", 0),
                    t.get("tp", 0),
                    t.get("pnl", 0),
                    t.get("close_reason", ""),
                ])

    def populate_indicators(self, payload: dict):
        self.indicator_plot.clear()
        data = payload.get("data", {})
        trades = payload.get("trades", [])
        df = data.get("M5", pd.DataFrame())
        if df.empty:
            return

        df = df.copy().reset_index(drop=True)
        for period, color in [(9, "#30c090"), (21, "#4090e0"), (50, "#f0c040")]:
            df[f"ema{period}"] = df["close"].ewm(span=period, adjust=False).mean()

        candle = CandlestickItem(df[["open", "high", "low", "close"]])
        self.indicator_plot.addItem(candle)

        x = list(range(len(df)))
        self.indicator_plot.plot(x, df["ema9"].tolist(), pen=pg.mkPen("#30c090", width=1.4), name="EMA9")
        self.indicator_plot.plot(x, df["ema21"].tolist(), pen=pg.mkPen("#4090e0", width=1.4), name="EMA21")
        self.indicator_plot.plot(x, df["ema50"].tolist(), pen=pg.mkPen("#f0c040", width=1.4), name="EMA50")

        if "time" in df.columns:
            df["time"] = pd.to_datetime(df["time"])

        for t in trades:
            if "time" in df.columns:
                open_time = pd.to_datetime(t.get("open_time"))
                idx = int((df["time"] - open_time).abs().idxmin())
            else:
                idx = min(max(int(t.get("entry_bar_idx", 0)), 0), len(df) - 1)

            entry = float(t.get("entry_price", 0))
            direction = t.get("direction", "")
            symbol = "t1" if direction == "BUY" else "t"
            brush = "#27ae60" if direction == "BUY" else "#e74c3c"
            arrow = pg.ArrowItem(pos=(idx, entry), angle=90 if direction == "BUY" else -90, brush=brush)
            self.indicator_plot.addItem(arrow)

            sl = float(t.get("sl", entry))
            tp = float(t.get("tp", entry))
            sl_line = pg.PlotCurveItem([idx - 2, idx + 2], [sl, sl], pen=pg.mkPen("#e74c3c", width=1))
            tp_line = pg.PlotCurveItem([idx - 2, idx + 2], [tp, tp], pen=pg.mkPen("#27ae60", width=1))
            self.indicator_plot.addItem(sl_line)
            self.indicator_plot.addItem(tp_line)

    def run_optimization(self):
        if not self.last_payload:
            QMessageBox.information(self, "Bilgi", "Önce backtest çalıştırın.")
            return

        base = self._collect_params()
        atr_values = self._frange(self.atr_min.value(), self.atr_max.value(), self.atr_step.value())
        rr_values = self._frange(self.rr_min.value(), self.rr_max.value(), self.rr_step.value())

        data = self.last_payload.get("data", {})
        self.opt_table.setRowCount(0)
        best_row = -1
        best_score = -10**9

        row = 0
        for atr in atr_values:
            for rr in rr_values:
                strategy_config = {
                    "strategy": {
                        "atr": {"sl_multiplier": atr},
                        "min_rr": rr,
                        "spread_filter": {"max_spread_points": base["max_spread"]},
                    }
                }
                run_config = {
                    "symbol": base["symbol"],
                    "lot": base["fixed_lot"],
                    "spread": base["max_spread"],
                    "commission": base["commission_per_lot"],
                }
                trades = BacktestRunner(config=run_config, strategy_config=strategy_config).run(data)
                metrics = BacktestMetrics(initial_balance=base["initial_balance"]).calculate(trades)

                self.opt_table.insertRow(row)
                vals = [f"{atr:.2f}", f"{rr:.2f}", f"{metrics.win_rate:.2f}%", f"{metrics.total_pnl:+.2f}", f"{metrics.max_drawdown:.2f}%"]
                for col, val in enumerate(vals):
                    self.opt_table.setItem(row, col, QTableWidgetItem(val))

                score = metrics.total_pnl - metrics.max_drawdown_abs
                if score > best_score:
                    best_score = score
                    best_row = row
                row += 1

        if best_row >= 0:
            for col in range(self.opt_table.columnCount()):
                item = self.opt_table.item(best_row, col)
                if item:
                    item.setBackground(QBrush(QColor("#1a5c34")))
            self.opt_table.selectRow(best_row)

    def apply_best_settings(self):
        row = self.opt_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Bilgi", "Tablodan bir satır seçin.")
            return
        atr_item = self.opt_table.item(row, 0)
        rr_item = self.opt_table.item(row, 1)
        if atr_item and rr_item:
            self.atr_multiplier.setValue(float(atr_item.text()))
            self.rr_ratio.setValue(float(rr_item.text()))

    @staticmethod
    def _frange(start: float, stop: float, step: float) -> List[float]:
        vals = []
        x = start
        while x <= stop + 1e-9:
            vals.append(round(x, 4))
            x += step
        return vals


def main():
    app = QApplication(sys.argv)
    pg.setConfigOption("background", "#16213e")
    pg.setConfigOption("foreground", "#d8dde8")
    win = GoldBacktestWindow()
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
