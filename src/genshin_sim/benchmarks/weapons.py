"""Expected Team DPS weapon comparison runner with fair per-weapon re-optimization."""

from __future__ import annotations

from genshin_sim.data_loader import DataRepository
from genshin_sim.mechanics.registry import HookRegistry
from genshin_sim.mechanics.simulator import RotationSimulator
from genshin_sim.models.profile import (
    EnemyConfig,
    TeamMemberConfig,
    TeamProfile,
    WeaponBenchmarkSpec,
    WeaponRef,
)
from genshin_sim.models.results import (
    TeamOptimizationResult,
    WeaponBenchmarkResult,
    WeaponBenchmarkRow,
)
from genshin_sim.optimizer.main_stats import optimize_character_build
from genshin_sim.optimizer.team_optimizer import optimize_team


def _replace_member_weapon(
    profile: TeamProfile, target_char_id: str, new_weapon: WeaponRef
) -> tuple[TeamProfile, TeamMemberConfig]:
    new_members: list[TeamMemberConfig] = []
    updated_target: TeamMemberConfig | None = None
    for member in profile.members:
        if member.character_id == target_char_id:
            replaced = member.model_copy(update={"weapon": new_weapon})
            new_members.append(replaced)
            updated_target = replaced
        else:
            new_members.append(member)
    if updated_target is None:
        raise ValueError(f"Target character {target_char_id!r} not found in profile {profile.id!r}")
    updated_profile = profile.model_copy(update={"members": new_members})
    return updated_profile, updated_target


def run_weapon_benchmark(
    *,
    repo: DataRepository,
    profile: TeamProfile,
    enemy: EnemyConfig,
    registry: HookRegistry,
    spec: WeaponBenchmarkSpec,
    baseline_result: TeamOptimizationResult | None = None,
) -> WeaponBenchmarkResult:
    """Compare candidate weapons for target_character_id under fixed er_requirement_pct."""
    repo.validate_profile(profile, registry=registry)
    if baseline_result is None:
        baseline_result = optimize_team(
            repo=repo,
            profile=profile,
            enemy=enemy,
            registry=registry,
            compute_weights=False,
        )

    target_id = spec.target_character_id
    target_baseline_build = baseline_result.builds[target_id]
    baseline_weapon = WeaponRef(
        weapon_id=target_baseline_build.weapon_id,
        refinement=target_baseline_build.refinement,
    )
    baseline_dps = baseline_result.simulation.team_dps

    # Ensure baseline weapon appears once in the evaluated candidate list.
    candidates: list[WeaponRef] = [baseline_weapon]
    seen: set[tuple[str, int]] = {(baseline_weapon.weapon_id, baseline_weapon.refinement)}
    for cand in spec.candidates:
        key = (cand.weapon_id, cand.refinement)
        if key not in seen:
            seen.add(key)
            candidates.append(cand)

    rotation = repo.rotations[profile.rotation_id]
    simulator = RotationSimulator(
        constants=repo.constants,
        characters=repo.characters,
        weapons=repo.weapons,
        artifact_sets=repo.artifact_sets,
        registry=registry,
        enemy=enemy,
    )

    rows: list[WeaponBenchmarkRow] = []
    for cand in candidates:
        is_baseline = (
            cand.weapon_id == baseline_weapon.weapon_id
            and cand.refinement == baseline_weapon.refinement
        )
        if is_baseline:
            sim_result = baseline_result.simulation
            cand_build = target_baseline_build
        elif spec.reoptimize_teammates:
            cand_profile, _ = _replace_member_weapon(profile, target_id, cand)
            opt_res = optimize_team(
                repo=repo,
                profile=cand_profile,
                enemy=enemy,
                registry=registry,
                compute_weights=False,
            )
            sim_result = opt_res.simulation
            cand_build = opt_res.builds[target_id]
        else:
            _, updated_member = _replace_member_weapon(profile, target_id, cand)
            cand_build, _ = optimize_character_build(
                constants=repo.constants,
                member=updated_member,
                character=repo.characters[target_id],
                weapon=repo.weapons[cand.weapon_id],
                artifact_set=repo.artifact_sets[updated_member.artifact_set_4pc],
                current_team_builds=baseline_result.builds,
                rotation=rotation,
                simulator=simulator,
                registry=registry,
            )
            cand_builds = dict(baseline_result.builds)
            cand_builds[target_id] = cand_build
            sim_result = simulator.simulate(cand_builds, rotation, record_breakdowns=False)

        delta_dps = sim_result.team_dps - baseline_dps
        improvement_pct = (delta_dps / baseline_dps) * 100.0 if baseline_dps > 0.0 else 0.0
        rows.append(
            WeaponBenchmarkRow(
                weapon_id=cand.weapon_id,
                weapon_name=repo.weapons[cand.weapon_id].name,
                refinement=cand.refinement,
                is_baseline=is_baseline,
                optimal_main_stats=cand_build.main_stats,
                er_rolls_used=cand_build.er_rolls_used,
                substat_rolls=cand_build.substat_rolls,
                team_dps=sim_result.team_dps,
                personal_dps=sim_result.character_dps[target_id],
                personal_dps_share_pct=sim_result.character_share_pct[target_id],
                delta_team_dps=delta_dps,
                improvement_pct=improvement_pct,
            )
        )

    rows.sort(key=lambda row: row.team_dps, reverse=True)
    return WeaponBenchmarkResult(
        profile_id=profile.id,
        target_character_id=target_id,
        baseline_weapon_id=baseline_weapon.weapon_id,
        baseline_refinement=baseline_weapon.refinement,
        baseline_team_dps=baseline_dps,
        reoptimize_teammates=spec.reoptimize_teammates,
        rows=rows,
    )
