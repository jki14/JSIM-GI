"""Main-stat candidate generator and joint (Sands, Goblet, Circlet) Team DPS optimizer."""

from __future__ import annotations

from collections.abc import Mapping
from itertools import product

from genshin_sim.mechanics.registry import HookRegistry
from genshin_sim.mechanics.simulator import RotationSimulator
from genshin_sim.mechanics.stats import (
    apply_substat_rolls,
    build_base_stat_sheet_without_substats,
    build_stat_sheet,
)
from genshin_sim.models.artifact import ArtifactSetData
from genshin_sim.models.character import CharacterData
from genshin_sim.models.common import SubstatKey, SubstatMode, VariableSlot
from genshin_sim.models.constants import ConstantsConfig
from genshin_sim.models.profile import TeamMemberConfig
from genshin_sim.models.results import ArtifactMainStats, CharacterBuild, StatSheet, SubstatRolls
from genshin_sim.models.rotation import RotationData
from genshin_sim.models.weapon import WeaponData
from genshin_sim.optimizer.allocators import (
    AllocationResult,
    allocate_crit_hig,
    allocate_crit_low,
    allocate_supre,
)
from genshin_sim.optimizer.constraints import (
    ERBudgetPlan,
    required_min_crit_rate_rolls,
    solve_er_budget,
)
from genshin_sim.optimizer.errors import InsufficientERRollBudgetError


def generate_main_stat_candidates(
    character: CharacterData,
    constants: ConstantsConfig,
    *,
    exhaustive: bool = False,
) -> list[ArtifactMainStats]:
    """Generate Cartesian product of valid (Sands, Goblet, Circlet) main stats."""
    sands_pool = (
        list(constants.variable_main_stats[VariableSlot.SANDS].keys())
        if exhaustive
        else [
            ms
            for ms in character.relevant_main_stats.sands
            if ms in constants.variable_main_stats[VariableSlot.SANDS]
        ]
    )
    goblet_pool = (
        list(constants.variable_main_stats[VariableSlot.GOBLET].keys())
        if exhaustive
        else [
            ms
            for ms in character.relevant_main_stats.goblet
            if ms in constants.variable_main_stats[VariableSlot.GOBLET]
        ]
    )
    circlet_pool = (
        list(constants.variable_main_stats[VariableSlot.CIRCLET].keys())
        if exhaustive
        else [
            ms
            for ms in character.relevant_main_stats.circlet
            if ms in constants.variable_main_stats[VariableSlot.CIRCLET]
        ]
    )
    return [
        ArtifactMainStats(sands=s, goblet=g, circlet=c)
        for s, g, c in product(sands_pool, goblet_pool, circlet_pool)
    ]


def build_character_snapshot(
    *,
    constants: ConstantsConfig,
    member: TeamMemberConfig,
    character: CharacterData,
    weapon: WeaponData,
    artifact_set: ArtifactSetData,
    main_stats: ArtifactMainStats,
    substat_rolls: SubstatRolls,
    er_plan: ERBudgetPlan,
    registry: HookRegistry,
) -> CharacterBuild:
    """Construct an immutable CharacterBuild with its computed StatSheet."""
    sheet = build_stat_sheet(
        constants=constants,
        character=character,
        constellation=member.constellation,
        weapon=weapon,
        refinement=member.weapon.refinement,
        artifact_set=artifact_set,
        main_stats=main_stats,
        substat_rolls=substat_rolls,
        registry=registry,
    )
    return CharacterBuild(
        character_id=member.character_id,
        constellation=member.constellation,
        weapon_id=member.weapon.weapon_id,
        refinement=member.weapon.refinement,
        artifact_set_4pc=member.artifact_set_4pc,
        er_requirement_pct=member.er_requirement_pct,
        substat_mode=member.substat_mode,
        main_stats=main_stats,
        substat_rolls=substat_rolls,
        er_rolls_used=er_plan.r_er,
        total_er_pct=sheet.er * 100.0,
        stat_sheet=sheet,
    )


def optimize_character_build(
    *,
    constants: ConstantsConfig,
    member: TeamMemberConfig,
    character: CharacterData,
    weapon: WeaponData,
    artifact_set: ArtifactSetData,
    current_team_builds: Mapping[str, CharacterBuild],
    rotation: RotationData,
    simulator: RotationSimulator,
    registry: HookRegistry,
) -> tuple[CharacterBuild, float]:
    """Select the (Sands, Goblet, Circlet) and substat allocation maximizing Team DPS."""
    candidates = generate_main_stat_candidates(
        character, constants, exhaustive=member.exhaustive_main_stats
    )
    candidate_weight_stats = (
        member.candidate_weight_stats
        if member.candidate_weight_stats is not None
        else character.candidate_weight_stats
    )

    best_build: CharacterBuild | None = None
    best_dps = -1.0
    any_er_feasible = False
    best_er_failure: ERBudgetPlan | None = None

    # Pre-bind team hooks with this member's weapon/refinement/set so inner probes stay O(rotation).
    base_team = dict(current_team_builds)
    base_team[member.character_id] = current_team_builds[member.character_id].model_copy(
        update={
            "constellation": member.constellation,
            "weapon_id": member.weapon.weapon_id,
            "refinement": member.weapon.refinement,
            "artifact_set_4pc": member.artifact_set_4pc,
        }
    )
    prepared = simulator.prepare(base_team, rotation)

    for main_stats in candidates:
        er_plan = solve_er_budget(
            constants=constants,
            character=character,
            constellation=member.constellation,
            weapon=weapon,
            refinement=member.weapon.refinement,
            artifact_set=artifact_set,
            main_stats=main_stats,
            er_requirement_pct=member.er_requirement_pct,
            registry=registry,
        )
        if not er_plan.feasible:
            if (
                best_er_failure is None
                or er_plan.max_achievable_er_pct > best_er_failure.max_achievable_er_pct
            ):
                best_er_failure = er_plan
            continue

        any_er_feasible = True
        min_cr_rolls = required_min_crit_rate_rolls(
            constants=constants,
            character=character,
            constellation=member.constellation,
            weapon=weapon,
            refinement=member.weapon.refinement,
            artifact_set=artifact_set,
            main_stats=main_stats,
            min_crit_rate_pct=member.min_crit_rate_pct,
            registry=registry,
        )
        if min_cr_rolls is None:
            continue

        base_sheet = build_base_stat_sheet_without_substats(
            constants=constants,
            character=character,
            constellation=member.constellation,
            weapon=weapon,
            refinement=member.weapon.refinement,
            artifact_set=artifact_set,
            main_stats=main_stats,
            registry=registry,
        )

        def _eval(rolls: SubstatRolls, sheet: StatSheet = base_sheet) -> float:
            trial_sheet = apply_substat_rolls(sheet, rolls, constants)
            return prepared.evaluate_with_override(member.character_id, trial_sheet)

        allocation: AllocationResult | None
        if member.substat_mode == SubstatMode.CRIT_HIG:
            allocation = allocate_crit_hig(
                constants=constants,
                main_stats=main_stats,
                er_plan=er_plan,
                min_cr_rolls=min_cr_rolls,
                evaluate=_eval,
            )
        elif member.substat_mode == SubstatMode.CRIT_LOW:
            allocation = allocate_crit_low(
                constants=constants,
                character=character,
                main_stats=main_stats,
                er_plan=er_plan,
                candidate_stats=candidate_weight_stats,
                min_cr_rolls=min_cr_rolls,
                evaluate=_eval,
            )
        else:
            allocation = allocate_supre(
                constants=constants,
                character=character,
                main_stats=main_stats,
                er_plan=er_plan,
                min_cr_rolls=min_cr_rolls,
                evaluate=_eval,
            )

        if allocation is not None and allocation.team_dps > best_dps:
            best_dps = allocation.team_dps
            best_build = build_character_snapshot(
                constants=constants,
                member=member,
                character=character,
                weapon=weapon,
                artifact_set=artifact_set,
                main_stats=main_stats,
                substat_rolls=allocation.substat_rolls,
                er_plan=er_plan,
                registry=registry,
            )

    if not any_er_feasible:
        assert best_er_failure is not None
        raise InsufficientERRollBudgetError(
            character_id=member.character_id,
            weapon_id=member.weapon.weapon_id,
            er_requirement_pct=member.er_requirement_pct,
            best_achievable_er_pct=best_er_failure.max_achievable_er_pct,
            min_er_deficit_pct=max(
                0.0, member.er_requirement_pct - best_er_failure.max_achievable_er_pct
            ),
            min_required_rolls=best_er_failure.r_er,
            max_allowed_rolls=best_er_failure.max_er_rolls,
        )

    if best_build is None:
        raise ValueError(
            f"No feasible substat allocation found for {member.character_id!r} "
            f"(check min_crit_rate_pct and per-piece roll caps)"
        )

    return best_build, best_dps


def initialize_feasible_build(
    *,
    constants: ConstantsConfig,
    member: TeamMemberConfig,
    character: CharacterData,
    weapon: WeaponData,
    artifact_set: ArtifactSetData,
    registry: HookRegistry,
) -> CharacterBuild:
    """Create a deterministic initial ER-feasible build for Pass 0 of team optimization."""
    candidates = generate_main_stat_candidates(
        character, constants, exhaustive=member.exhaustive_main_stats
    )
    best_er_failure: ERBudgetPlan | None = None
    for main_stats in candidates:
        er_plan = solve_er_budget(
            constants=constants,
            character=character,
            constellation=member.constellation,
            weapon=weapon,
            refinement=member.weapon.refinement,
            artifact_set=artifact_set,
            main_stats=main_stats,
            er_requirement_pct=member.er_requirement_pct,
            registry=registry,
        )
        if not er_plan.feasible:
            if (
                best_er_failure is None
                or er_plan.max_achievable_er_pct > best_er_failure.max_achievable_er_pct
            ):
                best_er_failure = er_plan
            continue

        rolls = SubstatRolls(rolls={SubstatKey.ER_PCT: er_plan.r_er} if er_plan.r_er > 0 else {})
        return build_character_snapshot(
            constants=constants,
            member=member,
            character=character,
            weapon=weapon,
            artifact_set=artifact_set,
            main_stats=main_stats,
            substat_rolls=rolls,
            er_plan=er_plan,
            registry=registry,
        )

    assert best_er_failure is not None
    raise InsufficientERRollBudgetError(
        character_id=member.character_id,
        weapon_id=member.weapon.weapon_id,
        er_requirement_pct=member.er_requirement_pct,
        best_achievable_er_pct=best_er_failure.max_achievable_er_pct,
        min_er_deficit_pct=max(
            0.0, member.er_requirement_pct - best_er_failure.max_achievable_er_pct
        ),
        min_required_rolls=best_er_failure.r_er,
        max_allowed_rolls=best_er_failure.max_er_rolls,
    )
