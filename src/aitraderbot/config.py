from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class AccountConfig:
    login: int
    password: str
    server: str


@dataclass(frozen=True)
class RiskConfig:
    max_positions: int
    lot_size: float
    use_atr: bool = True
    atr_multiplier: float = 1.2
    time_limit_minutes: int = 60
    cooldown_minutes: int = 3
    stop_loss_points: int = 200
    take_profit_points: int = 300
    rr_ratio: float = 2.0
    min_tp_pips: float = 300.0
    max_tp_pips: float = 1500.0
    atr_high_threshold: float = 0.0
    atr_lot_reduction: float = 0.5
    spread_max: float = 0.0


@dataclass(frozen=True)
class FeaturesConfig:
    use_fvg: bool
    use_stochastic: bool
    use_bollinger: bool
    use_volume: bool
    micro_scalping: bool
    use_breakout: bool = True


@dataclass(frozen=True)
class DashboardConfig:
    refresh_seconds: int


@dataclass(frozen=True)
class LoggingConfig:
    file: str
    level: str


@dataclass(frozen=True)
class TelegramConfig:
    enabled: bool
    token: str
    chat_id: str


@dataclass(frozen=True)
class EmailConfig:
    enabled: bool
    smtp_host: str
    smtp_port: int
    username: str
    password: str
    from_address: str
    to_address: str
    use_tls: bool = True


@dataclass(frozen=True)
class FiltersConfig:
    min_confidence_score: int = 25
    min_signal_score: int = 25
    min_tp_score: float = 10.0
    max_tp_minutes: int = 10
    min_tp_success_likelihood: float = 0.85


@dataclass(frozen=True)
class LearningConfig:
    enabled: bool = True
    update_interval_minutes: int = 60
    signal_weight_adjustment_rate: float = 0.1


@dataclass(frozen=True)
class ExecutionConfig:
    interval_seconds: int = 30
    enable_auto_trade: bool = True
    enable_end_of_day_routines: bool = True
    max_cpu_load_ratio: float = 1.0
    max_consecutive_sl: int = 3
    notify_errors: bool = False


@dataclass(frozen=True)
class BotConfig:
    account: AccountConfig
    symbol: str
    symbols: list[str]
    timeframe: str
    backtest_mode: bool
    risk: RiskConfig
    features: FeaturesConfig
    dashboard: DashboardConfig
    logging: LoggingConfig
    telegram: TelegramConfig
    email: EmailConfig
    filters: FiltersConfig
    learning: LearningConfig
    execution: ExecutionConfig
    strategy_profiles: dict[str, dict[str, Any]]


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def load_config(path: str) -> BotConfig:
    data = _read_yaml(Path(path))
    risk_data = {
        "use_atr": True,
        "atr_multiplier": 1.2,
        "time_limit_minutes": 60,
        "cooldown_minutes": 3,
        "atr_high_threshold": 0.0,
        "atr_lot_reduction": 0.5,
        "spread_max": 0.0,
        "rr_ratio": 2.0,
        "min_tp_pips": 300.0,
        "max_tp_pips": 1500.0,
        **data["risk"],
    }
    features_data = {
        "micro_scalping": False,
        "use_breakout": True,
        **data["features"],
    }
    telegram_data = data.get("telegram", {}) or {}
    telegram_config = {
        "enabled": bool(telegram_data.get("enabled", False)),
        "token": str(telegram_data.get("token", "")),
        "chat_id": str(telegram_data.get("chat_id", "")),
    }
    email_data = data.get("email", {}) or {}
    email_config = {
        "enabled": bool(email_data.get("enabled", False)),
        "smtp_host": str(email_data.get("smtp_host", "")),
        "smtp_port": int(email_data.get("smtp_port", 587)),
        "username": str(email_data.get("username", "")),
        "password": str(email_data.get("password", "")),
        "from_address": str(email_data.get("from_address", "")),
        "to_address": str(email_data.get("to_address", "")),
        "use_tls": bool(email_data.get("use_tls", True)),
    }
    filters_data = data.get("filters", {}) or {}
    filters_config = {
        "min_confidence_score": int(filters_data.get("min_confidence_score", 10)),
        "min_signal_score": int(filters_data.get("min_signal_score", 10)),
        "min_tp_score": float(filters_data.get("min_tp_score", 5.0)),
        "max_tp_minutes": int(filters_data.get("max_tp_minutes", 30)),
        "min_tp_success_likelihood": float(
            filters_data.get("min_tp_success_likelihood", 0.30)
        ),
    }
    learning_data = data.get("learning", {}) or {}
    learning_config = {
        "enabled": bool(learning_data.get("enabled", True)),
        "update_interval_minutes": int(learning_data.get("update_interval_minutes", 60)),
        "signal_weight_adjustment_rate": float(
            learning_data.get("signal_weight_adjustment_rate", 0.1)
        ),
    }
    execution_data = data.get("execution", {}) or {}
    execution_config = {
        "interval_seconds": int(execution_data.get("interval_seconds", 30)),
        "enable_auto_trade": bool(execution_data.get("enable_auto_trade", True)),
        "enable_end_of_day_routines": bool(
            execution_data.get("enable_end_of_day_routines", True)
        ),
        "max_cpu_load_ratio": float(execution_data.get("max_cpu_load_ratio", 1.0)),
        "max_consecutive_sl": int(execution_data.get("max_consecutive_sl", 3)),
        "notify_errors": bool(execution_data.get("notify_errors", False)),
    }
    symbols = data.get("symbols") or [data["symbol"]]
    return BotConfig(
        account=AccountConfig(**data["account"]),
        symbol=data["symbol"],
        symbols=[str(symbol) for symbol in symbols],
        timeframe=data["timeframe"],
        backtest_mode=bool(data.get("backtest_mode", False)),
        risk=RiskConfig(**risk_data),
        features=FeaturesConfig(**features_data),
        dashboard=DashboardConfig(**data["dashboard"]),
        logging=LoggingConfig(**data["logging"]),
        telegram=TelegramConfig(**telegram_config),
        email=EmailConfig(**email_config),
        filters=FiltersConfig(**filters_config),
        learning=LearningConfig(**learning_config),
        execution=ExecutionConfig(**execution_config),
        strategy_profiles=data.get("strategy_profiles", {}) or {},
    )
