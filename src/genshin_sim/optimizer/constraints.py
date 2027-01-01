"""ER% budget solver, main-stat exclusion, per-piece roll caps, and CRIT Rate floors."""

from __future__ import annotations

import math
from dataclasses import dataclass

from genshin_sim.mechanics.registry import HookRegistry
from genshin_sim.mechanics.stats import build_stat_sheet, extract_substat_er_sources_pct
from genshin_sim.models.artifact import ArtifactSetData
from genshin_sim.models.character import CharacterData
from genshin_sim.models.common import MainStatKey, SubstatKey, VariableSlot
from genshin_sim.models.constants import ConstantsConfig
from genshin_sim.models.results import ArtifactMainStats, SubstatRolls
from genshin_sim.models.weapon import WeaponData

_FLOAT_EPS = 1e-12


@dataclass(frozen=True, slots=True)
class ERBudgetPlan:
    char_self_er_pct: float
    weapon_er_pct: float
    artifact_set_er_pct: float
    sands_er_pct: float
    non_substat_er_pct: float
    er_requirement_pct: float
    er_deficit_pct: float
    r_er: int
    max_er_rolls: int
    total_er_pct: float
    max_achievable_er_pct: float
    feasible: bool


def eligible_piece_count(
    substat: SubstatKey,
    main_stats: ArtifactMainStats,
    constants: ConstantsConfig,
) -> int:
    """Count how many of the 5 artifact slots can legally roll `substat`."""
    if not constants.artifact_budget.enforce_main_stat_exclusion:
        return 5
    slot_main_stats = (
        constants.fixed_main_stats.flower.stat,
        constants.fixed_main_stats.plume.stat,
        main_stats.sands,
        main_stats.goblet,
        main_stats.circlet,
    )
    return sum(1 for ms in slot_main_stats if ms.value != substat.value)


def max_rolls_for_substat(
    substat: SubstatKey,
    main_stats: ArtifactMainStats,
    constants: ConstantsConfig,
) -> int:
    """Maximum total rolls of `substat` across all 5 pieces respecting main-stat exclusion."""
    return constants.artifact_budget.max_rolls_per_piece * eligible_piece_count(
        substat, main_stats, constants
    )


def solve_er_budget(
    *,
    constants: ConstantsConfig,
    character: CharacterData,
    constellation: int,
    weapon: WeaponData,
    refinement: int,
    artifact_set: ArtifactSetData,
    main_stats: ArtifactMainStats,
    er_requirement_pct: float,
    registry: HookRegistry,
) -> ERBudgetPlan:
    """Compute required integer ER% rolls across Character Self + Weapon + Artifacts."""
    char_self_er_pct, weapon_er_pct, artifact_set_er_pct = extract_substat_er_sources_pct(
        character=character,
        constellation=constellation,
        weapon=weapon,
        refinement=refinement,
        artifact_set=artifact_set,
        registry=registry,
    )
    sands_er_pct = (
        constants.variable_main_stats[VariableSlot.SANDS][MainStatKey.ER_PCT] * 100.0
        if main_stats.sands == MainStatKey.ER_PCT
        else 0.0
    )
    non_substat_er_pct = char_self_er_pct + weapon_er_pct + artifact_set_er_pct + sands_er_pct
    er_roll_pct = constants.substat_expected_rolls[SubstatKey.ER_PCT] * 100.0

    if er_requirement_pct <= 100.0:
        er_deficit_pct = 0.0
        r_er = 0
    else:
        er_deficit_pct = max(0.0, float(er_requirement_pct) - non_substat_er_pct)
        r_er = (
            0
            if er_deficit_pct <= _FLOAT_EPS
            else math.ceil((er_deficit_pct - _FLOAT_EPS) / er_roll_pct)
        )

    base_budget = constants.artifact_budget.base_substat_rolls
    max_er_rolls = min(base_budget, max_rolls_for_substat(SubstatKey.ER_PCT, main_stats, constants))
    feasible = r_er <= max_er_rolls
    total_er_pct = non_substat_er_pct + float(r_er) * er_roll_pct
    max_achievable_er_pct = non_substat_er_pct + float(max_er_rolls) * er_roll_pct

    return ERBudgetPlan(
        char_self_er_pct=char_self_er_pct,
        weapon_er_pct=weapon_er_pct,
        artifact_set_er_pct=artifact_set_er_pct,
        sands_er_pct=sands_er_pct,
        non_substat_er_pct=non_substat_er_pct,
        er_requirement_pct=float(er_requirement_pct),
        er_deficit_pct=er_deficit_pct,
        r_er=r_er,
        max_er_rolls=max_er_rolls,
        total_er_pct=total_er_pct,
        max_achievable_er_pct=max_achievable_er_pct,
        feasible=feasible,
    )


def crit_low_roll_split(r_er: int, base_budget: int = 27) -> tuple[int, int, int]:
    """Return (r_non_crit, r_crit, n_total) for CRIT_LOW with exact 1:2 integer ratio."""
    remaining = max(0, base_budget - r_er)
    r_non_crit = math.ceil(remaining / 3)
    r_crit = 2 * r_non_crit
    n_total = r_er + r_non_crit + r_crit
    return r_non_crit, r_crit, n_total


def required_min_crit_rate_rolls(
    *,
    constants: ConstantsConfig,
    character: CharacterData,
    constellation: int,
    weapon: WeaponData,
    refinement: int,
    artifact_set: ArtifactSetData,
    main_stats: ArtifactMainStats,
    min_crit_rate_pct: float,
    registry: HookRegistry,
) -> int | None:
    """Compute minimum CRIT_RATE substat rolls for min_crit_rate_pct, or None if infeasible."""
    target_pct = max(float(min_crit_rate_pct), float(weapon.recommended_min_crit_rate_pct))
    if target_pct <= 0.0:
        return 0
    zero_sheet = build_stat_sheet(
        constants=constants,
        character=character,
        constellation=constellation,
        weapon=weapon,
        refinement=refinement,
        artifact_set=artifact_set,
        main_stats=main_stats,
        substat_rolls=SubstatRolls(),
        registry=registry,
    )
    current_cr_pct = zero_sheet.crit_rate * 100.0
    deficit_pct = max(0.0, target_pct - current_cr_pct)
    if deficit_pct <= _FLOAT_EPS:
        return 0
    cr_roll_pct = constants.substat_expected_rolls[SubstatKey.CRIT_RATE] * 100.0
    needed = math.ceil((deficit_pct - _FLOAT_EPS) / cr_roll_pct)
    if needed > max_rolls_for_substat(SubstatKey.CRIT_RATE, main_stats, constants):
        return None
    return needed
