import logging
import time
from datetime import datetime

import MetaTrader5 as mt5

from .config import load_config
from .dashboard import DashboardState, render_dashboard
from .indicators import normalize_rates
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
from .strategy import build_order_request, calculate_atr, evaluate_strategy

logger = logging.getLogger(__name__)

TIMEFRAMES = {
    "M1": mt5.TIMEFRAME_M1,
    "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "H1": mt5.TIMEFRAME_H1,
    "H4": mt5.TIMEFRAME_H4,
}
DATA_CHECK_SECONDS = 60


def run(config_path: str) -> None:
    config = load_config(config_path)
    configure_logging(config.logging)

    initialize(config.account)
    ensure_symbol(config.symbol)

    opportunity_started_at: datetime | None = None

    try:
        while True:
            rates = get_rates(config.symbol, TIMEFRAMES[config.timeframe])
            df = normalize_rates(rates)
            if df.empty:
                logger.warning("No data received, sleeping")
                time.sleep(DATA_CHECK_SECONDS)
                continue

            decision = evaluate_strategy(df, config.features)
            tick = get_tick(config.symbol)
            price = tick.ask if tick else df["close"].iloc[-1]
            atr_value = calculate_atr(df)

            has_any_signal = decision.confidence_score > 0
            if has_any_signal and opportunity_started_at is None:
                opportunity_started_at = datetime.now()
            if not has_any_signal:
                opportunity_started_at = None

            if decision.should_trade:
                open_positions = get_open_positions_count(config.symbol)
                if open_positions < config.risk.max_positions:
                    request = build_order_request(config.symbol, price, config.risk, atr_value)
                    logger.info("Trade signal: %s", decision.reason)
                    logger.info("Order request: %s", request)
                    send_order(request)
                    opportunity_started_at = None
                else:
                    logger.info("Max positions reached (%s), skipping trade", config.risk.max_positions)

            if opportunity_started_at:
                elapsed_minutes = (datetime.now() - opportunity_started_at).total_seconds() / 60
                if elapsed_minutes >= config.risk.time_limit_minutes:
                    logger.info("Trade expired after %.1f minutes", elapsed_minutes)
                    opportunity_started_at = None

            render_dashboard(
                DashboardState(
                    symbol=config.symbol,
                    timeframe=config.timeframe,
                    price=price,
                    decision=decision,
                    last_update=datetime.now(),
                )
            )
            time.sleep(DATA_CHECK_SECONDS)
    finally:
        shutdown()


if __name__ == "__main__":
    run("config.yaml")
