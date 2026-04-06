"""
Settings widget for GoldBotPython.

All settings are persisted to / loaded from config.json.
Tabs:
  1. MT5 Bağlantı
  2. İşlem
  3. Strateji
  4. Risk Yönetimi
  5. Filtreler & Oturumlar
  6. Gelişmiş
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict

from PyQt5.QtCore import pyqtSignal, Qt, QPoint, QTimer
from PyQt5.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QPushButton, QLineEdit, QDoubleSpinBox, QSpinBox, QCheckBox,
    QComboBox, QScrollArea, QMessageBox, QTabWidget,
    QTextEdit, QSizePolicy, QFrame, QToolTip,
)


CONFIG_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "config.json"
)


def _load_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_config(cfg: dict):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


class SettingsWidget(QWidget):
    """Settings panel with save/reload functionality."""

    settings_saved = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        try:
            self._config: dict = _load_config()
        except Exception as exc:
            QMessageBox.warning(self, "Yapılandırma",
                                f"config.json okunamadı, varsayılan değerler kullanılıyor:\n{exc}")
            self._config = {}
        self._build_ui()
        self._load_to_form()

    # ------------------------------------------------------------------
    # UI helpers
    # ------------------------------------------------------------------

    def _make_section(self, title: str):
        """Return (container QWidget, QFormLayout) – replaces QGroupBox."""
        container = QWidget()
        vlay = QVBoxLayout(container)
        vlay.setSpacing(6)
        vlay.setContentsMargins(4, 10, 4, 8)

        header = QLabel(title)
        header.setStyleSheet(
            "color: white; font-weight: bold; font-size: 14px;"
        )
        header.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        vlay.addWidget(header)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setFrameShadow(QFrame.Plain)
        sep.setStyleSheet("background: #3a4a6a; max-height: 1px; border: none;")
        sep.setFixedHeight(1)
        vlay.addWidget(sep)

        form_widget = QWidget()
        form = QFormLayout(form_widget)
        form.setSpacing(8)
        form.setContentsMargins(8, 6, 8, 6)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        vlay.addWidget(form_widget)

        return container, form

    def _with_info(self, widget: QWidget, info_text: str) -> QWidget:
        """Wrap *widget* with a small ℹ button that shows *info_text* as tooltip."""
        container = QWidget()
        hlay = QHBoxLayout(container)
        hlay.setContentsMargins(0, 0, 0, 0)
        hlay.setSpacing(4)
        hlay.addWidget(widget)

        btn = QPushButton("ℹ")
        btn.setFixedSize(22, 22)
        btn.setToolTip(info_text)
        btn.setStyleSheet(
            "QPushButton {"
            "  background: #2a5298; color: white; border-radius: 11px;"
            "  font-size: 11px; font-weight: bold; border: none;"
            "}"
            "QPushButton:hover { background: #3a6bc8; }"
        )
        btn.setCursor(Qt.PointingHandCursor)
        # Keep reference so lambda captures correctly
        _text = info_text
        btn.clicked.connect(
            lambda _checked, b=btn, t=_text: QToolTip.showText(
                b.mapToGlobal(QPoint(0, b.height() + 2)), t, b
            )
        )
        hlay.addWidget(btn)
        hlay.addStretch()
        return container

    def _scroll_tab(self, *sections) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        scroll.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setSpacing(4)
        lay.setContentsMargins(4, 6, 4, 6)
        for sec in sections:
            lay.addWidget(sec)
        lay.addStretch()
        return scroll

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_mt5_tab(),      "MT5 Bağlantı")
        self._tabs.addTab(self._build_trading_tab(),  "İşlem")
        self._tabs.addTab(self._build_strategy_tab(), "Strateji")
        self._tabs.addTab(self._build_risk_tab(),     "Risk Yönetimi")
        self._tabs.addTab(self._build_filters_tab(),  "Filtreler")
        self._tabs.addTab(self._build_advanced_tab(), "Gelişmiş")
        root.addWidget(self._tabs)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_save = QPushButton("💾  Ayarları Kaydet")
        self.btn_save.setMinimumHeight(38)
        self.btn_save.setMinimumWidth(180)
        self.btn_save.clicked.connect(self._save)
        btn_row.addWidget(self.btn_save)

        self.lbl_save_ok = QLabel("✔  Ayarlar kaydedildi")
        self.lbl_save_ok.setStyleSheet("color: #2ecc71; font-weight: bold; font-size: 13px;")
        self.lbl_save_ok.hide()
        btn_row.addWidget(self.lbl_save_ok)
        btn_row.addStretch()
        root.addLayout(btn_row)

    # ── MT5 tab ───────────────────────────────────────────────────────

    def _build_mt5_tab(self) -> QWidget:
        sec, form = self._make_section("MetaTrader 5 Kimlik Bilgileri")

        self.inp_login    = QLineEdit()
        self.inp_password = QLineEdit()
        self.inp_password.setEchoMode(QLineEdit.Password)
        self.inp_server   = QLineEdit()
        self.inp_timeout  = QSpinBox()
        self.inp_timeout.setRange(1000, 60000)
        self.inp_timeout.setSingleStep(1000)
        self.inp_timeout.setSuffix(" ms")

        form.addRow("Giriş (Login):", self.inp_login)
        form.addRow("Parola:",        self.inp_password)
        form.addRow("Sunucu:",        self.inp_server)
        form.addRow("Zaman Aşımı:",   self.inp_timeout)

        return self._scroll_tab(sec)

    # ── Trading tab ───────────────────────────────────────────────────

    def _build_trading_tab(self) -> QWidget:
        sec, form = self._make_section("İşlem Parametreleri")

        self.inp_lot_mode = QComboBox()
        self.inp_lot_mode.addItems(["risk", "fixed"])

        self.inp_fixed_lot = QDoubleSpinBox()
        self.inp_fixed_lot.setRange(0.01, 100.0)
        self.inp_fixed_lot.setDecimals(2)
        self.inp_fixed_lot.setSingleStep(0.01)

        self.inp_risk_pct = QDoubleSpinBox()
        self.inp_risk_pct.setRange(0.1, 10.0)
        self.inp_risk_pct.setDecimals(1)
        self.inp_risk_pct.setSingleStep(0.1)
        self.inp_risk_pct.setSuffix(" %")

        self.inp_max_pos = QSpinBox()
        self.inp_max_pos.setRange(1, 20)

        self.inp_max_lot = QDoubleSpinBox()
        self.inp_max_lot.setRange(0.01, 500.0)
        self.inp_max_lot.setDecimals(2)
        self.inp_max_lot.setSingleStep(0.5)

        self.inp_magic = QSpinBox()
        self.inp_magic.setRange(1, 999999999)

        form.addRow("Lot Modu:", self.inp_lot_mode)
        form.addRow("Sabit Lot:",
                    self._with_info(self.inp_fixed_lot,
                                    "Sabit modda her işlemde kullanılacak lot. "
                                    "0.01 = micro lot = yaklaşık 1 dolar/pip."))
        form.addRow("Maks. Lot:",
                    self._with_info(self.inp_max_lot,
                                    "Risk bazlı modda hesaplanan lot bu değeri geçemez. "
                                    "Önerilen: 5.0. Hesabı büyük lot kayıplarından korur."))
        form.addRow("İşlem Başı Risk:",
                    self._with_info(self.inp_risk_pct,
                                    "Hesabın yüzde kaçını riske at. Önerilen: %1. "
                                    "Risk bazlı modda otomatik lot hesaplar."))
        form.addRow("Maks. Pozisyon:",
                    self._with_info(self.inp_max_pos,
                                    "Aynı anda en fazla kaç pozisyon açık olabilir. "
                                    "Önerilen: 3."))
        form.addRow("Magic Number:", self.inp_magic)

        return self._scroll_tab(sec)

    # ── Strategy tab ──────────────────────────────────────────────────

    def _build_strategy_tab(self) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        scroll.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setSpacing(4)
        lay.setContentsMargins(4, 6, 4, 6)

        # ── Bollinger Bantları ──────────────────────────────────────
        sec, form = self._make_section("Bollinger Bantları")
        self.inp_bb_period = QSpinBox(); self.inp_bb_period.setRange(5, 200)
        self.inp_bb_dev    = QDoubleSpinBox()
        self.inp_bb_dev.setRange(0.5, 5.0); self.inp_bb_dev.setDecimals(1)
        form.addRow("Periyot:",
                    self._with_info(self.inp_bb_period,
                                    "Bollinger Band hesaplama periyodu. GOLD için önerilen: 20. "
                                    "Düşürünce daha hassas, yükseltince daha geç sinyal."))
        form.addRow("Sapma:",
                    self._with_info(self.inp_bb_dev,
                                    "Standart sapma çarpanı. Önerilen: 2.0. "
                                    "Yükseltince bantlar genişler, az sinyal ama güçlü. "
                                    "Düşürünce çok sinyal ama gürültülü."))
        lay.addWidget(sec)

        # ── EMA ────────────────────────────────────────────────────
        sec, form = self._make_section("EMA")
        self.inp_ema_fast   = QSpinBox(); self.inp_ema_fast.setRange(2, 200)
        self.inp_ema_medium = QSpinBox(); self.inp_ema_medium.setRange(2, 200)
        self.inp_ema_slow   = QSpinBox(); self.inp_ema_slow.setRange(2, 500)
        form.addRow("Hızlı EMA:",
                    self._with_info(self.inp_ema_fast,
                                    "Kısa vadeli trend. Önerilen: 9. "
                                    "Düşük değer = hızlı tepki ama gürültülü."))
        form.addRow("Orta EMA:",
                    self._with_info(self.inp_ema_medium,
                                    "Orta vadeli trend. Önerilen: 21."))
        form.addRow("Yavaş EMA:",
                    self._with_info(self.inp_ema_slow,
                                    "Uzun vadeli ana trend yönü. Önerilen: 50."))
        lay.addWidget(sec)

        # ── RSI ────────────────────────────────────────────────────
        sec, form = self._make_section("RSI")
        self.inp_rsi_period = QSpinBox(); self.inp_rsi_period.setRange(2, 100)
        self.inp_rsi_ob     = QSpinBox(); self.inp_rsi_ob.setRange(50, 100)
        self.inp_rsi_os     = QSpinBox(); self.inp_rsi_os.setRange(0, 50)
        form.addRow("Periyot:",
                    self._with_info(self.inp_rsi_period,
                                    "Momentum ölçümü. Önerilen: 14. "
                                    "Düşürünce daha hassas."))
        form.addRow("Aşırı Alım:",
                    self._with_info(self.inp_rsi_ob,
                                    "Bu seviyenin üzerinde SATIŞ sinyali. "
                                    "GOLD için önerilen: 65."))
        form.addRow("Aşırı Satım:",
                    self._with_info(self.inp_rsi_os,
                                    "Bu seviyenin altında ALIŞ sinyali. "
                                    "GOLD için önerilen: 35."))
        lay.addWidget(sec)

        # ── MACD ───────────────────────────────────────────────────
        sec, form = self._make_section("MACD")
        self.inp_macd_fast   = QSpinBox(); self.inp_macd_fast.setRange(2, 100)
        self.inp_macd_slow   = QSpinBox(); self.inp_macd_slow.setRange(2, 200)
        self.inp_macd_signal = QSpinBox(); self.inp_macd_signal.setRange(2, 50)
        form.addRow("Hızlı:",
                    self._with_info(self.inp_macd_fast,  "Önerilen: 12."))
        form.addRow("Yavaş:",
                    self._with_info(self.inp_macd_slow,  "Önerilen: 26."))
        form.addRow("Sinyal:",
                    self._with_info(self.inp_macd_signal, "Önerilen: 9."))
        lay.addWidget(sec)

        # ── Stochastic ─────────────────────────────────────────────
        sec, form = self._make_section("Stochastic")
        self.inp_stoch_k    = QSpinBox(); self.inp_stoch_k.setRange(2, 100)
        self.inp_stoch_d    = QSpinBox(); self.inp_stoch_d.setRange(1, 20)
        self.inp_stoch_slow = QSpinBox(); self.inp_stoch_slow.setRange(1, 10)
        self.inp_stoch_ob   = QSpinBox(); self.inp_stoch_ob.setRange(50, 100)
        self.inp_stoch_os   = QSpinBox(); self.inp_stoch_os.setRange(0, 50)
        form.addRow("K Periyodu:",  self.inp_stoch_k)
        form.addRow("D Periyodu:",  self.inp_stoch_d)
        form.addRow("Yavaşlama:",   self.inp_stoch_slow)
        form.addRow("Aşırı Alım:",  self.inp_stoch_ob)
        form.addRow("Aşırı Satım:", self.inp_stoch_os)
        lay.addWidget(sec)

        # ── ATR ────────────────────────────────────────────────────
        sec, form = self._make_section("ATR")
        self.inp_atr_period = QSpinBox(); self.inp_atr_period.setRange(2, 100)
        self.inp_atr_sl     = QDoubleSpinBox()
        self.inp_atr_sl.setRange(0.1, 10.0); self.inp_atr_sl.setDecimals(1)
        self.inp_atr_tp     = QDoubleSpinBox()
        self.inp_atr_tp.setRange(0.1, 20.0); self.inp_atr_tp.setDecimals(1)
        form.addRow("Periyot:",
                    self._with_info(self.inp_atr_period,
                                    "Volatilite ölçümü. Önerilen: 14."))
        form.addRow("SL Çarpanı:",
                    self._with_info(self.inp_atr_sl,
                                    "Stop Loss = ATR x bu değer. Önerilen: 1.5. "
                                    "Yükseltince daha geniş SL, daha az stop out."))
        form.addRow("TP Çarpanı:",
                    self._with_info(self.inp_atr_tp,
                                    "Take Profit = ATR x bu değer. Önerilen: 3.0. "
                                    "Risk/Reward = 1:2 için SL çarpanının 2 katı yap."))
        lay.addWidget(sec)

        # ── CCI ────────────────────────────────────────────────────
        sec, form = self._make_section("CCI  (Commodity Channel Index)")
        self.inp_cci_period = QSpinBox(); self.inp_cci_period.setRange(5, 200)
        self.inp_cci_ob     = QSpinBox(); self.inp_cci_ob.setRange(50, 400)
        self.inp_cci_os     = QSpinBox(); self.inp_cci_os.setRange(-400, -50)
        form.addRow("Periyot:",    self.inp_cci_period)
        form.addRow("Aşırı Alım:", self.inp_cci_ob)
        form.addRow("Aşırı Satım:", self.inp_cci_os)
        lay.addWidget(sec)

        # ── Supertrend ─────────────────────────────────────────────
        sec, form = self._make_section("Supertrend")
        self.inp_st_period = QSpinBox(); self.inp_st_period.setRange(2, 100)
        self.inp_st_mult   = QDoubleSpinBox()
        self.inp_st_mult.setRange(0.1, 10.0); self.inp_st_mult.setDecimals(1)
        form.addRow("Periyot:",
                    self._with_info(self.inp_st_period,
                                    "Supertrend ATR hesaplama periyodu. Önerilen: 10."))
        form.addRow("Çarpan:",
                    self._with_info(self.inp_st_mult,
                                    "Supertrend ATR çarpanı. Önerilen: 3.0."))
        lay.addWidget(sec)

        # ── EMA200 ─────────────────────────────────────────────────
        sec, form = self._make_section("EMA200")
        self.chk_ema200_enabled = QCheckBox("EMA200 Filtresi Aktif")
        form.addRow("",
                    self._with_info(self.chk_ema200_enabled,
                                    "H1 EMA200'ü trend filtresi olarak kullan. "
                                    "Fiyat üzerindeyse BUY, altındaysa SELL yönü desteklenir."))
        lay.addWidget(sec)

        # ── HH/HL Yapı Filtresi ────────────────────────────────────
        sec, form = self._make_section("HH/HL Yapı Filtresi")
        self.chk_hh_hl_enabled  = QCheckBox("HH/HL Filtresi Aktif")
        self.inp_hh_hl_lookback = QSpinBox(); self.inp_hh_hl_lookback.setRange(3, 100)
        form.addRow("",
                    self._with_info(self.chk_hh_hl_enabled,
                                    "M15 Higher High / Higher Low yapısını onay sinyali olarak kullan."))
        form.addRow("Geriye Bakış (bar):",
                    self._with_info(self.inp_hh_hl_lookback,
                                    "Swing high/low tespiti için kaç bar geriye bakılsın. Önerilen: 10."))
        lay.addWidget(sec)

        # ── Sinyal Eşiği ───────────────────────────────────────────
        sec, form = self._make_section("Sinyal Eşiği")
        self.inp_min_signals       = QSpinBox(); self.inp_min_signals.setRange(1, 11)
        self.inp_signal_score_thr  = QSpinBox(); self.inp_signal_score_thr.setRange(10, 100)
        self.inp_vol_spike         = QDoubleSpinBox()
        self.inp_vol_spike.setRange(1.0, 5.0); self.inp_vol_spike.setDecimals(1)
        self.chk_scalping_mode     = QCheckBox("Scalping Modu (M1 RSI+BB+PinBar)")
        form.addRow("Min. Sinyal Sayısı:",   self.inp_min_signals)
        form.addRow("Puan Eşiği (0-100):",
                    self._with_info(self.inp_signal_score_thr,
                                    "Kaç puan üzerinde işlem açılsın. Önerilen: 60. "
                                    "Yükseltince az ama kaliteli sinyal."))
        form.addRow("Hacim Artış Çarpanı:", self.inp_vol_spike)
        form.addRow("", self.chk_scalping_mode)
        lay.addWidget(sec)

        lay.addStretch()
        return scroll

    # ── Risk tab ──────────────────────────────────────────────────────

    def _build_risk_tab(self) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        scroll.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setSpacing(4)
        lay.setContentsMargins(4, 6, 4, 6)

        # ── Limit Koruyucuları ─────────────────────────────────────
        sec, form = self._make_section("Limit Koruyucuları")
        self.chk_daily_loss_enabled = QCheckBox("Günlük Zarar Limitini Etkinleştir")
        self.inp_daily_loss = QDoubleSpinBox()
        self.inp_daily_loss.setRange(0.1, 20.0); self.inp_daily_loss.setSuffix(" %")
        self.inp_drawdown   = QDoubleSpinBox()
        self.inp_drawdown.setRange(0.1, 50.0);   self.inp_drawdown.setSuffix(" %")
        # Toggle disables the limit input when unchecked
        self.chk_daily_loss_enabled.toggled.connect(self.inp_daily_loss.setEnabled)
        form.addRow("",
                    self._with_info(self.chk_daily_loss_enabled,
                                    "Kapalıysa günlük zarar limiti hiç kontrol edilmez. "
                                    "Açıksa aşağıdaki yüzde değeri aşınca bot durur."))
        form.addRow("Günlük Kayıp Limiti:",
                    self._with_info(self.inp_daily_loss,
                                    "Hesabın yüzde kaçı kaybedilince bot durur. "
                                    "Önerilen: %3."))
        form.addRow("Drawdown Koruması:",
                    self._with_info(self.inp_drawdown,
                                    "Toplam hesap yüzde kaçı düşünce tüm işlemler kapanır. "
                                    "Önerilen: %5."))
        lay.addWidget(sec)

        # ── Trailing Stop ──────────────────────────────────────────
        sec, form = self._make_section("Trailing Stop")
        self.chk_trailing     = QCheckBox("Trailing Stop Aktif")
        self.inp_trailing_atr = QDoubleSpinBox()
        self.inp_trailing_atr.setRange(0.1, 5.0); self.inp_trailing_atr.setDecimals(1)
        form.addRow("",
                    self._with_info(self.chk_trailing,
                                    "Fiyat lehine gidince SL otomatik takip eder. "
                                    "Kârı korur."))
        form.addRow("ATR Çarpanı:", self.inp_trailing_atr)
        lay.addWidget(sec)

        # ── Breakeven ──────────────────────────────────────────────
        sec, form = self._make_section("Breakeven")
        self.chk_be         = QCheckBox("Breakeven Aktif")
        self.inp_be_trigger = QDoubleSpinBox()
        self.inp_be_trigger.setRange(10.0, 100.0); self.inp_be_trigger.setSuffix(" %")
        form.addRow("",
                    self._with_info(self.chk_be,
                                    "Pozisyon hedefe %50 ulaşınca SL giriş fiyatına çekilir. "
                                    "Zarar etmemeni sağlar."))
        form.addRow("Tetikleyici:", self.inp_be_trigger)
        lay.addWidget(sec)

        # ── Kısmi TP ──────────────────────────────────────────────
        sec, form = self._make_section("Kısmi TP  (33% / 33% / 34% trailing)")
        lbl = QLabel(
            "TP1: İlk %33 kapatma, TP2: İkinci %33 kapatma,\n"
            "Kalan %34 trailing stop ile takip edilir."
        )
        lbl.setStyleSheet("color:#6a7898; font-size:12px;")
        lbl.setWordWrap(True)
        self.inp_tp1_pct = QSpinBox(); self.inp_tp1_pct.setRange(10, 80); self.inp_tp1_pct.setSuffix(" %")
        self.inp_tp2_pct = QSpinBox(); self.inp_tp2_pct.setRange(10, 80); self.inp_tp2_pct.setSuffix(" %")
        _partial_info = (
            "Pozisyonu %33+%33+%34 olarak üç parçada kapatır. Riski azaltır."
        )
        form.addRow("", lbl)
        form.addRow("TP1 Yüzdesi:",
                    self._with_info(self.inp_tp1_pct, _partial_info))
        form.addRow("TP2 Yüzdesi:",
                    self._with_info(self.inp_tp2_pct, _partial_info))
        lay.addWidget(sec)

        # ── Piramitleme ────────────────────────────────────────────
        sec, form = self._make_section("Piramitleme (Pozisyon Ekleme)")
        self.chk_pyramid       = QCheckBox("Piramitleme Aktif")
        self.inp_pyramid_max   = QSpinBox(); self.inp_pyramid_max.setRange(1, 5)
        self.inp_pyramid_score = QDoubleSpinBox()
        self.inp_pyramid_score.setRange(50, 100); self.inp_pyramid_score.setSuffix(" puan")
        form.addRow("", self.chk_pyramid)
        form.addRow("Maks. Ekleme Sayısı:", self.inp_pyramid_max)
        form.addRow("Min. Sinyal Puanı:",   self.inp_pyramid_score)
        lay.addWidget(sec)

        # ── Zaman Bazlı Çıkış ──────────────────────────────────────
        sec, form = self._make_section("Zaman Bazlı Çıkış  (Time Exit)")
        self.chk_time_exit         = QCheckBox("Zaman Bazlı Çıkış Aktif")
        self.inp_time_exit_minutes = QSpinBox()
        self.inp_time_exit_minutes.setRange(1, 120)
        self.inp_time_exit_minutes.setSuffix(" dk")
        form.addRow("",
                    self._with_info(self.chk_time_exit,
                                    "Pozisyon belirlenen süre sonunda TP hedefine ulaşmamışsa "
                                    "TP %50'ye düşürülür ve bu yeni hedefe ulaşınca pozisyon kapanır."))
        form.addRow("Süre Limiti:",
                    self._with_info(self.inp_time_exit_minutes,
                                    "Kaç dakika sonra TP %50'ye düşürülsün. Önerilen: 10 dk."))
        lay.addWidget(sec)

        # ── Smart SL ──────────────────────────────────────────────
        sec, form = self._make_section("Smart SL  (Swing Tabanlı Dur-Kayıp)")
        self.chk_smart_sl          = QCheckBox("Smart SL Aktif")
        self.inp_smart_sl_lookback = QSpinBox(); self.inp_smart_sl_lookback.setRange(5, 100)
        form.addRow("", self.chk_smart_sl)
        form.addRow("Geriye Bakış (bar):", self.inp_smart_sl_lookback)
        lay.addWidget(sec)

        lay.addStretch()
        return scroll

    # ── Filters tab ───────────────────────────────────────────────────

    def _build_filters_tab(self) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        scroll.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setSpacing(4)
        lay.setContentsMargins(4, 6, 4, 6)

        # ── Oturum Güçlendirici ────────────────────────────────────
        sec, form = self._make_section("Oturum Güçlendirici  (Session Boost)")
        self.chk_session_boost = QCheckBox("Session Boost Aktif")
        self.inp_boost_mult    = QDoubleSpinBox()
        self.inp_boost_mult.setRange(1.0, 3.0); self.inp_boost_mult.setDecimals(1)
        self.inp_london_start  = QLineEdit(); self.inp_london_start.setPlaceholderText("08:00")
        self.inp_london_end    = QLineEdit(); self.inp_london_end.setPlaceholderText("09:00")
        self.inp_ny_start      = QLineEdit(); self.inp_ny_start.setPlaceholderText("13:00")
        self.inp_ny_end        = QLineEdit(); self.inp_ny_end.setPlaceholderText("14:00")
        form.addRow("", self.chk_session_boost)
        form.addRow("Güçlendirici Çarpanı:", self.inp_boost_mult)
        form.addRow("Londra Başlangıç (UTC):",
                    self._with_info(self.inp_london_start,
                                    "Londra açılışında (08:00-09:00 UTC) sinyal puanı %50 artar. "
                                    "GOLD en çok bu saatte hareket eder."))
        form.addRow("Londra Bitiş (UTC):",     self.inp_london_end)
        form.addRow("New York Başlangıç (UTC):",
                    self._with_info(self.inp_ny_start,
                                    "New York açılışında (13:00-14:00 UTC) sinyal puanı %50 artar."))
        form.addRow("New York Bitiş (UTC):",   self.inp_ny_end)
        lay.addWidget(sec)

        # ── Spread & Volatilite ────────────────────────────────────
        sec, form = self._make_section("Spread & Volatilite Filtresi")
        self.inp_max_spread = QSpinBox()
        self.inp_max_spread.setRange(0, 500); self.inp_max_spread.setSuffix(" puan")
        self.inp_min_atr    = QDoubleSpinBox()
        self.inp_min_atr.setRange(0.0, 50.0); self.inp_min_atr.setDecimals(2)
        form.addRow("Maks. Spread:",
                    self._with_info(self.inp_max_spread,
                                    "Spread bu değerin üzerindeyse işlem açma. "
                                    "Önerilen: 30 pip."))
        form.addRow("Min. ATR:", self.inp_min_atr)
        lay.addWidget(sec)

        # ── Seans Açılış Filtresi ──────────────────────────────────
        sec, form = self._make_section("Seans Açılış Filtresi  (UTC+3 Türkiye Saati)")
        self.chk_session_filter = QCheckBox("Seans Açılış Filtresi Aktif")
        self.chk_london_filter  = QCheckBox("Londra Filtresi Aktif")
        self.chk_newyork_filter = QCheckBox("New York Filtresi Aktif")
        self.chk_news_session_filter = QCheckBox("Haber Saati Filtresi Aktif")
        self.inp_london_opening = QLineEdit(); self.inp_london_opening.setPlaceholderText("10:00")
        self.inp_newyork_opening = QLineEdit(); self.inp_newyork_opening.setPlaceholderText("16:30")
        self.inp_news_session_time = QLineEdit(); self.inp_news_session_time.setPlaceholderText("15:30")
        self.inp_session_filter_minutes = QSpinBox()
        self.inp_session_filter_minutes.setRange(1, 60); self.inp_session_filter_minutes.setSuffix(" dk")
        self.chk_night_filter = QCheckBox("Gece Filtresi Aktif")
        self.inp_night_filter_start = QLineEdit(); self.inp_night_filter_start.setPlaceholderText("23:00")
        self.inp_night_filter_end = QLineEdit(); self.inp_night_filter_end.setPlaceholderText("01:00")
        form.addRow("",
                    self._with_info(self.chk_session_filter,
                                    "Seans açılışlarından ±N dakika önce/sonra yeni işlem açmaz. "
                                    "Mevcut açık pozisyonlara dokunmaz."))
        form.addRow("", self.chk_london_filter)
        form.addRow("Londra Açılış Saati (UTC+3):",
                    self._with_info(self.inp_london_opening,
                                    "Londra borsası açılışı UTC+3 ile 10:00'dır. "
                                    "Bu saatten ±N dakika içinde işlem açılmaz."))
        form.addRow("", self.chk_newyork_filter)
        form.addRow("New York Açılış Saati (UTC+3):",
                    self._with_info(self.inp_newyork_opening,
                                    "New York / Londra-NY overlap başlangıcı UTC+3 ile 16:30'dur. "
                                    "Bu saatten ±N dakika içinde işlem açılmaz."))
        form.addRow("", self.chk_news_session_filter)
        form.addRow("Haber Saati (UTC+3):",
                    self._with_info(self.inp_news_session_time,
                                    "NFP, CPI gibi ekonomik haberler için sabit saat (varsayılan 15:30). "
                                    "Bu saatten ±N dakika içinde işlem açılmaz."))
        form.addRow("Yasak Bölge Genişliği (±):", self.inp_session_filter_minutes)
        form.addRow("",
                    self._with_info(self.chk_night_filter,
                                    "Gece likiditesi düşük saatlerde yeni işlem açmaz. "
                                    "Varsayılan aralık: 23:00-01:00 (UTC+3)."))
        form.addRow("Gece Başlangıç (UTC+3):", self.inp_night_filter_start)
        form.addRow("Gece Bitiş (UTC+3):", self.inp_night_filter_end)
        lay.addWidget(sec)

        # ── ATR Volatilite Filtresi ────────────────────────────────
        sec, form = self._make_section("ATR Volatilite Filtresi")
        self.inp_atr_max_mult = QDoubleSpinBox()
        self.inp_atr_max_mult.setRange(0.5, 10.0); self.inp_atr_max_mult.setDecimals(1)
        self.inp_atr_min_mult = QDoubleSpinBox()
        self.inp_atr_min_mult.setRange(0.1, 2.0);  self.inp_atr_min_mult.setDecimals(1)
        form.addRow("ATR Maks. Çarpanı:",
                    self._with_info(self.inp_atr_max_mult,
                                    "Mevcut ATR, ortalama x bu değerin üzerindeyse HIGH (yüksek volatilite). "
                                    "Önerilen: 2.0."))
        form.addRow("ATR Min. Çarpanı:",
                    self._with_info(self.inp_atr_min_mult,
                                    "Mevcut ATR, ortalama x bu değerin altındaysa LOW (düşük volatilite). "
                                    "Önerilen: 0.5."))
        lay.addWidget(sec)

        # ── Likidite Sweep ─────────────────────────────────────────
        sec, form = self._make_section("Likidite Sweep")
        self.chk_liquidity_sweep = QCheckBox("Likidite Sweep Aktif")
        form.addRow("",
                    self._with_info(self.chk_liquidity_sweep,
                                    "Önceki gün/H4 yüksek/düşük seviyelerinde fiyatın sweep yapıp "
                                    "geri döndüğünü tespit et ve sinyal olarak kullan."))
        lay.addWidget(sec)

        # ── Cooldown ───────────────────────────────────────────────
        sec, form = self._make_section("Cooldown (Soğuma Süresi)")
        self.inp_cooldown_seconds = QSpinBox()
        self.inp_cooldown_seconds.setRange(0, 3600); self.inp_cooldown_seconds.setSuffix(" sn")
        form.addRow("Cooldown Süresi:",
                    self._with_info(self.inp_cooldown_seconds,
                                    "Son sinyal sonrası yeni işlem açılmadan önce beklenen süre (saniye). "
                                    "Önerilen: 30."))
        lay.addWidget(sec)

        # ── Haber Filtresi ─────────────────────────────────────────
        sec, form = self._make_section("Haber Filtresi")
        self.chk_news_filter = QCheckBox("Haber Filtresi Aktif")
        self.inp_news_before = QSpinBox()
        self.inp_news_before.setRange(0, 120); self.inp_news_before.setSuffix(" dk")
        self.inp_news_after  = QSpinBox()
        self.inp_news_after.setRange(0, 120); self.inp_news_after.setSuffix(" dk")
        self.inp_news_times  = QTextEdit()
        self.inp_news_times.setPlaceholderText("Her satıra bir haber saati (UTC)\nÖrnek:\n14:30\n16:00")
        self.inp_news_times.setFixedHeight(90)
        form.addRow("",
                    self._with_info(self.chk_news_filter,
                                    "Belirlenen saatlerde işlem açmaz. "
                                    "NFP, CPI, FED açıklamaları için kullan."))
        form.addRow("Haberde önce:",     self.inp_news_before)
        form.addRow("Haberden sonra:",   self.inp_news_after)
        form.addRow("Haber Saatleri (UTC):", self.inp_news_times)
        lay.addWidget(sec)

        lay.addStretch()
        return scroll

    # ── Advanced tab ──────────────────────────────────────────────────

    def _build_advanced_tab(self) -> QScrollArea:
        sec, form = self._make_section("Gelişmiş Günlük Kaydı")

        self.inp_log_level = QComboBox()
        self.inp_log_level.addItems(["DEBUG", "INFO", "WARNING", "ERROR"])

        self.inp_log_max_size = QSpinBox()
        self.inp_log_max_size.setRange(1, 500)
        self.inp_log_max_size.setSuffix(" MB")

        form.addRow("Log Seviyesi:",     self.inp_log_level)
        form.addRow("Maks. Log Boyutu:", self.inp_log_max_size)

        return self._scroll_tab(sec)

    # ------------------------------------------------------------------
    # Load / Save
    # ------------------------------------------------------------------

    def _load_to_form(self):
        c     = self._config
        mt5   = c.get("mt5", {})
        trd   = c.get("trading", {})
        strat = c.get("strategy", {})
        bb    = strat.get("bollinger", {})
        ema   = strat.get("ema", {})
        rsi   = strat.get("rsi", {})
        macd  = strat.get("macd", {})
        stoch = strat.get("stochastic", {})
        atr   = strat.get("atr", {})
        cci   = strat.get("cci", {})
        vf    = strat.get("volatility_filter", {})
        sf    = strat.get("spread_filter", {})
        ssl   = strat.get("smart_sl", {})
        risk  = c.get("risk", {})
        filt  = c.get("filters", {})
        log   = c.get("logging", {})

        # MT5
        self.inp_login.setText(str(mt5.get("login", "")))
        self.inp_password.setText(mt5.get("password", ""))
        self.inp_server.setText(mt5.get("server", ""))
        self.inp_timeout.setValue(int(mt5.get("timeout", 10000)))

        # Trading
        self.inp_lot_mode.setCurrentText(trd.get("lot_mode", "risk"))
        self.inp_fixed_lot.setValue(float(trd.get("fixed_lot", 0.01)))
        self.inp_max_lot.setValue(float(trd.get("max_lot", 5.0)))
        self.inp_risk_pct.setValue(float(trd.get("risk_percent", 1.0)))
        self.inp_max_pos.setValue(int(risk.get("max_positions", trd.get("max_open_positions", 3))))
        self.inp_magic.setValue(int(trd.get("magic_number", 20240101)))

        # Strategy
        self.inp_bb_period.setValue(int(bb.get("period", 20)))
        self.inp_bb_dev.setValue(float(bb.get("deviation", 2.0)))
        self.inp_ema_fast.setValue(int(ema.get("fast", 9)))
        self.inp_ema_medium.setValue(int(ema.get("medium", 21)))
        self.inp_ema_slow.setValue(int(ema.get("slow", 50)))
        self.inp_rsi_period.setValue(int(rsi.get("period", 14)))
        self.inp_rsi_ob.setValue(int(rsi.get("overbought", 65)))
        self.inp_rsi_os.setValue(int(rsi.get("oversold", 35)))
        self.inp_macd_fast.setValue(int(macd.get("fast", 12)))
        self.inp_macd_slow.setValue(int(macd.get("slow", 26)))
        self.inp_macd_signal.setValue(int(macd.get("signal", 9)))
        self.inp_stoch_k.setValue(int(stoch.get("k_period", 14)))
        self.inp_stoch_d.setValue(int(stoch.get("d_period", 3)))
        self.inp_stoch_slow.setValue(int(stoch.get("slowing", 3)))
        self.inp_stoch_ob.setValue(int(stoch.get("overbought", 80)))
        self.inp_stoch_os.setValue(int(stoch.get("oversold", 20)))
        self.inp_atr_period.setValue(int(atr.get("period", 14)))
        self.inp_atr_sl.setValue(float(atr.get("sl_multiplier", 1.5)))
        self.inp_atr_tp.setValue(float(atr.get("tp_multiplier", 3.0)))
        self.inp_cci_period.setValue(int(cci.get("period", 20)))
        self.inp_cci_ob.setValue(int(cci.get("overbought", 100)))
        self.inp_cci_os.setValue(int(cci.get("oversold", -100)))
        self.inp_min_signals.setValue(int(strat.get("min_signals_required", 3)))
        self.inp_signal_score_thr.setValue(int(strat.get("signal_score_threshold", 60)))
        self.inp_vol_spike.setValue(float(strat.get("volume_spike_multiplier", 1.5)))
        self.chk_scalping_mode.setChecked(bool(strat.get("scalping_mode", True)))
        # Supertrend
        self.inp_st_period.setValue(int(strat.get("supertrend_period", 10)))
        self.inp_st_mult.setValue(float(strat.get("supertrend_multiplier", 3.0)))
        # EMA200
        self.chk_ema200_enabled.setChecked(bool(strat.get("ema200_enabled", True)))
        # HH/HL
        self.chk_hh_hl_enabled.setChecked(bool(strat.get("hh_hl_enabled", True)))
        self.inp_hh_hl_lookback.setValue(int(strat.get("hh_hl_lookback", 10)))

        # Risk
        daily_loss_enabled = bool(risk.get("daily_loss_limit_enabled", True))
        self.chk_daily_loss_enabled.setChecked(daily_loss_enabled)
        self.inp_daily_loss.setEnabled(daily_loss_enabled)
        self.inp_daily_loss.setValue(float(risk.get("daily_loss_limit_percent", 3.0)))
        self.inp_drawdown.setValue(float(risk.get("drawdown_protection_percent", 5.0)))
        self.chk_trailing.setChecked(bool(risk.get("trailing_stop_enabled", True)))
        self.inp_trailing_atr.setValue(float(risk.get("trailing_stop_atr_multiplier", 1.0)))
        self.chk_be.setChecked(bool(risk.get("breakeven_enabled", True)))
        self.inp_be_trigger.setValue(float(risk.get("breakeven_trigger_percent", 50.0)))
        partial_tp = risk.get("partial_tp_levels", [33, 33, 34])
        self.inp_tp1_pct.setValue(int(partial_tp[0]) if len(partial_tp) > 0 else 33)
        self.inp_tp2_pct.setValue(int(partial_tp[1]) if len(partial_tp) > 1 else 33)
        self.chk_pyramid.setChecked(bool(risk.get("pyramiding_enabled", True)))
        self.inp_pyramid_max.setValue(int(risk.get("pyramiding_max_additions", 2)))
        self.inp_pyramid_score.setValue(float(risk.get("pyramiding_min_score", 70.0)))
        self.chk_time_exit.setChecked(bool(risk.get("time_exit_enabled", True)))
        self.inp_time_exit_minutes.setValue(int(risk.get("time_exit_minutes", 10)))
        self.chk_smart_sl.setChecked(bool(ssl.get("enabled", True)))
        self.inp_smart_sl_lookback.setValue(int(ssl.get("lookback", 20)))

        # Filters — Seans Açılış Filtresi
        self.chk_session_filter.setChecked(bool(filt.get("session_filter_enabled", True)))
        self.chk_london_filter.setChecked(bool(filt.get("london_filter_enabled", True)))
        self.inp_london_opening.setText(filt.get("london_opening_time", "10:00"))
        self.chk_newyork_filter.setChecked(bool(filt.get("newyork_filter_enabled", True)))
        self.inp_newyork_opening.setText(filt.get("newyork_opening_time", "16:30"))
        self.chk_news_session_filter.setChecked(bool(filt.get("news_session_filter_enabled", True)))
        self.inp_news_session_time.setText(filt.get("news_session_time", "15:30"))
        self.inp_session_filter_minutes.setValue(int(filt.get("session_filter_minutes", 15)))
        self.chk_night_filter.setChecked(bool(filt.get("night_filter_enabled", True)))
        self.inp_night_filter_start.setText(str(filt.get("night_filter_start", "23:00")))
        self.inp_night_filter_end.setText(str(filt.get("night_filter_end", "01:00")))

        # Filters
        self.chk_session_boost.setChecked(bool(filt.get("session_boost_enabled", True)))
        self.inp_boost_mult.setValue(float(filt.get("session_boost_multiplier", 1.5)))
        self.inp_london_start.setText(filt.get("london_start", "08:00"))
        self.inp_london_end.setText(filt.get("london_end", "09:00"))
        self.inp_ny_start.setText(filt.get("ny_start", "13:00"))
        self.inp_ny_end.setText(filt.get("ny_end", "14:00"))
        self.inp_max_spread.setValue(int(sf.get("max_spread_points", 30)))
        self.inp_min_atr.setValue(float(vf.get("min_atr", 0.0)))
        # ATR volatility filter multipliers
        self.inp_atr_max_mult.setValue(float(vf.get("atr_max_multiplier", 2.0)))
        self.inp_atr_min_mult.setValue(float(vf.get("atr_min_multiplier", 0.5)))
        # Liquidity sweep
        self.chk_liquidity_sweep.setChecked(bool(strat.get("liquidity_sweep_enabled", True)))
        # Cooldown
        self.inp_cooldown_seconds.setValue(int(strat.get("cooldown_seconds", 30)))
        self.chk_news_filter.setChecked(bool(filt.get("news_filter_enabled", False)))
        self.inp_news_before.setValue(int(filt.get("news_filter_minutes_before", 30)))
        self.inp_news_after.setValue(int(filt.get("news_filter_minutes_after", 15)))
        news_times = filt.get("news_times", [])
        self.inp_news_times.setPlainText("\n".join(str(t) for t in news_times))

        # Logging
        self.inp_log_level.setCurrentText(log.get("level", "INFO"))
        self.inp_log_max_size.setValue(int(log.get("max_size_mb", 50)))

    def _validate(self) -> list:
        """Return a list of validation error messages. Empty list means OK."""
        errors = []
        if self.inp_fixed_lot.value() <= 0:
            errors.append("Sabit Lot sıfır veya negatif olamaz (min 0.01).")
        if self.inp_max_lot.value() <= 0:
            errors.append("Maks. Lot sıfır veya negatif olamaz.")
        if self.inp_risk_pct.value() <= 0:
            errors.append("İşlem Başı Risk %0 veya negatif olamaz (min 0.1%).")
        if self.inp_max_pos.value() <= 0:
            errors.append("Maks. Pozisyon en az 1 olmalıdır.")
        if self.inp_daily_loss.value() <= 0:
            errors.append("Günlük Kayıp Limiti sıfır veya negatif olamaz.")
        if self.inp_drawdown.value() <= 0:
            errors.append("Drawdown Koruması sıfır veya negatif olamaz.")
        tp1 = self.inp_tp1_pct.value()
        tp2 = self.inp_tp2_pct.value()
        if tp1 + tp2 >= 100:
            errors.append(f"TP1+TP2 toplamı ({tp1+tp2}%) 100'den küçük olmalı; kalan %34 trailing için gerekli.")
        return errors

    def _save(self):
        errors = self._validate()
        if errors:
            QMessageBox.warning(self, "Geçersiz Değer",
                                "Lütfen aşağıdaki hataları düzeltin:\n\n" + "\n".join(f"• {e}" for e in errors))
            return

        c = self._config
        # Ensure top-level sections exist (guards against empty/partial config)
        for section in ("mt5", "trading", "strategy", "risk", "filters", "logging"):
            c.setdefault(section, {})
        for sub in ("bollinger", "ema", "rsi", "macd", "stochastic", "atr",
                    "cci", "volatility_filter", "spread_filter", "smart_sl"):
            c["strategy"].setdefault(sub, {})

        c["mt5"]["login"]    = int(self.inp_login.text() or 0)
        c["mt5"]["password"] = self.inp_password.text()
        c["mt5"]["server"]   = self.inp_server.text()
        c["mt5"]["timeout"]  = self.inp_timeout.value()

        c["trading"]["lot_mode"]           = self.inp_lot_mode.currentText()
        c["trading"]["fixed_lot"]          = self.inp_fixed_lot.value()
        c["trading"]["max_lot"]            = self.inp_max_lot.value()
        c["trading"]["risk_percent"]       = self.inp_risk_pct.value()
        c["trading"]["max_open_positions"] = self.inp_max_pos.value()
        c["risk"]["max_positions"]         = self.inp_max_pos.value()
        c["trading"]["magic_number"]       = self.inp_magic.value()

        c["strategy"]["bollinger"]["period"]    = self.inp_bb_period.value()
        c["strategy"]["bollinger"]["deviation"] = self.inp_bb_dev.value()
        c["strategy"]["ema"]["fast"]   = self.inp_ema_fast.value()
        c["strategy"]["ema"]["medium"] = self.inp_ema_medium.value()
        c["strategy"]["ema"]["slow"]   = self.inp_ema_slow.value()
        c["strategy"]["rsi"]["period"]     = self.inp_rsi_period.value()
        c["strategy"]["rsi"]["overbought"] = self.inp_rsi_ob.value()
        c["strategy"]["rsi"]["oversold"]   = self.inp_rsi_os.value()
        c["strategy"]["macd"]["fast"]   = self.inp_macd_fast.value()
        c["strategy"]["macd"]["slow"]   = self.inp_macd_slow.value()
        c["strategy"]["macd"]["signal"] = self.inp_macd_signal.value()
        c["strategy"]["stochastic"]["k_period"]   = self.inp_stoch_k.value()
        c["strategy"]["stochastic"]["d_period"]   = self.inp_stoch_d.value()
        c["strategy"]["stochastic"]["slowing"]    = self.inp_stoch_slow.value()
        c["strategy"]["stochastic"]["overbought"] = self.inp_stoch_ob.value()
        c["strategy"]["stochastic"]["oversold"]   = self.inp_stoch_os.value()
        c["strategy"]["atr"]["period"]        = self.inp_atr_period.value()
        c["strategy"]["atr"]["sl_multiplier"] = self.inp_atr_sl.value()
        c["strategy"]["atr"]["tp_multiplier"] = self.inp_atr_tp.value()
        c["strategy"]["cci"]["period"]     = self.inp_cci_period.value()
        c["strategy"]["cci"]["overbought"] = self.inp_cci_ob.value()
        c["strategy"]["cci"]["oversold"]   = self.inp_cci_os.value()
        c["strategy"]["min_signals_required"]    = self.inp_min_signals.value()
        c["strategy"]["signal_score_threshold"]  = self.inp_signal_score_thr.value()
        c["strategy"]["volume_spike_multiplier"] = self.inp_vol_spike.value()
        c["strategy"]["scalping_mode"]           = self.chk_scalping_mode.isChecked()
        c["strategy"]["spread_filter"]["max_spread_points"] = self.inp_max_spread.value()
        c["strategy"]["volatility_filter"]["min_atr"]            = self.inp_min_atr.value()
        c["strategy"]["volatility_filter"]["atr_max_multiplier"] = self.inp_atr_max_mult.value()
        c["strategy"]["volatility_filter"]["atr_min_multiplier"] = self.inp_atr_min_mult.value()
        c["strategy"]["smart_sl"]["enabled"]  = self.chk_smart_sl.isChecked()
        c["strategy"]["smart_sl"]["lookback"] = self.inp_smart_sl_lookback.value()
        c["strategy"]["supertrend_period"]     = self.inp_st_period.value()
        c["strategy"]["supertrend_multiplier"] = self.inp_st_mult.value()
        c["strategy"]["ema200_enabled"]        = self.chk_ema200_enabled.isChecked()
        c["strategy"]["hh_hl_enabled"]         = self.chk_hh_hl_enabled.isChecked()
        c["strategy"]["hh_hl_lookback"]        = self.inp_hh_hl_lookback.value()
        c["strategy"]["liquidity_sweep_enabled"] = self.chk_liquidity_sweep.isChecked()
        c["strategy"]["cooldown_seconds"]      = self.inp_cooldown_seconds.value()

        c["risk"]["daily_loss_limit_enabled"]    = self.chk_daily_loss_enabled.isChecked()
        c["risk"]["daily_loss_limit_percent"]    = self.inp_daily_loss.value()
        c["risk"]["drawdown_protection_percent"] = self.inp_drawdown.value()
        c["risk"]["trailing_stop_enabled"]         = self.chk_trailing.isChecked()
        c["risk"]["trailing_stop_atr_multiplier"]  = self.inp_trailing_atr.value()
        c["risk"]["breakeven_enabled"]             = self.chk_be.isChecked()
        c["risk"]["breakeven_trigger_percent"]     = self.inp_be_trigger.value()
        tp1 = self.inp_tp1_pct.value()
        tp2 = self.inp_tp2_pct.value()
        tp3 = max(1, 100 - tp1 - tp2)
        c["risk"]["partial_tp_levels"]           = [tp1, tp2, tp3]
        c["risk"]["pyramiding_enabled"]          = self.chk_pyramid.isChecked()
        c["risk"]["pyramiding_max_additions"]    = self.inp_pyramid_max.value()
        c["risk"]["pyramiding_min_score"]        = self.inp_pyramid_score.value()
        c["risk"]["time_exit_enabled"]           = self.chk_time_exit.isChecked()
        c["risk"]["time_exit_minutes"]           = self.inp_time_exit_minutes.value()

        c["filters"]["session_filter_enabled"]       = self.chk_session_filter.isChecked()
        c["filters"]["london_filter_enabled"]        = self.chk_london_filter.isChecked()
        c["filters"]["london_opening_time"]          = self.inp_london_opening.text().strip() or "10:00"
        c["filters"]["newyork_filter_enabled"]       = self.chk_newyork_filter.isChecked()
        c["filters"]["newyork_opening_time"]         = self.inp_newyork_opening.text().strip() or "16:30"
        c["filters"]["news_session_filter_enabled"]  = self.chk_news_session_filter.isChecked()
        c["filters"]["news_session_time"]            = self.inp_news_session_time.text().strip() or "15:30"
        c["filters"]["session_filter_minutes"]       = self.inp_session_filter_minutes.value()
        c["filters"]["night_filter_enabled"]         = self.chk_night_filter.isChecked()
        c["filters"]["night_filter_start"]           = self.inp_night_filter_start.text().strip() or "23:00"
        c["filters"]["night_filter_end"]             = self.inp_night_filter_end.text().strip() or "01:00"

        c["filters"]["session_boost_enabled"]    = self.chk_session_boost.isChecked()
        c["filters"]["session_boost_multiplier"] = self.inp_boost_mult.value()
        c["filters"]["london_start"]             = self.inp_london_start.text().strip() or "08:00"
        c["filters"]["london_end"]               = self.inp_london_end.text().strip()   or "09:00"
        c["filters"]["ny_start"]                 = self.inp_ny_start.text().strip()     or "13:00"
        c["filters"]["ny_end"]                   = self.inp_ny_end.text().strip()       or "14:00"
        c["filters"]["news_filter_enabled"]      = self.chk_news_filter.isChecked()
        c["filters"]["news_filter_minutes_before"] = self.inp_news_before.value()
        c["filters"]["news_filter_minutes_after"]  = self.inp_news_after.value()
        raw_times = self.inp_news_times.toPlainText().strip()
        c["filters"]["news_times"] = [
            t.strip() for t in raw_times.splitlines() if t.strip()
        ]

        c["logging"]["level"]       = self.inp_log_level.currentText()
        c["logging"]["max_size_mb"] = self.inp_log_max_size.value()

        try:
            _save_config(c)
            self.settings_saved.emit(c)
            self.lbl_save_ok.show()
            QTimer.singleShot(3000, self.lbl_save_ok.hide)
        except Exception as exc:
            QMessageBox.critical(self, "Hata", f"Ayarlar kaydedilemedi:\n{exc}")
