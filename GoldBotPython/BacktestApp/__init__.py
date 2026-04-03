"""BacktestApp — GoldBotPython için geçmiş veri backtest motoru."""
from .backtest_engine import BacktestDataLoader
from .backtest_runner import BacktestRunner, ClosedTrade, VirtualPosition
from .backtest_metrics import BacktestMetrics, MetricsResult

__all__ = [
    "BacktestDataLoader",
    "BacktestRunner",
    "BacktestMetrics",
    "ClosedTrade",
    "VirtualPosition",
    "MetricsResult",
]
