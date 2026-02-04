from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from .config import load_config
from .missed_trade_analyzer import analyze_missed_trades, suggest_threshold_adjustments
from .notifier import notify_daily_report, set_config_path

TRADES_PATH = Path("trades.csv")
MISSED_TRADES_PATH = Path("missed_trades.csv")
HISTORICAL_PRICE_PATH = Path("historical_price.csv")
REPORTS_DIR = Path("reports")


@dataclass(frozen=True)
class DailyTradeSummary:
    total_trades: int
    tp_count: int
    sl_count: int
    tp_rate: float
    avg_tp_time: float
    avg_tp_score: float


@dataclass(frozen=True)
class MissedTradeSummary:
    total_missed: int
    actually_tp: int
    reasons: dict[str, int]
    passed_thresholds: int


@dataclass(frozen=True)
class SignalPerformanceSummary:
    top_tp_signal: str | None
    top_sl_signal: str | None
    combo_rankings: list[tuple[str, float]]


def generate_daily_report(
    report_date: date | None = None,
    trades_path: Path | str = TRADES_PATH,
    missed_trades_path: Path | str = MISSED_TRADES_PATH,
    historical_price_path: Path | str = HISTORICAL_PRICE_PATH,
    config_path: Path | str | None = None,
) -> str:
    report_date = report_date or datetime.now(timezone.utc).date()
    thresholds = _load_thresholds(config_path)

    trades_df = _load_csv(Path(trades_path))
    trades_df = _normalize_trades(trades_df)
    trades_df = _filter_by_date(trades_df, report_date)

    trade_summary = _summarize_trades(trades_df)

    missed_df = _load_csv(Path(missed_trades_path))
    missed_df = _normalize_missed_trades(missed_df)
    missed_df = _filter_by_date(missed_df, report_date)
    missed_summary = _summarize_missed_trades(missed_df, thresholds)

    missed_stats = analyze_missed_trades(
        missed_path=missed_trades_path,
        historical_path=historical_price_path,
        min_tp_score=thresholds["min_tp_score"],
        min_signal_score=thresholds["min_signal_score"],
    )
    threshold_suggestions = suggest_threshold_adjustments(
        missed_stats=missed_stats,
        current_thresholds=thresholds,
    )

    signal_summary = _summarize_signal_performance(trades_df)

    return _render_report(
        report_date,
        trade_summary,
        missed_summary,
        missed_stats,
        threshold_suggestions,
        signal_summary,
    )


def save_report(report_text: str, report_date: date | None = None, output_dir: Path | str = REPORTS_DIR) -> Path:
    report_date = report_date or datetime.now(timezone.utc).date()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / f"{report_date.isoformat()}.txt"
    report_path.write_text(report_text, encoding="utf-8")
    return report_path


def send_to_telegram(report_text: str, config_path: Path | str) -> None:
    set_config_path(str(config_path))
    notify_daily_report(report_text)


def _load_thresholds(config_path: Path | str | None) -> dict[str, float]:
    if config_path is None:
        return {"min_tp_score": 85.0, "min_signal_score": 85.0}
    config = load_config(str(config_path))
    return {
        "min_tp_score": float(config.filters.min_tp_score),
        "min_signal_score": float(config.filters.min_signal_score),
    }


def _load_csv(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except (OSError, pd.errors.ParserError):
        return pd.DataFrame()


def _normalize_trades(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.copy()
    df["timestamp"] = pd.to_datetime(df.get("timestamp"), errors="coerce", utc=True)
    df = df.dropna(subset=["timestamp"])
    df["tp_sl_result"] = df.get("tp_sl_result", "").astype(str).str.lower()
    df["duration_minutes"] = pd.to_numeric(df.get("duration_minutes"), errors="coerce")
    df["tp_score"] = pd.to_numeric(df.get("tp_score"), errors="coerce")
    df["signals"] = df.get("signals", "").fillna("").astype(str)
    return df


def _normalize_missed_trades(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.copy()
    df["timestamp"] = pd.to_datetime(df.get("timestamp"), errors="coerce", utc=True)
    df = df.dropna(subset=["timestamp"])
    df["tp_score"] = pd.to_numeric(df.get("tp_score"), errors="coerce")
    df["signal_score"] = pd.to_numeric(df.get("signal_score"), errors="coerce")
    df["why_skipped"] = df.get("why_skipped", "").fillna("").astype(str)
    return df


def _filter_by_date(df: pd.DataFrame, report_date: date) -> pd.DataFrame:
    if df.empty:
        return df
    return df[df["timestamp"].dt.date == report_date]


def _summarize_trades(df: pd.DataFrame) -> DailyTradeSummary:
    if df.empty:
        return DailyTradeSummary(0, 0, 0, 0.0, 0.0, 0.0)
    tp_trades = df[df["tp_sl_result"] == "tp"]
    sl_trades = df[df["tp_sl_result"] == "sl"]
    total = len(df)
    tp_count = len(tp_trades)
    sl_count = len(sl_trades)
    tp_rate = (tp_count / max(tp_count + sl_count, 1)) * 100

    # Handle NaN values properly
    tp_time_series = tp_trades["duration_minutes"].dropna()
    avg_tp_time = float(tp_time_series.mean()) if not tp_time_series.empty else 0.0
    tp_score_series = tp_trades["tp_score"].dropna()
    avg_tp_score = float(tp_score_series.mean()) if not tp_score_series.empty else 0.0

    # If no TP/SL, also count timeouts with positive/negative pip_change
    if tp_count == 0 and sl_count == 0 and "pip_change" in df.columns:
        pip_changes = pd.to_numeric(df["pip_change"], errors="coerce")
        tp_count = int((pip_changes > 0).sum())
        sl_count = int((pip_changes < 0).sum())
        tp_rate = (tp_count / max(tp_count + sl_count, 1)) * 100

    return DailyTradeSummary(total, tp_count, sl_count, tp_rate, avg_tp_time, avg_tp_score)


def _summarize_missed_trades(df: pd.DataFrame, thresholds: dict[str, float]) -> MissedTradeSummary:
    if df.empty:
        return MissedTradeSummary(0, 0, {}, 0)
    total = len(df)
    reasons = df["why_skipped"].value_counts().to_dict()
    passed_thresholds = df[
        (df["tp_score"] >= thresholds["min_tp_score"])
        & (df["signal_score"] >= thresholds["min_signal_score"])
    ]
    return MissedTradeSummary(total, 0, reasons, int(len(passed_thresholds)))


def _summarize_signal_performance(df: pd.DataFrame) -> SignalPerformanceSummary:
    if df.empty:
        return SignalPerformanceSummary(None, None, [])
    signal_stats: dict[str, dict[str, int]] = {}
    combo_stats: dict[str, dict[str, int]] = {}

    for _, row in df.iterrows():
        signals = _parse_signals(row.get("signals", ""))
        if not signals:
            continue
        result = str(row.get("tp_sl_result", "")).lower()
        combo_key = " + ".join(sorted(signals))
        combo_stats.setdefault(combo_key, {"tp": 0, "sl": 0, "total": 0})
        combo_stats[combo_key]["total"] += 1
        if result == "tp":
            combo_stats[combo_key]["tp"] += 1
        elif result == "sl":
            combo_stats[combo_key]["sl"] += 1

        for signal in signals:
            signal_stats.setdefault(signal, {"tp": 0, "sl": 0, "total": 0})
            signal_stats[signal]["total"] += 1
            if result == "tp":
                signal_stats[signal]["tp"] += 1
            elif result == "sl":
                signal_stats[signal]["sl"] += 1

    top_tp_signal = _select_signal(signal_stats, key="tp")
    top_sl_signal = _select_signal(signal_stats, key="sl")
    combo_rankings = _rank_combos(combo_stats)
    return SignalPerformanceSummary(top_tp_signal, top_sl_signal, combo_rankings)


def _parse_signals(signals_raw: str) -> list[str]:
    return [signal.strip() for signal in signals_raw.split(",") if signal.strip()]


def _select_signal(signal_stats: dict[str, dict[str, int]], key: str) -> str | None:
    if not signal_stats:
        return None
    return max(signal_stats, key=lambda name: signal_stats[name].get(key, 0))


def _rank_combos(combo_stats: dict[str, dict[str, int]]) -> list[tuple[str, float]]:
    rankings: list[tuple[str, float]] = []
    for combo, stats in combo_stats.items():
        total = stats.get("total", 0)
        if total < 2:
            continue
        tp_rate = stats.get("tp", 0) / max(total, 1) * 100
        rankings.append((combo, tp_rate))
    rankings.sort(key=lambda item: item[1], reverse=True)
    return rankings[:3]


def _render_report(
    report_date: date,
    trade_summary: DailyTradeSummary,
    missed_summary: MissedTradeSummary,
    missed_stats: dict[str, Any],
    threshold_suggestions: dict[str, float],
    signal_summary: SignalPerformanceSummary,
) -> str:
    missed_tp_count = int(missed_stats.get("actually_tp_today", 0))
    missed_summary = MissedTradeSummary(
        total_missed=missed_summary.total_missed,
        actually_tp=missed_tp_count,
        reasons=missed_summary.reasons,
        passed_thresholds=missed_summary.passed_thresholds,
    )
    reasons_text = ", ".join(f"{reason}: {count}" for reason, count in missed_summary.reasons.items()) or "N/A"
    combo_lines = "\n".join(
        f"{combo}: {rate:.0f}% TP" for combo, rate in signal_summary.combo_rankings
    ) or "N/A"
    alarm_line = (
        f"⚠️ Thresholds passed but skipped: {missed_summary.passed_thresholds}"
        if missed_summary.passed_thresholds
        else "No threshold breaches detected"
    )

    # Format values safely (avoid "nan" in output)
    import math
    avg_tp_time_str = f"{trade_summary.avg_tp_time:.1f} min" if trade_summary.avg_tp_time > 0 and not math.isnan(trade_summary.avg_tp_time) else "N/A"
    avg_tp_score_str = f"{trade_summary.avg_tp_score:.1f}" if trade_summary.avg_tp_score > 0 and not math.isnan(trade_summary.avg_tp_score) else "N/A"
    tp_rate_str = f"{trade_summary.tp_rate:.1f}%" if not math.isnan(trade_summary.tp_rate) else "N/A"

    return (
        f"📊 Daily Strategy Report – {report_date.isoformat()}\n\n"
        f"🔹 Trades: {trade_summary.total_trades} opened | TP: {trade_summary.tp_count} ✅ | SL: "
        f"{trade_summary.sl_count} ❌\n"
        f"🔹 TP Rate: {tp_rate_str} | Avg TP Time: {avg_tp_time_str}\n"
        f"🔹 Avg TP Score: {avg_tp_score_str}\n\n"
        f"⏳ Missed: {missed_summary.total_missed} skipped | {missed_summary.actually_tp} were TP\n"
        f"• Reasons: {reasons_text}\n"
        f"• {alarm_line}\n\n"
        "🔁 Signal Ranking:\n"
        f"{signal_summary.top_tp_signal or 'N/A'}: top TP ✅\n"
        f"{signal_summary.top_sl_signal or 'N/A'}: top SL ❌\n"
        f"{combo_lines}\n\n"
        "🧠 Suggested Adjustments:\n"
        f"TP Threshold: {threshold_suggestions['min_tp_score']:.1f}\n"
        f"Signal Score: {threshold_suggestions['min_signal_score']:.1f}\n"
    )
