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
    stop_loss_points: int
    take_profit_points: int
    time_limit_minutes: int


@dataclass(frozen=True)
class FeaturesConfig:
    use_fvg: bool
    use_stochastic: bool
    use_bollinger: bool
    use_volume: bool


@dataclass(frozen=True)
class DashboardConfig:
    refresh_seconds: int


@dataclass(frozen=True)
class LoggingConfig:
    file: str
    level: str


@dataclass(frozen=True)
class BotConfig:
    account: AccountConfig
    symbol: str
    timeframe: str
    risk: RiskConfig
    features: FeaturesConfig
    dashboard: DashboardConfig
    logging: LoggingConfig


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def load_config(path: str) -> BotConfig:
    data = _read_yaml(Path(path))
    return BotConfig(
        account=AccountConfig(**data["account"]),
        symbol=data["symbol"],
        timeframe=data["timeframe"],
        risk=RiskConfig(**data["risk"]),
        features=FeaturesConfig(**data["features"]),
        dashboard=DashboardConfig(**data["dashboard"]),
        logging=LoggingConfig(**data["logging"]),
    )
