import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

import MetaTrader5 as mt5

from .config import load_config
from .dashboard import DashboardState, render_dashboard
from .indicators import normalize_rates
from .learning import record_trade_result, update_signal_weights
from .logging_setup import configure_logging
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


def run(config_path: str) -> None:
    config = load_config(config_path)
    configure_logging(config.logging)

    initialize(config.account)
    ensure_symbol(config.symbol)

    opportunity_started_at: datetime | None = None
    last_trade_attempt: datetime | None = None
    last_weight_update: datetime | None = None

    try:
        while True:
            if last_weight_update is None or (
                datetime.now(timezone.utc) - last_weight_update
            ).total_seconds() >= 3600:
                update_signal_weights()
                last_weight_update = datetime.now(timezone.utc)

            rates = get_rates(config.symbol, TIMEFRAMES[config.timeframe])
            df = normalize_rates(rates)
            if df.empty:
                logger.warning("No data received, sleeping")
                time.sleep(DATA_CHECK_SECONDS)
                continue

            decision = evaluate_strategy(df, config.features)
            tick = get_tick(config.symbol)
            price = tick.ask if tick else df["close"].iloc[-1]
            atr_value = decision.signals.atr

            has_any_signal = decision.score > 0
            if has_any_signal and opportunity_started_at is None:
                opportunity_started_at = datetime.now()
            if not has_any_signal:
                opportunity_started_at = None

            open_trade = _load_open_trade()
            position_duration_minutes = None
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
                    )
                _clear_open_trade()
                open_trade = None
                position_duration_minutes = None

            if decision.should_trade:
                cooldown_elapsed = True
                if last_trade_attempt:
                    elapsed = (datetime.now() - last_trade_attempt).total_seconds() / 60
                    cooldown_elapsed = elapsed >= config.risk.cooldown_minutes
                if not cooldown_elapsed:
                    logger.info("Cooldown active, skipping trade")
                else:
                    open_positions = get_open_positions_count(config.symbol)
                    if open_positions < config.risk.max_positions and open_trade is None:
                        request = build_order_request(config.symbol, price, config.risk, atr_value)
                        logger.info("Trade signal: %s", decision.reason)
                        logger.info("Order request: %s", request)
                        send_order(request)
                        last_trade_attempt = datetime.now()
                        opportunity_started_at = None
                        record_trade_result(
                            signals=decision.signals,
                            score=decision.score,
                            result="open",
                            duration_min=0.0,
                        )
                        open_trade_payload = {
                            "ticket": int(datetime.now().timestamp()),
                            "open_time": datetime.now(timezone.utc).isoformat(),
                            "symbol": config.symbol,
                            "type": "buy",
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
            render_dashboard(
                DashboardState(
                    symbol=config.symbol,
                    timeframe=config.timeframe,
                    price=price,
                    decision=decision,
                    atr_value=atr_value,
                    trade_status=trade_status,
                    position_duration_minutes=position_duration_minutes,
                    last_update=datetime.now(),
                )
            )
            time.sleep(DATA_CHECK_SECONDS)
    finally:
        shutdown()


if __name__ == "__main__":
    run("config.yaml")
