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
from .logger import log_trade
from .logging_setup import configure_logging
from .micro_filter import micro_opportunity_detected
from .mt5_client import (
    ensure_symbol,
    get_open_positions_total,
    get_rates,
    get_tick,
    initialize,
    send_order,
    shutdown,
)
from .risk import adjust_trailing_stop, calculate_dynamic_lot
from .schedule import apply_profile, select_strategy_profile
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
) -> tuple[str, float, float]:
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
    configure_logging(config.logging)

    initialize(config.account)
    for symbol in config.symbols:
        ensure_symbol(symbol)

    opportunity_started_at: dict[str, datetime | None] = {symbol: None for symbol in config.symbols}
    last_trade_attempt: dict[str, datetime | None] = {symbol: None for symbol in config.symbols}
    last_weight_update: datetime | None = None
    last_timeframe_evaluation: dict[str, datetime | None] = {symbol: None for symbol in config.symbols}
    active_timeframes = {symbol: config.timeframe for symbol in config.symbols}
    last_backtest_time = _load_last_backtest_time()
    data_check_seconds = config.dashboard.refresh_seconds or DATA_CHECK_SECONDS

    try:
        while True:
            if last_weight_update is None or (
                datetime.now(timezone.utc) - last_weight_update
            ).total_seconds() >= 3600:
                update_signal_weights()
                last_weight_update = datetime.now(timezone.utc)

            for symbol in config.symbols:
                last_eval = last_timeframe_evaluation.get(symbol)
                if last_eval is None or (datetime.now(timezone.utc) - last_eval).total_seconds() >= 1800:
                    active_timeframes[symbol] = evaluate_best_timeframe(symbol, config.features, TIMEFRAMES)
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
                    if opened_at:
                        duration_min = (datetime.now(timezone.utc) - opened_at).total_seconds() / 60
                        position_duration_minutes_by_symbol[symbol] = duration_min
                        if duration_min >= config.risk.time_limit_minutes:
                            logger.info("Trade expired without TP for %s", symbol)
                            if trade.get("signals"):
                                record_trade_result(
                                    signals=trade["signals"],
                                    score=trade.get("score", 0.0),
                                    result="timeout",
                                    duration_min=duration_min,
                                    timestamp=datetime.now(timezone.utc),
                                    open_time=opened_at or datetime.now(timezone.utc),
                                )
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
                                        "atr": trade.get("atr", 0.0),
                                        "pip_change": 0.0,
                                    }
                                )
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
                        simulated_decision = evaluate_strategy(subset, profile_features)
                        if not simulated_decision.should_trade:
                            continue
                        result, duration, pip_change = _simulate_trade_outcome(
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
                                "atr": float(atr_series.iloc[idx]) if not pd.isna(atr_series.iloc[idx]) else 0.0,
                                "pip_change": pip_change,
                            }
                        )
                        last_backtest_time = bar_time

            candidates = []
            for symbol in config.symbols:
                rates = get_rates(symbol, TIMEFRAMES[active_timeframes[symbol]])
                df = normalize_rates(rates)
                if df.empty:
                    logger.warning("No data received for %s, skipping", symbol)
                    continue

                profile_features = apply_profile(config.features, active_profile)
                decision = evaluate_strategy(df, profile_features)
                micro_opportunity = False
                tick = None
                if config.backtest_mode:
                    price = df["close"].iloc[-1]
                    spread = 0.0
                else:
                    tick = get_tick(symbol)
                    price = tick.ask if tick else df["close"].iloc[-1]
                    spread = (tick.ask - tick.bid) if tick else 0.0
                    if profile_features.micro_scalping and tick:
                        micro_opportunity = micro_opportunity_detected(df, tick)
                atr_value = decision.signals.atr

                has_any_signal = decision.score > 0
                if has_any_signal and opportunity_started_at.get(symbol) is None:
                    opportunity_started_at[symbol] = datetime.now()
                if not has_any_signal:
                    opportunity_started_at[symbol] = None

                open_trade = open_trades.get(symbol)
                if open_trade and tick:
                    new_sl = adjust_trailing_stop(open_trade, price)
                    if new_sl is not None:
                        logger.info("Trailing stop updated for %s: %.5f", symbol, new_sl)
                        _save_open_trades(open_trades)

                candidates.append(
                    {
                        "symbol": symbol,
                        "df": df,
                        "decision": decision,
                        "micro_opportunity": micro_opportunity,
                        "price": price,
                        "spread": spread,
                        "atr_value": atr_value,
                        "timeframe": active_timeframes[symbol],
                    }
                )

            candidate = None
            for item in sorted(candidates, key=lambda entry: entry["decision"].score, reverse=True):
                if item["decision"].trade_direction == "none":
                    continue
                should_trade = item["decision"].should_trade or item["micro_opportunity"]
                if should_trade:
                    candidate = item
                    break

            if candidate and not config.backtest_mode:
                symbol = candidate["symbol"]
                decision = candidate["decision"]
                price = candidate["price"]
                atr_value = candidate["atr_value"]
                spread = candidate["spread"]
                micro_opportunity = candidate["micro_opportunity"]
                open_trade = open_trades.get(symbol)

                cooldown_elapsed = True
                last_attempt = last_trade_attempt.get(symbol)
                if last_attempt:
                    elapsed = (datetime.now() - last_attempt).total_seconds() / 60
                    cooldown_elapsed = elapsed >= config.risk.cooldown_minutes
                if not cooldown_elapsed:
                    logger.info("Cooldown active for %s, skipping trade", symbol)
                else:
                    open_positions = get_open_positions_total()
                    if open_positions < config.risk.max_positions and open_trade is None:
                        lot_size = calculate_dynamic_lot(atr_value, spread, config.risk)
                        if lot_size is None:
                            logger.info("Spread too high for %s, skipping trade", symbol)
                        else:
                            request = build_order_request(
                                symbol,
                                price,
                                config.risk,
                                atr_value,
                                decision.trade_direction,
                                lot_size=lot_size,
                            )
                            if micro_opportunity and not decision.should_trade:
                                logger.info("Micro opportunity detected; overriding low score.")
                            logger.info("Trade signal (%s): %s", symbol, decision.reason)
                            logger.info("Order request: %s", request)
                            send_order(request)
                            send_trade_notification(
                                config.telegram,
                                symbol,
                                decision.trade_direction.upper(),
                                [
                                    name
                                    for name, active in {
                                        "FVG": decision.signals.fvg,
                                        "Stochastic": decision.signals.stochastic,
                                        "Bollinger": decision.signals.bollinger,
                                        "Volume": decision.signals.volume,
                                        "Breakout": decision.signals.breakout,
                                    }.items()
                                    if active
                                ],
                                decision.score,
                                request["tp"],
                                request["sl"],
                            )
                            last_trade_attempt[symbol] = datetime.now()
                            opportunity_started_at[symbol] = None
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
                                "symbol": symbol,
                                "type": decision.trade_direction,
                                "signals": {
                                    "fvg": decision.signals.fvg,
                                    "stochastic": decision.signals.stochastic,
                                    "bollinger": decision.signals.bollinger,
                                    "volume": decision.signals.volume,
                                    "breakout": decision.signals.breakout,
                                },
                                "score": decision.score,
                                "open_price": price,
                                "tp": request["tp"],
                                "sl": request["sl"],
                                "atr": atr_value,
                            }
                            open_trades[symbol] = open_trade_payload
                            _save_open_trades(open_trades)
                    elif open_trade is not None:
                        logger.info("Trade already in progress for %s, skipping new entry", symbol)
                    else:
                        logger.info("Max positions reached (%s), skipping trade", config.risk.max_positions)

            for symbol, started_at in opportunity_started_at.items():
                if started_at:
                    elapsed_minutes = (datetime.now() - started_at).total_seconds() / 60
                    if elapsed_minutes >= config.risk.time_limit_minutes:
                        logger.info("Trade expired after %.1f minutes for %s", elapsed_minutes, symbol)
                        opportunity_started_at[symbol] = None

            if candidates:
                display = max(candidates, key=lambda entry: entry["decision"].score)
                trade_status = "Trade in progress" if open_trades.get(display["symbol"]) else "Waiting"
                if config.backtest_mode:
                    trade_status = "Backtest mode"
                render_dashboard(
                    DashboardState(
                        symbol=display["symbol"],
                        timeframe=display["timeframe"],
                        price=display["price"],
                        decision=display["decision"],
                        atr_value=display["atr_value"],
                        trade_status=trade_status,
                        micro_opportunity=display["micro_opportunity"],
                        position_duration_minutes=position_duration_minutes_by_symbol.get(display["symbol"]),
                        last_update=datetime.now(),
                    )
                )
            time.sleep(data_check_seconds)
    finally:
        shutdown()


if __name__ == "__main__":
    run("config.yaml")
