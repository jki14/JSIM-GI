"""Multi-pass Team DPS coordinator optimizing SUPRE supports and CRIT carries jointly."""

from __future__ import annotations

from genshin_sim.data_loader import DataRepository
from genshin_sim.mechanics.registry import HookRegistry
from genshin_sim.mechanics.simulator import RotationSimulator
from genshin_sim.models.common import SubstatMode
from genshin_sim.models.profile import EnemyConfig, TeamMemberConfig, TeamProfile
from genshin_sim.models.results import (
    CharacterBuild,
    CharacterWeightTable,
    TeamOptimizationResult,
)
from genshin_sim.optimizer.main_stats import initialize_feasible_build, optimize_character_build
from genshin_sim.optimizer.weights import compute_character_weights


def _ordered_members(members: list[TeamMemberConfig]) -> list[TeamMemberConfig]:
    """Optimize SUPRE buffers first, then CRIT_LOW / CRIT_HIG carries."""
    supre = [m for m in members if m.substat_mode == SubstatMode.SUPRE]
    carries = [m for m in members if m.substat_mode != SubstatMode.SUPRE]
    return supre + carries


def optimize_team(
    *,
    repo: DataRepository,
    profile: TeamProfile,
    enemy: EnemyConfig,
    registry: HookRegistry,
    compute_weights: bool = True,
    max_passes: int = 5,
    convergence_rel_tol: float = 1e-6,
) -> TeamOptimizationResult:
    """Run multi-pass coordinated Team DPS optimization across all 4 team members."""
    repo.validate_profile(profile, registry=registry)
    rotation = repo.rotations[profile.rotation_id]
    simulator = RotationSimulator(
        constants=repo.constants,
        characters=repo.characters,
        weapons=repo.weapons,
        artifact_sets=repo.artifact_sets,
        registry=registry,
        enemy=enemy,
    )

    # Pass 0: Initialize all 4 members with ER-feasible baseline builds.
    builds: dict[str, CharacterBuild] = {}
    for member in profile.members:
        builds[member.character_id] = initialize_feasible_build(
            constants=repo.constants,
            member=member,
            character=repo.characters[member.character_id],
            weapon=repo.weapons[member.weapon.weapon_id],
            artifact_set=repo.artifact_sets[member.artifact_set_4pc],
            registry=registry,
        )

    ordered = _ordered_members(profile.members)
    prev_dps = simulator.evaluate_team_dps(builds, rotation)
    converged = False
    passes_run = 0

    for pass_idx in range(1, max_passes + 1):
        passes_run = pass_idx
        changed = False
        for member in ordered:
            old_build = builds[member.character_id]
            new_build, _ = optimize_character_build(
                constants=repo.constants,
                member=member,
                character=repo.characters[member.character_id],
                weapon=repo.weapons[member.weapon.weapon_id],
                artifact_set=repo.artifact_sets[member.artifact_set_4pc],
                current_team_builds=builds,
                rotation=rotation,
                simulator=simulator,
                registry=registry,
            )
            if (
                new_build.main_stats != old_build.main_stats
                or new_build.substat_rolls != old_build.substat_rolls
            ):
                changed = True
            builds[member.character_id] = new_build

        new_dps = simulator.evaluate_team_dps(builds, rotation)
        delta_rel = abs(new_dps - prev_dps) / max(prev_dps, 1e-12)
        prev_dps = new_dps
        if not changed or (pass_idx >= 2 and delta_rel < convergence_rel_tol):
            converged = True
            break

    final_sim = simulator.simulate(builds, rotation, record_breakdowns=True)

    weight_tables: dict[str, CharacterWeightTable | None] = {}
    for member in profile.members:
        if compute_weights:
            weight_tables[member.character_id] = compute_character_weights(
                constants=repo.constants,
                member=member,
                character=repo.characters[member.character_id],
                weapon=repo.weapons[member.weapon.weapon_id],
                artifact_set=repo.artifact_sets[member.artifact_set_4pc],
                builds=builds,
                rotation=rotation,
                simulator=simulator,
                registry=registry,
            )
        else:
            weight_tables[member.character_id] = None

    return TeamOptimizationResult(
        profile_id=profile.id,
        profile_name=profile.name,
        passes_run=passes_run,
        converged=converged,
        simulation=final_sim,
        builds=builds,
        weight_tables=weight_tables,
    )
