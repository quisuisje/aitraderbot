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
    time_limit_minutes: int = 10
    cooldown_minutes: int = 3
    stop_loss_points: int = 200
    take_profit_points: int = 300


@dataclass(frozen=True)
class FeaturesConfig:
    use_fvg: bool
    use_stochastic: bool
    use_bollinger: bool
    use_volume: bool
    micro_scalping: bool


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
class BotConfig:
    account: AccountConfig
    symbol: str
    timeframe: str
    backtest_mode: bool
    risk: RiskConfig
    features: FeaturesConfig
    dashboard: DashboardConfig
    logging: LoggingConfig
    telegram: TelegramConfig


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def load_config(path: str) -> BotConfig:
    data = _read_yaml(Path(path))
    risk_data = {
        "use_atr": True,
        "atr_multiplier": 1.2,
        "time_limit_minutes": 10,
        "cooldown_minutes": 3,
        **data["risk"],
    }
    features_data = {
        "micro_scalping": False,
        **data["features"],
    }
    telegram_data = data.get("telegram", {}) or {}
    telegram_config = {
        "enabled": bool(telegram_data.get("enabled", False)),
        "token": str(telegram_data.get("token", "")),
        "chat_id": str(telegram_data.get("chat_id", "")),
    }
    return BotConfig(
        account=AccountConfig(**data["account"]),
        symbol=data["symbol"],
        timeframe=data["timeframe"],
        backtest_mode=bool(data.get("backtest_mode", False)),
        risk=RiskConfig(**risk_data),
        features=FeaturesConfig(**features_data),
        dashboard=DashboardConfig(**data["dashboard"]),
        logging=LoggingConfig(**data["logging"]),
        telegram=TelegramConfig(**telegram_config),
    )
