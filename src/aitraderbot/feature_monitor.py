"""Feature Health Monitor - Self-scanning module that checks all bot features.

Periodically scans every module/feature for correct operation, validates
configuration sanity, monitors trade outcomes, and logs issues to
logs/feature_health.json so they can be detected and fixed quickly.
"""

from __future__ import annotations

import csv
import json
import logging
import importlib
import traceback
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .rr_optimizer import _pip_value_for_symbol

logger = logging.getLogger(__name__)

HEALTH_LOG_PATH = Path("logs/feature_health.json")
HEALTH_HISTORY_PATH = Path("logs/feature_health_history.csv")
HEALTH_HISTORY_HEADERS = [
    "timestamp",
    "feature",
    "status",
    "severity",
    "message",
]


@dataclass
class FeatureHealthEntry:
    feature: str
    status: str  # "ok", "warning", "error", "critical"
    severity: int  # 1=info, 2=warning, 3=error, 4=critical
    message: str
    timestamp: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()


@dataclass
class HealthReport:
    scan_time: str
    total_checks: int
    passed: int
    warnings: int
    errors: int
    critical: int
    issues: list[FeatureHealthEntry]
    summary: str


def run_health_scan(config=None, open_trades: dict | None = None) -> HealthReport:
    """Run a full health scan of all bot features and return a report."""
    issues: list[FeatureHealthEntry] = []

    # 1. Module import checks
    issues.extend(_check_module_imports())

    # 2. Configuration sanity checks
    if config:
        issues.extend(_check_config_sanity(config))

    # 3. Trade outcome analysis
    issues.extend(_check_trade_outcomes())

    # 4. Open trade health
    if open_trades:
        issues.extend(_check_open_trades(open_trades))

    # 5. Telegram/notification health
    if config:
        issues.extend(_check_notification_health(config))

    # 6. Log file anomaly detection
    issues.extend(_check_log_anomalies())

    # 7. RR ratio validation
    if config:
        issues.extend(_check_rr_config(config))

    # 8. Trend filter effectiveness
    issues.extend(_check_trend_filter_effectiveness())

    # 9. Spread/volume checks
    issues.extend(_check_spread_history())

    passed = sum(1 for i in issues if i.status == "ok")
    warnings = sum(1 for i in issues if i.status == "warning")
    errors = sum(1 for i in issues if i.status == "error")
    critical = sum(1 for i in issues if i.status == "critical")

    summary_parts = []
    if critical > 0:
        summary_parts.append(f"{critical} CRITICAL")
    if errors > 0:
        summary_parts.append(f"{errors} errors")
    if warnings > 0:
        summary_parts.append(f"{warnings} warnings")
    summary_parts.append(f"{passed} passed")
    summary = " | ".join(summary_parts)

    report = HealthReport(
        scan_time=datetime.now(timezone.utc).isoformat(),
        total_checks=len(issues),
        passed=passed,
        warnings=warnings,
        errors=errors,
        critical=critical,
        issues=[i for i in issues if i.status != "ok"],
        summary=summary,
    )

    _save_health_report(report)
    _log_health_history(report)

    return report


def _check_module_imports() -> list[FeatureHealthEntry]:
    """Check that all required modules can be imported without error."""
    results = []
    modules = [
        ("aitraderbot.indicators", "Teknik indikatörler"),
        ("aitraderbot.strategy", "Strateji motoru"),
        ("aitraderbot.mt5_client", "MT5 bağlantısı"),
        ("aitraderbot.notifier", "Bildirim sistemi"),
        ("aitraderbot.learning", "Öğrenme sistemi"),
        ("aitraderbot.risk", "Risk yönetimi"),
        ("aitraderbot.risk_heat", "Risk ısı skoru"),
        ("aitraderbot.tp_guard", "TP koruma"),
        ("aitraderbot.tp_lock", "TP kilit"),
        ("aitraderbot.trade_guard", "Trade koruma"),
        ("aitraderbot.spread_filter", "Spread filtresi"),
        ("aitraderbot.trend_filter", "Trend filtresi"),
        ("aitraderbot.recovery", "Recovery sistemi"),
        ("aitraderbot.rr_optimizer", "RR optimizasyonu"),
        ("aitraderbot.confidence_engine", "Güven motoru"),
        ("aitraderbot.regime", "Market rejimi"),
        ("aitraderbot.scaler", "Pozisyon ölçekleme"),
        ("aitraderbot.daily_strategy_report", "Günlük rapor"),
        ("aitraderbot.self_tuning_config", "Otomatik ayar"),
        ("aitraderbot.signal_fusion", "Sinyal füzyon"),
        ("aitraderbot.tp_scorer", "TP skorlama"),
        ("aitraderbot.micro_filter", "Mikro filtre"),
        ("aitraderbot.momentum_spike", "Momentum spike"),
        ("aitraderbot.candle_filter", "Mum filtresi"),
        ("aitraderbot.candle_match", "Mum eşleşme"),
        ("aitraderbot.liquidity", "Likidite analizi"),
        ("aitraderbot.pattern_similarity_checker", "Pattern benzerlik"),
        ("aitraderbot.dashboard", "Dashboard"),
    ]
    for module_name, description in modules:
        try:
            importlib.import_module(module_name)
            results.append(FeatureHealthEntry(
                feature=f"module:{module_name}",
                status="ok",
                severity=1,
                message=f"{description} modülü yüklendi",
            ))
        except Exception as exc:
            results.append(FeatureHealthEntry(
                feature=f"module:{module_name}",
                status="critical",
                severity=4,
                message=f"{description} modülü yüklenemedi: {exc}",
                details={"traceback": traceback.format_exc()},
            ))
    return results


def _check_config_sanity(config) -> list[FeatureHealthEntry]:
    """Validate configuration values for sanity."""
    results = []
    risk = config.risk

    # RR ratio check
    if risk.rr_ratio < 1.0:
        results.append(FeatureHealthEntry(
            feature="config:rr_ratio",
            status="critical",
            severity=4,
            message=f"RR oranı çok düşük: {risk.rr_ratio}. Minimum 1.0 olmalı, "
                    f"aksi halde her trade'de risk > ödül",
            details={"current": risk.rr_ratio, "recommended": 1.5},
        ))
    elif risk.rr_ratio < 1.5:
        results.append(FeatureHealthEntry(
            feature="config:rr_ratio",
            status="warning",
            severity=2,
            message=f"RR oranı düşük: {risk.rr_ratio}. 1.5+ önerilir",
            details={"current": risk.rr_ratio, "recommended": 1.5},
        ))
    else:
        results.append(FeatureHealthEntry(
            feature="config:rr_ratio",
            status="ok",
            severity=1,
            message=f"RR oranı normal: {risk.rr_ratio}",
        ))

    # TP pip limits per symbol
    symbols = getattr(config, "symbols", [])
    for sym in symbols:
        pip_val = _pip_value_for_symbol(sym)
        max_tp_dist = risk.max_tp_pips * pip_val if risk.max_tp_pips > 0 else 0.0
        min_tp_dist = risk.min_tp_pips * pip_val if risk.min_tp_pips > 0 else 0.0
        if sym.upper() in ("GOLD", "XAUUSD"):
            if max_tp_dist > 0 and max_tp_dist < 5.0:
                results.append(FeatureHealthEntry(
                    feature=f"config:max_tp_pips_{sym.lower()}",
                    status="critical",
                    severity=4,
                    message=f"{sym} için max_tp_pips çok düşük: {risk.max_tp_pips} "
                            f"(= {max_tp_dist:.2f} fiyat mesafesi). "
                            f"GOLD ATR genelde 5-15 arası, TP buna yakın olmalı",
                    details={
                        "current_max_tp_pips": risk.max_tp_pips,
                        "current_distance": max_tp_dist,
                        "pip_value": pip_val,
                        "recommended_max_tp_pips": 1500,
                    },
                ))
            elif max_tp_dist > 0:
                results.append(FeatureHealthEntry(
                    feature=f"config:max_tp_pips_{sym.lower()}",
                    status="ok",
                    severity=1,
                    message=f"{sym} max TP mesafesi: {max_tp_dist:.2f} (GOLD ATR aralığında)",
                ))
            if min_tp_dist > 0 and min_tp_dist < 2.0:
                results.append(FeatureHealthEntry(
                    feature=f"config:min_tp_pips_{sym.lower()}",
                    status="error",
                    severity=3,
                    message=f"{sym} için min_tp_pips çok düşük: {risk.min_tp_pips} "
                            f"(= {min_tp_dist:.2f} fiyat mesafesi). "
                            f"Spread bile karşılamayabilir",
                    details={
                        "current_min_tp_pips": risk.min_tp_pips,
                        "pip_value": pip_val,
                        "recommended_min_tp_pips": 200,
                    },
                ))
            elif min_tp_dist > 0:
                results.append(FeatureHealthEntry(
                    feature=f"config:min_tp_pips_{sym.lower()}",
                    status="ok",
                    severity=1,
                    message=f"{sym} min TP mesafesi: {min_tp_dist:.2f}",
                ))

    # Spread max check
    if risk.spread_max <= 0:
        results.append(FeatureHealthEntry(
            feature="config:spread_max",
            status="warning",
            severity=2,
            message="Spread limiti tanımlı değil (0). Yüksek spread'de trade açılabilir",
        ))
    else:
        results.append(FeatureHealthEntry(
            feature="config:spread_max",
            status="ok",
            severity=1,
            message=f"Spread limiti: {risk.spread_max} pips",
        ))

    # Time limit check
    if risk.time_limit_minutes < 5:
        results.append(FeatureHealthEntry(
            feature="config:time_limit",
            status="warning",
            severity=2,
            message=f"Zaman limiti çok kısa: {risk.time_limit_minutes} dk. "
                    f"TP'ye ulaşmak için yeterli süre olmayabilir",
        ))

    # Cooldown check
    if risk.cooldown_minutes < 1:
        results.append(FeatureHealthEntry(
            feature="config:cooldown",
            status="warning",
            severity=2,
            message="Cooldown süresi çok kısa. Aynı sinyal tekrar tekrar trade açabilir",
        ))

    # Lot size check
    if risk.lot_size < 0.01:
        results.append(FeatureHealthEntry(
            feature="config:lot_size",
            status="warning",
            severity=2,
            message=f"Lot boyutu ({risk.lot_size}) broker minimum (0.01) altında, "
                    f"clamp edilecek",
        ))

    # Filters check
    filters = config.filters
    if filters.min_confidence_score < 10:
        results.append(FeatureHealthEntry(
            feature="config:min_confidence",
            status="warning",
            severity=2,
            message=f"Min güven skoru çok düşük: {filters.min_confidence_score}",
        ))

    return results


def _check_trade_outcomes() -> list[FeatureHealthEntry]:
    """Analyze recent trade outcomes for patterns."""
    results = []
    trades_path = Path("logs/trades.csv")
    if not trades_path.exists():
        results.append(FeatureHealthEntry(
            feature="trades:history",
            status="warning",
            severity=2,
            message="Trade geçmişi dosyası bulunamadı (logs/trades.csv)",
        ))
        return results

    try:
        with trades_path.open("r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except (OSError, csv.Error) as exc:
        results.append(FeatureHealthEntry(
            feature="trades:history",
            status="error",
            severity=3,
            message=f"Trade geçmişi okunamadı: {exc}",
        ))
        return results

    if not rows:
        results.append(FeatureHealthEntry(
            feature="trades:history",
            status="ok",
            severity=1,
            message="Trade geçmişi boş",
        ))
        return results

    # Check recent trade results
    recent = rows[-20:] if len(rows) >= 20 else rows
    tp_count = sum(1 for r in recent if str(r.get("tp_sl_result", "")).lower() == "tp")
    sl_count = sum(1 for r in recent if str(r.get("tp_sl_result", "")).lower() == "sl")
    timeout_count = sum(1 for r in recent if str(r.get("tp_sl_result", "")).lower() == "timeout")

    if len(recent) > 5:
        win_rate = tp_count / len(recent) * 100
        timeout_rate = timeout_count / len(recent) * 100

        if win_rate < 30:
            results.append(FeatureHealthEntry(
                feature="trades:win_rate",
                status="error",
                severity=3,
                message=f"Win rate çok düşük: {win_rate:.0f}% "
                        f"(Son {len(recent)} trade: {tp_count} TP, {sl_count} SL, {timeout_count} timeout)",
                details={"win_rate": win_rate, "tp": tp_count, "sl": sl_count, "timeout": timeout_count},
            ))
        elif win_rate < 50:
            results.append(FeatureHealthEntry(
                feature="trades:win_rate",
                status="warning",
                severity=2,
                message=f"Win rate düşük: {win_rate:.0f}% "
                        f"(Son {len(recent)} trade: {tp_count} TP, {sl_count} SL, {timeout_count} timeout)",
            ))
        else:
            results.append(FeatureHealthEntry(
                feature="trades:win_rate",
                status="ok",
                severity=1,
                message=f"Win rate: {win_rate:.0f}%",
            ))

        if timeout_rate > 50:
            results.append(FeatureHealthEntry(
                feature="trades:timeout_rate",
                status="critical",
                severity=4,
                message=f"Timeout oranı çok yüksek: {timeout_rate:.0f}%. "
                        f"TP mesafesi muhtemelen ulaşılamaz seviyede. "
                        f"RR optimizasyonu ve TP konfigürasyonu kontrol edilmeli",
                details={"timeout_rate": timeout_rate, "timeout_count": timeout_count},
            ))
        elif timeout_rate > 30:
            results.append(FeatureHealthEntry(
                feature="trades:timeout_rate",
                status="warning",
                severity=2,
                message=f"Timeout oranı yüksek: {timeout_rate:.0f}%",
            ))

    # Check consecutive SL streak
    streak = 0
    for row in reversed(rows):
        result = str(row.get("tp_sl_result", "")).lower()
        if result == "sl":
            streak += 1
        elif result:
            break
    if streak >= 5:
        results.append(FeatureHealthEntry(
            feature="trades:sl_streak",
            status="critical",
            severity=4,
            message=f"Art arda {streak} SL! Strateji ciddi sorunlu olabilir",
            details={"streak": streak},
        ))
    elif streak >= 3:
        results.append(FeatureHealthEntry(
            feature="trades:sl_streak",
            status="warning",
            severity=2,
            message=f"Art arda {streak} SL serisi",
        ))

    # Check RR quality of recent trades
    bad_rr_count = 0
    for row in recent:
        try:
            tp_dist = float(row.get("tp_distance", 0))
            atr = float(row.get("atr", 0))
            if atr > 0 and tp_dist > 0 and tp_dist < atr * 0.3:
                bad_rr_count += 1
        except (ValueError, TypeError):
            pass
    if bad_rr_count > len(recent) * 0.5:
        results.append(FeatureHealthEntry(
            feature="trades:rr_quality",
            status="critical",
            severity=4,
            message=f"Son {len(recent)} trade'in {bad_rr_count} tanesinde "
                    f"TP mesafesi ATR'nin %30'undan az. RR optimizer bozuk",
        ))

    return results


def _check_open_trades(open_trades: dict) -> list[FeatureHealthEntry]:
    """Check health of currently open trades."""
    results = []
    now = datetime.now(timezone.utc)

    for symbol, trade in open_trades.items():
        open_time_str = trade.get("open_time", "")
        try:
            opened_at = datetime.fromisoformat(open_time_str)
            if opened_at.tzinfo is None:
                opened_at = opened_at.replace(tzinfo=timezone.utc)
            duration = (now - opened_at).total_seconds() / 60

            if duration > 120:
                results.append(FeatureHealthEntry(
                    feature=f"open_trade:{symbol}",
                    status="warning",
                    severity=2,
                    message=f"{symbol} trade'i {duration:.0f} dk açık. "
                            f"Timeout veya SL bekleniyor",
                    details={"duration_min": duration, "open_time": open_time_str},
                ))
        except (TypeError, ValueError):
            results.append(FeatureHealthEntry(
                feature=f"open_trade:{symbol}",
                status="error",
                severity=3,
                message=f"{symbol} trade'inde geçersiz open_time: {open_time_str}",
            ))

        # Check TP/SL sanity
        tp = trade.get("tp", 0)
        sl = trade.get("sl", 0)
        price = trade.get("open_price", 0)
        trade_type = trade.get("type", "")
        if tp and sl and price:
            if trade_type == "long":
                tp_dist = tp - price
                sl_dist = price - sl
            elif trade_type == "short":
                tp_dist = price - tp
                sl_dist = sl - price
            else:
                tp_dist = 0
                sl_dist = 0

            if tp_dist > 0 and sl_dist > 0:
                rr = tp_dist / sl_dist
                if rr < 0.3:
                    results.append(FeatureHealthEntry(
                        feature=f"open_trade:{symbol}:rr",
                        status="critical",
                        severity=4,
                        message=f"{symbol} açık trade RR = {rr:.2f} (TP:{tp_dist:.2f} / SL:{sl_dist:.2f}). "
                                f"Risk ödülden çok büyük",
                        details={"rr": rr, "tp_dist": tp_dist, "sl_dist": sl_dist},
                    ))

    return results


def _check_notification_health(config) -> list[FeatureHealthEntry]:
    """Check if notification systems are working."""
    results = []
    telegram = config.telegram

    if telegram.enabled:
        if not telegram.token or not telegram.chat_id:
            results.append(FeatureHealthEntry(
                feature="notification:telegram",
                status="error",
                severity=3,
                message="Telegram aktif ama token veya chat_id eksik",
            ))
        else:
            # Check if SSL works
            try:
                import ssl
                try:
                    import certifi
                    ctx = ssl.create_default_context(cafile=certifi.where())
                    results.append(FeatureHealthEntry(
                        feature="notification:telegram:ssl",
                        status="ok",
                        severity=1,
                        message="SSL sertifika doğrulaması certifi ile çalışıyor",
                    ))
                except ImportError:
                    ctx = ssl.create_default_context()
                    results.append(FeatureHealthEntry(
                        feature="notification:telegram:ssl",
                        status="warning",
                        severity=2,
                        message="certifi paketi yüklü değil, sistem SSL kullanılıyor. "
                                "Proxy/firewall arkasında sorun çıkabilir",
                    ))
                # Test actual connection
                import urllib.request
                url = f"https://api.telegram.org/bot{telegram.token}/getMe"
                req = urllib.request.Request(url)
                try:
                    with urllib.request.urlopen(req, timeout=5, context=ctx) as resp:
                        resp.read()
                    results.append(FeatureHealthEntry(
                        feature="notification:telegram",
                        status="ok",
                        severity=1,
                        message="Telegram API bağlantısı başarılı",
                    ))
                except Exception as exc:
                    # Try without SSL verification as fallback test
                    try:
                        ctx_noverify = ssl.create_default_context()
                        ctx_noverify.check_hostname = False
                        ctx_noverify.verify_mode = ssl.CERT_NONE
                        with urllib.request.urlopen(req, timeout=5, context=ctx_noverify) as resp:
                            resp.read()
                        results.append(FeatureHealthEntry(
                            feature="notification:telegram",
                            status="warning",
                            severity=2,
                            message=f"Telegram SSL doğrulaması başarısız ama SSL'siz çalışıyor. "
                                    f"Proxy/firewall SSL intercept yapıyor olabilir. Hata: {exc}",
                            details={"ssl_error": str(exc)},
                        ))
                    except Exception:
                        results.append(FeatureHealthEntry(
                            feature="notification:telegram",
                            status="error",
                            severity=3,
                            message=f"Telegram API'ye bağlanılamıyor: {exc}",
                        ))
            except Exception as exc:
                results.append(FeatureHealthEntry(
                    feature="notification:telegram",
                    status="error",
                    severity=3,
                    message=f"SSL kontrolü sırasında hata: {exc}",
                ))
    else:
        results.append(FeatureHealthEntry(
            feature="notification:telegram",
            status="warning",
            severity=2,
            message="Telegram bildirimleri devre dışı",
        ))

    return results


def _check_log_anomalies() -> list[FeatureHealthEntry]:
    """Check log files for recurring anomalies."""
    results = []

    # Check skipped trades
    skipped_path = Path("logs/atlananlar.csv")
    if skipped_path.exists():
        try:
            with skipped_path.open("r", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))

            if rows:
                recent = rows[-50:] if len(rows) >= 50 else rows
                reason_counts: dict[str, int] = {}
                for row in recent:
                    reason = row.get("reason", "Unknown")
                    reason_counts[reason] = reason_counts.get(reason, 0) + 1

                for reason, count in sorted(reason_counts.items(), key=lambda x: x[1], reverse=True):
                    if count > len(recent) * 0.5:
                        results.append(FeatureHealthEntry(
                            feature="logs:skipped_trades",
                            status="warning",
                            severity=2,
                            message=f"Son {len(recent)} atlanan trade'in {count} tanesi "
                                    f"aynı sebepten: '{reason}'",
                            details={"reason": reason, "count": count},
                        ))
        except (OSError, csv.Error):
            pass

    # Check TP decision log
    tp_log_path = Path("logs/tp_decision_log.csv")
    if tp_log_path.exists():
        try:
            with tp_log_path.open("r", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            if rows:
                recent = rows[-50:] if len(rows) >= 50 else rows
                failed = sum(1 for r in recent if str(r.get("passed", "")).lower() == "false")
                if failed > len(recent) * 0.9:
                    results.append(FeatureHealthEntry(
                        feature="logs:tp_lock",
                        status="warning",
                        severity=2,
                        message=f"TP lock son {len(recent)} kontrolün {failed}'inde başarısız. "
                                f"Eşik değerleri çok yüksek olabilir",
                    ))
        except (OSError, csv.Error):
            pass

    return results


def _check_rr_config(config) -> list[FeatureHealthEntry]:
    """Validate RR optimizer configuration for the traded symbols."""
    results = []
    risk = config.risk

    # Check pip value calculation per symbol
    symbols = getattr(config, "symbols", [])
    for symbol in symbols:
        pip_val = _pip_value_for_symbol(symbol)
        tp_max_distance = risk.max_tp_pips * pip_val if risk.max_tp_pips > 0 else float("inf")
        tp_min_distance = risk.min_tp_pips * pip_val if risk.min_tp_pips > 0 else 0

        if symbol.upper() in ("GOLD", "XAUUSD"):
            if tp_max_distance < 5.0:
                results.append(FeatureHealthEntry(
                    feature=f"rr:{symbol}:tp_clamp",
                    status="critical",
                    severity=4,
                    message=f"{symbol} için max TP mesafesi {tp_max_distance:.2f} "
                            f"(max_tp_pips={risk.max_tp_pips}, pip={pip_val}). GOLD ATR genelde 5-15 arası, "
                            f"TP bu kadar sıkı olmamalı. TP asla ulaşılamaz",
                    details={
                        "max_tp_pips": risk.max_tp_pips,
                        "max_tp_distance": tp_max_distance,
                        "pip_value": pip_val,
                        "recommendation": "max_tp_pips=1500 veya daha yüksek yapın",
                    },
                ))
            else:
                results.append(FeatureHealthEntry(
                    feature=f"rr:{symbol}:tp_clamp",
                    status="ok",
                    severity=1,
                    message=f"{symbol} max TP mesafesi: {tp_max_distance:.2f} (uygun)",
                ))

            if 0 < tp_min_distance < 2.0:
                results.append(FeatureHealthEntry(
                    feature=f"rr:{symbol}:tp_min",
                    status="error",
                    severity=3,
                    message=f"{symbol} için min TP mesafesi {tp_min_distance:.2f} "
                            f"spread'i bile karşılamayabilir",
                    details={
                        "min_tp_pips": risk.min_tp_pips,
                        "min_tp_distance": tp_min_distance,
                        "pip_value": pip_val,
                    },
                ))
            else:
                results.append(FeatureHealthEntry(
                    feature=f"rr:{symbol}:tp_min",
                    status="ok",
                    severity=1,
                    message=f"{symbol} min TP mesafesi: {tp_min_distance:.2f} (uygun)",
                ))

    return results


def _check_trend_filter_effectiveness() -> list[FeatureHealthEntry]:
    """Check if trend filter is too aggressively blocking trades."""
    results = []

    # Read the main log file to count trend filter blocks
    log_path = Path("logs/aitraderbot.log")
    if not log_path.exists():
        return results

    try:
        content = log_path.read_text(encoding="utf-8", errors="ignore")
        lines = content.strip().split("\n")
        recent_lines = lines[-500:] if len(lines) > 500 else lines

        trend_mismatch_count = 0
        total_cycle_count = 0
        for line in recent_lines:
            if "Trade direction mismatch with trend" in line:
                trend_mismatch_count += 1
            if "Active strategy profile:" in line:
                total_cycle_count += 1

        if total_cycle_count > 10:
            block_rate = trend_mismatch_count / total_cycle_count * 100
            if block_rate > 80:
                results.append(FeatureHealthEntry(
                    feature="trend_filter:block_rate",
                    status="error",
                    severity=3,
                    message=f"Trend filtresi son {total_cycle_count} döngünün "
                            f"{trend_mismatch_count} tanesinde (%{block_rate:.0f}) bloke etti. "
                            f"Filtre çok agresif, bot neredeyse hiç trade açamıyor",
                    details={
                        "block_rate": block_rate,
                        "blocked": trend_mismatch_count,
                        "total": total_cycle_count,
                    },
                ))
            elif block_rate > 50:
                results.append(FeatureHealthEntry(
                    feature="trend_filter:block_rate",
                    status="warning",
                    severity=2,
                    message=f"Trend filtresi %{block_rate:.0f} oranında bloke ediyor",
                ))
    except OSError:
        pass

    return results


def _check_spread_history() -> list[FeatureHealthEntry]:
    """Check spread history for anomalies."""
    results = []
    spread_path = Path("logs/spread.csv")
    if not spread_path.exists():
        return results

    try:
        with spread_path.open("r", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        if rows:
            recent = rows[-50:] if len(rows) >= 50 else rows
            spreads = []
            for r in recent:
                try:
                    spreads.append(float(r.get("spread_pips", 0)))
                except (ValueError, TypeError):
                    pass
            if spreads:
                avg_spread = sum(spreads) / len(spreads)
                max_spread = max(spreads)
                if avg_spread > 5.0:
                    results.append(FeatureHealthEntry(
                        feature="spread:average",
                        status="warning",
                        severity=2,
                        message=f"Ortalama spread yüksek: {avg_spread:.1f} pips "
                                f"(max: {max_spread:.1f})",
                    ))
    except (OSError, csv.Error):
        pass

    return results


def _save_health_report(report: HealthReport) -> None:
    """Save health report to JSON file."""
    HEALTH_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "scan_time": report.scan_time,
        "total_checks": report.total_checks,
        "passed": report.passed,
        "warnings": report.warnings,
        "errors": report.errors,
        "critical": report.critical,
        "summary": report.summary,
        "issues": [asdict(i) for i in report.issues],
    }
    with HEALTH_LOG_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _log_health_history(report: HealthReport) -> None:
    """Append health issues to CSV history for tracking over time."""
    if not report.issues:
        return
    HEALTH_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    file_exists = HEALTH_HISTORY_PATH.exists()
    with HEALTH_HISTORY_PATH.open("a", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HEALTH_HISTORY_HEADERS)
        if not file_exists:
            writer.writeheader()
        for issue in report.issues:
            writer.writerow({
                "timestamp": issue.timestamp,
                "feature": issue.feature,
                "status": issue.status,
                "severity": issue.severity,
                "message": issue.message,
            })


def format_health_report(report: HealthReport) -> str:
    """Format health report as a readable string for logging/notification."""
    lines = [
        f"=== Feature Health Report ({report.scan_time}) ===",
        f"Summary: {report.summary}",
        "",
    ]
    if report.issues:
        for issue in sorted(report.issues, key=lambda x: -x.severity):
            icon = {"critical": "🔴", "error": "🟠", "warning": "🟡"}.get(issue.status, "⚪")
            lines.append(f"  {icon} [{issue.status.upper()}] {issue.feature}")
            lines.append(f"     {issue.message}")
            if issue.details:
                for key, val in issue.details.items():
                    if key != "traceback":
                        lines.append(f"     {key}: {val}")
            lines.append("")
    else:
        lines.append("  Tüm kontroller geçti!")

    return "\n".join(lines)
