"""
BacktestRunner — mum mum stratejiyi simüle eder ve sanal işlemleri yönetir.

Her M5 mumunda:
  1. O ana kadar oluşmuş H1 / M15 / M5 / M1 verilerini dilimlere keser.
  2. strategy.analyze() çağırır.
  3. Sinyal varsa ve açık pozisyon yoksa sanal pozisyon açar.
  4. Her mumda açık pozisyonlar için SL/TP kontrolü yapar.
  5. Kapanan işlemi trades listesine ekler.

Spread ve komisyon config üzerinden uygulanır.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

# Proje kökünü path'e ekle
_HERE = Path(__file__).resolve().parent
_PROJECT_ROOT = _HERE.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.strategy import GoldStrategy, SignalResult  # noqa: E402


# ---------------------------------------------------------------------------
# Veri yapıları
# ---------------------------------------------------------------------------

@dataclass
class VirtualPosition:
    """Açık sanal pozisyonu temsil eder."""
    ticket: int
    direction: str          # "BUY" veya "SELL"
    entry_price: float
    sl: float
    tp: float
    lot: float
    open_time: datetime
    entry_bar_idx: int
    commission: float = 0.0  # Açılış komisyonu (para birimi)


@dataclass
class ClosedTrade:
    """Kapanmış bir işlemi temsil eder."""
    ticket: int
    direction: str
    entry_price: float
    close_price: float
    sl: float
    tp: float
    lot: float
    open_time: datetime
    close_time: datetime
    duration_bars: int
    pnl: float              # Net kar/zarar (spread + komisyon düşülmüş)
    close_reason: str       # "SL", "TP", "FORCED"
    commission: float
    spread_cost: float


# ---------------------------------------------------------------------------
# BacktestRunner
# ---------------------------------------------------------------------------

class BacktestRunner:
    """
    Geçmiş veri üzerinde stratejiyi simüle eder.

    Parametreler
    ------------
    config : dict
        Aşağıdaki anahtarları tanır::

            {
              "symbol"     : "XAUUSD",
              "lot"        : 0.01,       # sabit lot (risk modu yok)
              "spread"     : 20,         # puan cinsinden (GOLD için 20 puan = 0.20 $)
              "commission" : 3.5,        # lot başına USD (round-trip yarısı)
              "point_value": 0.01,       # 1 puan = kaç para birimi (XAUUSD mini lot)
              "max_open"   : 1,          # aynı anda en fazla kaç pozisyon
            }
    """

    DEFAULT_CONFIG = {
        "symbol"     : "XAUUSD",
        "lot"        : 0.01,
        "spread"     : 20,          # puan
        "commission" : 3.5,         # USD / lot / yön
        "point_value": 0.01,        # XAUUSD: 0.01 lot × 1 puan ≈ 0.01 $
        "max_open"   : 1,
    }

    def __init__(self, config: Optional[dict] = None, strategy_config: Optional[dict] = None):
        self.config = {**self.DEFAULT_CONFIG, **(config or {})}
        self.strategy = GoldStrategy(strategy_config or {})

        self.trades: List[ClosedTrade] = []
        self._open: List[VirtualPosition] = []
        self._ticket_seq = 1

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self, data: Dict[str, pd.DataFrame]) -> List[ClosedTrade]:
        """
        Backtest'i çalıştırır.

        Parameters
        ----------
        data : {"H1": df_h1, "M15": df_m15, "M5": df_m5, "M1": df_m1}
               Tüm zaman dilimlerini içeren sözlük.

        Returns
        -------
        Kapanmış işlemlerin listesi (ClosedTrade).
        """
        self.trades.clear()
        self._open.clear()
        self._ticket_seq = 1

        df_h1  = data.get("H1",  pd.DataFrame())
        df_m15 = data.get("M15", pd.DataFrame())
        df_m5  = data.get("M5",  pd.DataFrame())
        df_m1  = data.get("M1",  pd.DataFrame())

        if df_m5.empty:
            print("[Runner] M5 verisi boş, backtest durduruluyor.")
            return self.trades

        print(f"[Runner] Backtest başlıyor: {len(df_m5)} M5 mumu")

        warmup = 60  # ilk 60 mumu ısınma için atla (indikatör stabilizasyonu)

        for i in range(warmup, len(df_m5)):
            bar = df_m5.iloc[i]
            bar_time: datetime = bar["time"].to_pydatetime() if hasattr(bar["time"], "to_pydatetime") else bar["time"]

            # --- Açık pozisyonları kontrol et ---
            self._check_exits(bar, i, bar_time)

            # --- Yeni sinyal üret ---
            if len(self._open) < self.config["max_open"]:
                signal = self._get_signal(df_m5, df_h1, df_m15, df_m1, i, bar_time)
                if signal and signal.direction in ("BUY", "SELL"):
                    self._open_position(signal, bar, i, bar_time)

        # --- Kalan açık pozisyonları zorla kapat ---
        if self._open and not df_m5.empty:
            last_bar  = df_m5.iloc[-1]
            last_time = last_bar["time"].to_pydatetime() if hasattr(last_bar["time"], "to_pydatetime") else last_bar["time"]
            for pos in list(self._open):
                self._close_position(pos, last_bar["close"], last_time,
                                     len(df_m5) - 1 - pos.entry_bar_idx, "FORCED")
            self._open.clear()

        print(f"[Runner] Backtest tamamlandı: {len(self.trades)} işlem")
        return self.trades

    # ------------------------------------------------------------------
    # Sinyal üretimi
    # ------------------------------------------------------------------

    def _get_signal(
        self,
        df_m5: pd.DataFrame,
        df_h1: pd.DataFrame,
        df_m15: pd.DataFrame,
        df_m1: pd.DataFrame,
        i: int,
        bar_time: datetime,
    ) -> Optional[SignalResult]:
        """O ana kadar görünen veriyi keserek stratejiyi çağırır."""
        slice_m5  = df_m5.iloc[: i + 1].copy()
        slice_h1  = self._slice_up_to(df_h1,  bar_time)
        slice_m15 = self._slice_up_to(df_m15, bar_time)
        slice_m1  = self._slice_up_to(df_m1,  bar_time)

        spread = float(self.config["spread"])

        try:
            signal = self.strategy.analyze(
                df_m5=slice_m5,
                df_h1=slice_h1 if not slice_h1.empty else None,
                df_m1=slice_m1 if not slice_m1.empty else None,
                df_m15=slice_m15 if not slice_m15.empty else None,
                spread=spread,
            )
        except Exception as exc:
            print(f"[Runner] analyze() hatası bar {i}: {exc}")
            return None

        return signal

    # ------------------------------------------------------------------
    # Pozisyon yönetimi
    # ------------------------------------------------------------------

    def _open_position(
        self,
        signal: SignalResult,
        bar: pd.Series,
        bar_idx: int,
        bar_time: datetime,
    ):
        spread_pts  = float(self.config["spread"])
        point_value = float(self.config["point_value"])
        lot         = float(self.config["lot"])
        commission  = float(self.config["commission"]) * lot  # açılış komisyonu

        # Spread maliyetini giriş fiyatına yansıt
        if signal.direction == "BUY":
            entry = bar["close"] + spread_pts * point_value
        else:
            entry = bar["close"] - spread_pts * point_value

        sl = signal.sl_price
        tp = signal.tp_price

        # Sinyal geçersizse atla
        if sl == 0.0 or tp == 0.0:
            return

        pos = VirtualPosition(
            ticket        = self._ticket_seq,
            direction     = signal.direction,
            entry_price   = entry,
            sl            = sl,
            tp            = tp,
            lot           = lot,
            open_time     = bar_time,
            entry_bar_idx = bar_idx,
            commission    = commission,
        )
        self._ticket_seq += 1
        self._open.append(pos)

    def _check_exits(self, bar: pd.Series, bar_idx: int, bar_time: datetime):
        """Mevcut mum içinde SL veya TP tetiklenip tetiklenmediğini kontrol et."""
        high  = float(bar["high"])
        low   = float(bar["low"])
        close = float(bar["close"])

        for pos in list(self._open):
            reason: Optional[str] = None
            exit_price: float     = close

            if pos.direction == "BUY":
                if low <= pos.sl:
                    reason     = "SL"
                    exit_price = pos.sl
                elif high >= pos.tp:
                    reason     = "TP"
                    exit_price = pos.tp
            else:  # SELL
                if high >= pos.sl:
                    reason     = "SL"
                    exit_price = pos.sl
                elif low <= pos.tp:
                    reason     = "TP"
                    exit_price = pos.tp

            if reason:
                duration = bar_idx - pos.entry_bar_idx
                self._close_position(pos, exit_price, bar_time, duration, reason)
                self._open.remove(pos)

    def _close_position(
        self,
        pos: VirtualPosition,
        close_price: float,
        close_time: datetime,
        duration_bars: int,
        reason: str,
    ):
        point_value  = float(self.config["point_value"])
        spread_pts   = float(self.config["spread"])
        commission   = pos.commission  # kapanışta aynı komisyon tekrar

        # Spread kapanış maliyeti
        if pos.direction == "BUY":
            spread_cost = spread_pts * point_value * pos.lot
        else:
            spread_cost = spread_pts * point_value * pos.lot

        # Pip P&L
        if pos.direction == "BUY":
            price_diff = close_price - pos.entry_price
        else:
            price_diff = pos.entry_price - close_price

        # Lot bazlı P&L (XAUUSD: 1 lot = 100 oz, mini = 10 oz, micro = 1 oz)
        # point_value zaten lot başına ayarlanmış; burada puan sayısı × değer
        raw_pnl = price_diff / point_value * point_value * pos.lot * 100
        # Basitleştirilmiş: price_diff × lot × 100 (standart XAUUSD hesabı)
        raw_pnl = price_diff * pos.lot * 100

        net_pnl = raw_pnl - spread_cost - commission - pos.commission

        trade = ClosedTrade(
            ticket       = pos.ticket,
            direction    = pos.direction,
            entry_price  = pos.entry_price,
            close_price  = close_price,
            sl           = pos.sl,
            tp           = pos.tp,
            lot          = pos.lot,
            open_time    = pos.open_time,
            close_time   = close_time,
            duration_bars= duration_bars,
            pnl          = round(net_pnl, 2),
            close_reason = reason,
            commission   = commission + pos.commission,
            spread_cost  = round(spread_cost, 4),
        )
        self.trades.append(trade)

    # ------------------------------------------------------------------
    # Yardımcı
    # ------------------------------------------------------------------

    @staticmethod
    def _slice_up_to(df: pd.DataFrame, bar_time: datetime) -> pd.DataFrame:
        """bar_time'a kadar olan (dahil) satırları döndürür."""
        if df.empty:
            return df
        mask = df["time"] <= pd.Timestamp(bar_time)
        return df.loc[mask].copy()
