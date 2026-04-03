"""
BacktestMetrics — backtest işlemlerinden performans istatistikleri hesaplar.

Hesaplanan metrikler:
  - Toplam işlem sayısı
  - Win rate (%)
  - Toplam kar/zarar
  - Max drawdown (%)
  - Sharpe ratio (günlük getiriler üzerinden)
  - Profit factor
  - Ortalama kazanç / ortalama kayıp
  - En uzun kazanç serisi / kayıp serisi
  - Equity curve listesi
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional

try:
    # backtest_runner aynı pakette; yoksa ClosedTrade'i dışarıdan da geçirebilirsin
    from backtest_runner import ClosedTrade
except ImportError:
    from BacktestApp.backtest_runner import ClosedTrade  # type: ignore


@dataclass
class MetricsResult:
    """Hesaplanan tüm metrikleri tutan veri sınıfı."""
    total_trades: int       = 0
    win_count: int          = 0
    loss_count: int         = 0
    win_rate: float         = 0.0      # yüzde

    total_pnl: float        = 0.0
    gross_profit: float     = 0.0
    gross_loss: float       = 0.0

    profit_factor: float    = 0.0      # gross_profit / |gross_loss|; ∞ → -1
    sharpe_ratio: float     = 0.0

    avg_win: float          = 0.0
    avg_loss: float         = 0.0
    avg_pnl: float          = 0.0

    max_drawdown: float     = 0.0      # yüzde (başlangıç bakiyesine göre)
    max_drawdown_abs: float = 0.0      # mutlak değer (para)

    max_win_streak: int     = 0
    max_loss_streak: int    = 0

    equity_curve: List[float] = field(default_factory=list)

    # SL / TP dağılımı
    sl_count: int           = 0
    tp_count: int           = 0
    forced_count: int       = 0

    def __str__(self) -> str:
        pf = f"{self.profit_factor:.2f}" if self.profit_factor >= 0 else "∞"
        lines = [
            "=" * 48,
            "           BACKTEST SONUÇLARI",
            "=" * 48,
            f"  Toplam İşlem        : {self.total_trades}",
            f"  Kazanan / Kaybeden  : {self.win_count} / {self.loss_count}",
            f"  Win Rate            : {self.win_rate:.1f}%",
            f"  Toplam P&L          : {self.total_pnl:+.2f}",
            f"  Brüt Kâr            : {self.gross_profit:.2f}",
            f"  Brüt Zarar          : {self.gross_loss:.2f}",
            f"  Profit Factor       : {pf}",
            f"  Sharpe Ratio        : {self.sharpe_ratio:.3f}",
            f"  Ort. Kazanç         : {self.avg_win:.2f}",
            f"  Ort. Kayıp          : {self.avg_loss:.2f}",
            f"  Max Drawdown        : {self.max_drawdown:.2f}%  ({self.max_drawdown_abs:.2f})",
            f"  En Uzun Kzn Serisi  : {self.max_win_streak}",
            f"  En Uzun Kyr Serisi  : {self.max_loss_streak}",
            f"  SL / TP / Forced    : {self.sl_count} / {self.tp_count} / {self.forced_count}",
            "=" * 48,
        ]
        return "\n".join(lines)


class BacktestMetrics:
    """
    Backtest sonuçlarından performans metrikleri üretir.

    Kullanım::

        metrics = BacktestMetrics(initial_balance=10_000)
        result  = metrics.calculate(trades)
        print(result)
    """

    def __init__(self, initial_balance: float = 10_000.0):
        self.initial_balance = initial_balance

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def calculate(self, trades: List[ClosedTrade]) -> MetricsResult:
        """
        Tüm metrikleri hesaplar.

        Parameters
        ----------
        trades : BacktestRunner.trades listesi (ClosedTrade nesneleri)

        Returns
        -------
        MetricsResult
        """
        result = MetricsResult()

        if not trades:
            return result

        pnls = [t.pnl for t in trades]

        # --- Temel sayımlar ---
        result.total_trades = len(trades)
        result.win_count    = sum(1 for p in pnls if p > 0)
        result.loss_count   = sum(1 for p in pnls if p <= 0)
        result.win_rate     = (result.win_count / result.total_trades * 100
                               if result.total_trades else 0.0)

        # --- Toplam P&L ---
        result.total_pnl    = round(sum(pnls), 2)
        result.gross_profit = round(sum(p for p in pnls if p > 0), 2)
        result.gross_loss   = round(abs(sum(p for p in pnls if p <= 0)), 2)
        result.avg_pnl      = round(result.total_pnl / result.total_trades, 4)

        # --- Ortalama kazanç / kayıp ---
        wins   = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        result.avg_win  = round(sum(wins)   / len(wins),   4) if wins   else 0.0
        result.avg_loss = round(sum(losses) / len(losses), 4) if losses else 0.0

        # --- Profit factor ---
        if result.gross_loss > 0:
            result.profit_factor = round(result.gross_profit / result.gross_loss, 4)
        else:
            result.profit_factor = float("inf") if result.gross_profit > 0 else 0.0

        # --- Equity curve ---
        equity = self.initial_balance
        curve  = [equity]
        for p in pnls:
            equity += p
            curve.append(round(equity, 2))
        result.equity_curve = curve

        # --- Max Drawdown ---
        result.max_drawdown, result.max_drawdown_abs = self._max_drawdown(curve)

        # --- Sharpe Ratio (günlük getiri yaklaşımı) ---
        result.sharpe_ratio = self._sharpe(pnls)

        # --- Seri (streak) analizi ---
        result.max_win_streak, result.max_loss_streak = self._streaks(pnls)

        # --- Kapanış sebebi dağılımı ---
        result.sl_count     = sum(1 for t in trades if t.close_reason == "SL")
        result.tp_count     = sum(1 for t in trades if t.close_reason == "TP")
        result.forced_count = sum(1 for t in trades if t.close_reason == "FORCED")

        return result

    # ------------------------------------------------------------------
    # Dahili hesaplamalar
    # ------------------------------------------------------------------

    @staticmethod
    def _max_drawdown(equity_curve: List[float]):
        """
        Equity curve üzerinden en büyük düşüşü hesaplar.

        Returns
        -------
        (max_dd_pct, max_dd_abs)  : (yüzde, mutlak değer)
        """
        if not equity_curve:
            return 0.0, 0.0

        peak       = equity_curve[0]
        max_dd_abs = 0.0
        max_dd_pct = 0.0

        for val in equity_curve:
            if val > peak:
                peak = val
            dd_abs = peak - val
            if dd_abs > max_dd_abs:
                max_dd_abs = dd_abs
                max_dd_pct = (dd_abs / peak * 100) if peak > 0 else 0.0

        return round(max_dd_pct, 2), round(max_dd_abs, 2)

    @staticmethod
    def _sharpe(pnls: List[float], risk_free: float = 0.0) -> float:
        """
        Annualised Sharpe ratio (252 gün varsayımıyla).

        İşlem başına getiri = pnl; piyasa faizini (risk-free) düşme opsiyonu var.
        """
        n = len(pnls)
        if n < 2:
            return 0.0

        mean  = sum(pnls) / n
        var   = sum((p - mean) ** 2 for p in pnls) / (n - 1)
        std   = math.sqrt(var) if var > 0 else 0.0

        if std == 0:
            return 0.0

        # İşlem başına Sharpe → yıllık faktörle ölçeklendirme
        # Günde ortalama ~5 M5 işlem varsayımıyla yıllık katsayı
        sharpe = (mean - risk_free) / std * math.sqrt(252)
        return round(sharpe, 4)

    @staticmethod
    def _streaks(pnls: List[float]):
        """En uzun kazanç ve kayıp serilerini döndürür."""
        max_win = max_loss = 0
        cur_win = cur_loss = 0

        for p in pnls:
            if p > 0:
                cur_win  += 1
                cur_loss  = 0
            else:
                cur_loss += 1
                cur_win   = 0
            max_win  = max(max_win,  cur_win)
            max_loss = max(max_loss, cur_loss)

        return max_win, max_loss
