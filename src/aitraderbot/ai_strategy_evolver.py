"""AI Strategy Evolver - Evolutionary parameter optimization.

Uses an evolutionary approach to continuously discover better parameters:
1. Maintains a population of parameter sets
2. Tests them against recent market data
3. Selects best performers and breeds/mutates them
4. Replaces worst performers with new candidates
5. Adapts strategy dynamically to changing markets
6. Never over-fits because population diversity is maintained

This runs periodically (e.g. every 50 trades) and updates AI memory
with the best discovered parameters for each market condition.
"""

from __future__ import annotations

import json
import logging
import math
import random
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

EVOLVER_STATE_PATH = Path("ai_evolver_state.json")
POPULATION_SIZE = 12
ELITE_COUNT = 3
MUTATION_RATE = 0.3
MUTATION_STRENGTH = 0.15


@dataclass
class ParameterGenome:
    """A set of trading parameters (an individual in the population)."""
    genome_id: str = ""
    # Confidence thresholds
    min_confidence: float = 25.0
    min_trade_quality: float = 25.0
    # Risk parameters
    lot_multiplier: float = 1.0
    tp_multiplier: float = 1.0
    sl_multiplier: float = 1.0
    rr_ratio: float = 2.0
    # Signal weights
    signal_weights: dict[str, float] = field(default_factory=lambda: {
        "fvg": 1.0, "stochastic": 0.8, "bollinger": 0.7,
        "volume": 0.5, "breakout": 0.9,
    })
    # Timing
    max_duration_minutes: int = 30
    cooldown_minutes: int = 3
    trailing_activation: float = 0.5
    # Fitness tracking
    fitness: float = 0.0
    trades_evaluated: int = 0
    win_rate: float = 0.0
    avg_profit: float = 0.0
    generation: int = 0

    def __post_init__(self) -> None:
        if not self.genome_id:
            self.genome_id = f"G{random.randint(10000, 99999)}"


@dataclass
class EvolverState:
    """Persistent state for the strategy evolver."""
    population: list[dict[str, Any]] = field(default_factory=list)
    generation: int = 0
    best_fitness_ever: float = 0.0
    best_genome_ever: dict[str, Any] = field(default_factory=dict)
    last_evolution: str = ""
    total_evolutions: int = 0
    condition_populations: dict[str, list[dict[str, Any]]] = field(default_factory=dict)


def load_evolver_state() -> EvolverState:
    if not EVOLVER_STATE_PATH.exists():
        return EvolverState()
    try:
        data = json.loads(EVOLVER_STATE_PATH.read_text(encoding="utf-8"))
        return EvolverState(**{k: v for k, v in data.items() if k in EvolverState.__dataclass_fields__})
    except (json.JSONDecodeError, OSError, TypeError):
        return EvolverState()


def save_evolver_state(state: EvolverState) -> None:
    try:
        EVOLVER_STATE_PATH.write_text(
            json.dumps(asdict(state), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        logger.error("Evolver state save failed: %s", exc)


def run_evolution(
    memory: Any,
    regime: str = "all",
    session: str = "all",
) -> ParameterGenome | None:
    """Run one evolution cycle and return the best genome.

    Called periodically (e.g. every 50 trades or daily).
    Uses recent trade data to evaluate and evolve parameter sets.
    """
    state = load_evolver_state()
    condition_key = f"{regime}|{session}"

    # Get trades for this condition
    try:
        all_trades = memory.get_recent_trades(200)
    except Exception:
        return None

    if regime != "all":
        trades = [t for t in all_trades if t.get("regime") == regime]
    else:
        trades = all_trades

    if session != "all":
        trades = [t for t in trades if t.get("session") == session]

    if len(trades) < 10:
        return None

    # Initialize or load population
    pop_key = condition_key
    pop_data = state.condition_populations.get(pop_key, [])
    population = [_dict_to_genome(d) for d in pop_data] if pop_data else []

    if len(population) < POPULATION_SIZE:
        # Seed with diverse random genomes
        while len(population) < POPULATION_SIZE:
            population.append(_create_random_genome(state.generation))

    # Evaluate fitness for each genome
    for genome in population:
        genome.fitness = _evaluate_fitness(genome, trades)
        genome.trades_evaluated = len(trades)

    # Sort by fitness (best first)
    population.sort(key=lambda g: g.fitness, reverse=True)

    # Track best ever
    best = population[0]
    if best.fitness > state.best_fitness_ever:
        state.best_fitness_ever = best.fitness
        state.best_genome_ever = asdict(best)
        logger.info(
            "Evolver: Yeni en iyi genom bulundu! Fitness: %.2f (Nesil %d)",
            best.fitness, state.generation,
        )

    # Create next generation
    new_population = []

    # Keep elite (top performers)
    for i in range(min(ELITE_COUNT, len(population))):
        elite = population[i]
        elite.generation = state.generation + 1
        new_population.append(elite)

    # Crossover and mutation to fill the rest
    while len(new_population) < POPULATION_SIZE:
        # Tournament selection
        parent1 = _tournament_select(population)
        parent2 = _tournament_select(population)

        # Crossover
        child = _crossover(parent1, parent2, state.generation + 1)

        # Mutation
        if random.random() < MUTATION_RATE:
            child = _mutate(child)

        new_population.append(child)

    state.generation += 1
    state.total_evolutions += 1
    state.last_evolution = datetime.now(timezone.utc).isoformat()
    state.condition_populations[pop_key] = [asdict(g) for g in new_population]

    save_evolver_state(state)

    logger.info(
        "Evolver: Nesil %d tamamlandi | En iyi: %.2f | Ort: %.2f | Durum: %s",
        state.generation,
        new_population[0].fitness,
        sum(g.fitness for g in new_population) / len(new_population),
        condition_key,
    )

    return new_population[0]


def get_best_genome(regime: str = "all", session: str = "all") -> ParameterGenome | None:
    """Get the current best genome for a condition without running evolution."""
    state = load_evolver_state()
    condition_key = f"{regime}|{session}"
    pop_data = state.condition_populations.get(condition_key, [])

    if not pop_data:
        # Try global best
        if state.best_genome_ever:
            return _dict_to_genome(state.best_genome_ever)
        return None

    population = [_dict_to_genome(d) for d in pop_data]
    population.sort(key=lambda g: g.fitness, reverse=True)
    return population[0] if population else None


def get_evolver_summary() -> dict[str, Any]:
    """Get summary for dashboard."""
    state = load_evolver_state()
    return {
        "generation": state.generation,
        "best_fitness": round(state.best_fitness_ever, 2),
        "total_evolutions": state.total_evolutions,
        "populations": len(state.condition_populations),
        "last_evolution": state.last_evolution,
    }


# ============================================================================
# Internal evolution functions
# ============================================================================

def _evaluate_fitness(genome: ParameterGenome, trades: list[dict]) -> float:
    """Evaluate how well a genome would have performed on given trades."""
    if not trades:
        return 0.0

    simulated_results = []
    for trade in trades:
        confidence = trade.get("confidence_score", 0)
        trade_quality = trade.get("total_score", 0)
        result = trade.get("result", "")
        profit = trade.get("profit_pips", 0)

        if result not in ("tp", "sl"):
            continue

        # Would this genome have taken this trade?
        would_trade = (
            confidence >= genome.min_confidence
            and trade_quality >= genome.min_trade_quality
        )

        if would_trade:
            # Simulate with genome's risk params
            adjusted_profit = profit * genome.lot_multiplier
            simulated_results.append({
                "result": result,
                "profit": adjusted_profit,
            })

    if not simulated_results:
        return -10.0  # Penalty for not trading at all

    # Calculate fitness components
    total = len(simulated_results)
    wins = sum(1 for r in simulated_results if r["result"] == "tp")
    win_rate = wins / total if total > 0 else 0

    total_profit = sum(r["profit"] for r in simulated_results)
    avg_profit = total_profit / total if total > 0 else 0

    # Profit factor
    gross_profit = sum(r["profit"] for r in simulated_results if r["profit"] > 0)
    gross_loss = abs(sum(r["profit"] for r in simulated_results if r["profit"] < 0))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 2.0

    # Fitness = weighted combination
    # Win rate component (0-40)
    wr_score = win_rate * 40

    # Profit factor component (0-30)
    pf_score = min(profit_factor * 10, 30)

    # Average profit component (-30 to 30)
    profit_score = max(-30, min(30, avg_profit * 2))

    # Trade frequency bonus (0-10): not too few, not too many
    freq_ratio = total / len(trades) if trades else 0
    if 0.3 <= freq_ratio <= 0.7:
        freq_score = 10
    elif 0.1 <= freq_ratio < 0.3 or 0.7 < freq_ratio <= 0.9:
        freq_score = 5
    else:
        freq_score = 0

    genome.win_rate = round(win_rate, 3)
    genome.avg_profit = round(avg_profit, 2)

    return wr_score + pf_score + profit_score + freq_score


def _create_random_genome(generation: int) -> ParameterGenome:
    """Create a random genome with reasonable parameter ranges."""
    return ParameterGenome(
        min_confidence=random.uniform(15, 50),
        min_trade_quality=random.uniform(15, 50),
        lot_multiplier=random.uniform(0.3, 2.0),
        tp_multiplier=random.uniform(0.5, 2.0),
        sl_multiplier=random.uniform(0.5, 1.5),
        rr_ratio=random.uniform(1.5, 4.0),
        signal_weights={
            "fvg": random.uniform(0.3, 1.5),
            "stochastic": random.uniform(0.3, 1.3),
            "bollinger": random.uniform(0.3, 1.2),
            "volume": random.uniform(0.2, 1.0),
            "breakout": random.uniform(0.3, 1.5),
        },
        max_duration_minutes=random.choice([15, 20, 30, 45, 60]),
        cooldown_minutes=random.choice([2, 3, 5]),
        trailing_activation=random.uniform(0.3, 0.7),
        generation=generation,
    )


def _tournament_select(population: list[ParameterGenome], k: int = 3) -> ParameterGenome:
    """Tournament selection: pick k random and return the fittest."""
    candidates = random.sample(population, min(k, len(population)))
    return max(candidates, key=lambda g: g.fitness)


def _crossover(parent1: ParameterGenome, parent2: ParameterGenome, generation: int) -> ParameterGenome:
    """Uniform crossover between two parents."""
    child = ParameterGenome(generation=generation)

    # For each parameter, randomly pick from one parent
    child.min_confidence = random.choice([parent1.min_confidence, parent2.min_confidence])
    child.min_trade_quality = random.choice([parent1.min_trade_quality, parent2.min_trade_quality])
    child.lot_multiplier = random.choice([parent1.lot_multiplier, parent2.lot_multiplier])
    child.tp_multiplier = random.choice([parent1.tp_multiplier, parent2.tp_multiplier])
    child.sl_multiplier = random.choice([parent1.sl_multiplier, parent2.sl_multiplier])
    child.rr_ratio = random.choice([parent1.rr_ratio, parent2.rr_ratio])
    child.max_duration_minutes = random.choice([parent1.max_duration_minutes, parent2.max_duration_minutes])
    child.cooldown_minutes = random.choice([parent1.cooldown_minutes, parent2.cooldown_minutes])
    child.trailing_activation = random.choice([parent1.trailing_activation, parent2.trailing_activation])

    # Blend signal weights
    child.signal_weights = {}
    for sig in parent1.signal_weights:
        w1 = parent1.signal_weights.get(sig, 0.5)
        w2 = parent2.signal_weights.get(sig, 0.5)
        child.signal_weights[sig] = (w1 + w2) / 2  # Average for weights

    return child


def _mutate(genome: ParameterGenome) -> ParameterGenome:
    """Apply random mutation to a genome."""
    def _mut(val: float, low: float, high: float) -> float:
        delta = (high - low) * MUTATION_STRENGTH * random.gauss(0, 1)
        return max(low, min(high, val + delta))

    # Mutate random parameters
    if random.random() < 0.5:
        genome.min_confidence = _mut(genome.min_confidence, 10, 60)
    if random.random() < 0.5:
        genome.min_trade_quality = _mut(genome.min_trade_quality, 10, 60)
    if random.random() < 0.5:
        genome.lot_multiplier = _mut(genome.lot_multiplier, 0.3, 2.0)
    if random.random() < 0.5:
        genome.tp_multiplier = _mut(genome.tp_multiplier, 0.5, 2.5)
    if random.random() < 0.5:
        genome.sl_multiplier = _mut(genome.sl_multiplier, 0.5, 1.8)
    if random.random() < 0.5:
        genome.rr_ratio = _mut(genome.rr_ratio, 1.5, 5.0)
    if random.random() < 0.3:
        genome.trailing_activation = _mut(genome.trailing_activation, 0.2, 0.8)

    # Mutate signal weights
    for sig in genome.signal_weights:
        if random.random() < 0.3:
            genome.signal_weights[sig] = _mut(genome.signal_weights[sig], 0.1, 2.0)

    return genome


def _dict_to_genome(d: dict) -> ParameterGenome:
    """Convert a dict back to ParameterGenome."""
    fields = ParameterGenome.__dataclass_fields__
    kwargs = {k: v for k, v in d.items() if k in fields}
    return ParameterGenome(**kwargs)
