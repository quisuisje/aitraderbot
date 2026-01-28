import csv
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import MetaTrader5 as mt5
import pandas as pd

from .config import load_config
from .dashboard import DashboardState, render_dashboard
from .indicators import calculate_atr, normalize_rates
from .learning import record_trade_result, update_signal_weights
from .logging_setup import configure_logging
from .micro_filter import micro_opportunity_detected
from .mt5_client import (
    ensure_symbol,
    get_open_positions_count,
    get_rates,
    get_tick,
    initialize,
    send_order,
    shutdown,
)
from .strategy import build_order_request, evaluate_strategy
from .telegram_bot import send_trade_notification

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
TIMEFRAME_MINUTES = {
    "M1": 1,
    "M5": 5,
    "M15": 15,
    "H1": 60,
    "H4": 240,
}


def _load_open_trade() -> dict | None:
    if not OPEN_TRADES_PATH.exists():
        return None
    try:
        with OPEN_TRADES_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to read open trades file: %s", exc)
        return None
    return data if isinstance(data, dict) else None


def _save_open_trade(trade: dict) -> None:
    with OPEN_TRADES_PATH.open("w", encoding="utf-8") as handle:
        json.dump(trade, handle, ensure_ascii=False, indent=2)


def _clear_open_trade() -> None:
    if OPEN_TRADES_PATH.exists():
        OPEN_TRADES_PATH.unlink()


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


def evaluate_best_timeframe(symbol: str, features, timeframes: dict[str, int]) -> str:
    best_timeframe = None
    best_score = float("-inf")
    for name, tf in timeframes.items():
        rates = get_rates(symbol, tf)
        df = normalize_rates(rates)
        if df.empty:
            continue
        decision = evaluate_strategy(df, features)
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
) -> tuple[str, float]:
    price = df["close"].iloc[start_index]
    atr_value = atr_series.iloc[start_index]
    if risk.use_atr and atr_value and not pd.isna(atr_value):
        sl_distance = atr_value * risk.atr_multiplier
        tp_distance = atr_value * risk.atr_multiplier
    else:
        sl_distance = risk.stop_loss_points * 0.01
        tp_distance = risk.take_profit_points * 0.01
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
                return "sl", duration
            if bar_high >= tp:
                duration = (idx - start_index) * timeframe_minutes
                return "tp", duration
        else:
            if bar_high >= sl:
                duration = (idx - start_index) * timeframe_minutes
                return "sl", duration
            if bar_low <= tp:
                duration = (idx - start_index) * timeframe_minutes
                return "tp", duration
    duration = (end_index - start_index) * timeframe_minutes
    return "timeout", duration


def run(config_path: str) -> None:
    config = load_config(config_path)
    configure_logging(config.logging)

    initialize(config.account)
    ensure_symbol(config.symbol)

    opportunity_started_at: datetime | None = None
    last_trade_attempt: datetime | None = None
    last_weight_update: datetime | None = None
    last_timeframe_evaluation: datetime | None = None
    active_timeframe = config.timeframe
    last_backtest_time = _load_last_backtest_time()
    data_check_seconds = DATA_CHECK_SECONDS

    try:
        while True:
            if last_weight_update is None or (
                datetime.now(timezone.utc) - last_weight_update
            ).total_seconds() >= 3600:
                update_signal_weights()
                last_weight_update = datetime.now(timezone.utc)

            if last_timeframe_evaluation is None or (
                datetime.now(timezone.utc) - last_timeframe_evaluation
            ).total_seconds() >= 1800:
                active_timeframe = evaluate_best_timeframe(config.symbol, config.features, TIMEFRAMES)
                last_timeframe_evaluation = datetime.now(timezone.utc)
                logger.info("Active timeframe selected: %s", active_timeframe)

            rates = get_rates(config.symbol, TIMEFRAMES[active_timeframe])
            df = normalize_rates(rates)
            if df.empty:
                logger.warning("No data received, sleeping")
                time.sleep(data_check_seconds)
                continue

            decision = evaluate_strategy(df, config.features)
            micro_opportunity = False
            tick = None
            if config.backtest_mode:
                price = df["close"].iloc[-1]
            else:
                tick = get_tick(config.symbol)
                price = tick.ask if tick else df["close"].iloc[-1]
                if config.features.micro_scalping and tick:
                    micro_opportunity = micro_opportunity_detected(df, tick)
            atr_value = decision.signals.atr

            has_any_signal = decision.score > 0
            if has_any_signal and opportunity_started_at is None:
                opportunity_started_at = datetime.now()
            if not has_any_signal:
                opportunity_started_at = None

            open_trade = None
            position_duration_minutes = None
            if not config.backtest_mode:
                open_trade = _load_open_trade()
                opened_at: datetime | None = None
                if open_trade and open_trade.get("open_time"):
                    try:
                        opened_at = datetime.fromisoformat(open_trade["open_time"])
                        if opened_at.tzinfo is None:
                            opened_at = opened_at.replace(tzinfo=timezone.utc)
                        position_duration_minutes = (datetime.now(timezone.utc) - opened_at).total_seconds() / 60
                    except ValueError:
                        logger.warning("Invalid open_time in open trade file")
                if position_duration_minutes is not None and position_duration_minutes >= config.risk.time_limit_minutes:
                    logger.info("Trade expired without TP")
                    if open_trade and open_trade.get("signals"):
                        record_trade_result(
                            signals=open_trade["signals"],
                            score=open_trade.get("score", 0.0),
                            result="timeout",
                            duration_min=position_duration_minutes,
                            timestamp=datetime.now(timezone.utc),
                            open_time=opened_at or datetime.now(timezone.utc),
                        )
                    _clear_open_trade()
                    open_trade = None
                    position_duration_minutes = None

            if config.backtest_mode:
                atr_series = calculate_atr(df)
                timeframe_minutes = TIMEFRAME_MINUTES.get(active_timeframe, 1)
                last_index = len(df) - 2
                for idx in range(last_index):
                    bar_time = df.index[idx].to_pydatetime()
                    if last_backtest_time and bar_time <= last_backtest_time:
                        continue
                    subset = df.iloc[: idx + 1]
                    simulated_decision = evaluate_strategy(subset, config.features)
                    if not simulated_decision.should_trade:
                        continue
                    result, duration = _simulate_trade_outcome(
                        df,
                        idx,
                        simulated_decision.trade_direction,
                        config.risk,
                        timeframe_minutes,
                        atr_series,
                    )
                    signals_list = [
                        name
                        for name, active in {
                            "FVG": simulated_decision.signals.fvg,
                            "Stochastic": simulated_decision.signals.stochastic,
                            "Bollinger": simulated_decision.signals.bollinger,
                            "Volume": simulated_decision.signals.volume,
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
                    last_backtest_time = bar_time

            should_trade = decision.should_trade or micro_opportunity
            if decision.trade_direction == "none":
                should_trade = False
            if should_trade and not config.backtest_mode:
                cooldown_elapsed = True
                if last_trade_attempt:
                    elapsed = (datetime.now() - last_trade_attempt).total_seconds() / 60
                    cooldown_elapsed = elapsed >= config.risk.cooldown_minutes
                if not cooldown_elapsed:
                    logger.info("Cooldown active, skipping trade")
                else:
                    open_positions = get_open_positions_count(config.symbol)
                    if open_positions < config.risk.max_positions and open_trade is None:
                        request = build_order_request(
                            config.symbol,
                            price,
                            config.risk,
                            atr_value,
                            decision.trade_direction,
                        )
                        if micro_opportunity and not decision.should_trade:
                            logger.info("Micro opportunity detected; overriding low score.")
                        logger.info("Trade signal: %s", decision.reason)
                        logger.info("Order request: %s", request)
                        if not config.backtest_mode:
                            send_order(request)
                            send_trade_notification(
                                config.telegram,
                                config.symbol,
                                decision.trade_direction.upper(),
                                [
                                    name
                                    for name, active in {
                                        "FVG": decision.signals.fvg,
                                        "Stochastic": decision.signals.stochastic,
                                        "Bollinger": decision.signals.bollinger,
                                        "Volume": decision.signals.volume,
                                    }.items()
                                    if active
                                ],
                                decision.score,
                                request["tp"],
                                request["sl"],
                            )
                        last_trade_attempt = datetime.now()
                        opportunity_started_at = None
                        record_trade_result(
                            signals=decision.signals,
                            score=decision.score,
                            result="open",
                            duration_min=0.0,
                            open_time=datetime.now(timezone.utc),
                        )
                        open_trade_payload = {
                            "ticket": int(datetime.now().timestamp()),
                            "open_time": datetime.now(timezone.utc).isoformat(),
                            "symbol": config.symbol,
                            "type": decision.trade_direction,
                            "signals": {
                                "fvg": decision.signals.fvg,
                                "stochastic": decision.signals.stochastic,
                                "bollinger": decision.signals.bollinger,
                                "volume": decision.signals.volume,
                            },
                            "score": decision.score,
                        }
                        _save_open_trade(open_trade_payload)
                        open_trade = open_trade_payload
                    elif open_trade is not None:
                        logger.info("Trade already in progress, skipping new entry")
                    else:
                        logger.info("Max positions reached (%s), skipping trade", config.risk.max_positions)

            if opportunity_started_at:
                elapsed_minutes = (datetime.now() - opportunity_started_at).total_seconds() / 60
                if elapsed_minutes >= config.risk.time_limit_minutes:
                    logger.info("Trade expired after %.1f minutes", elapsed_minutes)
                    opportunity_started_at = None

            trade_status = "Trade in progress" if open_trade else "Waiting"
            if config.backtest_mode:
                trade_status = "Backtest mode"
            render_dashboard(
                DashboardState(
                    symbol=config.symbol,
                    timeframe=active_timeframe,
                    price=price,
                    decision=decision,
                    atr_value=atr_value,
                    trade_status=trade_status,
                    micro_opportunity=micro_opportunity,
                    position_duration_minutes=position_duration_minutes,
                    last_update=datetime.now(),
                )
            )
            time.sleep(data_check_seconds)
    finally:
        shutdown()


if __name__ == "__main__":
    run("config.yaml")
