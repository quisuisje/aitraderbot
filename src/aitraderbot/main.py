import csv
import json
import logging
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from pathlib import Path

import MetaTrader5 as mt5
import pandas as pd

from .adaptive_signal_scorer import get_top_signal, load_weights, score_signals, update_weights_periodically
from .config import load_config
from .dashboard import DashboardState, get_live, render_dashboard
from .indicators import calculate_atr, normalize_rates
from .learning import record_trade_result, update_signal_weights
from .daily_strategy_report import generate_daily_report, save_report, send_to_telegram
from .logger import DAILY_REPORT_PATH, TRADES_PATH, log_trade
from .logging_setup import configure_logging
from .candle_filter import is_strong_candle_structure
from .momentum_spike import is_momentum_spike
from .cooldown_guard import is_cooldown_passed
from .micro_filter import micro_opportunity_detected
from .mt5_client import (
    close_position,
    ensure_symbol,
    get_open_positions_total,
    get_positions_for_symbol,
    get_closed_deals_since,
    get_rates,
    get_symbol_volume_limits,
    get_tick,
    initialize,
    modify_position_sl,
    send_order,
    shutdown,
)
from .notifier import (
    build_daily_report_message,
    build_trade_message,
    notify_skipped_trade,
    notify_trade_close,
    notify_trade_open,
    send_email,
    send_telegram,
    set_config_path,
)
from .risk import adjust_trailing_stop, calculate_dynamic_lot
from .tp_sl_dynamic import smart_trailing_tp
from .risk_heat import adjust_lot_for_risk, calculate_risk_score
from .recovery import (
    recovery_lot_multiplier,
    recovery_score_threshold,
    refresh_recovery_state,
    update_recovery_state,
)
from .smart_learner import (
    build_fingerprint,
    get_recommendation,
    record_outcome,
    get_adaptive_confidence_threshold,
    get_adaptive_score_threshold,
)
from .schedule import apply_profile, select_strategy_profile
from .scaler import evaluate_scale_opportunity, log_scaled_trade, mark_scaled
from .scoring_engine import calculate_total_score
from .signal_heatmap import finalize_daily_heatmap, record_signal_outcome
from .signal_backtest import is_signal_backtested
from .signal_fusion import calculate_combo_bonus, get_combination_score
from .spread_filter import calculate_spread_pips, is_spread_allowed, log_spread
from .strategy import build_order_request, evaluate_strategy, is_tp_duration_fast
from .time_weight import load_trade_history
from .tp_time_predictor import estimate_tp_duration
from .time_quality import is_good_time_for_trade, log_time_quality
from .time_analysis import get_hourly_tp_stats, is_current_time_optimal_for_tp
from .tp_guard import calculate_tp_confidence_score, should_enter_trade
from .tp_lock import evaluate_tp_lock, log_tp_lock_decision
from .tp_log import log_tp_history
from .tp_reachability import is_tp_reachable
from .tp_scorer import score_tp_feasibility
from .trade_guard import TradeGuardResult, evaluate_trade_guard
from .trend_filter import is_trade_in_trend_direction
from .trend_strength import calculate_trend_strength
from .rr_optimizer import get_dynamic_tp_sl, _pip_value_for_symbol
from .signal_history_checker import is_signal_historically_successful
from .missed_trade_analyzer import (
    analyze_missed_trades,
    suggest_threshold_adjustments,
    update_config_thresholds,
)
from .self_tuning_config import (
    apply_config_updates,
    load_missed_trades,
    optimize_config_from_performance,
)
from .feature_monitor import run_health_scan, format_health_report
from .ai_brain import (
    ai_evaluate_trade,
    ai_evaluate_position,
    ai_record_trade_outcome,
    ai_get_dashboard_info,
    AITradeDecision,
)
from .ai_autonomous_controller import (
    on_trade_completed as autonomous_on_trade_completed,
    on_error as autonomous_on_error,
    get_autonomous_status,
    generate_status_report as generate_autonomous_report,
)
from .ai_wealth_manager import (
    record_trade_result as wealth_record_trade,
)
from .telegram_chat import (
    start_telegram_listener,
    stop_telegram_listener,
    update_market_state,
)
from .backtest_engine import run_backtest
from .nanoscalper import (
    initialize_nanoscalper,
    is_nanoscalper_active,
    get_nanoscalper_params,
    get_nanoscalper_state,
    calculate_nanoscalper_tp_sl,
    check_nanoscalper_cooldown,
    check_nanoscalper_rate_limit,
    record_nanoscalper_trade,
    format_nanoscalper_status,
)

logger = logging.getLogger(__name__)

TIMEFRAMES = {
    "M1": mt5.TIMEFRAME_M1,
    "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "H1": mt5.TIMEFRAME_H1,
    "H4": mt5.TIMEFRAME_H4,
}
DATA_CHECK_SECONDS = 60
OPEN_TRADES_PATH = Path("open_trades.json")
BACKTEST_PATH = Path("logs/backtest.csv")
BACKTEST_HEADERS = ["time", "signals", "score", "action", "TP/SL", "duration"]
SKIPPED_TRADES_PATH = Path("logs/atlananlar.csv")
SKIPPED_TRADES_HEADERS = ["time", "symbol", "signals", "reason", "tp_score", "total_score"]
SKIPPED_REVIEW_PATH = Path("logs/atlananlar_review.csv")
SKIPPED_REVIEW_HEADERS = ["time", "symbol", "result", "reason"]
TIMEFRAME_MINUTES = {
    "M1": 1,
    "M5": 5,
    "M15": 15,
    "H1": 60,
    "H4": 240,
}


def _calculate_tp_distance(atr_value: float, risk_config, symbol: str | None = None) -> float:
    if risk_config.use_atr:
        return atr_value * risk_config.atr_multiplier * risk_config.rr_ratio
    return risk_config.take_profit_points * _pip_value_for_symbol(symbol)


def _is_cpu_overloaded(max_load_ratio: float) -> bool:
    if max_load_ratio <= 0:
        return False
    try:
        load_avg = os.getloadavg()[0]
    except (AttributeError, OSError):
        return False
    cpu_count = os.cpu_count() or 1
    load_ratio = load_avg / cpu_count
    return load_ratio >= max_load_ratio


def _ensure_mt5_connection(account) -> bool:
    if mt5.terminal_info() is not None and mt5.account_info() is not None:
        return True
    logger.warning("MT5 connection lost. Attempting to reconnect.")
    for attempt in range(1, 4):
        try:
            shutdown()
        except Exception as exc:
            logger.warning("MT5 shutdown failed: %s", exc)
        try:
            initialize(account)
            if mt5.account_info() is not None:
                logger.info("MT5 reconnected successfully.")
                return True
        except Exception as exc:
            logger.warning("MT5 reconnect attempt %s failed: %s", attempt, exc)
        time.sleep(5)
    return False


def _consecutive_sl_count(trades_path: Path, max_hours: float = 4.0) -> int:
    """Count consecutive SL results, only within the last *max_hours*.

    Old SL streaks should not permanently block trading.  Only SL trades
    that happened within the recent window count towards the streak.
    """
    if not trades_path.exists():
        return 0
    try:
        with trades_path.open("r", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error) as exc:
        logger.warning("Failed to read trades for SL streak: %s", exc)
        return 0

    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_hours)
    streak = 0
    for row in reversed(rows):
        result = str(row.get("tp_sl_result") or row.get("result") or "").lower()
        # Check if trade is within the time window
        close_time_str = row.get("close_time") or row.get("time") or ""
        if close_time_str:
            try:
                close_time = datetime.fromisoformat(close_time_str.replace("Z", "+00:00"))
                if close_time.tzinfo is None:
                    close_time = close_time.replace(tzinfo=timezone.utc)
                if close_time < cutoff:
                    break  # Older trades are outside the window
            except (ValueError, TypeError):
                pass
        if result == "sl":
            streak += 1
            continue
        if result:
            break
    return streak


def _sl_streak_cooldown_passed(trades_path: Path, cooldown_minutes: float = 30.0) -> bool:
    """Return True if enough time has passed since the last SL trade.

    After a streak of SL losses, the bot should pause for *cooldown_minutes*
    then resume trading instead of staying blocked forever.
    """
    if not trades_path.exists():
        return True
    try:
        with trades_path.open("r", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error):
        return True
    if not rows:
        return True

    # Find the last SL trade time
    for row in reversed(rows):
        result = str(row.get("tp_sl_result") or row.get("result") or "").lower()
        if result == "sl":
            close_time_str = row.get("close_time") or row.get("time") or ""
            if close_time_str:
                try:
                    close_time = datetime.fromisoformat(close_time_str.replace("Z", "+00:00"))
                    if close_time.tzinfo is None:
                        close_time = close_time.replace(tzinfo=timezone.utc)
                    elapsed = (datetime.now(timezone.utc) - close_time).total_seconds() / 60
                    return elapsed >= cooldown_minutes
                except (ValueError, TypeError):
                    return True
            return True
        break
    return True


def _load_open_trades() -> dict[str, dict]:
    if not OPEN_TRADES_PATH.exists():
        return {}
    try:
        with OPEN_TRADES_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to read open trades file: %s", exc)
        return {}
    if isinstance(data, dict) and "symbol" in data:
        return {str(data["symbol"]): data}
    if isinstance(data, dict):
        return {str(key): value for key, value in data.items() if isinstance(value, dict)}
    return {}


def _save_open_trades(trades: dict[str, dict]) -> None:
    with OPEN_TRADES_PATH.open("w", encoding="utf-8") as handle:
        json.dump(trades, handle, ensure_ascii=False, indent=2)


def _clear_open_trade(trades: dict[str, dict], symbol: str) -> None:
    trades.pop(symbol, None)
    if trades:
        _save_open_trades(trades)
    elif OPEN_TRADES_PATH.exists():
        OPEN_TRADES_PATH.unlink()


def _record_smart_learner_outcome(trade: dict, result: str, profit_pips: float = 0.0) -> None:
    """Record trade outcome to smart learner using stored fingerprint keys.

    Now also passes MFE data so the smart learner can learn exit patterns.
    """
    fp_key = trade.get("fingerprint_key")
    fp_broad = trade.get("fingerprint_broad_key")
    fp_trend = trade.get("fingerprint_trend_dir_key")
    if not fp_key:
        return
    # Reconstruct a minimal fingerprint for recording
    parts = fp_key.split("|")
    if len(parts) < 6:
        return
    from .smart_learner import MarketFingerprint, record_outcome
    fp = MarketFingerprint(
        trend=parts[0],
        volatility=parts[1],
        rsi_zone=parts[2],
        session=parts[3],
        direction=parts[4],
        signal_combo=parts[5],
    )
    record_outcome(
        fp, result,
        profit_pips=profit_pips,
        max_favorable_excursion=trade.get("peak_progress", 0.0),
        peak_profit_pips=trade.get("peak_profit_pips", 0.0),
    )


def _load_last_backtest_time() -> datetime | None:
    if not BACKTEST_PATH.exists():
        return None
    try:
        with BACKTEST_PATH.open("r", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error) as exc:
        logger.warning("Failed to read backtest file: %s", exc)
        return None
    if not rows:
        return None
    last_time = rows[-1].get("time")
    if not last_time:
        return None
    try:
        return datetime.fromisoformat(last_time)
    except ValueError:
        return None


def _log_backtest_entry(entry: dict[str, str]) -> None:
    BACKTEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    file_exists = BACKTEST_PATH.exists()
    with BACKTEST_PATH.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=BACKTEST_HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(entry)


def _log_skipped_trade(entry: dict[str, str]) -> None:
    SKIPPED_TRADES_PATH.parent.mkdir(parents=True, exist_ok=True)
    file_exists = SKIPPED_TRADES_PATH.exists()
    with SKIPPED_TRADES_PATH.open("a", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=SKIPPED_TRADES_HEADERS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(entry)


def _review_skipped_trades(df: pd.DataFrame, timeframe_minutes: int, review_date: date, symbol: str) -> None:
    if not SKIPPED_TRADES_PATH.exists():
        return
    try:
        with SKIPPED_TRADES_PATH.open("r", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, csv.Error) as exc:
        logger.warning("Failed to read skipped trades file: %s", exc)
        return

    reviews = []
    for row in rows:
        if row.get("symbol") != symbol:
            continue
        row_time = row.get("time")
        if not row_time:
            continue
        try:
            timestamp = datetime.fromisoformat(row_time)
        except ValueError:
            continue
        if timestamp.tzinfo is not None:
            timestamp = timestamp.replace(tzinfo=None)
        if timestamp.date() != review_date:
            continue
        if timestamp not in df.index:
            continue
        start_index = df.index.get_loc(timestamp)
        atr_series = calculate_atr(df)
        atr_value = float(atr_series.iloc[start_index]) if not pd.isna(atr_series.iloc[start_index]) else 0.0
        tp_distance = atr_value if atr_value > 0 else float((df["high"] - df["low"]).iloc[start_index])
        if tp_distance <= 0:
            continue
        direction_long = bool(df["close"].iloc[start_index] >= df["close"].iloc[max(start_index - 1, 0)])
        lookahead = max(1, int(20 / timeframe_minutes))
        end_index = min(start_index + lookahead, len(df) - 1)
        result = "missed"
        for idx in range(start_index + 1, end_index + 1):
            bar = df.iloc[idx]
            if direction_long and float(bar["high"]) - float(df["close"].iloc[start_index]) >= tp_distance:
                result = "tp"
                break
            if not direction_long and float(df["close"].iloc[start_index]) - float(bar["low"]) >= tp_distance:
                result = "tp"
                break
        reviews.append(
            {
                "time": timestamp.isoformat(),
                "symbol": symbol,
                "result": result,
                "reason": row.get("reason", ""),
            }
        )

    if reviews:
        SKIPPED_REVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)
        file_exists = SKIPPED_REVIEW_PATH.exists()
        with SKIPPED_REVIEW_PATH.open("a", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=SKIPPED_REVIEW_HEADERS)
            if not file_exists:
                writer.writeheader()
            writer.writerows(reviews)


def evaluate_best_timeframe(symbol: str, features, timeframes: dict[str, int], indicator_config=None) -> str:
    best_timeframe = None
    best_score = float("-inf")
    for name, tf in timeframes.items():
        rates = get_rates(symbol, tf)
        df = normalize_rates(rates)
        if df.empty:
            continue
        decision = evaluate_strategy(df, features, indicator_config=indicator_config)
        if decision.score > best_score:
            best_score = decision.score
            best_timeframe = name
    return best_timeframe or next(iter(timeframes))


def _simulate_trade_outcome(
    df,
    start_index: int,
    direction: str,
    risk,
    timeframe_minutes: int,
    atr_series,
    symbol: str | None = None,
) -> tuple[str, float, float]:
    price = df["close"].iloc[start_index]
    atr_value = atr_series.iloc[start_index]
    pip_value = _pip_value_for_symbol(symbol)
    if risk.use_atr and atr_value and not pd.isna(atr_value):
        sl_distance = atr_value * risk.atr_multiplier
        tp_distance = atr_value * risk.atr_multiplier * risk.rr_ratio
    else:
        sl_distance = risk.stop_loss_points * pip_value
        tp_distance = risk.take_profit_points * pip_value
    is_long = direction == "long"
    tp = price + tp_distance if is_long else price - tp_distance
    sl = price - sl_distance if is_long else price + sl_distance
    max_bars = max(1, int(risk.time_limit_minutes / timeframe_minutes))
    end_index = min(start_index + max_bars, len(df) - 1)
    for idx in range(start_index + 1, end_index + 1):
        bar_high = df["high"].iloc[idx]
        bar_low = df["low"].iloc[idx]
        if is_long:
            if bar_low <= sl:
                duration = (idx - start_index) * timeframe_minutes
                return "sl", duration, -(price - sl)
            if bar_high >= tp:
                duration = (idx - start_index) * timeframe_minutes
                return "tp", duration, tp - price
        else:
            if bar_high >= sl:
                duration = (idx - start_index) * timeframe_minutes
                return "sl", duration, -(sl - price)
            if bar_low <= tp:
                duration = (idx - start_index) * timeframe_minutes
                return "tp", duration, price - tp
    duration = (end_index - start_index) * timeframe_minutes
    return "timeout", duration, 0.0


def run(config_path: str) -> None:
    config = load_config(config_path)
    set_config_path(config_path)
    configure_logging(config.logging)
    def _log_unhandled_exception(exc_type, exc, tb) -> None:
        logger.error("Unhandled exception", exc_info=(exc_type, exc, tb))
        if config.execution.notify_errors:
            send_telegram(config.telegram, f"⚠️ Unhandled error: {exc}")
        # Notify autonomous controller of error
        try:
            autonomous_on_error(str(exc))
        except Exception:
            pass

    sys.excepthook = _log_unhandled_exception

    try:
        initialize(config.account)
    except RuntimeError as exc:
        logger.error("Failed to initialize MT5: %s", exc)
        if config.execution.notify_errors:
            send_telegram(config.telegram, f"⚠️ MT5 init failed: {exc}")
        return
    unavailable_symbols: list[str] = []
    for symbol in config.symbols:
        try:
            ensure_symbol(symbol)
        except RuntimeError as exc:
            logger.warning("Skipping symbol %s: %s", symbol, exc)
            unavailable_symbols.append(symbol)
    for symbol in unavailable_symbols:
        config.symbols.remove(symbol)
    if not config.symbols:
        logger.error("No tradeable symbols available, exiting.")
        shutdown()
        return

    # Initialize nanoscalper
    initialize_nanoscalper(config.nanoscalper)

    # === BACKTEST MODE ===
    # When backtest.enabled is true, run historical simulation and exit.
    if config.backtest.enabled:
        logger.info("Backtest modu aktif — gecmis veri testi basliyor...")
        try:
            bt_result = run_backtest(config)
            logger.info(
                "Backtest tamamlandi: %d islem | Kazanma: %.1f%% | Net: $%.2f",
                bt_result.total_trades,
                bt_result.win_rate,
                bt_result.total_profit_usd,
            )
        except Exception as exc:
            logger.error("Backtest hatasi: %s", exc, exc_info=True)
            if config.telegram.enabled:
                send_telegram(config.telegram, f"❌ Backtest hatasi: {exc}")
        finally:
            shutdown()
        return

    opportunity_started_at: dict[str, datetime | None] = {symbol: None for symbol in config.symbols}
    last_trade_attempt: dict[str, datetime | None] = {symbol: None for symbol in config.symbols}
    last_weight_update: datetime | None = None
    last_timeframe_evaluation: dict[str, datetime | None] = {symbol: None for symbol in config.symbols}
    active_timeframes = {symbol: config.timeframe for symbol in config.symbols}
    last_backtest_time = _load_last_backtest_time()
    data_check_seconds = max(1, config.execution.interval_seconds or DATA_CHECK_SECONDS)
    last_report_date: date | None = None
    last_missed_trade_hour: datetime | None = None
    last_config_opt_date: date | None = None
    last_end_of_day_date: date | None = None
    last_health_scan: datetime | None = None
    HEALTH_SCAN_INTERVAL_SECONDS = 1800  # 30 minutes

    # Start Telegram AI chat listener
    if config.telegram.enabled and config.telegram.token and config.telegram.chat_id:
        try:
            start_telegram_listener(config.telegram.token, config.telegram.chat_id)
            logger.info("Telegram AI chat listener started.")
        except Exception as exc:
            logger.warning("Failed to start Telegram chat listener: %s", exc)

    live = get_live()
    try:
        live.start()
        while True:
            now = datetime.now(timezone.utc)
            if not config.backtest_mode and not _ensure_mt5_connection(config.account):
                logger.warning("MT5 connection unavailable; skipping cycle.")
                time.sleep(data_check_seconds)
                continue
            recovery_state = refresh_recovery_state()
            score_threshold = (
                recovery_score_threshold() if recovery_state.active else 0.8
            )
            lot_multiplier = recovery_lot_multiplier() if recovery_state.active else 1.0
            history_df = load_trade_history()

            # Periodic feature health scan
            if last_health_scan is None or (now - last_health_scan).total_seconds() >= HEALTH_SCAN_INTERVAL_SECONDS:
                try:
                    open_trades_for_scan = _load_open_trades()
                    health_report = run_health_scan(config=config, open_trades=open_trades_for_scan)
                    if health_report.critical > 0 or health_report.errors > 0:
                        report_text = format_health_report(health_report)
                        logger.warning("Feature health issues detected:\n%s", report_text)
                        if config.telegram.enabled and (health_report.critical > 0):
                            send_telegram(
                                config.telegram,
                                f"🔴 Feature Monitor Alert\n{health_report.summary}\n"
                                + "\n".join(
                                    f"- {i.message}"
                                    for i in health_report.issues
                                    if i.severity >= 4
                                ),
                            )
                    else:
                        logger.info("Feature health scan: %s", health_report.summary)
                except Exception as exc:
                    logger.warning("Feature health scan failed: %s", exc)
                    autonomous_on_error(f"Health scan failed: {exc}")

                # Log autonomous AI status
                try:
                    ai_status = get_autonomous_status()
                    _mode = ai_status.get("mode", "unknown")
                    _wealth = ai_status.get("wealth", {})
                    logger.info(
                        "AI Otonom | Mod: %s | Bugun: %.1f pip | Drawdown: Lv%d | Compound: Lv%d | Uptime: %.1fh",
                        _mode.upper(),
                        _wealth.get("today_profit_pips", 0),
                        _wealth.get("drawdown_level", 0),
                        _wealth.get("compound_level", 0),
                        ai_status.get("uptime_hours", 0),
                    )
                except Exception:
                    pass

                last_health_scan = now
            if (
                config.execution.enable_end_of_day_routines
                and now.hour == 23
                and now.minute >= 58
                and last_end_of_day_date != now.date()
            ):
                report_text = generate_daily_report(report_date=now.date(), config_path=config_path)
                save_report(report_text, report_date=now.date())
                send_to_telegram(report_text, config_path)
                missed_df = load_missed_trades()
                new_config = optimize_config_from_performance(history_df, missed_df)
                log_message = apply_config_updates(new_config, config_path=config_path)
                if log_message:
                    send_telegram(config.telegram, log_message)
                last_config_opt_date = now.date()
                last_end_of_day_date = now.date()
                # Generate and send autonomous AI report
                try:
                    ai_report = generate_autonomous_report()
                    logger.info("AI Otonom Raporu:\n%s", ai_report)
                    if config.telegram.enabled:
                        send_telegram(config.telegram, f"🤖 AI OTONOM RAPOR\n{ai_report}")
                except Exception as exc:
                    logger.warning("Autonomous report generation failed: %s", exc)

            adaptive_weights = load_weights()
            if config.learning.enabled:
                interval_seconds = config.learning.update_interval_minutes * 60
                if last_weight_update is None or (
                    datetime.now(timezone.utc) - last_weight_update
                ).total_seconds() >= interval_seconds:
                    update_signal_weights()
                    adaptive_weights = update_weights_periodically()
                    last_weight_update = datetime.now(timezone.utc)

            for symbol in config.symbols:
                last_eval = last_timeframe_evaluation.get(symbol)
                if last_eval is None or (datetime.now(timezone.utc) - last_eval).total_seconds() >= 1800:
                    active_timeframes[symbol] = evaluate_best_timeframe(symbol, config.features, TIMEFRAMES, config.indicators)
                    last_timeframe_evaluation[symbol] = datetime.now(timezone.utc)
                    logger.info("Active timeframe selected for %s: %s", symbol, active_timeframes[symbol])

            active_profile_name, active_profile = select_strategy_profile(config.strategy_profiles)
            if active_profile_name:
                logger.info("Active strategy profile: %s", active_profile_name)

            open_trades: dict[str, dict] = {}
            position_duration_minutes_by_symbol: dict[str, float] = {}
            if not config.backtest_mode:
                open_trades = _load_open_trades()
                for symbol, trade in list(open_trades.items()):
                    opened_at: datetime | None = None
                    try:
                        opened_at = datetime.fromisoformat(trade.get("open_time"))
                        if opened_at.tzinfo is None:
                            opened_at = opened_at.replace(tzinfo=timezone.utc)
                    except (TypeError, ValueError):
                        logger.warning("Invalid open_time in open trade file")

                    # === CHECK IF MT5 CLOSED THE POSITION (TP/SL HIT) ===
                    mt5_positions = get_positions_for_symbol(symbol)
                    position_still_open = len(mt5_positions) > 0
                    trade_closed_by_broker = not position_still_open and opened_at is not None

                    if trade_closed_by_broker:
                        # Position was closed by broker (TP or SL hit)
                        duration_min = (datetime.now(timezone.utc) - opened_at).total_seconds() / 60 if opened_at else 0.0
                        position_duration_minutes_by_symbol[symbol] = duration_min
                        open_price = float(trade.get("open_price", 0.0))
                        tp_price = float(trade.get("tp", 0.0))
                        sl_price = float(trade.get("sl", 0.0))
                        is_long = trade.get("type") == "long"

                        # Try to get actual close price and profit from deal history
                        close_price = 0.0
                        actual_profit_usd = 0.0
                        open_timestamp = int(opened_at.timestamp()) if opened_at else 0
                        closed_deals = get_closed_deals_since(open_timestamp, symbol=symbol)
                        if closed_deals:
                            last_deal = closed_deals[-1]
                            close_price = float(last_deal.get("price", 0.0))
                            actual_profit_usd = float(last_deal.get("profit", 0.0))
                        else:
                            # Fallback: estimate from tick
                            tick = get_tick(symbol)
                            if tick:
                                close_price = tick.bid if is_long else tick.ask

                        # Determine if it was TP or SL
                        if close_price > 0 and open_price > 0:
                            pip_change = (close_price - open_price) if is_long else (open_price - close_price)
                            # Check if close price is near TP or SL
                            tp_dist = abs(close_price - tp_price) if tp_price > 0 else float("inf")
                            sl_dist = abs(close_price - sl_price) if sl_price > 0 else float("inf")
                            if actual_profit_usd > 0 or (tp_dist < sl_dist and pip_change > 0):
                                result = "tp"
                            elif actual_profit_usd < 0 or (sl_dist <= tp_dist and pip_change < 0):
                                result = "sl"
                            else:
                                result = "tp" if pip_change > 0 else "sl"
                        else:
                            pip_change = 0.0
                            result = "timeout"

                        pip_change_display = pip_change / _pip_value_for_symbol(symbol) if abs(pip_change) > 0 else 0.0  # Convert to pips

                        signal_names = [
                            name for name, active in trade.get("signals", {}).items() if active
                        ]
                        logger.info(
                            "Trade closed by broker (%s) for %s: %s | %.2f pips | $%.2f | Duration: %.1f min",
                            result.upper(), symbol, "TP HIT" if result == "tp" else "SL HIT",
                            pip_change_display, actual_profit_usd, duration_min,
                        )

                        if trade.get("signals"):
                            record_trade_result(
                                signals=trade["signals"],
                                score=trade.get("score", 0.0),
                                result=result,
                                duration_min=duration_min,
                                timestamp=datetime.now(timezone.utc),
                                open_time=opened_at or datetime.now(timezone.utc),
                            )

                        result_emoji = "✅" if result == "tp" else "❌"
                        close_message = (
                            f"{result_emoji} Trade Closed - {symbol}\n"
                            f"Result: {result.upper()}\n"
                            f"Profit: {pip_change_display:+.1f} pips (${actual_profit_usd:+.2f})\n"
                            f"Open: {open_price:.2f} → Close: {close_price:.2f}\n"
                            f"Signals: {', '.join(signal_names) if signal_names else 'N/A'}\n"
                            f"Duration: {duration_min:.1f} min"
                        )
                        notify_trade_close(symbol, result.upper(), actual_profit_usd, duration_min)
                        send_email(config.email, f"Trade Closed {symbol}", close_message)

                        log_trade(
                            {
                                "timestamp": datetime.now(timezone.utc).isoformat(),
                                "symbol": symbol,
                                "trade_type": trade.get("type"),
                                "price": trade.get("open_price"),
                                "tp_sl_result": result,
                                "duration_minutes": duration_min,
                                "signals": trade.get("signals"),
                                "score": trade.get("score", 0.0),
                                "confidence_score": trade.get("confidence_score", 0.0),
                                "atr": trade.get("atr", 0.0),
                                "tp_score": trade.get("tp_score", 0.0),
                                "tp_distance": trade.get("tp_distance", 0.0),
                                "pip_change": pip_change_display,
                            }
                        )
                        log_tp_history(
                            timestamp=datetime.now(timezone.utc),
                            signals=signal_names,
                            atr=float(trade.get("atr", 0.0)),
                            tp_minutes=duration_min if result == "tp" else None,
                            tp_score=float(trade.get("tp_confidence_score", 0.0)),
                            confidence_score=float(trade.get("confidence_score", 0.0)),
                            result=result,
                        )
                        record_signal_outcome(signal_names, result, datetime.now(timezone.utc))
                        update_recovery_state(result)

                        # Record to smart learner
                        _record_smart_learner_outcome(trade, result, profit_pips=pip_change_display)
                        # Record to AI brain memory
                        if config.ai_brain.enabled and trade.get("ai_controlled"):
                            ai_record_trade_outcome(trade, result, pip_change_display, duration_min)
                        # Notify autonomous controller + wealth manager
                        try:
                            autonomous_on_trade_completed(result, pip_change_display, trade.get("session", "unknown"))
                        except Exception:
                            pass
                        try:
                            wealth_record_trade(result, pip_change_display, trade.get("session", "unknown"))
                        except Exception:
                            pass
                        _clear_open_trade(open_trades, symbol)
                        continue  # Skip timeout check since trade already closed

                    if opened_at:
                        duration_min = (datetime.now(timezone.utc) - opened_at).total_seconds() / 60
                        position_duration_minutes_by_symbol[symbol] = duration_min
                        if duration_min >= config.risk.time_limit_minutes:
                            logger.info("Trade expired without TP for %s", symbol)
                            # CRITICAL: Actually close the position in MT5
                            if not config.backtest_mode:
                                try:
                                    close_position(symbol, comment="timeout-close")
                                except Exception as _close_exc:
                                    logger.error("Failed to close timed-out position for %s: %s", symbol, _close_exc)
                            if trade.get("signals"):
                                signal_names = [
                                    name
                                    for name, active in trade.get("signals", {}).items()
                                    if active
                                ]
                                record_trade_result(
                                    signals=trade["signals"],
                                    score=trade.get("score", 0.0),
                                    result="timeout",
                                    duration_min=duration_min,
                                    timestamp=datetime.now(timezone.utc),
                                    open_time=opened_at or datetime.now(timezone.utc),
                                )
                                # Get actual current P&L for timeout
                                tick = get_tick(symbol)
                                timeout_price = 0.0
                                if tick:
                                    timeout_price = tick.bid if trade.get("type") == "long" else tick.ask
                                timeout_pip_change = 0.0
                                if timeout_price > 0 and trade.get("open_price", 0) > 0:
                                    op = float(trade["open_price"])
                                    timeout_pip_change = ((timeout_price - op) if trade.get("type") == "long" else (op - timeout_price)) / _pip_value_for_symbol(symbol)

                                close_message = (
                                    f"⏰ Trade Closed - {symbol}\n"
                                    f"Result: TIMEOUT\n"
                                    f"P&L: {timeout_pip_change:+.1f} pips\n"
                                    f"Signals: {', '.join(signal_names) if signal_names else 'N/A'}\n"
                                    f"Duration: {duration_min:.1f} min"
                                )
                                notify_trade_close(symbol, "TIMEOUT", timeout_pip_change * _pip_value_for_symbol(symbol))
                                send_email(config.email, f"Trade Closed {symbol}", close_message)
                                log_trade(
                                    {
                                        "timestamp": datetime.now(timezone.utc).isoformat(),
                                        "symbol": symbol,
                                        "trade_type": trade.get("type"),
                                        "price": trade.get("open_price"),
                                        "tp_sl_result": "timeout",
                                        "duration_minutes": duration_min,
                                        "signals": trade.get("signals"),
                                        "score": trade.get("score", 0.0),
                                        "confidence_score": trade.get("confidence_score", 0.0),
                                        "atr": trade.get("atr", 0.0),
                                        "tp_score": trade.get("tp_score", 0.0),
                                        "tp_distance": trade.get("tp_distance", 0.0),
                                        "pip_change": timeout_pip_change,
                                    }
                                )
                                log_tp_history(
                                    timestamp=datetime.now(timezone.utc),
                                    signals=signal_names,
                                    atr=float(trade.get("atr", 0.0)),
                                    tp_minutes=None,
                                    tp_score=float(trade.get("tp_confidence_score", 0.0)),
                                    confidence_score=float(trade.get("confidence_score", 0.0)),
                                    result="timeout",
                                )
                            # Record to smart learner
                            _record_smart_learner_outcome(trade, "timeout")
                            # Record to AI brain memory
                            if config.ai_brain.enabled and trade.get("ai_controlled"):
                                ai_record_trade_outcome(trade, "timeout", 0.0, duration_min)
                            # Notify autonomous controller
                            try:
                                autonomous_on_trade_completed("timeout", 0.0, trade.get("session", "unknown"))
                            except Exception:
                                pass
                            _clear_open_trade(open_trades, symbol)

            if config.backtest_mode:
                for symbol in config.symbols:
                    rates = get_rates(symbol, TIMEFRAMES[active_timeframes[symbol]])
                    df = normalize_rates(rates)
                    if df.empty:
                        continue
                    atr_series = calculate_atr(df)
                    timeframe_minutes = TIMEFRAME_MINUTES.get(active_timeframes[symbol], 1)
                    last_index = len(df) - 2
                    for idx in range(last_index):
                        bar_time = df.index[idx].to_pydatetime()
                        if last_backtest_time and bar_time <= last_backtest_time:
                            continue
                        subset = df.iloc[: idx + 1]
                        profile_features = apply_profile(config.features, active_profile)
                        atr_mean_value = (
                            float(atr_series.iloc[: idx + 1].rolling(window=50).mean().iloc[-1])
                            if not atr_series.empty
                            else 0.0
                        )
                        simulated_decision = evaluate_strategy(
                            subset,
                            profile_features,
                            indicator_config=config.indicators,
                            timestamp=bar_time,
                            score_threshold=score_threshold,
                            atr_mean=atr_mean_value,
                            spread_pips=0.0,
                            min_confidence_score=config.filters.min_confidence_score,
                            history_df=history_df,
                        )
                        trend_strength = calculate_trend_strength(subset)
                        tp_distance = _calculate_tp_distance(simulated_decision.signals.atr, config.risk)
                        tp_result = score_tp_feasibility(
                            subset,
                            simulated_decision.signals.atr,
                            tp_distance,
                            simulated_decision.signals,
                            bar_time.hour,
                            trend_strength,
                            trade_direction=simulated_decision.trade_direction,
                        )
                        tp_score = float(tp_result["tp_score"])
                        if tp_score < config.filters.min_tp_score:
                            logger.info("TP score below threshold (%.1f), log-only - devam ediliyor", tp_score)
                        tp_lock_result = evaluate_tp_lock(
                            subset,
                            simulated_decision.signals,
                            simulated_decision.signals.atr,
                            None,
                            config,
                        )
                        log_tp_lock_decision(symbol, tp_lock_result, timestamp=bar_time)
                        if not tp_lock_result.passed:
                            logger.info("TP lock skoru düşük (%.1f), log-only - devam ediliyor", tp_lock_result.score)
                        if not simulated_decision.should_trade:
                            continue
                        result, duration, pip_change = _simulate_trade_outcome(
                            df,
                            idx,
                            simulated_decision.trade_direction,
                            config.risk,
                            timeframe_minutes,
                            atr_series,
                            symbol=symbol,
                        )
                        signals_list = [
                            name
                            for name, active in {
                                "FVG": simulated_decision.signals.fvg,
                                "Stochastic": simulated_decision.signals.stochastic,
                                "Bollinger": simulated_decision.signals.bollinger,
                                "Volume": simulated_decision.signals.volume,
                                "Breakout": simulated_decision.signals.breakout,
                            }.items()
                            if active
                        ]
                        _log_backtest_entry(
                            {
                                "time": bar_time.isoformat(),
                                "signals": ", ".join(signals_list),
                                "score": f"{simulated_decision.score:.2f}",
                                "action": simulated_decision.trade_direction.upper(),
                                "TP/SL": result.upper(),
                                "duration": f"{duration:.1f}",
                            }
                        )
                        record_trade_result(
                            signals=simulated_decision.signals,
                            score=simulated_decision.score,
                            result=result,
                            duration_min=duration,
                            timestamp=bar_time,
                            open_time=bar_time,
                        )
                        log_trade(
                            {
                                "timestamp": bar_time.isoformat(),
                                "symbol": symbol,
                                "trade_type": simulated_decision.trade_direction,
                                "price": float(df["close"].iloc[idx]),
                                "tp_sl_result": result,
                                "duration_minutes": duration,
                                "signals": signals_list,
                                "score": simulated_decision.score,
                                "confidence_score": simulated_decision.confidence_score,
                                "atr": float(atr_series.iloc[idx]) if not pd.isna(atr_series.iloc[idx]) else 0.0,
                                "tp_score": tp_score,
                                "tp_distance": tp_distance,
                                "pip_change": pip_change,
                            }
                        )
                        tp_confidence_score = calculate_tp_confidence_score(
                            subset,
                            simulated_decision.signals,
                            simulated_decision.signals.atr,
                            None,
                            config,
                        )
                        log_tp_history(
                            timestamp=bar_time,
                            signals=signals_list,
                            atr=float(atr_series.iloc[idx]) if not pd.isna(atr_series.iloc[idx]) else 0.0,
                            tp_minutes=duration if result == "tp" else None,
                            tp_score=tp_confidence_score,
                            confidence_score=simulated_decision.confidence_score,
                            result=result,
                        )
                        record_signal_outcome(signals_list, result, bar_time)
                        log_time_quality(bar_time, result)
                        update_recovery_state(result)
                        last_backtest_time = bar_time

            candidates = []
            for symbol in config.symbols:
                rates = get_rates(symbol, TIMEFRAMES[active_timeframes[symbol]])
                df = normalize_rates(rates)
                if df.empty:
                    logger.warning("No data received for %s, skipping", symbol)
                    continue

                profile_features = apply_profile(config.features, active_profile)
                micro_opportunity = False
                momentum_spike = False
                tick = None
                spread_pips = None
                current_time = datetime.now(timezone.utc)
                if config.backtest_mode:
                    price = df["close"].iloc[-1]
                    spread = 0.0
                else:
                    tick = get_tick(symbol)
                    price = tick.ask if tick else df["close"].iloc[-1]
                    spread = (tick.ask - tick.bid) if tick else 0.0
                    if tick:
                        spread_pips = calculate_spread_pips(symbol, tick, config)
                        log_spread(symbol, spread_pips)
                    if profile_features.micro_scalping and tick:
                        micro_opportunity = micro_opportunity_detected(df, tick)
                    if tick:
                        momentum_spike = is_momentum_spike(df, tick)
                        micro_opportunity = micro_opportunity or momentum_spike
                atr_series = calculate_atr(df)
                _atr_rolling = atr_series.rolling(window=50).mean().iloc[-1] if not atr_series.empty else float("nan")
                if pd.isna(_atr_rolling):
                    # Not enough data for 50-bar rolling mean; fall back to simple mean
                    atr_mean = float(atr_series.dropna().mean()) if not atr_series.dropna().empty else 0.0
                else:
                    atr_mean = float(_atr_rolling)
                decision = evaluate_strategy(
                    df,
                    profile_features,
                    indicator_config=config.indicators,
                    timestamp=current_time,
                    score_threshold=score_threshold,
                    atr_mean=atr_mean,
                    spread_pips=spread_pips,
                    min_confidence_score=config.filters.min_confidence_score,
                    history_df=history_df,
                )
                adaptive_signal_score = score_signals(decision.signals, adaptive_weights)
                top_signal_name, top_signal_weight = get_top_signal(adaptive_weights)
                top_signal_display = f"{top_signal_name.upper()} ({top_signal_weight:.1f}x)"
                df_for_tp = df
                if spread_pips is not None:
                    df_for_tp = df.copy()
                    df_for_tp["spread_pips"] = spread_pips
                trend_strength = calculate_trend_strength(df)
                tp_distance = _calculate_tp_distance(decision.signals.atr, config.risk)
                tp_result = score_tp_feasibility(
                    df_for_tp,
                    decision.signals.atr,
                    tp_distance,
                    decision.signals,
                    current_time.hour,
                    trend_strength,
                    trade_direction=decision.trade_direction,
                )
                tp_score = float(tp_result["tp_score"])
                tp_passed = tp_score >= config.filters.min_tp_score
                if not tp_passed:
                    logger.info("TP score below threshold (%.1f), log-only - devam ediliyor", tp_score)
                tp_confidence_score = calculate_tp_confidence_score(
                    df_for_tp,
                    decision.signals,
                    decision.signals.atr,
                    tick,
                    config,
                )
                tp_confidence_passed = should_enter_trade(
                    df_for_tp,
                    decision.signals,
                    decision.signals.atr,
                    tick,
                    config,
                )
                tp_lock_result = evaluate_tp_lock(
                    df_for_tp,
                    decision.signals,
                    decision.signals.atr,
                    tick,
                    config,
                )
                log_tp_lock_decision(symbol, tp_lock_result)
                tp_lock_passed = tp_lock_result.passed
                if not tp_lock_passed:
                    logger.info("TP lock skoru düşük (%.1f), işlem atlandı", tp_lock_result.score)
                if decision.score >= score_threshold and decision.confidence_score < config.filters.min_confidence_score:
                    logger.info(
                        "Low confidence for %s (%.0f < %s), skipping",
                        symbol,
                        decision.confidence_score,
                        config.filters.min_confidence_score,
                    )
                atr_value = decision.signals.atr
                volume_mean_series = df["tick_volume"].rolling(window=20).mean()
                volume_mean = float(volume_mean_series.iloc[-1]) if not volume_mean_series.empty else 0.0
                tick_volume = float(df["tick_volume"].iloc[-1])
                risk_score = calculate_risk_score(
                    atr_value=atr_value,
                    atr_mean=atr_mean,
                    spread_pips=spread_pips or 0.0,
                    tick_volume=tick_volume,
                    volume_mean=volume_mean,
                    news_expected=False,
                    timestamp=current_time,
                )
                time_ok = is_good_time_for_trade(current_time.hour)
                tp_time_ok = is_current_time_optimal_for_tp(current_time.hour)
                tp_time_stats = get_hourly_tp_stats(current_time.hour)
                candle_ok = is_strong_candle_structure(df)
                primary_signal = _select_primary_signal(decision.signals)
                backtest_ok = True if primary_signal is None else is_signal_backtested(df, primary_signal)
                signal_history_ok = True
                active_signal_names = [
                    name
                    for name, active in {
                        "fvg": decision.signals.fvg,
                        "stochastic": decision.signals.stochastic,
                        "bollinger": decision.signals.bollinger,
                        "volume": decision.signals.volume,
                        "breakout": decision.signals.breakout,
                    }.items()
                    if active
                ]
                for signal_name in active_signal_names:
                    if not is_signal_historically_successful(df, signal_name):
                        signal_history_ok = False
                        break
                tp_reachable = True
                tp_distance = _calculate_tp_distance(atr_value, config.risk, symbol=symbol)
                sl_distance = atr_value * config.risk.atr_multiplier if config.risk.use_atr else config.risk.stop_loss_points * _pip_value_for_symbol(symbol)
                if decision.trade_direction in {"long", "short"}:
                    tp_target = price + tp_distance if decision.trade_direction == "long" else price - tp_distance
                    tp_reachable = is_tp_reachable(price, tp_target, atr_series, tick)
                trade_guard = evaluate_trade_guard(atr_value, sl_distance, tp_distance, spread_pips, symbol=symbol)
                if decision.trade_direction not in {"long", "short"}:
                    trade_guard = TradeGuardResult(True, "🛡️ SL Guard Active – Waiting")
                trend_ok = is_trade_in_trend_direction(df, decision.trade_direction)
                tp_duration_avg = estimate_tp_duration(df, tp_distance, atr_value)
                tp_speed_ok = is_tp_duration_fast(df, tp_distance, atr_value, config)
                tp_speed_safe = tp_duration_avg <= config.filters.max_tp_minutes * 1.5
                signal_flags = {
                    "fvg": decision.signals.fvg,
                    "stochastic": decision.signals.stochastic,
                    "bollinger": decision.signals.bollinger,
                    "volume": decision.signals.volume,
                    "breakout": decision.signals.breakout,
                }
                combo_score = get_combination_score(signal_flags, history_df)
                combo_bonus = calculate_combo_bonus(combo_score)
                score_breakdown = calculate_total_score(
                    signals=decision.signals,
                    tp_score=tp_score,
                    trend_strength=trend_strength,
                    time_quality_ok=time_ok,
                    candle_ok=candle_ok,
                    spread_pips=spread_pips,
                    volume_strength=decision.signals.volume_strength,
                )
                total_score = min(score_breakdown.total + combo_bonus, 100.0)
                rr_context = SimpleNamespace(risk=config.risk, trade_direction=decision.trade_direction)
                tp_price, sl_price = get_dynamic_tp_sl(price, trend_strength, atr_value, rr_context, symbol=symbol)
                tp_rr_distance = abs(tp_price - price)
                sl_rr_distance = abs(price - sl_price)
                rr_ratio = tp_rr_distance / sl_rr_distance if sl_rr_distance > 0 else None

                has_any_signal = decision.score > 0
                if has_any_signal and opportunity_started_at.get(symbol) is None:
                    opportunity_started_at[symbol] = datetime.now(timezone.utc)
                if not has_any_signal:
                    opportunity_started_at[symbol] = None

                open_trade = open_trades.get(symbol)
                if open_trade and tick:
                    # === TRACK PEAK PROFIT / MFE / MAE on every tick ===
                    _ot_open_price = open_trade.get("open_price", price)
                    _ot_tp = open_trade.get("tp", price)
                    _ot_is_long = open_trade.get("type") == "long"
                    _ot_tp_dist = abs(_ot_tp - _ot_open_price)
                    if _ot_tp_dist > 0:
                        _ot_profit_dist = (price - _ot_open_price) if _ot_is_long else (_ot_open_price - price)
                        _ot_current_progress = _ot_profit_dist / _ot_tp_dist
                        _ot_old_peak = open_trade.get("peak_progress", 0.0)
                        if _ot_current_progress > _ot_old_peak:
                            open_trade["peak_progress"] = round(_ot_current_progress, 4)
                            open_trade["peak_profit_pips"] = round(_ot_profit_dist / _pip_value_for_symbol(symbol), 1)
                        _ot_adverse = max(0.0, -_ot_current_progress)
                        _ot_old_adverse = open_trade.get("max_adverse_excursion", 0.0)
                        if _ot_adverse > _ot_old_adverse:
                            open_trade["max_adverse_excursion"] = round(_ot_adverse, 4)

                    # === AI BRAIN POSITION MANAGEMENT ===
                    if config.ai_brain.enabled and open_trade.get("ai_controlled"):
                        _ai_pos_duration = position_duration_minutes_by_symbol.get(symbol, 0.0)
                        ai_pos_decision = ai_evaluate_position(
                            open_trade=open_trade,
                            df=df,
                            symbol=symbol,
                            current_price=price,
                            spread_pips=spread_pips,
                            elapsed_minutes=_ai_pos_duration,
                        )
                        if ai_pos_decision.action == "close":
                            logger.info("AI Brain KAPAT karari (%s): %s", symbol, ai_pos_decision.reason)
                            # CRITICAL: Actually close the position in MT5
                            if not config.backtest_mode:
                                try:
                                    close_position(symbol, comment="ai-close")
                                except Exception as _close_exc:
                                    logger.error("Failed to close AI position for %s: %s", symbol, _close_exc)
                            # Record trade outcome via AI
                            _is_long = open_trade.get("type") == "long"
                            _profit = (price - open_trade.get("open_price", price)) if _is_long else (open_trade.get("open_price", price) - price)
                            _result = "tp" if _profit > 0 else "sl"
                            ai_record_trade_outcome(open_trade, _result, _profit, _ai_pos_duration)
                            _record_smart_learner_outcome(open_trade, _result)
                            # Notify autonomous controller
                            try:
                                autonomous_on_trade_completed(_result, _profit, open_trade.get("session", "unknown"))
                            except Exception:
                                pass
                            _clear_open_trade(open_trades, symbol)
                            notify_trade_close(symbol, "AI_CLOSE", _profit)
                        elif ai_pos_decision.action in ("move_sl", "trail") and ai_pos_decision.new_sl is not None:
                            logger.info(
                                "AI Brain SL guncelleme (%s): %s -> %.5f | %s",
                                symbol, ai_pos_decision.action,
                                ai_pos_decision.new_sl, ai_pos_decision.reason,
                            )
                            # Actually modify SL in MT5
                            if not config.backtest_mode:
                                _ticket = open_trade.get("ticket")
                                _tp = open_trade.get("tp", 0.0)
                                if _ticket:
                                    try:
                                        modify_position_sl(symbol, _ticket, ai_pos_decision.new_sl, _tp)
                                    except Exception as _mod_exc:
                                        logger.error("Failed to modify SL in MT5 for %s: %s", symbol, _mod_exc)
                            open_trade["sl"] = ai_pos_decision.new_sl
                            _save_open_trades(open_trades)
                        else:
                            logger.debug("AI Brain: Pozisyon tutuluyor (%s)", symbol)
                    else:
                        # Legacy trailing stop
                        new_sl = adjust_trailing_stop(open_trade, price)
                        if new_sl is not None:
                            logger.info("Trailing stop updated for %s: %.5f", symbol, new_sl)
                            # Actually modify SL in MT5
                            if not config.backtest_mode:
                                _ticket = open_trade.get("ticket")
                                _tp = open_trade.get("tp", 0.0)
                                if _ticket:
                                    try:
                                        modify_position_sl(symbol, _ticket, new_sl, _tp)
                                    except Exception as _mod_exc:
                                        logger.error("Failed to modify trailing SL in MT5 for %s: %s", symbol, _mod_exc)
                            _save_open_trades(open_trades)
                    # Smart trailing TP: TP'ye yaklasinca TP'yi genislet
                    if not config.backtest_mode:
                        _stt_ticket = open_trade.get("ticket")
                        _stt_entry = open_trade.get("open_price", 0.0)
                        _stt_tp = open_trade.get("tp", 0.0)
                        _stt_atr = open_trade.get("atr", 0.0)
                        if _stt_ticket and _stt_entry and _stt_tp and _stt_atr:
                            try:
                                smart_trailing_tp(
                                    _stt_ticket, price, _stt_entry, _stt_tp, _stt_atr,
                                )
                            except Exception as _stt_exc:
                                logger.debug("Smart trailing TP error: %s", _stt_exc)
                    scale_decision = evaluate_scale_opportunity(open_trade, price)
                    if scale_decision.should_scale:
                        open_positions = get_open_positions_total()
                        if open_positions < config.risk.max_positions:
                            base_lot = calculate_dynamic_lot(atr_value, spread_pips or 0.0, config.risk)
                            if base_lot is not None:
                                base_lot *= lot_multiplier
                                base_lot = adjust_lot_for_risk(base_lot, risk_score)
                                scale_request = build_order_request(
                                    symbol,
                                    price,
                                    config,
                                    atr_value,
                                    open_trade.get("type", decision.trade_direction),
                                    trend_strength,
                                    lot_size=base_lot,
                                )
                                logger.info("Scaling trade for %s: %s", symbol, scale_request)
                                send_order(scale_request)
                                log_scaled_trade(
                                    symbol,
                                    open_trade.get("type", decision.trade_direction),
                                    open_trade.get("open_price", price),
                                    price,
                                    scale_decision.progress,
                                )
                                mark_scaled(open_trade)
                                _save_open_trades(open_trades)

                # Build smart learner fingerprint
                atr_series_for_mean = calculate_atr(df)
                _mean_raw = atr_series_for_mean.rolling(window=50).mean().iloc[-1] if len(atr_series_for_mean) >= 50 else atr_series_for_mean.mean()
                atr_mean_val = float(_mean_raw) if not pd.isna(_mean_raw) else float(atr_series_for_mean.dropna().mean() if not atr_series_for_mean.dropna().empty else 0.0)
                fingerprint = build_fingerprint(
                    trend_strength=trend_strength,
                    atr_value=atr_value,
                    atr_mean=atr_mean_val if atr_mean_val > 0 else atr_value,
                    rsi_value=decision.signals.rsi_value,
                    trade_direction=decision.trade_direction,
                    active_signals=decision.active_signals,
                    timestamp=current_time,
                )
                smart_recommendation = get_recommendation(fingerprint)
                logger.info(
                    "Smart Learner [%s]: %s (confidence=%.0f, win_rate=%s)",
                    symbol,
                    smart_recommendation.reason,
                    smart_recommendation.confidence,
                    f"{smart_recommendation.pattern_win_rate*100:.0f}%" if smart_recommendation.pattern_win_rate is not None else "N/A",
                )

                # === AI BRAIN EVALUATION ===
                ai_decision: AITradeDecision | None = None
                if config.ai_brain.enabled:
                    ai_decision = ai_evaluate_trade(
                        df=df,
                        symbol=symbol,
                        current_price=price,
                        spread_pips=spread_pips,
                        signals=decision.signals,
                        strategy_score=decision.score,
                        strategy_direction=decision.trade_direction,
                        confidence_score=decision.confidence_score,
                        active_signals=list(decision.active_signals),
                        timestamp=current_time,
                        config=config,
                    )
                    logger.info(
                        "AI Brain [%s]: %s | Guven: %.0f | Skor: %.0f | Yon: %s | Risk: %s",
                        symbol,
                        "ISLEM ONAYLI" if ai_decision.should_trade else "ISLEM REDDEDILDI",
                        ai_decision.confidence,
                        ai_decision.ai_score,
                        ai_decision.direction,
                        ai_decision.risk_level,
                    )
                    # Log rejection reasons at INFO level so users can diagnose
                    # why trades are being blocked
                    _reason_level = logging.INFO if not ai_decision.should_trade else logging.DEBUG
                    for reason in ai_decision.reasons:
                        logger.log(_reason_level, "  AI: %s", reason)

                    # Update market state for Telegram AI chat bot
                    try:
                        _chat_state = {
                            "current_price": price,
                            "trade_direction": decision.trade_direction,
                            "ai_direction": ai_decision.direction if ai_decision else decision.trade_direction,
                            "ai_confidence": ai_decision.confidence if ai_decision else decision.confidence_score,
                            "confidence_score": decision.confidence_score,
                            "total_score": decision.score,
                            "active_signals": list(decision.active_signals),
                            "rsi_value": decision.signals.rsi_value,
                            "price_momentum": decision.signals.price_momentum,
                            "volume_strength": decision.signals.volume_strength,
                            "stochastic_k": 0.0,
                            "fvg_active": decision.signals.fvg,
                            "breakout_active": decision.signals.breakout,
                            "spread_pips": spread_pips,
                            "trend_strength": trend_strength,
                            "has_open_position": bool(open_trades.get(symbol)),
                        }
                        if ai_decision:
                            _ma = ai_decision.market_analysis
                            _chat_state.update({
                                "market_phase": _ma.phase.phase,
                                "volatility_regime": _ma.volatility.volatility_regime,
                                "volatility_trend": _ma.volatility.volatility_trend,
                                "current_atr": _ma.volatility.current_atr,
                                "atr_mean": _ma.volatility.atr_mean,
                                "squeeze_detected": _ma.volatility.squeeze_detected,
                                "micro_trend": _ma.trend.micro_trend,
                                "short_trend": _ma.trend.short_trend,
                                "medium_trend": _ma.trend.medium_trend,
                                "momentum_score": _ma.momentum.momentum_score,
                                "buy_score": _ma.buy_score,
                                "sell_score": _ma.sell_score,
                                "trade_quality": _ma.trade_quality,
                                "nearest_support": _ma.support_resistance.nearest_support,
                                "nearest_resistance": _ma.support_resistance.nearest_resistance,
                                "support_strength": _ma.support_resistance.support_strength,
                                "resistance_strength": _ma.support_resistance.resistance_strength,
                                "price_position": _ma.support_resistance.price_position,
                                "risk_level": ai_decision.risk_level,
                                "lot_multiplier": ai_decision.lot_multiplier,
                            })
                        # Add AI performance data
                        _ai_info = ai_get_dashboard_info()
                        _chat_state.update({
                            "total_trades": _ai_info.get("total_trades", 0),
                            "total_tp": _ai_info.get("total_tp", 0),
                            "total_sl": _ai_info.get("total_sl", 0),
                            "total_profit_pips": _ai_info.get("total_profit_pips", 0),
                            "recent_win_rate": _ai_info.get("recent_win_rate", 0),
                            "best_streak": _ai_info.get("best_streak", 0),
                            "current_streak": _ai_info.get("current_streak", 0),
                            "streak_type": _ai_info.get("streak_type", "none"),
                            "today_profit_pips": _ai_info.get("today_profit_pips", 0),
                            "drawdown_level": _ai_info.get("drawdown_level", 0),
                            "autonomous_mode": _ai_info.get("autonomous_mode", "normal"),
                        })
                        # Open position info
                        _open = open_trades.get(symbol)
                        if _open:
                            _chat_state.update({
                                "position_type": _open.get("type", ""),
                                "position_entry_price": _open.get("open_price", 0),
                                "position_tp": _open.get("tp", 0),
                                "position_sl": _open.get("sl", 0),
                                "position_profit_pips": _open.get("profit_pips", 0),
                                "position_elapsed_minutes": position_duration_minutes_by_symbol.get(symbol, 0),
                            })
                        update_market_state(_chat_state)
                    except Exception:
                        pass  # Never let chat state update break the main loop

                candidates.append(
                    {
                        "symbol": symbol,
                        "df": df,
                        "decision": decision,
                        "adaptive_signal_score": adaptive_signal_score,
                        "top_signal": top_signal_display,
                        "micro_opportunity": micro_opportunity,
                        "price": price,
                        "spread": spread,
                        "spread_pips": spread_pips,
                        "atr_value": atr_value,
                        "tp_distance": tp_distance,
                        "risk_score": risk_score,
                        "timeframe": active_timeframes[symbol],
                        "tp_score": tp_score,
                        "tp_passed": tp_passed,
                        "tp_confidence_score": tp_confidence_score,
                        "tp_confidence_passed": tp_confidence_passed,
                        "tp_lock_score": tp_lock_result.score,
                        "tp_lock_passed": tp_lock_passed,
                        "trend_strength": trend_strength,
                        "tp_price": tp_price,
                        "sl_price": sl_price,
                        "rr_ratio": rr_ratio,
                        "time_ok": time_ok,
                        "tp_time_ok": tp_time_ok,
                        "tp_time_success_rate": tp_time_stats.success_rate * 100 if tp_time_stats else None,
                        "tp_time_hour": tp_time_stats.hour if tp_time_stats else None,
                        "candle_ok": candle_ok,
                        "backtest_ok": backtest_ok,
                        "signal_history_ok": signal_history_ok,
                        "tp_reachable": tp_reachable,
                        "combo_score": combo_score,
                        "combo_bonus": combo_bonus,
                        "tp_duration_avg": tp_duration_avg,
                        "tp_speed_ok": tp_speed_ok,
                        "tp_speed_safe": tp_speed_safe,
                        "trend_ok": trend_ok,
                        "trade_guard": trade_guard,
                        "total_score": total_score,
                        "fingerprint": fingerprint,
                        "smart_recommendation": smart_recommendation,
                        "ai_decision": ai_decision,
                    }
                )

            candidate = None
            adaptive_conf_threshold = get_adaptive_confidence_threshold()
            adaptive_score_threshold = get_adaptive_score_threshold()

            # === AI BRAIN CANDIDATE SELECTION ===
            ai_brain_active = config.ai_brain.enabled and config.ai_brain.override_strategy

            if ai_brain_active:
                # AI Brain controls candidate selection
                # Sort by AI score instead of traditional total_score
                ai_sorted = sorted(
                    candidates,
                    key=lambda e: e.get("ai_decision").ai_score if e.get("ai_decision") else e["total_score"],
                    reverse=True,
                )
                for item in ai_sorted:
                    ai_dec = item.get("ai_decision")
                    if ai_dec is None:
                        continue

                    if not ai_dec.should_trade:
                        logger.debug(
                            "AI Brain REDDETTI (%s): %s",
                            item["symbol"], ai_dec.reason_text,
                        )
                        _log_skipped_trade(
                            {
                                "time": datetime.now(timezone.utc).isoformat(),
                                "symbol": item["symbol"],
                                "signals": _summarize_signals(item["decision"].signals),
                                "reason": f"AI Brain: {ai_dec.reason_text[:100]}",
                                "tp_score": f"{item['tp_score']:.1f}",
                                "total_score": f"{ai_dec.ai_score:.1f}",
                            }
                        )
                        continue

                    # AI approved - but still check trade_guard (broker-level safety)
                    trade_guard = item.get("trade_guard")
                    if trade_guard and not trade_guard.passed:
                        logger.info(
                            "Trade Guard ENGELLEDI (%s): %s",
                            item["symbol"], trade_guard.reason,
                        )
                        _log_skipped_trade(
                            {
                                "time": datetime.now(timezone.utc).isoformat(),
                                "symbol": item["symbol"],
                                "signals": _summarize_signals(item["decision"].signals),
                                "reason": f"Trade Guard: {trade_guard.reason}",
                                "tp_score": f"{item['tp_score']:.1f}",
                                "total_score": f"{ai_dec.ai_score:.1f}",
                            }
                        )
                        continue

                    logger.info(
                        "AI Brain ONAYLI (%s): %s yon, guven=%.0f, risk=%s, skor=%.0f",
                        item["symbol"],
                        ai_dec.direction.upper(),
                        ai_dec.confidence,
                        ai_dec.risk_level,
                        ai_dec.ai_score,
                    )
                    # Override the decision direction with AI's direction
                    candidate = item
                    break
            else:
                # Legacy candidate selection (original logic)
                for item in sorted(candidates, key=lambda entry: entry["total_score"], reverse=True):
                    if item["decision"].trade_direction == "none":
                        continue

                    # Smart learner can block trades with known-bad patterns
                    smart_rec = item.get("smart_recommendation")
                    if smart_rec and not smart_rec.should_trade:
                        logger.info(
                            "Smart Learner ENGELLEDI (%s): %s",
                            item["symbol"], smart_rec.reason,
                        )
                        _log_skipped_trade(
                            {
                                "time": datetime.now(timezone.utc).isoformat(),
                                "symbol": item["symbol"],
                                "signals": _summarize_signals(item["decision"].signals),
                                "reason": f"Smart Learner: {smart_rec.reason}",
                                "tp_score": f"{item['tp_score']:.1f}",
                                "total_score": f"{item['total_score']:.1f}",
                            }
                        )
                        continue

                    is_micro = item["micro_opportunity"]
                    learner_approved = smart_rec and smart_rec.confidence >= 60
                    should_trade = item["decision"].should_trade or (
                        is_micro and learner_approved
                        and item["decision"].confidence_score >= adaptive_conf_threshold
                    )
                    if not should_trade:
                        continue

                    trade_guard = item.get("trade_guard")
                    if trade_guard and not trade_guard.passed:
                        _log_skipped_trade(
                            {
                                "time": datetime.now(timezone.utc).isoformat(),
                                "symbol": item["symbol"],
                                "signals": _summarize_signals(item["decision"].signals),
                                "reason": trade_guard.reason,
                                "tp_score": f"{item['tp_score']:.1f}",
                                "total_score": f"{item['total_score']:.1f}",
                            }
                        )
                        continue

                    if not item.get("trend_ok", True):
                        logger.info("Trend uyumu zayif (%s), islem engellendi", item["symbol"])
                        _log_skipped_trade(
                            {
                                "time": datetime.now(timezone.utc).isoformat(),
                                "symbol": item["symbol"],
                                "signals": _summarize_signals(item["decision"].signals),
                                "reason": "Trend filtresi: yon uyumsuz",
                                "tp_score": f"{item['tp_score']:.1f}",
                                "total_score": f"{item['total_score']:.1f}",
                            }
                        )
                        continue

                    if not item.get("tp_speed_ok", True):
                        logger.info("TP suresi uzun (%s), devam ediliyor", item["symbol"])
                    if not item.get("tp_time_ok", True):
                        logger.info("Saat TP basarisi dusuk (%s), devam ediliyor", item["symbol"])
                    candidate = item
                    break

            if candidate and not config.backtest_mode:
                sl_streak = _consecutive_sl_count(TRADES_PATH)
                cpu_overloaded = _is_cpu_overloaded(config.execution.max_cpu_load_ratio)
                symbol = candidate["symbol"]
                decision = candidate["decision"]
                price = candidate["price"]
                atr_value = candidate["atr_value"]
                spread = candidate["spread"]
                spread_pips = candidate["spread_pips"]
                risk_score = candidate["risk_score"]
                micro_opportunity = candidate["micro_opportunity"]
                open_trade = open_trades.get(symbol)

                last_attempt = last_trade_attempt.get(symbol)
                cooldown_elapsed = is_cooldown_passed(last_attempt, datetime.now(timezone.utc))
                config_cooldown_elapsed = True
                if last_attempt:
                    elapsed = (datetime.now(timezone.utc) - last_attempt).total_seconds() / 60
                    config_cooldown_elapsed = elapsed >= config.risk.cooldown_minutes
                if not cooldown_elapsed or not config_cooldown_elapsed:
                    logger.info("Cooldown active for %s, skipping trade", symbol)
                    _log_skipped_trade(
                        {
                            "time": datetime.now(timezone.utc).isoformat(),
                            "symbol": symbol,
                            "signals": _summarize_signals(decision.signals),
                            "reason": "Cooldown aktif",
                            "tp_score": f"{candidate['tp_score']:.1f}",
                            "total_score": f"{candidate['total_score']:.1f}",
                        }
                    )
                elif not config.execution.enable_auto_trade:
                    logger.info("Auto trade disabled; skipping trade for %s", symbol)
                    _log_skipped_trade(
                        {
                            "time": datetime.now(timezone.utc).isoformat(),
                            "symbol": symbol,
                            "signals": _summarize_signals(decision.signals),
                            "reason": "Oto işlem kapalı",
                            "tp_score": f"{candidate['tp_score']:.1f}",
                            "total_score": f"{candidate['total_score']:.1f}",
                        }
                    )
                elif cpu_overloaded:
                    logger.warning("CPU load too high; skipping trade for %s", symbol)
                    _log_skipped_trade(
                        {
                            "time": datetime.now(timezone.utc).isoformat(),
                            "symbol": symbol,
                            "signals": _summarize_signals(decision.signals),
                            "reason": "CPU yükü yüksek",
                            "tp_score": f"{candidate['tp_score']:.1f}",
                            "total_score": f"{candidate['total_score']:.1f}",
                        }
                    )
                elif sl_streak >= config.execution.max_consecutive_sl and not _sl_streak_cooldown_passed(TRADES_PATH, cooldown_minutes=30.0):
                    logger.warning(
                        "SL streak limit reached (%s); pausing trades for %s (cooldown active)",
                        sl_streak,
                        symbol,
                    )
                    _log_skipped_trade(
                        {
                            "time": datetime.now(timezone.utc).isoformat(),
                            "symbol": symbol,
                            "signals": _summarize_signals(decision.signals),
                            "reason": "SL serisi koruması (bekleme süresi)",
                            "tp_score": f"{candidate['tp_score']:.1f}",
                            "total_score": f"{candidate['total_score']:.1f}",
                        }
                    )
                else:
                    open_positions = get_open_positions_total()
                    if open_positions < config.risk.max_positions and open_trade is None:
                        lot_size = calculate_dynamic_lot(atr_value, spread_pips or 0.0, config.risk)
                        if lot_size is None:
                            logger.info("Spread too high for %s, skipping trade", symbol)
                        elif risk_score.mode == "block":
                            logger.info("Risk score too high for %s (%.1f), skipping trade", symbol, risk_score.score)
                        elif spread_pips is not None and not is_spread_allowed(spread_pips, max_pips=config.risk.spread_max, symbol=symbol):
                            logger.info("Spread too high for %s (%.2f pips, max=%.1f), skipping trade", symbol, spread_pips, config.risk.spread_max)
                        elif not ai_brain_active and decision.confidence_score < config.filters.min_confidence_score:
                            logger.info(
                                "Low confidence for %s (%.0f < %s), skipping trade",
                                symbol,
                                decision.confidence_score,
                                config.filters.min_confidence_score,
                            )
                        else:
                            # === AI BRAIN CONTROLS TRADE PARAMETERS ===
                            ai_dec = candidate.get("ai_decision")
                            trade_direction = decision.trade_direction
                            ai_lot_mult = 1.0
                            ai_tp_mult = 1.0
                            ai_sl_mult = 1.0

                            # === NANOSCALPER MODE ===
                            _ns_active = is_nanoscalper_active()
                            _ns_params = None
                            if _ns_active:
                                _ns_params = get_nanoscalper_params(config.nanoscalper)
                                if not check_nanoscalper_cooldown(config.nanoscalper):
                                    logger.info("Nanoscalper cooldown active, skipping")
                                    _ns_active = False
                                elif not check_nanoscalper_rate_limit(config.nanoscalper):
                                    logger.info("Nanoscalper rate limit reached, skipping")
                                    _ns_active = False

                            if _ns_active and _ns_params:
                                # Nanoscalper overrides lot and TP/SL
                                lot_size = _ns_params.lot_size
                                trade_direction = ai_dec.direction if (ai_brain_active and ai_dec and ai_dec.should_trade) else decision.trade_direction
                                logger.info(
                                    "Nanoscalper AKTIF: mode=%s, lot=%.2f, tp_mult=%.2f, sl_mult=%.2f",
                                    _ns_params.mode, _ns_params.lot_size,
                                    _ns_params.tp_atr_mult, _ns_params.sl_atr_mult,
                                )
                            elif ai_brain_active and ai_dec and config.ai_brain.override_risk:
                                # AI controls direction
                                trade_direction = ai_dec.direction
                                # AI controls lot size
                                ai_lot_mult = max(
                                    config.ai_brain.min_lot_multiplier,
                                    min(ai_dec.lot_multiplier, config.ai_brain.max_lot_multiplier)
                                )
                                lot_size *= ai_lot_mult
                                # AI controls TP/SL multipliers
                                ai_tp_mult = ai_dec.tp_multiplier
                                ai_sl_mult = ai_dec.sl_multiplier
                                logger.info(
                                    "AI Risk: lot=%.3f (x%.2f), TP mult=%.2f, SL mult=%.2f, RR=%.1f, risk=%s",
                                    lot_size, ai_lot_mult, ai_tp_mult, ai_sl_mult,
                                    ai_dec.rr_ratio, ai_dec.risk_level,
                                )
                            else:
                                lot_size *= lot_multiplier

                            if not (_ns_active and _ns_params):
                                lot_size = adjust_lot_for_risk(lot_size, risk_score)
                            # Broker minimum volume kontrolu: lot broker min altindaysa
                            # risk hesaplamasi bozulmasin diye min lot'a yukselt
                            _vol_min, _vol_max, _vol_step = get_symbol_volume_limits(symbol)
                            if lot_size < _vol_min:
                                logger.info(
                                    "Lot size %.4f broker min %.4f altinda, min lot kullaniliyor",
                                    lot_size, _vol_min,
                                )
                                lot_size = _vol_min
                            request = build_order_request(
                                symbol,
                                price,
                                config,
                                atr_value * ai_tp_mult,  # AI adjusts TP distance via ATR multiplier
                                trade_direction,
                                trend_strength,
                                lot_size=lot_size,
                            )
                            # SL toggle kontrolu
                            _enable_sl = getattr(config.risk, "enable_stop_loss", True)
                            # Nanoscalper overrides TP/SL after order build
                            if _ns_active and _ns_params:
                                _ns_tp, _ns_sl = calculate_nanoscalper_tp_sl(
                                    price, trade_direction, atr_value,
                                    _ns_params, symbol=symbol,
                                )
                                request["tp"] = _ns_tp
                                if _enable_sl:
                                    request["sl"] = _ns_sl
                                else:
                                    # Genis guvenlik agi SL: broker SL zorunlu tutuyor
                                    _ns_sl_dist = abs(price - _ns_sl)
                                    _safety_dist = _ns_sl_dist * 3.0
                                    request["sl"] = price - _safety_dist if trade_direction == "long" else price + _safety_dist
                                record_nanoscalper_trade()
                                logger.info(
                                    "Nanoscalper TP/SL: TP=%.2f, SL=%.2f, Lot=%.2f (SL enabled=%s)",
                                    _ns_tp, request["sl"], lot_size, _enable_sl,
                                )
                            # Apply AI SL multiplier: TP was built using
                            # atr*ai_tp_mult so SL is also scaled by ai_tp_mult.
                            # Recalculate SL independently from original ATR and
                            # ai_sl_mult so the two distances are truly independent.
                            elif ai_sl_mult != ai_tp_mult and ai_tp_mult > 0:
                                # Build SL from scratch using original ATR * ai_sl_mult
                                _sl_atr = atr_value * ai_sl_mult
                                _sl_rr_context = SimpleNamespace(
                                    risk=config.risk,
                                    trade_direction=trade_direction,
                                )
                                _, _independent_sl = get_dynamic_tp_sl(
                                    price, trend_strength, _sl_atr, _sl_rr_context, symbol=symbol,
                                )
                                # Use the independently-calculated SL distance but
                                # ensure it is at least 1.5x original ATR to survive
                                # GOLD's intrabar noise / wicks (raised from 1.0x).
                                _indep_sl_dist = abs(price - _independent_sl)
                                _min_sl_dist = atr_value * 1.5
                                if _indep_sl_dist < _min_sl_dist:
                                    _indep_sl_dist = _min_sl_dist
                                # Respect enable_stop_loss=false: widen SL 3x for safety net
                                if not _enable_sl:
                                    _indep_sl_dist = _indep_sl_dist * 3.0
                                if trade_direction == "long":
                                    request["sl"] = price - _indep_sl_dist
                                else:
                                    request["sl"] = price + _indep_sl_dist
                            if not _enable_sl:
                                logger.info("SL guvenlik agi modu: enable_stop_loss=false, genis SL kullaniliyor (trailing stop korur)")
                            logger.info("Trade signal (%s): %s", symbol, decision.reason)
                            if ai_brain_active and ai_dec:
                                logger.info("AI Brain karar: %s", ai_dec.reason_text)
                            logger.info("Order request: %s", request)
                            order_result = send_order(request)
                            if order_result is None or order_result.retcode != mt5.TRADE_RETCODE_DONE:
                                logger.warning("Order failed for %s, not recording trade state (cooldown tetiklenmedi)", symbol)
                            else:
                                # Cooldown sadece basarili order sonrasi tetiklenir
                                last_trade_attempt[symbol] = datetime.now(timezone.utc)
                                signal_list = [
                                    name
                                    for name, active in {
                                        "FVG": decision.signals.fvg,
                                        "Stochastic": decision.signals.stochastic,
                                        "Bollinger": decision.signals.bollinger,
                                        "Volume": decision.signals.volume,
                                        "Breakout": decision.signals.breakout,
                                    }.items()
                                    if active
                                ]
                                message = build_trade_message(
                                    symbol,
                                    decision.trade_direction.upper(),
                                    signal_list,
                                    decision.score,
                                    request["tp"],
                                    request["sl"],
                                    risk_score.score,
                                )
                                notify_trade_open(
                                    symbol,
                                    trade_direction,
                                    price,
                                    request["tp"],
                                    request["sl"],
                                    float(candidate.get("tp_confidence_score", 0.0)),
                                    signals=signal_list,
                                    rr_ratio=candidate.get("rr_ratio"),
                                    ai_confidence=ai_dec.confidence if ai_dec else None,
                                )
                                send_email(config.email, f"Trade {symbol} {decision.trade_direction.upper()}", message)
                                opportunity_started_at[symbol] = None
                                record_trade_result(
                                    signals=decision.signals,
                                    score=decision.score,
                                    result="open",
                                    duration_min=0.0,
                                    open_time=datetime.now(timezone.utc),
                                )
                                log_tp_history(
                                    timestamp=datetime.now(timezone.utc),
                                    signals=signal_list,
                                    atr=atr_value,
                                    tp_minutes=None,
                                    tp_score=float(candidate.get("tp_confidence_score", 0.0)),
                                    confidence_score=decision.confidence_score,
                                    result="open",
                                )
                                open_trade_payload = {
                                    "ticket": order_result.order if order_result else int(datetime.now(timezone.utc).timestamp()),
                                    "open_time": datetime.now(timezone.utc).isoformat(),
                                    "symbol": symbol,
                                    "type": trade_direction,
                                    "signals": {
                                        "fvg": decision.signals.fvg,
                                        "stochastic": decision.signals.stochastic,
                                        "bollinger": decision.signals.bollinger,
                                        "volume": decision.signals.volume,
                                        "breakout": decision.signals.breakout,
                                    },
                                    "score": decision.score,
                                    "confidence_score": decision.confidence_score,
                                    "tp_confidence_score": float(candidate.get("tp_confidence_score", 0.0)),
                                    "tp_score": float(candidate.get("tp_score", 0.0)),
                                    "open_price": price,
                                    "tp": request["tp"],
                                    "sl": request["sl"],
                                    "atr": atr_value,
                                    "tp_distance": float(candidate.get("tp_distance", 0.0)),
                                    "scaled": False,
                                    "fingerprint_key": candidate.get("fingerprint").key if candidate.get("fingerprint") else None,
                                    "fingerprint_broad_key": candidate.get("fingerprint").broad_key if candidate.get("fingerprint") else None,
                                    "fingerprint_trend_dir_key": candidate.get("fingerprint").trend_direction_key if candidate.get("fingerprint") else None,
                                    # AI Brain data
                                    "ai_controlled": ai_brain_active,
                                    "ai_confidence": ai_dec.confidence if ai_dec else 0.0,
                                    "ai_score": ai_dec.ai_score if ai_dec else 0.0,
                                    "ai_risk_level": ai_dec.risk_level if ai_dec else "normal",
                                    "ai_lot_multiplier": ai_lot_mult,
                                    "ai_tp_multiplier": ai_tp_mult,
                                    "ai_sl_multiplier": ai_sl_mult,
                                    "ai_max_duration": ai_dec.max_duration_minutes if ai_dec else 30,
                                    "ai_use_trailing": ai_dec.use_trailing_stop if ai_dec else False,
                                    "ai_trailing_activation": ai_dec.trailing_activation if ai_dec else 0.5,
                                    "trend_strength": candidate.get("trend_strength", 50.0),
                                    "regime": ai_dec.market_regime if ai_dec else "neutral",
                                    "session": ai_dec.session if ai_dec else "unknown",
                                    "spread_pips": spread_pips or 0.0,
                                    "active_signal_names": list(decision.active_signals),
                                    "volume_strength": decision.signals.volume_strength,
                                    "rsi_value": decision.signals.rsi_value,
                                    "total_score": candidate.get("total_score", 0.0),
                                    # MFE/MAE tracking for exit intelligence
                                    "peak_progress": 0.0,
                                    "peak_profit_pips": 0.0,
                                    "max_adverse_excursion": 0.0,
                                }
                                open_trades[symbol] = open_trade_payload
                                _save_open_trades(open_trades)
                    elif open_trade is not None:
                        logger.info("Trade already in progress for %s, skipping new entry", symbol)
                    else:
                        logger.info("Max positions reached (%s), skipping trade", config.risk.max_positions)

            for symbol, started_at in opportunity_started_at.items():
                if started_at:
                    elapsed_minutes = (datetime.now(timezone.utc) - started_at).total_seconds() / 60
                    if elapsed_minutes >= config.risk.time_limit_minutes:
                        logger.info("Trade expired after %.1f minutes for %s", elapsed_minutes, symbol)
                        opportunity_started_at[symbol] = None

            missed_stats: dict[str, float | int | dict] | None = None
            new_thresholds: dict[str, float] | None = None
            if candidates:
                display = max(candidates, key=lambda entry: entry["decision"].score)
                trade_status = "Trade in progress" if open_trades.get(display["symbol"]) else "Waiting"
                if config.backtest_mode:
                    trade_status = "Backtest mode"
                if now.minute == 0 and (last_missed_trade_hour is None or last_missed_trade_hour.hour != now.hour):
                    missed_stats = analyze_missed_trades(
                        min_tp_score=config.filters.min_tp_score,
                        min_signal_score=config.filters.min_signal_score,
                    )
                    new_thresholds = suggest_threshold_adjustments(
                        missed_stats,
                        {
                            "min_tp_score": config.filters.min_tp_score,
                            "min_signal_score": config.filters.min_signal_score,
                        },
                    )
                    update_config_thresholds(config_path, new_thresholds)
                    last_missed_trade_hour = now
                position_metrics = _calculate_position_metrics(
                    open_trades.get(display["symbol"]),
                    display["price"],
                )
                volume_trend = _calculate_volume_trend(display["df"])
                candles_remaining = _calculate_candles_remaining(
                    position_duration_minutes_by_symbol.get(display["symbol"]),
                    TIMEFRAME_MINUTES.get(display["timeframe"], 1),
                    config.risk.time_limit_minutes,
                )
                render_dashboard(
                    DashboardState(
                        symbol=display["symbol"],
                        timeframe=display["timeframe"],
                        price=display["price"],
                        tp_price=display.get("tp_price"),
                        sl_price=display.get("sl_price"),
                        rr_ratio=display.get("rr_ratio"),
                        decision=display["decision"],
                        atr_value=display["atr_value"],
                        min_confidence_score=config.filters.min_confidence_score,
                        min_signal_score=config.filters.min_signal_score,
                        min_tp_score=config.filters.min_tp_score,
                        adaptive_signal_score=display.get("adaptive_signal_score"),
                        top_signal=display.get("top_signal"),
                        tp_probability=display.get("tp_score"),
                        tp_passed=display.get("tp_passed", False),
                        tp_confidence_score=display.get("tp_confidence_score"),
                        tp_confidence_passed=display.get("tp_confidence_passed", False),
                        tp_lock_score=display.get("tp_lock_score"),
                        tp_lock_active=display.get("tp_lock_passed"),
                        dynamic_score=display.get("total_score"),
                        trade_status=trade_status,
                        micro_opportunity=display["micro_opportunity"],
                        position_duration_minutes=position_duration_minutes_by_symbol.get(display["symbol"]),
                        tp_remaining_pct=position_metrics.tp_remaining_pct,
                        sl_remaining_pct=position_metrics.sl_remaining_pct,
                        tp_sl_progress=position_metrics.progress,
                        volume_trend=volume_trend,
                        candles_remaining=candles_remaining,
                        risk_score=display["risk_score"].score if display.get("risk_score") else None,
                        spread_pips=display.get("spread_pips"),
                        tp_time_hour=display.get("tp_time_hour"),
                        tp_time_success_rate=display.get("tp_time_success_rate"),
                        tp_time_optimal=display.get("tp_time_ok"),
                        tp_estimated_minutes=display.get("tp_duration_avg"),
                        max_tp_minutes=config.filters.max_tp_minutes,
                        trade_guard_reason=display.get("trade_guard").reason if display.get("trade_guard") else None,
                        trade_guard_passed=display.get("trade_guard").passed if display.get("trade_guard") else None,
                        last_update=datetime.now(timezone.utc),
                        missed_trades_today=missed_stats.get("missed_today", 0) if missed_stats else 0,
                        actually_tp_today=missed_stats.get("actually_tp_today", 0) if missed_stats else 0,
                        suggested_min_tp_score=new_thresholds.get("min_tp_score") if new_thresholds else None,
                    )
                )
                current_date = datetime.now(timezone.utc).date()
                if last_report_date and current_date != last_report_date:
                    finalize_daily_heatmap(last_report_date)
                    for symbol in config.symbols:
                        rates = get_rates(symbol, TIMEFRAMES[active_timeframes[symbol]])
                        df = normalize_rates(rates)
                        if df.empty:
                            continue
                        timeframe_minutes = TIMEFRAME_MINUTES.get(active_timeframes[symbol], 1)
                        _review_skipped_trades(df, timeframe_minutes, last_report_date, symbol)
                    report_text = DAILY_REPORT_PATH.read_text(encoding="utf-8") if DAILY_REPORT_PATH.exists() else ""
                    report_message = build_daily_report_message(
                        report_text or "Veri bulunamadı.",
                        display["risk_score"].score if display.get("risk_score") else None,
                    )
                    send_telegram(config.telegram, report_message)
                    send_email(config.email, "Gün Sonu Raporu", report_message)
                last_report_date = current_date
            time.sleep(data_check_seconds)
    finally:
        try:
            stop_telegram_listener()
        except Exception:
            pass
        live.stop()
        shutdown()


class PositionMetrics:
    def __init__(
        self,
        tp_remaining_pct: float | None,
        sl_remaining_pct: float | None,
        progress: float | None,
    ) -> None:
        self.tp_remaining_pct = tp_remaining_pct
        self.sl_remaining_pct = sl_remaining_pct
        self.progress = progress


def _calculate_position_metrics(open_trade: dict | None, current_price: float) -> PositionMetrics:
    if not open_trade:
        return PositionMetrics(None, None, None)

    trade_type = open_trade.get("type")
    open_price = open_trade.get("open_price")
    tp = open_trade.get("tp")
    sl = open_trade.get("sl")
    if trade_type not in {"long", "short"}:
        return PositionMetrics(None, None, None)
    if not all(isinstance(value, (int, float)) for value in (open_price, tp, sl, current_price)):
        return PositionMetrics(None, None, None)

    is_long = trade_type == "long"
    tp_distance = tp - open_price if is_long else open_price - tp
    sl_distance = open_price - sl if is_long else sl - open_price
    if tp_distance <= 0 or sl_distance <= 0:
        return PositionMetrics(None, None, None)

    tp_remaining = tp - current_price if is_long else current_price - tp
    sl_remaining = current_price - sl if is_long else sl - current_price

    tp_remaining_pct = max(0.0, min(tp_remaining / tp_distance, 1.0)) * 100
    sl_remaining_pct = max(0.0, min(sl_remaining / sl_distance, 1.0)) * 100
    progress = 1.0 - max(0.0, min(tp_remaining / tp_distance, 1.0))

    return PositionMetrics(tp_remaining_pct, sl_remaining_pct, progress)


def _calculate_volume_trend(df: pd.DataFrame) -> str | None:
    if df.empty or "tick_volume" not in df.columns:
        return None
    recent = df["tick_volume"].tail(5)
    baseline = df["tick_volume"].rolling(window=20).mean().iloc[-1]
    if pd.isna(baseline) or baseline == 0:
        return None
    recent_mean = float(recent.mean())
    if recent_mean >= baseline * 1.2:
        return "📈 Rising"
    if recent_mean <= baseline * 0.8:
        return "📉 Falling"
    return "➖ Stable"


def _calculate_candles_remaining(
    position_duration_minutes: float | None,
    timeframe_minutes: int,
    time_limit_minutes: int,
) -> int | None:
    if position_duration_minutes is None:
        return None
    remaining_minutes = max(0.0, time_limit_minutes - position_duration_minutes)
    if timeframe_minutes <= 0:
        return None
    return int(round(remaining_minutes / timeframe_minutes))


def _calculate_volatility_level(df: pd.DataFrame) -> float:
    atr_series = calculate_atr(df)
    recent = atr_series.tail(20).dropna()
    if recent.empty:
        return 1.0
    mean_atr = float(recent.mean())
    if mean_atr <= 0:
        return 1.0
    return float(recent.std() / mean_atr + 1.0)


def _select_primary_signal(signals) -> str | None:
    priority = [
        ("fvg", signals.fvg),
        ("breakout", signals.breakout),
        ("stochastic", signals.stochastic),
        ("bollinger", signals.bollinger),
        ("volume", signals.volume),
    ]
    for name, active in priority:
        if active:
            return name
    return None


def _summarize_signals(signals) -> str:
    signal_names = [
        name
        for name, active in {
            "FVG": signals.fvg,
            "Stochastic": signals.stochastic,
            "Bollinger": signals.bollinger,
            "Volume": signals.volume,
            "Breakout": signals.breakout,
        }.items()
        if active
    ]
    return ", ".join(signal_names) if signal_names else "-"


if __name__ == "__main__":
    run("config.yaml")
