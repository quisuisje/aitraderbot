"""Backtest report generation and file output.

Creates detailed CSV trade logs and comprehensive text reports
after a backtest run completes.
"""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class BacktestTrade:
    """A single virtual trade recorded during backtest."""
    trade_id: int
    symbol: str
    direction: str
    timeframe: str
    bar_time: datetime
    entry_price: float
    tp_price: float
    sl_price: float
    exit_price: float = 0.0
    result: str = ""           # "tp", "sl", "timeout"
    profit_pips: float = 0.0
    profit_usd: float = 0.0
    duration_min: float = 0.0
    score: float = 0.0
    confidence: float = 0.0
    signals: list[str] = field(default_factory=list)
    trend_strength: float = 0.0
    market_regime: str = ""
    rr_ratio: float = 0.0
    atr: float = 0.0
    close_time: datetime | None = None


@dataclass
class BacktestResult:
    """Aggregated results from a complete backtest run."""
    start_date: str
    end_date: str
    symbols: list[str]
    timeframes: list[str]
    initial_balance: float
    final_balance: float
    trades: list[BacktestTrade] = field(default_factory=list)

    @property
    def total_trades(self) -> int:
        return len(self.trades)

    @property
    def tp_count(self) -> int:
        return sum(1 for t in self.trades if t.result == "tp")

    @property
    def sl_count(self) -> int:
        return sum(1 for t in self.trades if t.result == "sl")

    @property
    def timeout_count(self) -> int:
        return sum(1 for t in self.trades if t.result == "timeout")

    @property
    def win_rate(self) -> float:
        closed = self.tp_count + self.sl_count
        if closed == 0:
            return 0.0
        return self.tp_count / closed * 100

    @property
    def total_profit_pips(self) -> float:
        return sum(t.profit_pips for t in self.trades)

    @property
    def total_profit_usd(self) -> float:
        return sum(t.profit_usd for t in self.trades)

    @property
    def profit_factor(self) -> float:
        gross_profit = sum(t.profit_usd for t in self.trades if t.profit_usd > 0)
        gross_loss = abs(sum(t.profit_usd for t in self.trades if t.profit_usd < 0))
        if gross_loss == 0:
            return float("inf") if gross_profit > 0 else 0.0
        return gross_profit / gross_loss

    @property
    def max_drawdown_usd(self) -> float:
        peak = self.initial_balance
        max_dd = 0.0
        balance = self.initial_balance
        for t in self.trades:
            balance += t.profit_usd
            if balance > peak:
                peak = balance
            dd = peak - balance
            if dd > max_dd:
                max_dd = dd
        return max_dd

    @property
    def max_drawdown_pct(self) -> float:
        peak = self.initial_balance
        max_dd_pct = 0.0
        balance = self.initial_balance
        for t in self.trades:
            balance += t.profit_usd
            if balance > peak:
                peak = balance
            if peak > 0:
                dd_pct = (peak - balance) / peak * 100
                if dd_pct > max_dd_pct:
                    max_dd_pct = dd_pct
        return max_dd_pct

    @property
    def avg_profit_per_trade(self) -> float:
        if not self.trades:
            return 0.0
        return self.total_profit_usd / len(self.trades)

    @property
    def avg_duration_min(self) -> float:
        if not self.trades:
            return 0.0
        return sum(t.duration_min for t in self.trades) / len(self.trades)

    @property
    def max_consecutive_wins(self) -> int:
        max_streak = 0
        streak = 0
        for t in self.trades:
            if t.result == "tp":
                streak += 1
                max_streak = max(max_streak, streak)
            else:
                streak = 0
        return max_streak

    @property
    def max_consecutive_losses(self) -> int:
        max_streak = 0
        streak = 0
        for t in self.trades:
            if t.result == "sl":
                streak += 1
                max_streak = max(max_streak, streak)
            else:
                streak = 0
        return max_streak

    @property
    def best_trade_usd(self) -> float:
        if not self.trades:
            return 0.0
        return max(t.profit_usd for t in self.trades)

    @property
    def worst_trade_usd(self) -> float:
        if not self.trades:
            return 0.0
        return min(t.profit_usd for t in self.trades)

    @property
    def avg_rr_ratio(self) -> float:
        rr_vals = [t.rr_ratio for t in self.trades if t.rr_ratio > 0]
        if not rr_vals:
            return 0.0
        return sum(rr_vals) / len(rr_vals)


def _signal_stats(trades: list[BacktestTrade]) -> dict[str, dict[str, float | int]]:
    """Calculate per-signal performance stats."""
    stats: dict[str, dict[str, float | int]] = {}
    for t in trades:
        for sig in t.signals:
            if sig not in stats:
                stats[sig] = {"total": 0, "tp": 0, "sl": 0, "timeout": 0, "profit_pips": 0.0}
            stats[sig]["total"] += 1
            if t.result == "tp":
                stats[sig]["tp"] += 1
            elif t.result == "sl":
                stats[sig]["sl"] += 1
            else:
                stats[sig]["timeout"] += 1
            stats[sig]["profit_pips"] += t.profit_pips
    return stats


def _timeframe_stats(trades: list[BacktestTrade]) -> dict[str, dict[str, float | int]]:
    """Calculate per-timeframe performance stats."""
    stats: dict[str, dict[str, float | int]] = {}
    for t in trades:
        tf = t.timeframe
        if tf not in stats:
            stats[tf] = {"total": 0, "tp": 0, "sl": 0, "profit_pips": 0.0}
        stats[tf]["total"] += 1
        if t.result == "tp":
            stats[tf]["tp"] += 1
        elif t.result == "sl":
            stats[tf]["sl"] += 1
        stats[tf]["profit_pips"] += t.profit_pips
    return stats


def _direction_stats(trades: list[BacktestTrade]) -> dict[str, dict[str, float | int]]:
    """Calculate per-direction (long/short) stats."""
    stats: dict[str, dict[str, float | int]] = {}
    for t in trades:
        d = t.direction
        if d not in stats:
            stats[d] = {"total": 0, "tp": 0, "sl": 0, "profit_pips": 0.0, "profit_usd": 0.0}
        stats[d]["total"] += 1
        if t.result == "tp":
            stats[d]["tp"] += 1
        elif t.result == "sl":
            stats[d]["sl"] += 1
        stats[d]["profit_pips"] += t.profit_pips
        stats[d]["profit_usd"] += t.profit_usd
    return stats


def _hourly_stats(trades: list[BacktestTrade]) -> dict[int, dict[str, float | int]]:
    """Calculate per-hour performance stats."""
    stats: dict[int, dict[str, float | int]] = {}
    for t in trades:
        h = t.bar_time.hour
        if h not in stats:
            stats[h] = {"total": 0, "tp": 0, "sl": 0, "profit_pips": 0.0}
        stats[h]["total"] += 1
        if t.result == "tp":
            stats[h]["tp"] += 1
        elif t.result == "sl":
            stats[h]["sl"] += 1
        stats[h]["profit_pips"] += t.profit_pips
    return stats


def _equity_curve(initial_balance: float, trades: list[BacktestTrade]) -> list[float]:
    """Return equity curve as list of balances after each trade."""
    curve = [initial_balance]
    balance = initial_balance
    for t in trades:
        balance += t.profit_usd
        curve.append(balance)
    return curve


def generate_report_text(result: BacktestResult) -> str:
    """Generate comprehensive human-readable report."""
    lines: list[str] = []

    # === HEADER ===
    lines.append("=" * 50)
    lines.append("         BACKTEST RAPORU")
    lines.append("=" * 50)
    lines.append(f"Tarih Aralığı : {result.start_date} → {result.end_date}")
    lines.append(f"Semboller     : {', '.join(result.symbols)}")
    lines.append(f"Zaman Dilimleri: {', '.join(result.timeframes)}")
    lines.append(f"Oluşturulma   : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("")

    # === GENEL ÖZET ===
    lines.append("-" * 50)
    lines.append("📊 GENEL ÖZET")
    lines.append("-" * 50)
    lines.append(f"Toplam İşlem      : {result.total_trades}")
    lines.append(f"TP (Kazanç)       : {result.tp_count}")
    lines.append(f"SL (Kayıp)        : {result.sl_count}")
    lines.append(f"Zaman Aşımı       : {result.timeout_count}")
    lines.append(f"Kazanma Oranı     : {result.win_rate:.1f}%")
    lines.append(f"Profit Factor     : {result.profit_factor:.2f}")
    lines.append("")
    lines.append(f"Başlangıç Bakiye  : ${result.initial_balance:,.2f}")
    lines.append(f"Bitiş Bakiye      : ${result.final_balance:,.2f}")
    lines.append(f"Net Kar/Zarar     : ${result.total_profit_usd:+,.2f}")
    lines.append(f"Net Kar/Zarar Pip : {result.total_profit_pips:+,.1f} pip")
    lines.append(f"Getiri            : {((result.final_balance / result.initial_balance) - 1) * 100:+.2f}%")
    lines.append("")
    lines.append(f"Max Drawdown      : ${result.max_drawdown_usd:,.2f} ({result.max_drawdown_pct:.1f}%)")
    lines.append(f"Ort. İşlem Karı   : ${result.avg_profit_per_trade:+,.2f}")
    lines.append(f"Ort. İşlem Süresi : {result.avg_duration_min:.1f} dk")
    lines.append(f"Ort. RR Oranı     : {result.avg_rr_ratio:.2f}")
    lines.append("")
    lines.append(f"En İyi İşlem      : ${result.best_trade_usd:+,.2f}")
    lines.append(f"En Kötü İşlem     : ${result.worst_trade_usd:+,.2f}")
    lines.append(f"Maks Ard Arda Kazanç : {result.max_consecutive_wins}")
    lines.append(f"Maks Ard Arda Kayıp  : {result.max_consecutive_losses}")
    lines.append("")

    # === YÖN ANALİZİ ===
    dir_stats = _direction_stats(result.trades)
    if dir_stats:
        lines.append("-" * 50)
        lines.append("📈📉 YÖN ANALİZİ")
        lines.append("-" * 50)
        for direction, s in sorted(dir_stats.items()):
            total = int(s["total"])
            tp = int(s["tp"])
            wr = (tp / total * 100) if total > 0 else 0
            lines.append(
                f"  {direction.upper():6s} | İşlem: {total:3d} | "
                f"TP: {tp:3d} | Kazanma: {wr:.1f}% | "
                f"Pip: {s['profit_pips']:+.1f} | USD: ${s['profit_usd']:+,.2f}"
            )
        lines.append("")

    # === SİNYAL PERFORMANSI ===
    sig_stats = _signal_stats(result.trades)
    if sig_stats:
        lines.append("-" * 50)
        lines.append("📡 SİNYAL PERFORMANSI")
        lines.append("-" * 50)
        for sig, s in sorted(sig_stats.items(), key=lambda x: float(x[1]["profit_pips"]), reverse=True):
            total = int(s["total"])
            tp = int(s["tp"])
            wr = (tp / total * 100) if total > 0 else 0
            lines.append(
                f"  {sig:12s} | İşlem: {total:3d} | "
                f"TP: {tp:3d} | Kazanma: {wr:.1f}% | "
                f"Pip: {s['profit_pips']:+.1f}"
            )
        lines.append("")

    # === ZAMAN DİLİMİ ANALİZİ ===
    tf_stats = _timeframe_stats(result.trades)
    if tf_stats:
        lines.append("-" * 50)
        lines.append("⏱ ZAMAN DİLİMİ ANALİZİ")
        lines.append("-" * 50)
        for tf, s in sorted(tf_stats.items()):
            total = int(s["total"])
            tp = int(s["tp"])
            wr = (tp / total * 100) if total > 0 else 0
            lines.append(
                f"  {tf:6s} | İşlem: {total:3d} | "
                f"TP: {tp:3d} | Kazanma: {wr:.1f}% | "
                f"Pip: {s['profit_pips']:+.1f}"
            )
        lines.append("")

    # === SAAT BAZLI ANALİZ ===
    hour_stats = _hourly_stats(result.trades)
    if hour_stats:
        lines.append("-" * 50)
        lines.append("🕐 SAAT BAZLI ANALİZ")
        lines.append("-" * 50)
        for hour in sorted(hour_stats.keys()):
            s = hour_stats[hour]
            total = int(s["total"])
            tp = int(s["tp"])
            wr = (tp / total * 100) if total > 0 else 0
            lines.append(
                f"  {hour:02d}:00 | İşlem: {total:3d} | "
                f"TP: {tp:3d} | Kazanma: {wr:.1f}% | "
                f"Pip: {s['profit_pips']:+.1f}"
            )
        lines.append("")

    # === BAKIYE EĞRİSİ (mini) ===
    curve = _equity_curve(result.initial_balance, result.trades)
    if len(curve) > 1:
        lines.append("-" * 50)
        lines.append("💰 BAKİYE EĞRİSİ")
        lines.append("-" * 50)
        step = max(1, len(curve) // 20)
        for i in range(0, len(curve), step):
            bar_len = int((curve[i] / max(curve)) * 30) if max(curve) > 0 else 0
            bar = "█" * bar_len
            label = f"#{i}" if i > 0 else "Başlangıç"
            lines.append(f"  {label:>12s} | ${curve[i]:>10,.2f} {bar}")
        if (len(curve) - 1) % step != 0:
            i = len(curve) - 1
            bar_len = int((curve[i] / max(curve)) * 30) if max(curve) > 0 else 0
            bar = "█" * bar_len
            lines.append(f"  {'Son':>12s} | ${curve[i]:>10,.2f} {bar}")
        lines.append("")

    # === EN İYİ 10 İŞLEM ===
    if result.trades:
        sorted_by_profit = sorted(result.trades, key=lambda t: t.profit_usd, reverse=True)
        lines.append("-" * 50)
        lines.append("🏆 EN İYİ 10 İŞLEM")
        lines.append("-" * 50)
        for t in sorted_by_profit[:10]:
            lines.append(
                f"  {t.bar_time.strftime('%m-%d %H:%M')} | "
                f"{t.symbol} {t.direction.upper():5s} | "
                f"${t.profit_usd:+.2f} | {t.profit_pips:+.1f} pip | "
                f"{', '.join(t.signals)}"
            )
        lines.append("")

    # === EN KÖTÜ 10 İŞLEM ===
    if result.trades:
        sorted_by_loss = sorted(result.trades, key=lambda t: t.profit_usd)
        lines.append("-" * 50)
        lines.append("💀 EN KÖTÜ 10 İŞLEM")
        lines.append("-" * 50)
        for t in sorted_by_loss[:10]:
            lines.append(
                f"  {t.bar_time.strftime('%m-%d %H:%M')} | "
                f"{t.symbol} {t.direction.upper():5s} | "
                f"${t.profit_usd:+.2f} | {t.profit_pips:+.1f} pip | "
                f"{', '.join(t.signals)}"
            )
        lines.append("")

    lines.append("=" * 50)
    lines.append("        Rapor Sonu")
    lines.append("=" * 50)

    return "\n".join(lines)


def generate_short_summary(result: BacktestResult) -> str:
    """Generate a concise summary for Telegram completion message."""
    lines = [
        f"Toplam İşlem: {result.total_trades}",
        f"TP: {result.tp_count} | SL: {result.sl_count} | Timeout: {result.timeout_count}",
        f"Kazanma Oranı: {result.win_rate:.1f}%",
        f"Profit Factor: {result.profit_factor:.2f}",
        f"Net Kar: ${result.total_profit_usd:+,.2f} ({result.total_profit_pips:+,.1f} pip)",
        f"Max Drawdown: ${result.max_drawdown_usd:,.2f} ({result.max_drawdown_pct:.1f}%)",
        f"Başlangıç: ${result.initial_balance:,.2f} → Bitiş: ${result.final_balance:,.2f}",
        f"Getiri: {((result.final_balance / result.initial_balance) - 1) * 100:+.2f}%",
    ]
    return "\n".join(lines)


def save_trades_csv(trades: list[BacktestTrade], path: Path) -> None:
    """Save all backtest trades to a CSV file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    headers = [
        "trade_id", "symbol", "direction", "timeframe", "bar_time",
        "entry_price", "tp_price", "sl_price", "exit_price",
        "result", "profit_pips", "profit_usd", "duration_min",
        "score", "confidence", "signals", "trend_strength",
        "market_regime", "rr_ratio", "atr", "close_time",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        for t in trades:
            writer.writerow({
                "trade_id": t.trade_id,
                "symbol": t.symbol,
                "direction": t.direction,
                "timeframe": t.timeframe,
                "bar_time": t.bar_time.isoformat(),
                "entry_price": f"{t.entry_price:.5f}",
                "tp_price": f"{t.tp_price:.5f}",
                "sl_price": f"{t.sl_price:.5f}",
                "exit_price": f"{t.exit_price:.5f}",
                "result": t.result,
                "profit_pips": f"{t.profit_pips:.2f}",
                "profit_usd": f"{t.profit_usd:.2f}",
                "duration_min": f"{t.duration_min:.1f}",
                "score": f"{t.score:.2f}",
                "confidence": f"{t.confidence:.0f}",
                "signals": "|".join(t.signals),
                "trend_strength": f"{t.trend_strength:.1f}",
                "market_regime": t.market_regime,
                "rr_ratio": f"{t.rr_ratio:.2f}",
                "atr": f"{t.atr:.5f}",
                "close_time": t.close_time.isoformat() if t.close_time else "",
            })
    logger.info("Backtest trades CSV saved: %s (%d trades)", path, len(trades))


def save_report_text(report: str, path: Path) -> None:
    """Save the full text report to a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report, encoding="utf-8")
    logger.info("Backtest report saved: %s", path)
