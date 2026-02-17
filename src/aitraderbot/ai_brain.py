"""AI Brain - Central AI controller that manages the entire trading bot.

The AI Brain is the single decision-maker. It:
1. Analyzes market conditions using ai_market_analyzer
2. Retrieves learned patterns from ai_memory
3. Makes trade entry/exit decisions
4. Sets all risk parameters via ai_risk_manager
5. Manages open positions via ai_position_manager
6. Dynamically adjusts all configuration parameters
7. Decides which features/signals to use per condition
8. Learns from every trade outcome
9. Self-optimizes all thresholds over time
10. Detects market traps (stop hunts, fake breakouts, liquidity sweeps)
11. Analyzes order flow for institutional activity
12. Recognizes advanced patterns (supply/demand zones, order blocks, structure)
13. Calculates multi-factor confluence before every trade
14. Optimizes entry timing for best R:R

All existing bot modules (strategy, scoring, indicators, etc.) become
data providers to the AI Brain, which makes the final call.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from .ai_market_analyzer import MarketAnalysis, analyze_market
from .ai_memory import AIMemory, TradeRecord, OptimizedParams
from .ai_risk_manager import AIRiskDecision, calculate_ai_risk
from .ai_position_manager import PositionAction, evaluate_position
from .ai_confluence_engine import ConfluenceResult, calculate_confluence
from .ai_smart_entry import EntryQuality, evaluate_entry_quality
from .ai_autonomous_controller import (
    autonomous_tick,
    on_trade_completed,
    on_error,
    get_autonomous_status,
    generate_status_report,
)
from .ai_self_healer import get_signal_weight_adjustments
from .ai_strategy_evolver import get_best_genome
from .ai_wealth_manager import get_wealth_summary
from .indicators import IndicatorSignals, evaluate_indicators, calculate_atr
from .regime import detect_market_regime
from .trend_strength import calculate_trend_strength
from .smart_learner import build_fingerprint, get_recommendation, get_exit_recommendation, MarketFingerprint

logger = logging.getLogger(__name__)

# Singleton memory instance
_memory: AIMemory | None = None


def get_memory() -> AIMemory:
    global _memory
    if _memory is None:
        _memory = AIMemory()
    return _memory


@dataclass
class AITradeDecision:
    """Complete trade decision from the AI brain."""
    should_trade: bool
    direction: str  # "long", "short", "none"
    confidence: float  # 0-100, AI's overall confidence
    # Risk parameters (AI-controlled)
    lot_multiplier: float
    tp_multiplier: float
    sl_multiplier: float
    rr_ratio: float
    max_duration_minutes: int
    use_trailing_stop: bool
    trailing_activation: float
    risk_level: str
    # Feature overrides (AI-controlled)
    features_override: dict[str, bool]
    signal_weights_override: dict[str, float]
    # Analysis context
    market_analysis: MarketAnalysis
    market_regime: str
    session: str
    # Scores
    ai_score: float  # AI's own composite score
    strategy_score: float  # Traditional strategy score
    smart_learner_approved: bool
    # Fingerprint for learning
    fingerprint: MarketFingerprint | None
    # Advanced analysis
    confluence: ConfluenceResult | None = None
    entry_quality: EntryQuality | None = None
    # Explanation
    reasons: list[str] = field(default_factory=list)

    @property
    def reason_text(self) -> str:
        return " | ".join(self.reasons)

    @property
    def confluence_grade(self) -> str:
        return self.confluence.confluence_grade if self.confluence else "N/A"


@dataclass
class AIPositionDecision:
    """AI's decision about an open position."""
    action: str  # "hold", "close", "move_sl", "trail"
    new_sl: float | None
    reason: str
    urgency: float


def ai_evaluate_trade(
    df: pd.DataFrame,
    symbol: str,
    current_price: float,
    spread_pips: float | None,
    signals: IndicatorSignals,
    strategy_score: float,
    strategy_direction: str,
    confidence_score: float,
    active_signals: list[str],
    timestamp: datetime | None = None,
    config: Any = None,
) -> AITradeDecision:
    """Main AI decision function - evaluates whether to trade and with what parameters.

    This replaces the static decision logic. The AI brain considers:
    1. Deep market analysis (phase, trend, momentum, volatility, S/R)
    2. Historical pattern matching (memory + smart learner)
    3. Signal effectiveness for current conditions
    4. Risk/reward optimization
    5. Dynamic feature/threshold adjustments
    """
    memory = get_memory()
    base_lot = float(getattr(getattr(config, "risk", None), "lot_size", 0.01))
    if timestamp is None:
        timestamp = datetime.now(timezone.utc)

    # Step 0: Autonomous controller tick
    _autonomous_directives: dict = {}
    try:
        recent_trades = memory.get_recent_trades(20)
        recent_results = [t.get("result", "") for t in recent_trades if t.get("result") in ("tp", "sl", "timeout")]
        _session = _detect_session(timestamp)
        open_trades_snapshot = {}  # Will be populated from main loop if available
        _autonomous_directives = autonomous_tick(
            config=config,
            memory=memory,
            open_trades=open_trades_snapshot,
            recent_results=recent_results,
            session=_session,
        )
    except Exception as exc:
        logger.warning("Autonomous controller tick failed: %s", exc)
        on_error(str(exc))

    # Check if autonomous controller blocks trading
    if _autonomous_directives.get("allow_trade") is False:
        _block_reasons = _autonomous_directives.get("alerts", ["Otonom kontrolcu durdurdu"])
        return AITradeDecision(
            should_trade=False,
            direction="none",
            confidence=0.0,
            lot_multiplier=1.0,
            tp_multiplier=1.0,
            sl_multiplier=1.0,
            rr_ratio=2.0,
            max_duration_minutes=30,
            use_trailing_stop=False,
            trailing_activation=0.5,
            risk_level="defensive",
            features_override={},
            signal_weights_override={},
            market_analysis=analyze_market(df, symbol, current_price, spread_pips, timestamp),
            market_regime="neutral",
            session=_detect_session(timestamp),
            ai_score=0.0,
            strategy_score=strategy_score,
            smart_learner_approved=False,
            fingerprint=None,
            reasons=[f"OTONOM DURDURMA: {r}" for r in _block_reasons],
        )

    # Step 1: Deep market analysis
    analysis = analyze_market(df, symbol, current_price, spread_pips, timestamp)

    # Step 2: Detect session
    session = _detect_session(timestamp)

    # Step 3: Get market regime
    regime = detect_market_regime(df)
    regime_name = regime.name if hasattr(regime, 'name') else str(regime)

    # Step 4: Build smart learner fingerprint
    atr_series = calculate_atr(df)
    atr_value = float(atr_series.iloc[-1]) if not pd.isna(atr_series.iloc[-1]) else 0.0
    atr_mean = float(atr_series.rolling(50).mean().iloc[-1]) if len(atr_series) >= 50 else float(atr_series.mean())
    if pd.isna(atr_mean) or atr_mean <= 0:
        atr_mean = atr_value

    trend_strength = calculate_trend_strength(df)

    fingerprint = build_fingerprint(
        trend_strength=trend_strength,
        atr_value=atr_value,
        atr_mean=atr_mean if atr_mean > 0 else atr_value,
        rsi_value=signals.rsi_value,
        trade_direction=strategy_direction,
        active_signals=active_signals,
        timestamp=timestamp,
    )

    # Step 5: Get smart learner recommendation
    smart_rec = get_recommendation(fingerprint)

    # Step 5.5: Get historical trade intelligence for this condition
    # This is where the AI "reasons" about past trade outcomes
    exit_intel = memory.get_pattern_exit_intelligence(regime_name, session, strategy_direction)
    mfe_stats = memory.get_mfe_stats_for_condition(regime_name, session)
    historical_reasoning = _build_historical_reasoning(
        memory, regime_name, session, strategy_direction, smart_rec, exit_intel, mfe_stats,
    )

    # Step 6: Get learned optimal params for this condition
    optimal_params = memory.optimize_params_for_condition(regime_name, session)

    # Step 7: AI direction decision (multi-factor, now with historical reasoning)
    ai_direction, direction_confidence = _ai_determine_direction(
        analysis, strategy_direction, signals, smart_rec, historical_reasoning,
    )

    # Step 8: Calculate AI confidence score (with historical reasoning + advanced indicators)
    ai_confidence = _calculate_ai_confidence(
        analysis=analysis,
        strategy_score=strategy_score,
        confidence_score=confidence_score,
        smart_rec=smart_rec,
        direction_confidence=direction_confidence,
        optimal_params=optimal_params,
        memory=memory,
        regime_name=regime_name,
        session=session,
        historical_reasoning=historical_reasoning,
        signals=signals,
    )

    # Step 9: AI risk decision
    perf = memory.get_performance_summary()
    streak_type = perf.get("streak_type", "none")
    streak_count = perf.get("current_streak", 0)

    risk_decision = calculate_ai_risk(
        analysis=analysis,
        memory=memory,
        base_lot=base_lot,
        ai_confidence=ai_confidence,
        streak_type=streak_type,
        streak_count=streak_count,
    )

    # Step 10: Feature and signal weight overrides
    features_override = _get_feature_overrides(optimal_params, analysis)
    signal_weights = _get_signal_weight_overrides(optimal_params, analysis, memory, regime_name, session)

    # Step 10.5: Apply autonomous controller adjustments
    # Apply evolved parameters if available
    evolved = _autonomous_directives.get("evolved_params")
    if evolved and evolved.get("fitness", 0) > 30:
        # Blend evolved signal weights with AI-determined weights
        evolved_sw = evolved.get("signal_weights", {})
        for sig, ew in evolved_sw.items():
            if sig in signal_weights:
                signal_weights[sig] = signal_weights[sig] * 0.6 + ew * 0.4  # 60/40 blend
        logger.debug("AI Brain: Evolved params blended (fitness=%.1f)", evolved.get("fitness", 0))

    # Apply healer signal adjustments (suppress failing signals)
    healer_adj = _autonomous_directives.get("signal_adjustments", {})
    for sig, adj_mult in healer_adj.items():
        if sig in signal_weights:
            signal_weights[sig] *= adj_mult

    # Apply wealth manager lot multiplier
    autonomous_lot_mult = _autonomous_directives.get("lot_multiplier", 1.0)
    autonomous_confidence_boost = _autonomous_directives.get("confidence_boost", 0)
    autonomous_mode = _autonomous_directives.get("mode", "normal")

    # Step 10.6: Calculate multi-factor confluence
    confluence_result = None
    try:
        _trap_dir = "none"
        _trap_conf = 0.0
        if analysis.trap_analysis and analysis.trap_analysis.has_traps:
            _trap_dir = analysis.trap_analysis.recommended_direction
            _trap_conf = analysis.trap_analysis.trap_risk_score

        _flow_score = 0.0
        _poc_dir = "at"
        if analysis.order_flow:
            _flow_score = analysis.order_flow.flow_score
            _poc_dir = analysis.order_flow.volume_profile.price_vs_poc

        _candle_bull = False
        _candle_bear = False
        if analysis.pattern_analysis:
            for cp in analysis.pattern_analysis.candle_patterns:
                if cp.direction == "bullish" and cp.strength >= 60:
                    _candle_bull = True
                if cp.direction == "bearish" and cp.strength >= 60:
                    _candle_bear = True

        _at_support = analysis.support_resistance.price_position < 0.25
        _at_resistance = analysis.support_resistance.price_position > 0.75

        _is_high_session = session in ("london", "ny")

        if ai_direction in ("long", "short"):
            confluence_result = calculate_confluence(
                direction=ai_direction,
                trend_micro=analysis.trend.micro_trend,
                trend_short=analysis.trend.short_trend,
                trend_medium=analysis.trend.medium_trend,
                ema_alignment=analysis.trend.ema_alignment,
                rsi=analysis.momentum.rsi,
                stochastic_k=analysis.momentum.stochastic_k,
                momentum_score=analysis.momentum.momentum_score,
                rsi_divergence=analysis.momentum.rsi_divergence,
                volume_strength=analysis.liquidity.volume_strength,
                volume_trend=analysis.liquidity.volume_trend,
                flow_score=_flow_score,
                candle_pattern_bullish=_candle_bull,
                candle_pattern_bearish=_candle_bear,
                fvg_bullish=signals.fvg_bullish if hasattr(signals, 'fvg_bullish') else False,
                fvg_bearish=signals.fvg_bearish if hasattr(signals, 'fvg_bearish') else False,
                price_at_support=_at_support,
                price_at_resistance=_at_resistance,
                support_strength=analysis.support_resistance.support_strength,
                resistance_strength=analysis.support_resistance.resistance_strength,
                poc_direction=_poc_dir,
                volatility_regime=analysis.volatility.volatility_regime,
                squeeze_detected=analysis.volatility.squeeze_detected,
                market_phase=analysis.phase.phase,
                phase_confidence=analysis.phase.confidence,
                trap_direction=_trap_dir,
                trap_confidence=_trap_conf,
                is_high_session=_is_high_session,
                session_name=session,
                pattern_match_confidence=smart_rec.confidence,
                smart_learner_approved=smart_rec.should_trade,
            )
    except Exception as exc:
        logger.warning("Confluence calculation failed: %s", exc)

    # Step 11: Final trade decision
    reasons = []
    should_trade = True

    # AI confidence gate (with autonomous confidence boost)
    # Minimum 25 base - let other gates (smart learner, confluence) handle quality
    min_confidence = optimal_params.min_confidence if optimal_params.sample_count >= 5 else 25
    min_confidence = max(min_confidence, 20)  # Floor at 20
    min_confidence += autonomous_confidence_boost
    if ai_confidence < min_confidence:
        should_trade = False
        reasons.append(f"AI guven yetersiz ({ai_confidence:.0f} < {min_confidence})")

    # Direction check
    if ai_direction == "none":
        should_trade = False
        reasons.append("AI yon belirleyemedi")

    # Smart learner veto - need enough samples to be statistically meaningful.
    # Low sample counts (5-7) can produce false negatives that block good trades.
    if not smart_rec.should_trade and smart_rec.pattern_samples >= 10:
        should_trade = False
        reasons.append(f"Smart learner engelledi: {smart_rec.reason}")
    elif not smart_rec.should_trade and smart_rec.pattern_samples >= 5:
        # Soft warning only - reduce confidence but don't block
        ai_confidence = max(0, ai_confidence - 5)
        reasons.append(f"Smart learner uyarisi (yetersiz ornek): {smart_rec.reason}")
    elif smart_rec.should_trade:
        reasons.append(f"Smart learner onayladi (guven: {smart_rec.confidence:.0f})")

    # Active signals gate - never trade without at least one confirmed signal
    if not active_signals or len(active_signals) == 0:
        should_trade = False
        reasons.append("Aktif sinyal yok - islem reddedildi")

    # Market quality gate (raised threshold to filter out poor setups)
    if analysis.trade_quality < 20:
        should_trade = False
        reasons.append(f"Piyasa kalitesi dusuk ({analysis.trade_quality:.0f} < 20)")

    # Spread gate
    if analysis.liquidity.spread_quality == "extreme":
        should_trade = False
        reasons.append("Spread cok yuksek")

    # Volatility gate (only block extreme volatility with very low confidence)
    if analysis.volatility.volatility_regime == "extreme" and ai_confidence < 50:
        should_trade = False
        reasons.append("Asiri volatilite, yeterli guven yok")

    # Risk level gate (only block defensive with very low confidence)
    if risk_decision.risk_level == "defensive" and ai_confidence < 15:
        should_trade = False
        reasons.append("Defansif risk seviyesi, guven yetersiz")

    # Direction alignment - raised threshold to avoid counter-trend trades
    if should_trade and ai_direction != "none":
        if ai_direction == "long" and analysis.buy_score < 35:
            should_trade = False
            reasons.append(f"Long skor dusuk ({analysis.buy_score:.0f} < 35)")
        elif ai_direction == "short" and analysis.sell_score < 35:
            should_trade = False
            reasons.append(f"Short skor dusuk ({analysis.sell_score:.0f} < 35)")

    # Trend consistency gate - block trades against strong multi-timeframe trend
    if should_trade and ai_direction != "none":
        _trend = analysis.trend
        _opposing_trends = 0
        if ai_direction == "long":
            if _trend.micro_trend == "down":
                _opposing_trends += 1
            if _trend.short_trend == "down":
                _opposing_trends += 1
            if _trend.medium_trend == "down":
                _opposing_trends += 1
        elif ai_direction == "short":
            if _trend.micro_trend == "up":
                _opposing_trends += 1
            if _trend.short_trend == "up":
                _opposing_trends += 1
            if _trend.medium_trend == "up":
                _opposing_trends += 1
        if _opposing_trends >= 2:
            should_trade = False
            reasons.append(f"Trend karsi: {_opposing_trends}/3 timeframe islem yonune karsi")

    # === Trap safety gate (relaxed to avoid blocking good trades) ===
    if should_trade and analysis.trap_analysis:
        trap = analysis.trap_analysis
        # Block only on very confident whipsaw (market chaos)
        if any(t.trap_type == "whipsaw" and t.confidence >= 80 for t in trap.traps_detected):
            should_trade = False
            reasons.append("Whipsaw tespit edildi - piyasa kaosu")
        # Block only when trap risk is very high and contradicts direction
        elif trap.recommended_direction != "none":
            if (ai_direction == "long" and trap.recommended_direction == "short" and trap.trap_risk_score > 65):
                should_trade = False
                reasons.append(f"Tuzak analizi: Ayri yon ({trap.trap_risk_score:.0f} risk)")
            elif (ai_direction == "short" and trap.recommended_direction == "long" and trap.trap_risk_score > 65):
                should_trade = False
                reasons.append(f"Tuzak analizi: Ayri yon ({trap.trap_risk_score:.0f} risk)")

    # === Confluence gate (strict - D and F grades consistently lose money) ===
    if should_trade and confluence_result:
        if confluence_result.confluence_grade == "F":
            should_trade = False
            reasons.append(f"Confluence yetersiz: {confluence_result.confluence_grade} ({confluence_result.aligned_factors}/{len(confluence_result.factors)} uyumlu)")
        elif confluence_result.confluence_grade == "D":
            should_trade = False
            reasons.append(f"Confluence D seviyesi yetersiz: {confluence_result.aligned_factors} uyumlu, {confluence_result.opposing_factors} karsi - ENGELLENDI")
        else:
            # High confluence bonus: boost confidence for A/A+ grades
            if confluence_result.confluence_grade in ("A+", "A"):
                ai_confidence = min(100, ai_confidence + 8)
                reasons.append(
                    f"YUKSEK Confluence: {confluence_result.confluence_grade} "
                    f"({confluence_result.aligned_factors} uyumlu) -> guven +8"
                )
            elif confluence_result.confluence_grade == "B":
                ai_confidence = min(100, ai_confidence + 3)
                reasons.append(
                    f"Iyi Confluence: {confluence_result.confluence_grade} "
                    f"({confluence_result.aligned_factors} uyumlu) -> guven +3"
                )
            else:
                reasons.append(
                    f"Confluence: {confluence_result.confluence_grade} "
                    f"({confluence_result.aligned_factors} uyumlu, "
                    f"{confluence_result.opposing_factors} karsi)"
                )

    # Historical win rate gate - block only with strong statistical evidence
    if historical_reasoning.get("has_data"):
        _hr_dir_wr = historical_reasoning.get("direction_win_rate", 0.5)
        _hr_samples = historical_reasoning.get("sample_count", 0)
        if _hr_samples >= 10 and _hr_dir_wr < 0.20:
            # Only block with 10+ samples AND very poor (<20%) win rate
            should_trade = False
            reasons.append(
                f"Gecmis veri engeli: Bu kosulda %{_hr_dir_wr*100:.0f} basari "
                f"({_hr_samples} islem) - cok dusuk"
            )
        elif _hr_samples >= 5 and _hr_dir_wr < 0.25:
            # Soft warning: reduce confidence but don't block
            ai_confidence = max(0, ai_confidence - 5)
            reasons.append(
                f"Gecmis veri uyarisi: Bu kosulda %{_hr_dir_wr*100:.0f} basari "
                f"({_hr_samples} islem) - dikkat"
            )

    # Add historical lessons to reasons for transparency
    if historical_reasoning.get("has_data") and historical_reasoning.get("lessons"):
        for lesson in historical_reasoning["lessons"][:3]:  # Max 3 lessons
            reasons.append(f"GECMIS DERS: {lesson}")

    if should_trade:
        reasons.append(
            f"AI ONAYLADI: {ai_direction.upper()} | "
            f"Guven: {ai_confidence:.0f} | "
            f"Risk: {risk_decision.risk_level} | "
            f"Faz: {analysis.phase.phase} | "
            f"Kalite: {analysis.trade_quality:.0f}"
        )

    # Calculate AI composite score (enhanced with confluence)
    confluence_boost = 0.0
    if confluence_result and confluence_result.is_high_confluence:
        confluence_boost = confluence_result.total_confluence * 0.1
    ai_score = _calculate_ai_score(
        ai_confidence, analysis.trade_quality,
        direction_confidence, smart_rec.confidence
    ) + confluence_boost

    # Apply autonomous lot multiplier from wealth manager
    final_lot_mult = risk_decision.lot_multiplier * autonomous_lot_mult

    # Add autonomous mode to reasons
    if autonomous_mode != "normal":
        reasons.append(f"Otonom mod: {autonomous_mode.upper()}")

    # === NEW: Evaluate entry quality (only if we're going to trade) ===
    entry_result = None
    if should_trade and ai_direction in ("long", "short"):
        try:
            # Estimate TP/SL from ATR for entry quality check
            _atr = atr_value if atr_value > 0 else 1.0
            _tp_dist = _atr * risk_decision.tp_multiplier * risk_decision.rr_ratio
            _sl_dist = _atr * risk_decision.sl_multiplier
            if ai_direction == "long":
                _est_tp = current_price + _tp_dist
                _est_sl = current_price - _sl_dist
            else:
                _est_tp = current_price - _tp_dist
                _est_sl = current_price + _sl_dist

            entry_result = evaluate_entry_quality(
                df=df,
                direction=ai_direction,
                current_price=current_price,
                tp_price=_est_tp,
                sl_price=_est_sl,
                spread_pips=spread_pips,
                symbol=symbol,
            )

            if entry_result.score < 20:
                should_trade = False
                reasons.append(f"Giris kalitesi cok dusuk ({entry_result.score:.0f})")
            elif entry_result.wait_for_pullback and entry_result.score < 35:
                should_trade = False
                reasons.append(f"Pullback beklenmeli ({entry_result.expected_pullback_level:.2f})")
            elif entry_result.rr_at_entry < 1.3:
                should_trade = False
                reasons.append(f"R:R giris noktasinda yetersiz ({entry_result.rr_at_entry:.1f})")
            else:
                # High quality entry bonus
                if entry_result.score >= 75 and entry_result.entry_zone == "optimal":
                    ai_confidence = min(100, ai_confidence + 5)
                    reasons.append(f"OPTIMAL Giris: {entry_result.entry_zone} ({entry_result.score:.0f}) R:R={entry_result.rr_at_entry:.1f} -> guven +5")
                else:
                    reasons.append(f"Giris: {entry_result.entry_zone} ({entry_result.score:.0f}) R:R={entry_result.rr_at_entry:.1f}")
        except Exception as exc:
            logger.warning("Entry quality evaluation failed: %s", exc)

    # Apply backtest lessons if available - now actually modifies trade parameters
    bt_lessons = _apply_backtest_lessons(memory, regime_name, session, ai_direction)
    if bt_lessons.get("has_lessons"):
        bt_samples = bt_lessons.get("sample_count", 0)

        # Apply backtest TP/SL multiplier recommendations (only with enough data)
        if bt_samples >= 5:
            bt_tp_mult = bt_lessons.get("recommended_tp_mult", 1.0)
            bt_sl_mult = bt_lessons.get("recommended_sl_mult", 1.0)
            if bt_tp_mult != 1.0:
                risk_decision = calculate_ai_risk(
                    analysis=analysis,
                    memory=memory,
                    base_lot=base_lot,
                    ai_confidence=ai_confidence,
                    streak_type=streak_type,
                    streak_count=streak_count,
                )
                # Blend backtest recommendation with AI risk decision
                risk_decision = replace(
                    risk_decision,
                    tp_multiplier=risk_decision.tp_multiplier * 0.6 + bt_tp_mult * 0.4,
                    sl_multiplier=risk_decision.sl_multiplier * 0.6 + bt_sl_mult * 0.4,
                )
                reasons.append(f"BT TP/SL ayar: TP x{bt_tp_mult:.2f}, SL x{bt_sl_mult:.2f}")

            # Use backtest win rate to adjust confidence
            bt_wr = bt_lessons.get("win_rate", 0.5)
            if bt_wr >= 0.6:
                ai_confidence = min(100, ai_confidence + 5)
                reasons.append(f"BT basari yuksek: %{bt_wr*100:.0f} -> guven +5")
            elif bt_wr < 0.35:
                ai_confidence = max(0, ai_confidence - 8)
                reasons.append(f"BT basari dusuk: %{bt_wr*100:.0f} -> guven -8")

        for note in bt_lessons.get("notes", [])[:2]:
            reasons.append(f"BT DERS: {note}")

    _final_decision = AITradeDecision(
        should_trade=should_trade,
        direction=ai_direction,
        confidence=round(ai_confidence, 1),
        lot_multiplier=final_lot_mult,
        tp_multiplier=risk_decision.tp_multiplier,
        sl_multiplier=risk_decision.sl_multiplier,
        rr_ratio=risk_decision.rr_ratio,
        max_duration_minutes=risk_decision.max_duration_minutes,
        use_trailing_stop=risk_decision.use_trailing_stop,
        trailing_activation=risk_decision.trailing_stop_activation,
        risk_level=risk_decision.risk_level,
        features_override=features_override,
        signal_weights_override=signal_weights,
        market_analysis=analysis,
        market_regime=regime_name,
        session=session,
        ai_score=round(min(ai_score, 100), 1),
        strategy_score=strategy_score,
        smart_learner_approved=smart_rec.should_trade,
        fingerprint=fingerprint,
        confluence=confluence_result,
        entry_quality=entry_result,
        reasons=reasons,
    )

    # Record to trade journal for post-analysis
    try:
        _record_trade_journal(_final_decision, regime_name, session, historical_reasoning)
    except Exception:
        pass

    return _final_decision


def ai_evaluate_position(
    open_trade: dict,
    df: pd.DataFrame,
    symbol: str,
    current_price: float,
    spread_pips: float | None,
    elapsed_minutes: float,
    ai_decision: AITradeDecision | None = None,
) -> AIPositionDecision:
    """AI evaluates an open position and decides what to do.

    Now uses historical trade data (MFE patterns, exit intelligence) to make
    smarter position management decisions. This is the core fix for:
    - Missing TP opportunities (profit decay detection)
    - Not closing in profit before SL hits (pattern-based early exit)
    - Not learning from past trades (using MFE data from memory)
    """
    memory = get_memory()
    analysis = analyze_market(df, symbol, current_price, spread_pips)

    max_duration = 30
    use_trailing = True
    trailing_activation = 0.5

    if ai_decision:
        max_duration = ai_decision.max_duration_minutes
        use_trailing = ai_decision.use_trailing_stop
        trailing_activation = ai_decision.trailing_activation

    # ---- NEW: Get historical exit intelligence ----
    exit_intelligence = None
    try:
        regime = open_trade.get("regime", "neutral")
        session = open_trade.get("session", "unknown")
        direction = open_trade.get("type", "long")

        # Source 1: AI Memory pattern exit data
        memory_exit = memory.get_pattern_exit_intelligence(regime, session, direction)

        # Source 2: Smart Learner fingerprint-based exit data
        fp_key = open_trade.get("fingerprint_key")
        learner_exit = {}
        if fp_key:
            parts = fp_key.split("|")
            if len(parts) >= 6:
                fp = MarketFingerprint(
                    trend=parts[0], volatility=parts[1], rsi_zone=parts[2],
                    session=parts[3], direction=parts[4], signal_combo=parts[5],
                )
                learner_exit = get_exit_recommendation(fp)

        # Merge intelligence from both sources (prefer the more data-rich one)
        if memory_exit.get("has_data") and learner_exit.get("has_data"):
            # Both have data - blend them
            m_samples = memory_exit.get("sample_count", 0)
            l_samples = learner_exit.get("samples", 0)
            total = m_samples + l_samples
            m_weight = m_samples / total if total > 0 else 0.5
            l_weight = l_samples / total if total > 0 else 0.5

            exit_intelligence = {
                "has_data": True,
                "recommended_trail_activation": (
                    memory_exit["recommended_trail_activation"] * m_weight
                    + learner_exit["recommended_trail_activation"] * l_weight
                ),
                "recommended_profit_lock_pct": (
                    memory_exit["recommended_profit_lock_pct"] * m_weight
                    + learner_exit["recommended_profit_lock"] * l_weight
                ),
                "tp_miss_rate": max(
                    memory_exit.get("tp_miss_rate", 0),
                    learner_exit.get("tp_miss_rate", 0),
                ),
                "aggressive_protection": (
                    memory_exit.get("aggressive_protection", False)
                    or learner_exit.get("aggressive_protection", False)
                ),
            }
        elif memory_exit.get("has_data"):
            exit_intelligence = memory_exit
        elif learner_exit.get("has_data"):
            exit_intelligence = {
                "has_data": True,
                "recommended_trail_activation": learner_exit["recommended_trail_activation"],
                "recommended_profit_lock_pct": learner_exit["recommended_profit_lock"],
                "tp_miss_rate": learner_exit.get("tp_miss_rate", 0),
                "aggressive_protection": learner_exit.get("aggressive_protection", False),
            }

        if exit_intelligence and exit_intelligence.get("has_data"):
            logger.debug(
                "AI Brain: Exit intelligence for %s|%s|%s: trail_act=%.2f, lock=%.2f, tp_miss=%.2f, aggressive=%s",
                regime, session, direction,
                exit_intelligence.get("recommended_trail_activation", 0),
                exit_intelligence.get("recommended_profit_lock_pct", 0),
                exit_intelligence.get("tp_miss_rate", 0),
                exit_intelligence.get("aggressive_protection", False),
            )
    except Exception as exc:
        logger.warning("Exit intelligence lookup failed: %s", exc)
        exit_intelligence = None

    action = evaluate_position(
        open_trade=open_trade,
        current_price=current_price,
        analysis=analysis,
        elapsed_minutes=elapsed_minutes,
        max_duration_minutes=max_duration,
        use_trailing=use_trailing,
        trailing_activation=trailing_activation,
        exit_intelligence=exit_intelligence,
    )

    return AIPositionDecision(
        action=action.action,
        new_sl=action.new_sl,
        reason=action.reason,
        urgency=action.urgency,
    )


def ai_record_trade_outcome(
    trade_data: dict,
    result: str,
    profit_pips: float,
    duration_minutes: float,
    analysis: MarketAnalysis | None = None,
) -> None:
    """Record trade outcome for AI learning.

    Now includes MFE/MAE data for pattern-based exit learning.
    """
    memory = get_memory()

    session = _detect_session(
        datetime.fromisoformat(trade_data.get("open_time", datetime.now(timezone.utc).isoformat()))
    )

    # Extract MFE/MAE from trade lifecycle tracking
    peak_progress = trade_data.get("peak_progress", 0.0)
    peak_profit_pips = trade_data.get("peak_profit_pips", 0.0)
    max_adverse = trade_data.get("max_adverse_excursion", 0.0)

    record = TradeRecord(
        timestamp=datetime.now(timezone.utc).isoformat(),
        symbol=trade_data.get("symbol", ""),
        direction=trade_data.get("type", ""),
        entry_price=trade_data.get("open_price", 0.0),
        tp_price=trade_data.get("tp", 0.0),
        sl_price=trade_data.get("sl", 0.0),
        lot_size=trade_data.get("lot_size", 0.0),
        result=result,
        profit_pips=profit_pips,
        duration_minutes=duration_minutes,
        trend_strength=trade_data.get("trend_strength", 50.0),
        atr_value=trade_data.get("atr", 0.0),
        atr_mean=trade_data.get("atr_mean", 0.0),
        rsi_value=trade_data.get("rsi_value", 50.0),
        volume_strength=trade_data.get("volume_strength", 1.0),
        spread_pips=trade_data.get("spread_pips", 0.0),
        regime=trade_data.get("regime", "neutral"),
        session=session,
        active_signals=trade_data.get("active_signal_names", []),
        confidence_score=trade_data.get("confidence_score", 0.0),
        total_score=trade_data.get("total_score", 0.0),
        tp_score=trade_data.get("tp_score", 0.0),
        ai_confidence=trade_data.get("ai_confidence", 0.0),
        ai_lot_multiplier=trade_data.get("ai_lot_multiplier", 1.0),
        ai_tp_multiplier=trade_data.get("ai_tp_multiplier", 1.0),
        ai_sl_multiplier=trade_data.get("ai_sl_multiplier", 1.0),
        max_favorable_excursion=peak_progress,
        max_adverse_excursion=max_adverse,
        peak_profit_pips=peak_profit_pips,
    )

    memory.record_trade(record)
    logger.info(
        "AI Brain: Trade sonucu kaydedildi [%s] %s | Kar: %.1f pip | Sure: %.1f dk | MFE: %.1f%% | Zirve: %.1f pip",
        record.symbol, result, profit_pips, duration_minutes,
        peak_progress * 100, peak_profit_pips,
    )

    # Notify autonomous controller
    try:
        on_trade_completed(result, profit_pips, session)
    except Exception as exc:
        logger.warning("Autonomous controller notification failed: %s", exc)

    # Trigger optimization if enough new data
    perf = memory.get_performance_summary()
    total = perf.get("total_trades", 0)
    if total > 0 and total % 10 == 0:
        _run_periodic_optimization(memory)


def ai_get_dashboard_info() -> dict[str, Any]:
    """Get AI brain status for dashboard display."""
    memory = get_memory()
    perf = memory.get_performance_summary()
    recent_wr = memory.get_recent_win_rate(20)

    info = {
        "ai_active": True,
        "total_trades": perf.get("total_trades", 0),
        "total_tp": perf.get("total_tp", 0),
        "total_sl": perf.get("total_sl", 0),
        "total_profit_pips": round(perf.get("total_profit_pips", 0.0), 1),
        "recent_win_rate": round(recent_wr * 100, 1),
        "best_streak": perf.get("best_streak", 0),
        "worst_streak": perf.get("worst_streak", 0),
        "current_streak": perf.get("current_streak", 0),
        "streak_type": perf.get("streak_type", "none"),
    }

    # Add autonomous status
    try:
        autonomous = get_autonomous_status()
        info["autonomous_mode"] = autonomous.get("mode", "unknown")
        info["autonomous_uptime"] = autonomous.get("uptime_hours", 0)
        info["circuit_breaker"] = autonomous.get("circuit_breaker", False)

        wealth = autonomous.get("wealth", {})
        info["today_profit_pips"] = wealth.get("today_profit_pips", 0)
        info["drawdown_level"] = wealth.get("drawdown_level", 0)
        info["drawdown_name"] = wealth.get("drawdown_name", "Normal")
        info["compound_level"] = wealth.get("compound_level", 0)
        info["wealth_lot_mult"] = wealth.get("lot_multiplier", 1.0)

        evolver = autonomous.get("evolver", {})
        info["evolution_gen"] = evolver.get("generation", 0)
        info["best_fitness"] = evolver.get("best_fitness", 0)

        healer = autonomous.get("healer", {})
        info["total_fixes"] = healer.get("total_fixes", 0)
        info["total_issues"] = healer.get("total_issues", 0)
    except Exception:
        info["autonomous_mode"] = "error"

    return info


# ============================================================================
# Internal AI decision functions
# ============================================================================

def _ai_determine_direction(
    analysis: MarketAnalysis,
    strategy_direction: str,
    signals: IndicatorSignals,
    smart_rec: Any,
    historical_reasoning: dict | None = None,
) -> tuple[str, float]:
    """AI determines trade direction using multiple factors (no EMA dependency).

    Now includes historical reasoning from past trade outcomes.
    Returns (direction, confidence).
    """
    scores = {"long": 0.0, "short": 0.0}
    hr = historical_reasoning or {}

    # Factor 1: Market analysis direction (weight: 25%)
    if analysis.recommended_direction == "long":
        scores["long"] += analysis.buy_score * 0.25
    elif analysis.recommended_direction == "short":
        scores["short"] += analysis.sell_score * 0.25
    else:
        scores["long"] += analysis.buy_score * 0.12
        scores["short"] += analysis.sell_score * 0.12

    # Factor 2: Traditional strategy direction (weight: 20%)
    if strategy_direction == "long":
        scores["long"] += 20
    elif strategy_direction == "short":
        scores["short"] += 20

    # Factor 3: Multi-timeframe trend (weight: 25%)
    trend = analysis.trend
    trend_points = {"long": 0.0, "short": 0.0}

    if trend.micro_trend == "up":
        trend_points["long"] += 10
    elif trend.micro_trend == "down":
        trend_points["short"] += 10

    if trend.short_trend == "up":
        trend_points["long"] += 9
    elif trend.short_trend == "down":
        trend_points["short"] += 9

    if trend.medium_trend == "up":
        trend_points["long"] += 6
    elif trend.medium_trend == "down":
        trend_points["short"] += 6

    scores["long"] += trend_points["long"]
    scores["short"] += trend_points["short"]

    # Factor 4: Momentum + RSI divergence (weight: 20%)
    mom = analysis.momentum
    if mom.momentum_score > 15:
        scores["long"] += min(mom.momentum_score * 0.20, 20)
    elif mom.momentum_score < -15:
        scores["short"] += min(abs(mom.momentum_score) * 0.20, 20)

    if mom.rsi_divergence == "bullish_div":
        scores["long"] += 10
    elif mom.rsi_divergence == "bearish_div":
        scores["short"] += 10

    # Factor 5: Market phase (weight: 5%)
    phase = analysis.phase.phase
    if phase == "markup":
        scores["long"] += 5
    elif phase == "markdown":
        scores["short"] += 5
    elif phase == "accumulation":
        scores["long"] += 3
    elif phase == "distribution":
        scores["short"] += 3

    # Factor 6: Smart learner direction preference (weight: 8% - increased)
    # Stronger weight when we have reliable data
    if smart_rec.should_trade and smart_rec.confidence > 50:
        _sl_boost = 5
        if smart_rec.pattern_samples >= 10:
            _sl_boost = 8  # More data = more trust
        elif smart_rec.pattern_samples >= 5:
            _sl_boost = 6
        if strategy_direction in ("long", "short"):
            scores[strategy_direction] += _sl_boost
    elif not smart_rec.should_trade and smart_rec.pattern_samples >= 5:
        # Pattern has negative history - penalize this direction
        if strategy_direction in ("long", "short"):
            scores[strategy_direction] -= 5

    # Factor 6.5: HISTORICAL REASONING (ENHANCED - weight: 20%)
    # Use past trade outcomes to guide direction decisions MORE aggressively
    if hr.get("has_data"):
        _hr_win_rate = hr.get("condition_win_rate", 0.5)
        _hr_direction_wr = hr.get("direction_win_rate", 0.5)
        _hr_samples = hr.get("sample_count", 0)

        if _hr_samples >= 3:  # Lowered from 5: start learning earlier
            # If this direction historically wins well, boost it strongly
            if _hr_direction_wr >= 0.55 and strategy_direction in ("long", "short"):
                boost = min((_hr_direction_wr - 0.45) * 55, 25)  # Up to 25 points (increased from 20)
                scores[strategy_direction] += boost
            # If this direction historically loses, penalize it strongly
            elif _hr_direction_wr < 0.40 and strategy_direction in ("long", "short"):
                penalty = min((0.5 - _hr_direction_wr) * 40, 20)  # Up to 20 points (increased from 15)
                scores[strategy_direction] -= penalty

            # If this overall condition is bad, reduce both
            if _hr_win_rate < 0.35 and _hr_samples >= 5:
                scores["long"] *= 0.75
                scores["short"] *= 0.75

        # NEW: Learn from best/worst signals in this condition
        best_sigs = hr.get("best_signals", [])
        worst_sigs = hr.get("worst_signals", [])
        if best_sigs and strategy_direction in ("long", "short"):
            # Check how many of our active signals are historically good
            active_set = set(s.lower() for s in (signals.fvg and ["fvg"] or [])
                            + (signals.stochastic and ["stochastic"] or [])
                            + (signals.bollinger and ["bollinger"] or [])
                            + (signals.volume and ["volume"] or [])
                            + (signals.breakout and ["breakout"] or []))
            good_overlap = len(active_set & set(best_sigs))
            bad_overlap = len(active_set & set(worst_sigs))
            scores[strategy_direction] += good_overlap * 3  # +3 per good signal
            scores[strategy_direction] -= bad_overlap * 4   # -4 per bad signal

    # Factor 7: Trap analysis direction (weight: 8%)
    if analysis.trap_analysis and analysis.trap_analysis.has_traps:
        trap_dir = analysis.trap_analysis.recommended_direction
        if trap_dir == "long":
            scores["long"] += 8
        elif trap_dir == "short":
            scores["short"] += 8

    # Factor 8: Order flow bias (weight: 7%)
    if analysis.order_flow:
        flow = analysis.order_flow
        if flow.flow_score > 20:
            scores["long"] += min(flow.flow_score * 0.07, 7)
        elif flow.flow_score < -20:
            scores["short"] += min(abs(flow.flow_score) * 0.07, 7)
        # Institutional bias
        if flow.institutional_bias == "bullish" and flow.institutional_confidence > 50:
            scores["long"] += 5
        elif flow.institutional_bias == "bearish" and flow.institutional_confidence > 50:
            scores["short"] += 5

    # Factor 9: Pattern analysis direction (weight: 6%)
    if analysis.pattern_analysis:
        pat = analysis.pattern_analysis
        if pat.pattern_direction == "long":
            scores["long"] += 6
        elif pat.pattern_direction == "short":
            scores["short"] += 6
        # Market structure
        if pat.current_structure == "bullish":
            scores["long"] += 3
        elif pat.current_structure == "bearish":
            scores["short"] += 3

    # === NEW ADVANCED INDICATOR FACTORS ===

    # Factor 10: Ichimoku Cloud confluence (weight: 12%) - HIGH VALUE
    if signals.ichimoku_above_cloud and signals.ichimoku_cloud_bullish:
        scores["long"] += 8
    elif signals.ichimoku_below_cloud and not signals.ichimoku_cloud_bullish:
        scores["short"] += 8
    elif signals.ichimoku_above_cloud:
        scores["long"] += 4
    elif signals.ichimoku_below_cloud:
        scores["short"] += 4
    # TK Cross is a strong entry trigger
    if signals.ichimoku_tk_cross_bull:
        scores["long"] += 5
    elif signals.ichimoku_tk_cross_bear:
        scores["short"] += 5

    # Factor 11: OBV divergence (weight: 10%) - VERY predictive
    if signals.obv_divergence_bull:
        scores["long"] += 10  # Smart money accumulating
    elif signals.obv_divergence_bear:
        scores["short"] += 10  # Smart money distributing
    elif signals.obv_trend_up:
        scores["long"] += 3
    elif signals.obv_trend_down:
        scores["short"] += 3

    # Factor 12: Reversal candlestick patterns (weight: 8%)
    if signals.bullish_engulfing or signals.morning_star:
        scores["long"] += 6
    elif signals.bearish_engulfing or signals.evening_star:
        scores["short"] += 6
    if signals.bullish_pin_bar:
        scores["long"] += 4
    elif signals.bearish_pin_bar:
        scores["short"] += 4

    # Factor 13: EMA200 position (weight: 5%) - Long-term trend
    if signals.price_vs_ema200 > 0.3:
        scores["long"] += 5
    elif signals.price_vs_ema200 > 0:
        scores["long"] += 2
    elif signals.price_vs_ema200 < -0.3:
        scores["short"] += 5
    elif signals.price_vs_ema200 < 0:
        scores["short"] += 2

    # Factor 14: Williams %R extreme zones (weight: 4%)
    if signals.williams_oversold:
        scores["long"] += 4
    elif signals.williams_overbought:
        scores["short"] += 4

    # Determine direction with adaptive threshold
    long_score = scores["long"]
    short_score = scores["short"]
    total = long_score + short_score
    if total == 0:
        return "none", 0.0

    # Count strong directional signals for adaptive threshold
    _strong_signals = 0
    if signals.ichimoku_above_cloud or signals.ichimoku_below_cloud:
        _strong_signals += 1
    if signals.obv_divergence_bull or signals.obv_divergence_bear:
        _strong_signals += 1
    if signals.adx_strong_trend:
        _strong_signals += 1
    if signals.macd_signal_cross != 0:
        _strong_signals += 1
    if signals.bullish_engulfing or signals.bearish_engulfing or signals.morning_star or signals.evening_star:
        _strong_signals += 1

    # Adaptive confidence threshold:
    # With strong signal support, accept slightly lower threshold
    # Without strong signals, require clearer directional consensus
    if _strong_signals >= 3:
        _min_confidence = 50  # Strong multi-signal confirmation
    elif _strong_signals >= 2:
        _min_confidence = 52
    elif _strong_signals >= 1:
        _min_confidence = 54
    else:
        _min_confidence = 56  # No strong signals -> require clear dominance

    if long_score > short_score:
        confidence = (long_score / total) * 100
        if confidence < _min_confidence:
            return "none", confidence
        return "long", confidence
    elif short_score > long_score:
        confidence = (short_score / total) * 100
        if confidence < _min_confidence:
            return "none", confidence
        return "short", confidence
    else:
        return "none", 50.0


def _calculate_ai_confidence(
    analysis: MarketAnalysis,
    strategy_score: float,
    confidence_score: float,
    smart_rec: Any,
    direction_confidence: float,
    optimal_params: OptimizedParams,
    memory: AIMemory,
    regime_name: str,
    session: str,
    historical_reasoning: dict | None = None,
    signals: IndicatorSignals | None = None,
) -> float:
    """Calculate AI's overall confidence score (0-100).

    Now includes historical reasoning adjustment for smarter confidence.
    """
    components = []
    hr = historical_reasoning or {}

    # 1. Market quality (weight: 18%)
    components.append(analysis.trade_quality * 0.18)

    # 2. Direction confidence (weight: 18%)
    components.append(direction_confidence * 0.18)

    # 3. Smart learner confidence (weight: 20%)
    # Higher weight for smart learner when it has good data
    sl_weight = 0.20
    if smart_rec.pattern_samples >= 10:
        sl_weight = 0.25  # Trust pattern data more with 10+ samples
    elif smart_rec.pattern_samples >= 5:
        sl_weight = 0.22
    components.append(smart_rec.confidence * sl_weight)

    # 4. Traditional confidence (weight: 12%, boosted to 20% during cold start)
    # When no AI trade history exists, traditional signals are the most
    # reliable data available - give them more weight.
    perf_summary = memory.get_performance_summary()
    _total_trades = perf_summary.get("total_trades", 0)
    _cold_start = _total_trades < 3
    trad_weight = 0.20 if _cold_start else 0.12
    components.append(min(confidence_score, 100) * trad_weight)

    # 5. Recent performance (weight: 10%, reduced to 5% during cold start)
    recent_wr = memory.get_recent_win_rate(20)
    if _total_trades == 0:
        recent_wr = 0.65  # Mildly optimistic to allow initial trades for learning
    perf_weight = 0.05 if _cold_start else 0.10
    components.append(recent_wr * 100 * perf_weight)

    # 6. Regime familiarity (weight: 10%, reduced to 5% during cold start)
    regime_stats = memory.get_regime_stats(regime_name)
    regime_weight = 0.05 if _cold_start else 0.10
    if regime_stats and regime_stats.get("total_trades", 0) >= 10:
        regime_wr = regime_stats.get("tp_count", 0) / regime_stats["total_trades"]
        components.append(regime_wr * 100 * regime_weight)
    else:
        # Neutral default (55) instead of pessimistic (40)
        components.append(55 * regime_weight)

    # 7. Historical reasoning bonus/penalty (BALANCED - weight: up to ±15)
    # Scale penalty by sample count to avoid over-punishing with few trades.
    hr_adjustment = 0.0
    _hr_samples = hr.get("sample_count", 0)
    if hr.get("has_data") and _hr_samples >= 5:  # Need 5+ samples for any penalty
        # Scale factor: small samples → small adjustment, large samples → full adjustment
        _sample_scale = min(1.0, _hr_samples / 20)  # Reaches full weight at 20 samples
        hr_adjustment = hr.get("confidence_adjustment", 0.0) * _sample_scale

        # If TP miss rate is high, reduce confidence
        _tp_miss = hr.get("tp_miss_rate", 0)
        if _tp_miss > 0.20:
            hr_adjustment -= 4 * _sample_scale
        elif _tp_miss > 0.10:
            hr_adjustment -= 2 * _sample_scale

        # If condition has high average MFE but low win rate, trades reach TP vicinity
        # but don't close in profit - this is an exit problem, not entry problem
        _avg_mfe = hr.get("avg_mfe", 0)
        _cond_wr = hr.get("condition_win_rate", 0.5)
        if _avg_mfe > 0.5 and _cond_wr < 0.5:
            hr_adjustment += 5  # Entry is OK, exit needs aggressive management

        # Direction-specific win rate affects confidence (scaled by sample count)
        _dir_wr = hr.get("direction_win_rate", 0.5)
        if _hr_samples >= 8:
            if _dir_wr >= 0.65:
                hr_adjustment += min((_dir_wr - 0.5) * 40, 10)  # Up to +10
            elif _dir_wr < 0.30:
                hr_adjustment -= min((0.5 - _dir_wr) * 30, 10)  # Up to -10

        # If aggressive protection is needed, slightly boost confidence
        # (the exit strategy will handle it, so entry is fine)
        if hr.get("aggressive_protection_needed"):
            hr_adjustment += 2

        # Cap the adjustment at ±15 to prevent single factor from dominating
        hr_adjustment = max(-15, min(15, hr_adjustment))

    # 8. Volatility penalty
    vol_penalty = 0
    if analysis.volatility.volatility_regime == "extreme":
        vol_penalty = 10
    elif analysis.volatility.volatility_regime == "high":
        vol_penalty = 3

    # 9. Spread penalty
    spread_penalty = 0
    if analysis.liquidity.spread_quality == "extreme":
        spread_penalty = 7
    elif analysis.liquidity.spread_quality == "wide":
        spread_penalty = 3

    # 10. Trap risk penalty
    trap_penalty = 0
    if analysis.trap_analysis:
        if analysis.trap_analysis.trap_risk_score > 70:
            trap_penalty = 7
        elif analysis.trap_analysis.trap_risk_score > 40:
            trap_penalty = 3

    # 11. Order flow bonus
    flow_bonus = 0
    if analysis.order_flow:
        if analysis.order_flow.institutional_confidence > 60:
            flow_bonus += 5
        if abs(analysis.order_flow.flow_score) > 30:
            flow_bonus += 3

    # 12. Pattern bonus
    pattern_bonus = 0
    if analysis.pattern_analysis:
        if analysis.pattern_analysis.current_structure in ("bullish", "bearish"):
            pattern_bonus += 4
        if analysis.pattern_analysis.at_demand_zone or analysis.pattern_analysis.at_supply_zone:
            pattern_bonus += 5

    # 13. Advanced indicator confluence bonus (NEW)
    advanced_bonus = 0
    # Ichimoku Cloud alignment
    if (strategy_score > 0 and (
        (signals.ichimoku_above_cloud and signals.ichimoku_cloud_bullish) or
        (signals.ichimoku_below_cloud and not signals.ichimoku_cloud_bullish)
    )):
        advanced_bonus += 5
    # TK Cross entry signal
    if signals.ichimoku_tk_cross_bull or signals.ichimoku_tk_cross_bear:
        advanced_bonus += 3
    # OBV divergence (strongest predictive signal)
    if signals.obv_divergence_bull or signals.obv_divergence_bear:
        advanced_bonus += 6
    # Reversal pattern
    if (signals.bullish_engulfing or signals.bearish_engulfing or
        signals.morning_star or signals.evening_star):
        advanced_bonus += 4
    # Pin bar
    if signals.bullish_pin_bar or signals.bearish_pin_bar:
        advanced_bonus += 2

    total = (
        sum(components)
        + hr_adjustment
        - vol_penalty - spread_penalty - trap_penalty
        + flow_bonus + pattern_bonus + advanced_bonus
    )
    result = max(0, min(100, total))

    # Log component breakdown for diagnosis when confidence is low
    if result < 50:
        logger.info(
            "AI Confidence breakdown: total=%.0f | "
            "mkt_q=%.1f dir=%.1f smart=%.1f trad=%.1f perf=%.1f regime=%.1f | "
            "hr=%.1f vol=-%d spr=-%d trap=-%d flow=+%d pat=+%d adv=+%d%s",
            result,
            components[0], components[1], components[2],
            components[3], components[4], components[5],
            hr_adjustment, vol_penalty, spread_penalty, trap_penalty,
            flow_bonus, pattern_bonus, advanced_bonus,
            " [COLD START]" if _cold_start else "",
        )

    return result


def _calculate_ai_score(
    ai_confidence: float,
    trade_quality: float,
    direction_confidence: float,
    smart_confidence: float,
) -> float:
    """Calculate composite AI score (0-100)."""
    return (
        ai_confidence * 0.35
        + trade_quality * 0.25
        + direction_confidence * 0.25
        + smart_confidence * 0.15
    )


def _get_feature_overrides(
    optimal_params: OptimizedParams,
    analysis: MarketAnalysis,
) -> dict[str, bool]:
    """Determine which features should be active for current conditions."""
    if optimal_params.sample_count < 10:
        # Not enough data, enable all
        return {
            "use_fvg": True,
            "use_stochastic": True,
            "use_bollinger": True,
            "use_volume": True,
            "use_breakout": True,
            "micro_scalping": True,
        }

    features = dict(optimal_params.features_enabled)

    # Dynamic adjustments based on current market
    if analysis.volatility.volatility_regime == "extreme":
        features["micro_scalping"] = False  # No micro in extreme vol

    if analysis.phase.phase in ("accumulation", "distribution"):
        features["use_breakout"] = True  # Breakouts important in ranges
        features["use_bollinger"] = True  # Bollinger works in ranges

    if analysis.phase.phase in ("markup", "markdown"):
        features["use_fvg"] = True  # FVG important in trends

    return features


def _get_signal_weight_overrides(
    optimal_params: OptimizedParams,
    analysis: MarketAnalysis,
    memory: AIMemory,
    regime_name: str,
    session: str,
) -> dict[str, float]:
    """Calculate signal weights optimized for current conditions."""
    if optimal_params.sample_count < 5:
        return {
            "fvg": 1.0, "stochastic": 0.8, "bollinger": 0.7,
            "volume": 0.5, "breakout": 0.9,
        }

    weights = dict(optimal_params.signal_weights)

    # Real-time effectiveness data
    effectiveness = memory.get_best_signals_for_condition(regime_name, session)

    # Blend learned weights with effectiveness data
    for sig in weights:
        if sig in effectiveness:
            eff_wr = effectiveness[sig]
            if eff_wr >= 0.6:
                weights[sig] = max(weights[sig], 1.0 + (eff_wr - 0.5))
            elif eff_wr < 0.35:
                weights[sig] = min(weights[sig], 0.3)

    # Phase-specific adjustments
    if analysis.phase.phase == "markup":
        weights["breakout"] = weights.get("breakout", 0.9) * 1.3
        weights["fvg"] = weights.get("fvg", 1.0) * 1.2
    elif analysis.phase.phase == "accumulation":
        weights["bollinger"] = weights.get("bollinger", 0.7) * 1.3
        weights["stochastic"] = weights.get("stochastic", 0.8) * 1.2

    return weights


def _detect_session(timestamp: datetime | None) -> str:
    if timestamp is None:
        timestamp = datetime.now(timezone.utc)
    if isinstance(timestamp, str):
        try:
            timestamp = datetime.fromisoformat(timestamp)
        except ValueError:
            return "off"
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


def _run_periodic_optimization(memory: AIMemory) -> None:
    """Run periodic optimization to update parameters for all known conditions."""
    logger.info("AI Brain: Periyodik optimizasyon calistiriliyor...")
    regimes = ["trending", "range", "neutral", "markup", "markdown", "accumulation", "distribution"]
    sessions = ["london", "ny", "asia", "off"]

    for regime in regimes:
        for session in sessions:
            try:
                memory.optimize_params_for_condition(regime, session)
            except Exception as exc:
                logger.warning("Optimization failed for %s|%s: %s", regime, session, exc)

    logger.info("AI Brain: Optimizasyon tamamlandi")


def _build_historical_reasoning(
    memory: AIMemory,
    regime: str,
    session: str,
    direction: str,
    smart_rec: Any,
    exit_intel: dict,
    mfe_stats: dict,
) -> dict:
    """Build a comprehensive historical reasoning context from past trades.

    This is the core of the AI's "learning from experience" capability.
    It analyzes past trade outcomes for the current conditions and provides
    actionable intelligence for the current trade decision.
    """
    result: dict = {"has_data": False}

    # Get all trades for this regime+session
    regime_stats = memory.get_regime_stats(regime)
    if not regime_stats or regime_stats.get("total_trades", 0) < 2:
        return result

    total = regime_stats.get("total_trades", 0)
    tp_count = regime_stats.get("tp_count", 0)
    sl_count = regime_stats.get("sl_count", 0)
    completed = tp_count + sl_count
    condition_wr = tp_count / completed if completed > 0 else 0.5

    # Get direction-specific performance (multi-level matching for better data)
    recent_trades = memory.get_recent_trades(200)

    # Level 1: exact match (regime+session+direction)
    dir_trades = [
        t for t in recent_trades
        if t.get("regime") == regime
        and t.get("session") == session
        and t.get("direction") == direction
        and t.get("result") in ("tp", "sl")
    ]

    # Level 2: regime+direction (ignore session) - if not enough exact matches
    if len(dir_trades) < 2:
        dir_trades_broad = [
            t for t in recent_trades
            if t.get("regime") == regime
            and t.get("direction") == direction
            and t.get("result") in ("tp", "sl")
        ]
        if len(dir_trades_broad) >= 2:
            dir_trades = dir_trades_broad

    # Level 3: direction only (last resort) - if still not enough
    if len(dir_trades) < 2:
        dir_trades_dir_only = [
            t for t in recent_trades
            if t.get("direction") == direction
            and t.get("result") in ("tp", "sl")
        ]
        if len(dir_trades_dir_only) >= 3:
            dir_trades = dir_trades_dir_only

    dir_tp = sum(1 for t in dir_trades if t["result"] == "tp")
    dir_total = len(dir_trades)
    dir_wr = dir_tp / dir_total if dir_total > 0 else 0.5

    # Analyze signal effectiveness for this condition
    signal_insights = memory.get_best_signals_for_condition(regime, session)
    best_signals = [s for s, wr in signal_insights.items() if wr >= 0.6]
    worst_signals = [s for s, wr in signal_insights.items() if wr < 0.35]

    # MFE analysis: how close do trades typically get to TP?
    avg_mfe = mfe_stats.get("avg_mfe", 0.0)
    tp_miss_rate = mfe_stats.get("tp_miss_rate", 0.0)

    # Exit intelligence: does this pattern historically miss TP?
    exit_aggressive = exit_intel.get("aggressive_protection", False) if exit_intel.get("has_data") else False
    exit_miss_rate = exit_intel.get("tp_miss_rate", 0.0) if exit_intel.get("has_data") else 0.0

    # Build lessons learned (learn from even 2 trades)
    lessons = []
    if dir_total >= 2 and dir_wr >= 0.55:
        lessons.append(f"{direction.upper()} bu kosulda guclu: %{dir_wr*100:.0f} basari ({dir_total} islem)")
    elif dir_total >= 2 and dir_wr < 0.40:
        lessons.append(f"{direction.upper()} bu kosulda zayif: %{dir_wr*100:.0f} basari ({dir_total} islem)")

    if tp_miss_rate > 0.10:
        lessons.append(f"TP kacirma orani yuksek: %{tp_miss_rate*100:.0f} - erken kar alma onerilir")
    if avg_mfe > 0.40 and condition_wr < 0.50:
        lessons.append(f"Islemler TP'ye yaklasip donuyor (ort MFE: %{avg_mfe*100:.0f}) - trailing gerekli")
    if best_signals:
        lessons.append(f"En iyi sinyaller: {', '.join(best_signals)}")
    if worst_signals:
        lessons.append(f"Kotu sinyaller: {', '.join(worst_signals)}")

    # Compute a historical confidence adjustment (ENHANCED)
    # Positive = past data suggests this is a good trade
    # Negative = past data suggests caution
    # Larger range and lower sample requirements for faster adaptation
    confidence_adjustment = 0.0
    if dir_total >= 2:  # Learn from just 2 trades
        if dir_wr >= 0.55:
            confidence_adjustment = min((dir_wr - 0.45) * 50, 15)  # Stronger +boost
        elif dir_wr < 0.40:
            confidence_adjustment = max((dir_wr - 0.5) * 50, -15)  # Stronger -penalty
    # Also factor in the overall condition win rate
    if completed >= 5 and condition_wr < 0.35:
        confidence_adjustment -= 5  # This entire condition is problematic

    # Check for consecutive loss patterns
    _recent_dir = [t for t in dir_trades[-10:]]  # Last 10 matching trades
    if len(_recent_dir) >= 3:
        _last3_results = [t.get("result") for t in _recent_dir[-3:]]
        if all(r == "sl" for r in _last3_results):
            lessons.append("SON 3 ISLEM SL - Bu kosulda dikkatli ol!")
            confidence_adjustment -= 5
        elif all(r == "tp" for r in _last3_results):
            lessons.append("Son 3 islem TP - Momentum devam ediyor")
            confidence_adjustment += 3

    result = {
        "has_data": True,
        "condition_win_rate": round(condition_wr, 3),
        "direction_win_rate": round(dir_wr, 3),
        "sample_count": dir_total,
        "total_condition_trades": total,
        "avg_mfe": round(avg_mfe, 3),
        "tp_miss_rate": round(exit_miss_rate, 3),
        "aggressive_protection_needed": exit_aggressive,
        "best_signals": best_signals,
        "worst_signals": worst_signals,
        "confidence_adjustment": round(confidence_adjustment, 1),
        "lessons": lessons,
    }

    if lessons:
        logger.debug("AI Gecmis Analizi [%s|%s|%s]: %s", regime, session, direction, " | ".join(lessons))

    return result


# ============================================================================
# Trade Journal - records every AI decision for post-analysis
# ============================================================================

_TRADE_JOURNAL_PATH = Path("trade_journal.jsonl")


def _record_trade_journal(
    decision: AITradeDecision,
    regime: str,
    session: str,
    historical_reasoning: dict,
) -> None:
    """Append a trade decision to the journal file for post-analysis.

    Records every AI decision (trade or no-trade) so we can analyze
    decision patterns and improve the AI's reasoning over time.
    """
    try:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "should_trade": decision.should_trade,
            "direction": decision.direction,
            "confidence": decision.confidence,
            "regime": regime,
            "session": session,
            "risk_level": decision.risk_level,
            "ai_score": decision.ai_score,
            "smart_learner_approved": decision.smart_learner_approved,
            "reasons": decision.reasons[:5],
            "historical_reasoning": {
                "has_data": historical_reasoning.get("has_data", False),
                "condition_win_rate": historical_reasoning.get("condition_win_rate", 0),
                "direction_win_rate": historical_reasoning.get("direction_win_rate", 0),
                "sample_count": historical_reasoning.get("sample_count", 0),
                "lessons": historical_reasoning.get("lessons", [])[:3],
            },
        }
        with _TRADE_JOURNAL_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as exc:
        logger.debug("Trade journal write failed: %s", exc)


def _apply_backtest_lessons(
    memory: AIMemory,
    regime: str,
    session: str,
    direction: str,
) -> dict:
    """Load and apply lessons extracted from backtest analysis.

    Returns a dict with backtest-derived adjustments that can influence
    the current trade decision. This bridges backtest learning with live trading.
    """
    result: dict = {"has_lessons": False}

    try:
        lessons_path = Path("backtest_lessons.json")
        if not lessons_path.exists():
            return result

        with lessons_path.open("r", encoding="utf-8") as f:
            lessons_data = json.load(f)

        if not isinstance(lessons_data, dict):
            return result

        # Look for lessons matching current condition
        condition_key = f"{regime}|{session}|{direction}"
        broad_key = f"{regime}|{session}"

        condition_lessons = lessons_data.get("conditions", {}).get(condition_key)
        broad_lessons = lessons_data.get("conditions", {}).get(broad_key)

        lessons = condition_lessons or broad_lessons
        if not lessons:
            return result

        result["has_lessons"] = True
        result["recommended_tp_mult"] = lessons.get("recommended_tp_mult", 1.0)
        result["recommended_sl_mult"] = lessons.get("recommended_sl_mult", 1.0)
        result["avg_duration_minutes"] = lessons.get("avg_duration_minutes", 30)
        result["win_rate"] = lessons.get("win_rate", 0.5)
        result["sample_count"] = lessons.get("sample_count", 0)
        result["notes"] = lessons.get("notes", [])

        logger.debug(
            "Backtest dersleri uygulandi [%s]: WR=%.2f, TP_mult=%.2f, SL_mult=%.2f",
            condition_key,
            result["win_rate"],
            result["recommended_tp_mult"],
            result["recommended_sl_mult"],
        )

    except Exception as exc:
        logger.debug("Backtest lessons load failed: %s", exc)

    return result
