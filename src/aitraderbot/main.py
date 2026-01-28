import logging
import time
from datetime import datetime

import MetaTrader5 as mt5

from .config import load_config
from .dashboard import DashboardState, render_dashboard
from .indicators import normalize_rates
from .logging_setup import configure_logging
from .mt5_client import ensure_symbol, get_rates, get_tick, initialize, shutdown
from .strategy import build_order_request, evaluate_strategy

logger = logging.getLogger(__name__)

TIMEFRAMES = {
    "M1": mt5.TIMEFRAME_M1,
    "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "H1": mt5.TIMEFRAME_H1,
    "H4": mt5.TIMEFRAME_H4,
}


def run(config_path: str) -> None:
    config = load_config(config_path)
    configure_logging(config.logging)

    initialize(config.account)
    ensure_symbol(config.symbol)

    try:
        while True:
            rates = get_rates(config.symbol, TIMEFRAMES[config.timeframe])
            df = normalize_rates(rates)
            if df.empty:
                logger.warning("No data received, sleeping")
                time.sleep(config.dashboard.refresh_seconds)
                continue

            decision = evaluate_strategy(df, config.features)
            tick = get_tick(config.symbol)
            price = tick.ask if tick else df["close"].iloc[-1]

            if decision.should_trade:
                request = build_order_request(config.symbol, price, config.risk)
                logger.info("Trade signal: %s", decision.reason)
                logger.info("Order request: %s", request)

            render_dashboard(
                DashboardState(
                    symbol=config.symbol,
                    timeframe=config.timeframe,
                    price=price,
                    decision=decision,
                    last_update=datetime.now(),
                )
            )
            time.sleep(config.dashboard.refresh_seconds)
    finally:
        shutdown()


if __name__ == "__main__":
    run("config.yaml")
