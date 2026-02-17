import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

# Minimum TP pip values per symbol class.  GOLD/XAUUSD pip = $0.01, so
# 100 pips = $1.00 price distance.  GOLD ATR typically ranges 5-15 ($5-$15),
# so TP must be large enough to capture ATR-scale moves.
_GOLD_MIN_TP_PIPS_FLOOR = 100      # $1.00 min TP distance (covers spread + room)
_GOLD_MAX_TP_PIPS_FLOOR = 500      # $5.00 max TP floor (must cover GOLD ATR 5-15)
_RR_RATIO_MINIMUM = 1.2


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
    atr_multiplier: float = 1.0  # Tighter ATR for higher TP hit rate
    time_limit_minutes: int = 45  # Reduced to exit stale trades faster
    cooldown_minutes: int = 2  # Reduced to catch more opportunities
    stop_loss_points: int = 200
    take_profit_points: int = 300
    rr_ratio: float = 2.0
    min_tp_pips: float = 200.0
    max_tp_pips: float = 1500.0
    atr_high_threshold: float = 0.0
    atr_lot_reduction: float = 0.5
    spread_max: float = 0.0
    enable_stop_loss: bool = True  # SL ana anahtari - false ise SL konulmaz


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
    min_confidence_score: int = 40  # Raised: low confidence trades consistently lose
    min_signal_score: int = 30  # Raised: require meaningful signal strength
    min_tp_score: float = 8.0  # Raised: TP must be realistically reachable
    max_tp_minutes: int = 25
    min_tp_success_likelihood: float = 0.45  # Raised: require better TP probability


@dataclass(frozen=True)
class LearningConfig:
    enabled: bool = True
    update_interval_minutes: int = 60
    signal_weight_adjustment_rate: float = 0.1


@dataclass(frozen=True)
class ExecutionConfig:
    interval_seconds: int = 15  # Faster scanning for more opportunities
    enable_auto_trade: bool = True
    enable_end_of_day_routines: bool = True
    max_cpu_load_ratio: float = 1.0
    max_consecutive_sl: int = 3  # Stop after 3 consecutive SL to prevent bleeding
    notify_errors: bool = False


@dataclass(frozen=True)
class InstrumentConfig:
    """Instrument-specific shared settings (single source of truth)."""
    gold_pip_value: float = 0.01
    jpy_pip_value: float = 0.01
    forex_pip_value: float = 0.0001


@dataclass(frozen=True)
class LotConfig:
    """Centralized lot settings used across bot modules."""
    base: float = 0.01
    min: float = 0.01
    max: float = 1.0


@dataclass(frozen=True)
class BreakoutConfig:
    lookback: int = 50
    volume_multiplier: float = 1.5


@dataclass(frozen=True)
class IndicatorConfig:
    """All indicator parameters should be controlled from config file."""
    atr_period: int = 14
    stochastic_k_window: int = 14
    stochastic_d_window: int = 3
    stochastic_oversold_k: float = 30.0
    stochastic_oversold_d: float = 35.0
    stochastic_overbought_k: float = 70.0
    stochastic_overbought_d: float = 65.0
    stochastic_cross_long_max: float = 40.0
    stochastic_cross_short_min: float = 60.0
    bollinger_window: int = 20
    bollinger_std_dev: float = 2.0
    bollinger_touch_threshold_pct: float = 0.08
    volume_ma_window: int = 20
    volume_signal_multiplier: float = 0.85
    breakout: BreakoutConfig = field(default_factory=lambda: BreakoutConfig(lookback=40, volume_multiplier=1.3))


@dataclass(frozen=True)
class AIBrainConfig:
    """Configuration for the AI brain controller."""
    enabled: bool = True  # Master switch for AI brain
    # AI overrides all decisions when enabled
    override_strategy: bool = True  # AI makes trade entry decisions
    override_risk: bool = True  # AI controls lot sizing, TP/SL
    override_features: bool = True  # AI decides which signals to use
    override_filters: bool = True  # AI sets confidence/score thresholds
    # AI learning parameters
    min_trades_for_optimization: int = 5  # Min trades before AI starts optimizing
    optimization_interval_trades: int = 10  # Re-optimize every N trades
    # AI confidence thresholds
    min_ai_confidence: int = 45  # Raised: low confidence = consistent SL
    min_trade_quality: int = 35  # Raised: poor quality trades lose money
    # Risk limits (hard caps that AI cannot exceed)
    max_lot_multiplier: float = 2.0  # AI cannot exceed this lot multiplier
    min_lot_multiplier: float = 0.5  # AI cannot go below this
    max_rr_ratio: float = 5.0
    min_rr_ratio: float = 1.5
    # Learning aggressiveness
    learning_rate: float = 0.15  # How fast AI adapts (0.05-0.30)


@dataclass(frozen=True)
class NanoscalperConfig:
    """Configuration for the nanoscalper mode (M1/M5/M15 aggressive scalping)."""
    enabled: bool = False                # Nanoscalper master switch
    mode: str = "M5"                     # Active mode: "M1", "M5", "M15"
    m1_enabled: bool = True              # Allow M1 scalping
    m5_enabled: bool = True              # Allow M5 scalping
    m15_enabled: bool = True             # Allow M15 scalping
    lot_size: float = 0.01              # Default lot size (inherits global lot.base)
    min_lot_size: float = 0.01          # Minimum lot size (inherits global lot.min)
    max_lot_size: float = 1.0           # Maximum lot size
    # AI-controlled TP/SL per mode
    m1_tp_atr_mult: float = 0.35        # M1: tighter TP for faster hits
    m1_sl_atr_mult: float = 0.25        # M1: tighter SL
    m1_max_duration: int = 4            # M1: max 4 min hold
    m5_tp_atr_mult: float = 0.5         # M5: tighter TP for better hit rate
    m5_sl_atr_mult: float = 0.35        # M5: proportional SL
    m5_max_duration: int = 12           # M5: max 12 min hold
    m15_tp_atr_mult: float = 0.7        # M15: balanced TP
    m15_sl_atr_mult: float = 0.45       # M15: balanced SL
    m15_max_duration: int = 30          # M15: max 30 min hold
    # Scalper-specific thresholds
    min_confidence: int = 15            # Lower confidence for speed
    min_rr_ratio: float = 1.2           # Lower RR for quick scalps
    cooldown_seconds: int = 30          # Fast cooldown between trades
    max_trades_per_hour: int = 10       # Limit overtrading


@dataclass(frozen=True)
class BacktestConfig:
    """Configuration for the historical backtest mode."""
    enabled: bool = False
    start_date: str = ""          # "YYYY-MM-DD" format
    end_date: str = ""            # "YYYY-MM-DD" format
    timeframes: list[str] | None = None  # ["M5", "M15", "H1"] etc.
    initial_balance: float = 10000.0
    report_dir: str = "logs/backtest_reports"
    send_signals_to_telegram: bool = True
    send_report_to_telegram: bool = True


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
    lot: LotConfig
    instruments: InstrumentConfig
    indicators: IndicatorConfig
    ai_brain: AIBrainConfig
    strategy_profiles: dict[str, dict[str, Any]]
    backtest: BacktestConfig = BacktestConfig()
    nanoscalper: NanoscalperConfig = NanoscalperConfig()


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _require_keys(data: dict[str, Any], required: list[str], context: str) -> None:
    missing = [key for key in required if key not in data]
    if missing:
        missing_str = ", ".join(missing)
        raise ValueError(f"Missing required {context} keys: {missing_str}")


def _validate_root_config(data: dict[str, Any]) -> None:
    _require_keys(
        data,
        ["account", "symbol", "timeframe", "risk", "features", "dashboard", "logging"],
        "config",
    )
    _require_keys(data["account"], ["login", "password", "server"], "account")
    _require_keys(data["risk"], ["max_positions"], "risk")
    _require_keys(
        data["features"],
        ["use_fvg", "use_stochastic", "use_bollinger", "use_volume", "micro_scalping"],
        "features",
    )
    _require_keys(data["dashboard"], ["refresh_seconds"], "dashboard")
    _require_keys(data["logging"], ["file", "level"], "logging")


def load_config(path: str) -> BotConfig:
    data = _read_yaml(Path(path))
    _validate_root_config(data)
    lot_data = data.get("lot", {}) or {}
    lot_config = {
        "base": float(lot_data.get("base", (data.get("risk", {}) or {}).get("lot_size", 0.01))),
        "min": float(lot_data.get("min", 0.01)),
        "max": float(lot_data.get("max", 1.0)),
    }
    # Keep boundaries sane (single source of truth for lot constraints)
    if lot_config["base"] < lot_config["min"]:
        lot_config["base"] = lot_config["min"]
    if lot_config["base"] > lot_config["max"]:
        lot_config["base"] = lot_config["max"]

    risk_data = {
        "use_atr": True,
        "atr_multiplier": 1.0,
        "time_limit_minutes": 45,
        "cooldown_minutes": 2,
        "atr_high_threshold": 0.0,
        "atr_lot_reduction": 0.5,
        "spread_max": 0.0,
        "enable_stop_loss": True,
        "rr_ratio": 2.0,
        "min_tp_pips": 200.0,
        "max_tp_pips": 1500.0,
        "lot_size": lot_config["base"],
        **(data.get("risk") or {}),
    }
    features_data = {
        "micro_scalping": False,
        "use_breakout": True,
        **(data.get("features") or {}),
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
        "min_confidence_score": int(filters_data.get("min_confidence_score", 15)),
        "min_signal_score": int(filters_data.get("min_signal_score", 15)),
        "min_tp_score": float(filters_data.get("min_tp_score", 6.0)),
        "max_tp_minutes": int(filters_data.get("max_tp_minutes", 25)),
        "min_tp_success_likelihood": float(
            filters_data.get("min_tp_success_likelihood", 0.35)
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
        "interval_seconds": int(execution_data.get("interval_seconds", 15)),
        "enable_auto_trade": bool(execution_data.get("enable_auto_trade", True)),
        "enable_end_of_day_routines": bool(
            execution_data.get("enable_end_of_day_routines", True)
        ),
        "max_cpu_load_ratio": float(execution_data.get("max_cpu_load_ratio", 1.0)),
        "max_consecutive_sl": int(execution_data.get("max_consecutive_sl", 5)),
        "notify_errors": bool(execution_data.get("notify_errors", False)),
    }
    instruments_data = data.get("instruments", {}) or {}
    instruments_config = {
        "gold_pip_value": float(instruments_data.get("gold_pip_value", 0.01)),
        "jpy_pip_value": float(instruments_data.get("jpy_pip_value", 0.01)),
        "forex_pip_value": float(instruments_data.get("forex_pip_value", 0.0001)),
    }
    indicators_data = data.get("indicators", {}) or {}
    breakout_data = indicators_data.get("breakout", {}) or {}
    breakout_config = {
        "lookback": int(breakout_data.get("lookback", 40)),
        "volume_multiplier": float(breakout_data.get("volume_multiplier", 1.3)),
    }
    indicators_config = {
        "atr_period": int(indicators_data.get("atr_period", 14)),
        "stochastic_k_window": int(indicators_data.get("stochastic_k_window", 14)),
        "stochastic_d_window": int(indicators_data.get("stochastic_d_window", 3)),
        "stochastic_oversold_k": float(indicators_data.get("stochastic_oversold_k", 30.0)),
        "stochastic_oversold_d": float(indicators_data.get("stochastic_oversold_d", 35.0)),
        "stochastic_overbought_k": float(indicators_data.get("stochastic_overbought_k", 70.0)),
        "stochastic_overbought_d": float(indicators_data.get("stochastic_overbought_d", 65.0)),
        "stochastic_cross_long_max": float(indicators_data.get("stochastic_cross_long_max", 40.0)),
        "stochastic_cross_short_min": float(indicators_data.get("stochastic_cross_short_min", 60.0)),
        "bollinger_window": int(indicators_data.get("bollinger_window", 20)),
        "bollinger_std_dev": float(indicators_data.get("bollinger_std_dev", 2.0)),
        "bollinger_touch_threshold_pct": float(indicators_data.get("bollinger_touch_threshold_pct", 0.08)),
        "volume_ma_window": int(indicators_data.get("volume_ma_window", 20)),
        "volume_signal_multiplier": float(indicators_data.get("volume_signal_multiplier", 0.85)),
        "breakout": BreakoutConfig(**breakout_config),
    }
    ai_brain_data = data.get("ai_brain", {}) or {}
    ai_brain_config = {
        "enabled": bool(ai_brain_data.get("enabled", True)),
        "override_strategy": bool(ai_brain_data.get("override_strategy", True)),
        "override_risk": bool(ai_brain_data.get("override_risk", True)),
        "override_features": bool(ai_brain_data.get("override_features", True)),
        "override_filters": bool(ai_brain_data.get("override_filters", True)),
        "min_trades_for_optimization": int(ai_brain_data.get("min_trades_for_optimization", 5)),
        "optimization_interval_trades": int(ai_brain_data.get("optimization_interval_trades", 10)),
        "min_ai_confidence": int(ai_brain_data.get("min_ai_confidence", 20)),
        "min_trade_quality": int(ai_brain_data.get("min_trade_quality", 20)),
        "max_lot_multiplier": float(ai_brain_data.get("max_lot_multiplier", 2.0)),
        "min_lot_multiplier": float(ai_brain_data.get("min_lot_multiplier", 0.3)),
        "max_rr_ratio": float(ai_brain_data.get("max_rr_ratio", 5.0)),
        "min_rr_ratio": float(ai_brain_data.get("min_rr_ratio", 1.5)),
        "learning_rate": float(ai_brain_data.get("learning_rate", 0.15)),
    }
    backtest_data = data.get("backtest", {}) or {}
    backtest_timeframes_raw = backtest_data.get("timeframes")
    backtest_timeframes = (
        [str(t) for t in backtest_timeframes_raw]
        if backtest_timeframes_raw
        else None
    )
    backtest_config = {
        "enabled": bool(backtest_data.get("enabled", False)),
        "start_date": str(backtest_data.get("start_date", "")),
        "end_date": str(backtest_data.get("end_date", "")),
        "timeframes": backtest_timeframes,
        "initial_balance": float(backtest_data.get("initial_balance", 10000.0)),
        "report_dir": str(backtest_data.get("report_dir", "logs/backtest_reports")),
        "send_signals_to_telegram": bool(
            backtest_data.get("send_signals_to_telegram", True)
        ),
        "send_report_to_telegram": bool(
            backtest_data.get("send_report_to_telegram", True)
        ),
    }
    # Nanoscalper config
    ns_data = data.get("nanoscalper", {}) or {}
    nanoscalper_config = {
        "enabled": bool(ns_data.get("enabled", False)),
        "mode": str(ns_data.get("mode", "M5")),
        "m1_enabled": bool(ns_data.get("m1_enabled", True)),
        "m5_enabled": bool(ns_data.get("m5_enabled", True)),
        "m15_enabled": bool(ns_data.get("m15_enabled", True)),
        "lot_size": float(ns_data.get("lot_size", lot_config["base"])),
        "min_lot_size": float(ns_data.get("min_lot_size", lot_config["min"])),
        "max_lot_size": float(ns_data.get("max_lot_size", lot_config["max"])),
        "m1_tp_atr_mult": float(ns_data.get("m1_tp_atr_mult", 0.4)),
        "m1_sl_atr_mult": float(ns_data.get("m1_sl_atr_mult", 0.3)),
        "m1_max_duration": int(ns_data.get("m1_max_duration", 5)),
        "m5_tp_atr_mult": float(ns_data.get("m5_tp_atr_mult", 0.6)),
        "m5_sl_atr_mult": float(ns_data.get("m5_sl_atr_mult", 0.4)),
        "m5_max_duration": int(ns_data.get("m5_max_duration", 15)),
        "m15_tp_atr_mult": float(ns_data.get("m15_tp_atr_mult", 0.8)),
        "m15_sl_atr_mult": float(ns_data.get("m15_sl_atr_mult", 0.5)),
        "m15_max_duration": int(ns_data.get("m15_max_duration", 30)),
        "min_confidence": int(ns_data.get("min_confidence", 15)),
        "min_rr_ratio": float(ns_data.get("min_rr_ratio", 1.2)),
        "cooldown_seconds": int(ns_data.get("cooldown_seconds", 30)),
        "max_trades_per_hour": int(ns_data.get("max_trades_per_hour", 10)),
    }

    symbols = data.get("symbols") or [data["symbol"]]
    symbols_str = [str(s) for s in symbols]
    risk_data = _validate_risk_for_symbols(risk_data, symbols_str)
    return BotConfig(
        account=AccountConfig(**data["account"]),
        symbol=str(data["symbol"]),
        symbols=[str(symbol) for symbol in symbols],
        timeframe=str(data["timeframe"]),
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
        lot=LotConfig(**lot_config),
        instruments=InstrumentConfig(**instruments_config),
        indicators=IndicatorConfig(**indicators_config),
        ai_brain=AIBrainConfig(**ai_brain_config),
        strategy_profiles=data.get("strategy_profiles", {}) or {},
        backtest=BacktestConfig(**backtest_config),
        nanoscalper=NanoscalperConfig(**nanoscalper_config),
    )


def _validate_risk_for_symbols(
    risk_data: dict[str, Any], symbols: list[str]
) -> dict[str, Any]:
    """Validate and auto-correct risk parameters that are clearly wrong.

    GOLD/XAUUSD uses pip_value=0.01, so min_tp_pips < 100 means < $1.00
    price distance which cannot even cover spread.  Similarly max_tp_pips
    < 500 means < $5.00 which is well below typical GOLD ATR (5-15).
    """
    has_gold = any(s.upper() in ("GOLD", "XAUUSD") for s in symbols)
    if not has_gold:
        return risk_data

    min_tp = float(risk_data.get("min_tp_pips", 0))
    max_tp = float(risk_data.get("max_tp_pips", 0))
    rr = float(risk_data.get("rr_ratio", 2.0))

    if 0 < min_tp < _GOLD_MIN_TP_PIPS_FLOOR:
        default = 200.0
        logger.warning(
            "GOLD min_tp_pips=%s too low (< %s). Auto-correcting to %s",
            min_tp, _GOLD_MIN_TP_PIPS_FLOOR, default,
        )
        risk_data["min_tp_pips"] = default

    if 0 < max_tp < _GOLD_MAX_TP_PIPS_FLOOR:
        default = 1500.0
        logger.warning(
            "GOLD max_tp_pips=%s too low (< %s). Auto-correcting to %s",
            max_tp, _GOLD_MAX_TP_PIPS_FLOOR, default,
        )
        risk_data["max_tp_pips"] = default

    if rr < _RR_RATIO_MINIMUM:
        logger.warning(
            "rr_ratio=%s below minimum %s. Auto-correcting to %s",
            rr, _RR_RATIO_MINIMUM, _RR_RATIO_MINIMUM,
        )
        risk_data["rr_ratio"] = _RR_RATIO_MINIMUM

    return risk_data


def pip_value_for_symbol(symbol: str | None, config: BotConfig | None = None) -> float:
    """Return pip value using centralized instrument settings from config."""
    if config is not None:
        instruments = config.instruments
        gold_pip = instruments.gold_pip_value
        jpy_pip = instruments.jpy_pip_value
        forex_pip = instruments.forex_pip_value
    else:
        gold_pip = 0.01
        jpy_pip = 0.01
        forex_pip = 0.0001

    if not symbol:
        return gold_pip
    upper = symbol.upper()
    if upper in {"GOLD", "XAUUSD"} or "XAU" in upper or "GOLD" in upper:
        return gold_pip
    if "JPY" in upper:
        return jpy_pip
    return forex_pip
