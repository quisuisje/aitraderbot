"""Core backtest engine for historical data simulation.

Downloads historical bars from MT5 for a date range, walks through
each bar applying the full strategy pipeline, simulates virtual
trades, and reports results via Telegram and report files.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import MetaTrader5 as mt5
import pandas as pd

from .backtest_report import (
    BacktestResult,
    BacktestTrade,
    generate_report_text,
    generate_short_summary,
    save_report_text,
    save_trades_csv,
)
from .backtest_telegram import (
    send_backtest_complete,
    send_backtest_report,
    send_backtest_signal,
    send_backtest_start,
    send_backtest_trade_result,
    send_nanoscalper_backtest_summary,
)
from .config import BotConfig
from .indicators import calculate_atr, normalize_rates
from .nanoscalper import (
    calculate_nanoscalper_tp_sl,
    get_nanoscalper_params,
    NanoscalperParams,
)
from .regime import detect_market_regime
from .rr_optimizer import get_dynamic_tp_sl, _pip_value_for_symbol
from .schedule import apply_profile, select_strategy_profile
from .strategy import evaluate_strategy
from .trend_strength import calculate_trend_strength
from .tp_scorer import score_tp_feasibility
from .notifier import send_telegram
from .smart_learner import build_fingerprint, get_recommendation, record_outcome as record_learner_outcome, reset_backtest_state as reset_smart_learner
from .ai_memory import AIMemory, TradeRecord
from .ai_brain import ai_evaluate_trade, AITradeDecision
from .backtest_lessons import extract_and_save_lessons
from .indicators import evaluate_indicators

logger = logging.getLogger(__name__)

TIMEFRAMES = {
    "M1": mt5.TIMEFRAME_M1,
    "M5": mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "H1": mt5.TIMEFRAME_H1,
    "H4": mt5.TIMEFRAME_H4,
}

TIMEFRAME_MINUTES = {
    "M1": 1,
    "M5": 5,
    "M15": 15,
    "H1": 60,
    "H4": 240,
}

# Minimum bars needed to evaluate strategy reliably
MIN_BARS_FOR_STRATEGY = 60

# Backtest trade quality filters
MIN_ACTIVE_SIGNALS_FOR_TRADE = 2  # Require at least 2 base signals (FVG/Stochastic/Bollinger/Volume/Breakout)
MAX_CONSECUTIVE_SL = 3            # After 3 consecutive SL, enforce extended cooldown
CONSECUTIVE_SL_COOLDOWN_BARS = 10 # Skip this many bars after SL streak (was 6, raised to avoid revenge trading)
POST_TRADE_COOLDOWN_BARS = 4      # Extra bars to skip after each trade (was 2, raised to prevent overtrading)
BT_SCORE_THRESHOLD = 2.0          # Higher threshold for better trade quality (was 1.5)


def _get_rates_range(
    symbol: str, timeframe: int, date_from: datetime, date_to: datetime
) -> list[dict]:
    """Fetch historical rates from MT5 for a date range."""
    rates = mt5.copy_rates_range(symbol, timeframe, date_from, date_to)
    if rates is None:
        logger.warning("No rates returned for %s in range %s - %s", symbol, date_from, date_to)
        return []
    return pd.DataFrame(rates).to_dict("records")


def _simulate_trade(
    df: pd.DataFrame,
    start_index: int,
    direction: str,
    tp_price: float,
    sl_price: float,
    max_bars: int,
    timeframe_minutes: int,
) -> tuple[str, float, float, float, float, float]:
    """Simulate a trade on historical data.

    Returns (result, duration_min, profit_pips, exit_price, max_favorable_excursion, max_adverse_excursion).
    MFE/MAE are expressed as progress toward TP (0.0 = entry, 1.0 = TP).
    """
    entry_price = float(df["close"].iloc[start_index])
    is_long = direction == "long"
    tp_distance = abs(tp_price - entry_price)
    if tp_distance <= 0:
        tp_distance = 0.001

    peak_progress = 0.0  # MFE: best progress toward TP
    worst_progress = 0.0  # MAE: worst adverse movement

    for idx in range(start_index + 1, min(start_index + max_bars + 1, len(df))):
        bar_high = float(df["high"].iloc[idx])
        bar_low = float(df["low"].iloc[idx])
        duration = (idx - start_index) * timeframe_minutes

        # Track MFE/MAE using bar extremes
        if is_long:
            best_price = bar_high
            worst_price = bar_low
            best_dist = best_price - entry_price
            worst_dist = entry_price - worst_price
        else:
            best_price = bar_low
            worst_price = bar_high
            best_dist = entry_price - best_price
            worst_dist = worst_price - entry_price

        bar_best_progress = best_dist / tp_distance
        bar_worst_adverse = worst_dist / tp_distance if worst_dist > 0 else 0.0

        if bar_best_progress > peak_progress:
            peak_progress = bar_best_progress
        if bar_worst_adverse > worst_progress:
            worst_progress = bar_worst_adverse

        if is_long:
            if bar_low <= sl_price:
                return "sl", duration, sl_price - entry_price, sl_price, peak_progress, worst_progress
            if bar_high >= tp_price:
                return "tp", duration, tp_price - entry_price, tp_price, 1.0, worst_progress
        else:
            if bar_high >= sl_price:
                return "sl", duration, entry_price - sl_price, sl_price, peak_progress, worst_progress
            if bar_low <= tp_price:
                return "tp", duration, entry_price - tp_price, tp_price, 1.0, worst_progress

    # Timeout: close at last bar's close
    end_idx = min(start_index + max_bars, len(df) - 1)
    duration = (end_idx - start_index) * timeframe_minutes
    close_price = float(df["close"].iloc[end_idx])
    if is_long:
        profit = close_price - entry_price
    else:
        profit = entry_price - close_price
    return "timeout", duration, profit, close_price, peak_progress, worst_progress


_backtest_memory: AIMemory | None = None


def _get_backtest_memory() -> AIMemory:
    """Get or create the AI memory singleton for backtest learning."""
    global _backtest_memory
    if _backtest_memory is None:
        _backtest_memory = AIMemory()
    return _backtest_memory


def _detect_session_from_time(timestamp: datetime) -> str:
    """Detect trading session from timestamp."""
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    hour = timestamp.astimezone(timezone.utc).hour
    if 7 <= hour < 13:
        return "london"
    elif 13 <= hour < 22:
        return "ny"
    elif 0 <= hour < 7:
        return "asia"
    return "off"


def run_backtest(config: BotConfig) -> BacktestResult:
    """Run a full historical backtest.

    This is the main entry point for backtest mode. It:
    1. Downloads historical data from MT5
    2. Walks through each bar
    3. Evaluates strategy at each bar
    4. Simulates virtual trades
    5. Sends each signal/result to Telegram
    6. Generates and saves comprehensive reports
    """
    bt_config = config.backtest

    # Parse dates
    try:
        start_dt = datetime.strptime(bt_config.start_date, "%Y-%m-%d").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        # Default: 30 days ago
        start_dt = datetime.now(timezone.utc) - timedelta(days=30)
        logger.warning("Invalid start_date, defaulting to 30 days ago: %s", start_dt.date())

    try:
        end_dt = datetime.strptime(bt_config.end_date, "%Y-%m-%d").replace(
            hour=23, minute=59, second=59, tzinfo=timezone.utc
        )
    except ValueError:
        end_dt = datetime.now(timezone.utc)
        logger.warning("Invalid end_date, defaulting to today: %s", end_dt.date())

    symbols = config.symbols
    timeframes = bt_config.timeframes or [config.timeframe]
    initial_balance = bt_config.initial_balance

    # Nanoscalper mode
    ns_config = config.nanoscalper
    ns_active = ns_config.enabled
    ns_params: NanoscalperParams | None = None
    if ns_active:
        ns_params = get_nanoscalper_params(ns_config)
        # Override timeframes with nanoscalper mode if enabled
        ns_timeframes = []
        if ns_config.m1_enabled:
            ns_timeframes.append("M1")
        if ns_config.m5_enabled:
            ns_timeframes.append("M5")
        if ns_config.m15_enabled:
            ns_timeframes.append("M15")
        if ns_timeframes:
            timeframes = ns_timeframes
        logger.info(
            "Nanoscalper backtest active: mode=%s, lot=%.2f, timeframes=%s",
            ns_config.mode, ns_params.lot_size, timeframes,
        )

    # Reset learning state so each backtest starts fresh.
    # Without this, patterns recorded in previous runs accumulate and
    # progressively block more trades (20 → 6 → 5 trade degradation).
    reset_smart_learner()
    global _backtest_memory
    _backtest_memory = AIMemory()
    _backtest_memory.reset()

    # Notify start via Telegram
    if bt_config.send_signals_to_telegram and config.telegram.enabled:
        send_backtest_start(
            config.telegram,
            symbols=symbols,
            start_date=start_dt.strftime("%Y-%m-%d"),
            end_date=end_dt.strftime("%Y-%m-%d"),
            timeframes=timeframes,
            initial_balance=initial_balance,
            nanoscalper_mode=ns_config.mode if ns_active else None,
        )

    all_trades: list[BacktestTrade] = []
    trade_counter = 0
    running_balance = initial_balance

    for symbol in symbols:
        for tf_name in timeframes:
            tf_mt5 = TIMEFRAMES.get(tf_name)
            if tf_mt5 is None:
                logger.warning("Unknown timeframe: %s, skipping", tf_name)
                continue

            tf_minutes = TIMEFRAME_MINUTES.get(tf_name, 1)
            max_bars_per_trade = max(1, int(config.risk.time_limit_minutes / tf_minutes))

            logger.info(
                "Backtest: %s / %s | %s → %s",
                symbol, tf_name,
                start_dt.strftime("%Y-%m-%d"),
                end_dt.strftime("%Y-%m-%d"),
            )

            # Download all historical data for the range
            rates = _get_rates_range(symbol, tf_mt5, start_dt, end_dt)
            if not rates:
                logger.warning("No data for %s/%s, skipping", symbol, tf_name)
                continue

            df = normalize_rates(rates)
            if df.empty or len(df) < MIN_BARS_FOR_STRATEGY:
                logger.warning(
                    "Insufficient data for %s/%s (%d bars), skipping",
                    symbol, tf_name, len(df),
                )
                continue

            atr_series = calculate_atr(df)
            pip_value = _pip_value_for_symbol(symbol)
            lot_size = config.risk.lot_size

            # Nanoscalper: use nanoscalper lot size and get mode params for this TF
            ns_tf_params: NanoscalperParams | None = None
            if ns_active:
                ns_tf_params = get_nanoscalper_params(ns_config, mode=tf_name)
                lot_size = ns_tf_params.lot_size
                max_bars_per_trade = max(1, int(ns_tf_params.max_duration_minutes / tf_minutes))

            # Select strategy profile
            active_profile_name, active_profile = select_strategy_profile(
                config.strategy_profiles
            )
            profile_features = apply_profile(config.features, active_profile)

            logger.info(
                "Backtest data loaded: %s/%s | %d bars | %s → %s",
                symbol, tf_name, len(df),
                df.index[0].strftime("%Y-%m-%d %H:%M"),
                df.index[-1].strftime("%Y-%m-%d %H:%M"),
            )

            # Send progress notification
            if bt_config.send_signals_to_telegram and config.telegram.enabled:
                send_telegram(
                    config.telegram,
                    f"⏳ Backtest: {symbol}/{tf_name} | {len(df)} bar analiz ediliyor...",
                )

            # Track cooldown: skip bars where a trade is already in progress
            skip_until_index = 0
            consecutive_sl_count = 0  # Track consecutive SL hits

            # Walk through each bar
            for idx in range(MIN_BARS_FOR_STRATEGY, len(df) - max_bars_per_trade - 1):
                if idx < skip_until_index:
                    continue

                bar_time = df.index[idx].to_pydatetime()
                if bar_time.tzinfo is None:
                    bar_time = bar_time.replace(tzinfo=timezone.utc)

                # Build subset for strategy evaluation
                subset = df.iloc[: idx + 1]

                # Calculate ATR mean for confidence
                atr_sub = atr_series.iloc[: idx + 1]
                atr_rolling = atr_sub.rolling(window=50).mean()
                atr_mean_val = float(atr_rolling.iloc[-1]) if not pd.isna(atr_rolling.iloc[-1]) else 0.0
                if atr_mean_val == 0.0 and not atr_sub.dropna().empty:
                    atr_mean_val = float(atr_sub.dropna().mean())

                # Evaluate strategy with higher threshold for backtest quality
                decision = evaluate_strategy(
                    subset,
                    profile_features,
                    timestamp=bar_time,
                    score_threshold=BT_SCORE_THRESHOLD,
                    atr_mean=atr_mean_val,
                    spread_pips=0.0,
                    min_confidence_score=config.filters.min_confidence_score,
                )

                if not decision.should_trade:
                    continue
                if decision.trade_direction not in ("long", "short"):
                    continue

                # --- FILTER 0: Off-session filter ---
                # Skip trades during low-liquidity off-hours (22:00-07:00 UTC)
                # These sessions have wide spreads, low volume, and poor price follow-through
                _bar_session = _detect_session_from_time(bar_time)
                if _bar_session in ("off", "asia"):
                    continue

                # --- FILTER 1: Minimum active signal count ---
                # Require at least 2 base signals to avoid weak setups
                signal_list_check = [
                    name
                    for name, active in {
                        "FVG": decision.signals.fvg,
                        "Stochastic": decision.signals.stochastic,
                        "Bollinger": decision.signals.bollinger,
                        "Volume": decision.signals.volume,
                        "Breakout": decision.signals.breakout,
                    }.items()
                    if active
                ]
                if len(signal_list_check) < MIN_ACTIVE_SIGNALS_FOR_TRADE:
                    continue

                # Calculate trade parameters
                entry_price = float(df["close"].iloc[idx])
                atr_value = float(atr_series.iloc[idx]) if not pd.isna(atr_series.iloc[idx]) else 0.0
                trend_strength = calculate_trend_strength(subset)
                regime = detect_market_regime(subset)

                # TP/SL calculation
                if ns_active and ns_tf_params:
                    # Nanoscalper: AI-based tight TP/SL for scalping
                    tp_price, sl_price = calculate_nanoscalper_tp_sl(
                        entry_price, decision.trade_direction, atr_value,
                        ns_tf_params, symbol=symbol,
                    )
                else:
                    rr_context = SimpleNamespace(
                        risk=config.risk, trade_direction=decision.trade_direction
                    )
                    tp_price, sl_price = get_dynamic_tp_sl(
                        entry_price, trend_strength, atr_value, rr_context, symbol=symbol, timestamp=bar_time
                    )

                # Fallback if TP/SL equal to entry
                if tp_price == entry_price or sl_price == entry_price:
                    if config.risk.use_atr and atr_value > 0:
                        sl_dist = atr_value * config.risk.atr_multiplier
                        tp_dist = sl_dist * config.risk.rr_ratio
                    else:
                        sl_dist = config.risk.stop_loss_points * pip_value
                        tp_dist = config.risk.take_profit_points * pip_value
                    if decision.trade_direction == "long":
                        tp_price = entry_price + tp_dist
                        sl_price = entry_price - sl_dist
                    else:
                        tp_price = entry_price - tp_dist
                        sl_price = entry_price + sl_dist

                tp_distance = abs(tp_price - entry_price)
                sl_distance = abs(entry_price - sl_price)
                rr_ratio = tp_distance / sl_distance if sl_distance > 0 else 0.0

                # --- FILTER 1.5: Trend-direction alignment ---
                # Reject trades that go against a clear trend
                # If trend_strength > 65 (strong up), only allow longs
                # If trend_strength < 35 (strong down), only allow shorts
                if trend_strength > 65 and decision.trade_direction == "short":
                    continue
                if trend_strength < 35 and decision.trade_direction == "long":
                    continue

                # TP feasibility check
                tp_result = score_tp_feasibility(
                    subset,
                    atr_value,
                    tp_distance,
                    decision.signals,
                    bar_time.hour,
                    trend_strength,
                    trade_direction=decision.trade_direction,
                )
                tp_score = float(tp_result["tp_score"])
                # Nanoscalper uses lower threshold for fast entries
                tp_threshold = config.filters.min_tp_score
                if ns_active:
                    tp_threshold = min(tp_threshold, 4.0)
                if tp_score < tp_threshold:
                    continue

                # Build signal list
                signal_list = [
                    name
                    for name, active in {
                        "FVG": decision.signals.fvg,
                        "Stochastic": decision.signals.stochastic,
                        "Bollinger": decision.signals.bollinger,
                        "Volume": decision.signals.volume,
                        "Breakout": decision.signals.breakout,
                    }.items()
                    if active
                ]

                # --- FILTER 2: Smart Learner recommendation check ---
                try:
                    _bt_rsi_check = 50.0
                    try:
                        _delta = subset["close"].diff()
                        _gains = _delta.where(_delta > 0, 0.0)
                        _losses = -_delta.where(_delta < 0, 0.0)
                        _avg_g = _gains.rolling(14).mean().iloc[-1]
                        _avg_l = _losses.rolling(14).mean().iloc[-1]
                        if not pd.isna(_avg_g) and not pd.isna(_avg_l) and _avg_l > 0:
                            _bt_rsi_check = 100 - 100 / (1 + _avg_g / _avg_l)
                    except Exception:
                        pass

                    _check_fp = build_fingerprint(
                        trend_strength=trend_strength,
                        atr_value=atr_value,
                        atr_mean=atr_mean_val if atr_mean_val > 0 else atr_value,
                        rsi_value=_bt_rsi_check,
                        trade_direction=decision.trade_direction,
                        active_signals=signal_list,
                        timestamp=bar_time,
                    )
                    _recommendation = get_recommendation(_check_fp)
                    if not _recommendation.should_trade:
                        logger.debug(
                            "BT Smart Learner BLOCKED: %s | %s",
                            bar_time.strftime("%Y-%m-%d %H:%M"),
                            _recommendation.reason,
                        )
                        continue
                except Exception:
                    pass  # If smart learner fails, allow trade

                # --- FILTER 3: Consecutive SL protection ---
                if consecutive_sl_count >= MAX_CONSECUTIVE_SL:
                    logger.debug(
                        "BT SL streak cooldown: %d consecutive SL, skipping %s",
                        consecutive_sl_count, bar_time.strftime("%H:%M"),
                    )
                    continue

                # === AI BRAIN EVALUATION IN BACKTEST ===
                # Run the same AI brain evaluation as live trading so that
                # backtest learning reflects what the AI would actually do.
                ai_bt_decision: AITradeDecision | None = None
                ai_bt_confidence = 0.0
                ai_bt_tp_mult = 1.0
                ai_bt_sl_mult = 1.0
                ai_bt_lot_mult = 1.0
                try:
                    ai_bt_decision = ai_evaluate_trade(
                        df=subset,
                        symbol=symbol,
                        current_price=entry_price,
                        spread_pips=0.0,
                        signals=decision.signals,
                        strategy_score=decision.score,
                        strategy_direction=decision.trade_direction,
                        confidence_score=decision.confidence_score,
                        active_signals=signal_list,
                        timestamp=bar_time,
                        config=config,
                    )
                    if ai_bt_decision:
                        ai_bt_confidence = ai_bt_decision.confidence
                        ai_bt_tp_mult = ai_bt_decision.tp_multiplier
                        ai_bt_sl_mult = ai_bt_decision.sl_multiplier
                        ai_bt_lot_mult = ai_bt_decision.lot_multiplier
                        # If AI brain rejects the trade, skip it (same as live)
                        if not ai_bt_decision.should_trade:
                            logger.debug(
                                "BT AI Brain REDDETTI: %s | %s",
                                bar_time.strftime("%Y-%m-%d %H:%M"),
                                ai_bt_decision.reason_text[:100],
                            )
                            continue
                        # Use AI's direction if different
                        if ai_bt_decision.direction in ("long", "short"):
                            decision = type(decision)(
                                should_trade=decision.should_trade,
                                reason=decision.reason,
                                score=decision.score,
                                confidence_score=decision.confidence_score,
                                signals=decision.signals,
                                trade_direction=ai_bt_decision.direction,
                                trade_power_index=decision.trade_power_index,
                                market_regime=decision.market_regime,
                                active_signals=decision.active_signals,
                            )
                            # Recalculate TP/SL with AI multipliers
                            if not (ns_active and ns_tf_params):
                                _ai_atr = atr_value * ai_bt_tp_mult
                                rr_context = SimpleNamespace(
                                    risk=config.risk,
                                    trade_direction=ai_bt_decision.direction,
                                )
                                tp_price, sl_price = get_dynamic_tp_sl(
                                    entry_price, trend_strength, _ai_atr,
                                    rr_context, symbol=symbol, timestamp=bar_time,
                                )
                                # Correct SL for AI multiplier
                                if ai_bt_sl_mult != ai_bt_tp_mult and ai_bt_tp_mult > 0:
                                    _sl_dist = abs(entry_price - sl_price)
                                    _corrected = _sl_dist * (ai_bt_sl_mult / ai_bt_tp_mult)
                                    if ai_bt_decision.direction == "long":
                                        sl_price = entry_price - _corrected
                                    else:
                                        sl_price = entry_price + _corrected
                                tp_distance = abs(tp_price - entry_price)
                                sl_distance = abs(entry_price - sl_price)
                                rr_ratio = tp_distance / sl_distance if sl_distance > 0 else 0.0
                except Exception as _ai_exc:
                    logger.debug("BT AI Brain evaluation failed: %s", _ai_exc)

                # Send signal to Telegram
                if bt_config.send_signals_to_telegram and config.telegram.enabled:
                    send_backtest_signal(
                        config.telegram,
                        symbol=symbol,
                        direction=decision.trade_direction,
                        entry_price=entry_price,
                        tp_price=tp_price,
                        sl_price=sl_price,
                        score=decision.score,
                        confidence=decision.confidence_score,
                        signals=signal_list,
                        timeframe=tf_name,
                        bar_time=bar_time,
                        atr=atr_value,
                        trend_strength=trend_strength,
                        market_regime=regime.name if hasattr(regime, "name") else str(regime),
                        rr_ratio=rr_ratio,
                        tp_distance=tp_distance,
                        sl_distance=sl_distance,
                        lot_size=lot_size,
                        nanoscalper=ns_active,
                    )

                # Simulate the trade
                result, duration, profit_price, exit_price, mfe, mae = _simulate_trade(
                    df,
                    idx,
                    decision.trade_direction,
                    tp_price,
                    sl_price,
                    max_bars_per_trade,
                    tf_minutes,
                )

                profit_pips = profit_price / pip_value if pip_value > 0 else 0.0
                # Simple profit USD: lot * contract_size * profit_price
                # For GOLD: 1 lot = 100 oz, pip = $0.01
                # profit_usd = lot_size * profit_price * 100 (standard gold)
                profit_usd = lot_size * profit_price * 100
                running_balance += profit_usd

                trade_counter += 1
                close_time = bar_time + timedelta(minutes=duration)

                trade = BacktestTrade(
                    trade_id=trade_counter,
                    symbol=symbol,
                    direction=decision.trade_direction,
                    timeframe=tf_name,
                    bar_time=bar_time,
                    entry_price=entry_price,
                    tp_price=tp_price,
                    sl_price=sl_price,
                    exit_price=exit_price,
                    result=result,
                    profit_pips=profit_pips,
                    profit_usd=profit_usd,
                    duration_min=duration,
                    score=decision.score,
                    confidence=decision.confidence_score,
                    signals=signal_list,
                    trend_strength=trend_strength,
                    market_regime=regime.name if hasattr(regime, "name") else str(regime),
                    rr_ratio=rr_ratio,
                    atr=atr_value,
                    close_time=close_time,
                )
                all_trades.append(trade)

                # Send trade result to Telegram
                if bt_config.send_signals_to_telegram and config.telegram.enabled:
                    send_backtest_trade_result(
                        config.telegram,
                        symbol=symbol,
                        direction=decision.trade_direction,
                        entry_price=entry_price,
                        exit_price=exit_price,
                        result=result,
                        profit_pips=profit_pips,
                        profit_usd=profit_usd,
                        duration_min=duration,
                        bar_time=close_time,
                        signals=signal_list,
                        running_balance=running_balance,
                        lot_size=lot_size,
                        nanoscalper=ns_active,
                        tp_price=tp_price,
                        sl_price=sl_price,
                    )

                # === LEARN FROM BACKTEST TRADE ===
                # Feed results into smart learner and AI memory so the bot
                # actually learns from historical patterns.
                try:
                    _bt_rsi = float(subset["close"].pct_change().rolling(14).apply(
                        lambda x: 100 - 100 / (1 + (x[x > 0].mean() / (-x[x < 0].mean())) if x[x < 0].mean() != 0 else 100),
                        raw=False,
                    ).iloc[-1]) if len(subset) > 14 else 50.0
                except Exception:
                    _bt_rsi = 50.0

                _bt_fp = build_fingerprint(
                    trend_strength=trend_strength,
                    atr_value=atr_value,
                    atr_mean=atr_mean_val if atr_mean_val > 0 else atr_value,
                    rsi_value=_bt_rsi,
                    trade_direction=decision.trade_direction,
                    active_signals=signal_list,
                    timestamp=bar_time,
                )
                # Record to smart learner with MFE data
                record_learner_outcome(
                    _bt_fp,
                    result,
                    tp_multiplier=1.0,
                    sl_multiplier=1.0,
                    profit_pips=profit_pips,
                    max_favorable_excursion=mfe,
                    peak_profit_pips=abs(profit_price / pip_value) * mfe if pip_value > 0 else 0.0,
                )

                # Record to AI memory
                _bt_regime_name = regime.name if hasattr(regime, "name") else str(regime)
                _bt_session = _detect_session_from_time(bar_time)
                _bt_memory = _get_backtest_memory()
                _bt_record = TradeRecord(
                    timestamp=bar_time.isoformat(),
                    symbol=symbol,
                    direction=decision.trade_direction,
                    entry_price=entry_price,
                    tp_price=tp_price,
                    sl_price=sl_price,
                    lot_size=lot_size,
                    result=result,
                    profit_pips=profit_pips,
                    duration_minutes=duration,
                    trend_strength=trend_strength,
                    atr_value=atr_value,
                    atr_mean=atr_mean_val if atr_mean_val > 0 else atr_value,
                    rsi_value=_bt_rsi,
                    volume_strength=1.0,
                    spread_pips=0.0,
                    regime=_bt_regime_name,
                    session=_bt_session,
                    active_signals=signal_list,
                    confidence_score=decision.confidence_score,
                    total_score=decision.score,
                    tp_score=tp_score,
                    ai_confidence=ai_bt_confidence,
                    ai_lot_multiplier=ai_bt_lot_mult,
                    ai_tp_multiplier=ai_bt_tp_mult,
                    ai_sl_multiplier=ai_bt_sl_mult,
                    max_favorable_excursion=mfe,
                    max_adverse_excursion=mae,
                    peak_profit_pips=abs(profit_price / pip_value) * mfe if pip_value > 0 else 0.0,
                )
                _bt_memory.record_trade(_bt_record)

                # Track consecutive SL for streak protection
                if result == "sl":
                    consecutive_sl_count += 1
                else:
                    consecutive_sl_count = 0  # Reset on TP or timeout

                # Skip forward past trade duration + cooldown to avoid overtrading
                bars_used = max(1, int(duration / tf_minutes)) if tf_minutes > 0 else 1
                cooldown_extra = POST_TRADE_COOLDOWN_BARS
                if consecutive_sl_count >= MAX_CONSECUTIVE_SL:
                    cooldown_extra = CONSECUTIVE_SL_COOLDOWN_BARS
                skip_until_index = idx + bars_used + 1 + cooldown_extra

                logger.info(
                    "BT #%d | %s %s %s | %s | %.2f → %.2f | %s%+.1f pip ($%+.2f) | Bakiye: $%.2f",
                    trade_counter, symbol, tf_name,
                    decision.trade_direction.upper(),
                    bar_time.strftime("%Y-%m-%d %H:%M"),
                    entry_price, exit_price,
                    "✅" if result == "tp" else "❌" if result == "sl" else "⏰",
                    profit_pips, profit_usd, running_balance,
                )

    # Build result
    bt_result = BacktestResult(
        start_date=start_dt.strftime("%Y-%m-%d"),
        end_date=end_dt.strftime("%Y-%m-%d"),
        symbols=symbols,
        timeframes=timeframes,
        initial_balance=initial_balance,
        final_balance=running_balance,
        trades=all_trades,
    )

    # Generate reports
    report_dir = Path(bt_config.report_dir)
    timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")

    report_text = generate_report_text(bt_result)
    short_summary = generate_short_summary(bt_result)

    # Save files
    report_path = report_dir / f"backtest_report_{timestamp_str}.txt"
    csv_path = report_dir / f"backtest_trades_{timestamp_str}.csv"
    save_report_text(report_text, report_path)
    save_trades_csv(all_trades, csv_path)

    logger.info(
        "Backtest complete: %d trades | WR: %.1f%% | Net: $%.2f | PF: %.2f",
        bt_result.total_trades,
        bt_result.win_rate,
        bt_result.total_profit_usd,
        bt_result.profit_factor,
    )

    # === LEARN FROM BACKTEST: Run optimization on all collected data ===
    try:
        bt_memory = _get_backtest_memory()
        perf = bt_memory.get_performance_summary()
        total_bt_trades = perf.get("total_trades", 0)
        if total_bt_trades >= 5:
            logger.info(
                "Backtest ogrenme: %d islemden parametre optimizasyonu yapiliyor...",
                total_bt_trades,
            )
            regimes = ["trending", "range", "neutral", "markup", "markdown",
                        "accumulation", "distribution"]
            sessions = ["london", "ny", "asia", "off"]
            optimized_count = 0
            for _regime in regimes:
                for _session in sessions:
                    try:
                        params = bt_memory.optimize_params_for_condition(_regime, _session)
                        if params.sample_count >= 3:
                            optimized_count += 1
                    except Exception:
                        pass
            bt_memory.save()
            logger.info(
                "Backtest ogrenme tamamlandi: %d kosula ait parametreler optimize edildi",
                optimized_count,
            )
        else:
            logger.info("Backtest ogrenme: Yetersiz islem (%d), optimizasyon atlandı", total_bt_trades)
    except Exception as exc:
        logger.warning("Backtest ogrenme hatasi: %s", exc)

    # === EXTRACT BACKTEST LESSONS ===
    # Analyze all trades to extract condition-specific lessons for live trading
    try:
        if all_trades:
            lessons = extract_and_save_lessons(all_trades)
            lesson_count = len(lessons.get("conditions", {}))
            logger.info("Backtest dersleri cikarildi: %d kosul icin dersler kaydedildi", lesson_count)
    except Exception as exc:
        logger.warning("Backtest ders cikarma hatasi: %s", exc)

    # Send report to Telegram
    if bt_config.send_report_to_telegram and config.telegram.enabled:
        send_backtest_report(config.telegram, report_text)
        send_backtest_complete(config.telegram, short_summary)

        # Nanoscalper summary per timeframe
        if ns_active:
            for tf_name in timeframes:
                tf_trades = [t for t in all_trades if t.timeframe == tf_name]
                if tf_trades:
                    tf_tp = sum(1 for t in tf_trades if t.result == "tp")
                    tf_sl = sum(1 for t in tf_trades if t.result == "sl")
                    tf_total = len(tf_trades)
                    tf_profit = sum(t.profit_usd for t in tf_trades)
                    tf_wr = (tf_tp / tf_total * 100) if tf_total > 0 else 0.0
                    _ns_lot = ns_params.lot_size if ns_params else config.risk.lot_size
                    send_nanoscalper_backtest_summary(
                        config.telegram,
                        mode=tf_name,
                        total_trades=tf_total,
                        tp_count=tf_tp,
                        sl_count=tf_sl,
                        total_profit_usd=tf_profit,
                        win_rate=tf_wr,
                        lot_size=_ns_lot,
                    )

    return bt_result
