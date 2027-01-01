"""Artifact main-stat, substat, ER% budget, and Team DPS optimizer package."""

from genshin_sim.optimizer.allocators import (
    AllocationResult,
    allocate_crit_hig,
    allocate_crit_low,
    allocate_crit_low_for_stat,
    allocate_supre,
)
from genshin_sim.optimizer.constraints import (
    ERBudgetPlan,
    crit_low_roll_split,
    eligible_piece_count,
    max_rolls_for_substat,
    required_min_crit_rate_rolls,
    solve_er_budget,
)
from genshin_sim.optimizer.errors import InsufficientERRollBudgetError
from genshin_sim.optimizer.main_stats import (
    build_character_snapshot,
    generate_main_stat_candidates,
    initialize_feasible_build,
    optimize_character_build,
)
from genshin_sim.optimizer.team_optimizer import optimize_team
from genshin_sim.optimizer.weights import compute_character_weights

__all__ = [
    "AllocationResult",
    "ERBudgetPlan",
    "InsufficientERRollBudgetError",
    "allocate_crit_hig",
    "allocate_crit_low",
    "allocate_crit_low_for_stat",
    "allocate_supre",
    "build_character_snapshot",
    "compute_character_weights",
    "crit_low_roll_split",
    "eligible_piece_count",
    "generate_main_stat_candidates",
    "initialize_feasible_build",
    "max_rolls_for_substat",
    "optimize_character_build",
    "optimize_team",
    "required_min_crit_rate_rolls",
    "solve_er_budget",
]
