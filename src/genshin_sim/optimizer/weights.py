"""Normalized marginal substat weight calculator (+1 roll vs. +1 CRIT roll)."""

from __future__ import annotations

from collections.abc import Mapping

from genshin_sim.mechanics.registry import HookRegistry
from genshin_sim.mechanics.simulator import RotationSimulator
from genshin_sim.mechanics.stats import (
    apply_substat_rolls,
    build_base_stat_sheet_without_substats,
)
from genshin_sim.models.artifact import ArtifactSetData
from genshin_sim.models.character import CharacterData
from genshin_sim.models.common import SubstatKey, SubstatMode
from genshin_sim.models.constants import ConstantsConfig
from genshin_sim.models.profile import TeamMemberConfig
from genshin_sim.models.results import (
    CharacterBuild,
    CharacterWeightTable,
    SubstatRolls,
    SubstatWeightEntry,
)
from genshin_sim.models.rotation import RotationData
from genshin_sim.models.weapon import WeaponData
from genshin_sim.optimizer.allocators import allocate_crit_low_for_stat
from genshin_sim.optimizer.constraints import (
    crit_low_roll_split,
    max_rolls_for_substat,
    required_min_crit_rate_rolls,
    solve_er_budget,
)


def compute_character_weights(
    *,
    constants: ConstantsConfig,
    member: TeamMemberConfig,
    character: CharacterData,
    weapon: WeaponData,
    artifact_set: ArtifactSetData,
    builds: Mapping[str, CharacterBuild],
    rotation: RotationData,
    simulator: RotationSimulator,
    registry: HookRegistry,
) -> CharacterWeightTable | None:
    """Compute normalized marginal substat weights (delta_dps_stat / delta_dps_crit)."""
    if member.substat_mode == SubstatMode.SUPRE:
        return None

    build = builds[member.character_id]
    main_stats = build.main_stats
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
    cap_cr = max_rolls_for_substat(SubstatKey.CRIT_RATE, main_stats, constants)
    cap_cd = max_rolls_for_substat(SubstatKey.CRIT_DMG, main_stats, constants)

    prepared = simulator.prepare(builds, rotation)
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

    def _eval(rolls: SubstatRolls) -> float:
        return prepared.evaluate_with_override(
            member.character_id, apply_substat_rolls(base_sheet, rolls, constants)
        )

    def _delta_dps_crit(base_rolls: SubstatRolls, base_dps: float) -> float | None:
        gains: list[float] = []
        if base_rolls.get(SubstatKey.CRIT_RATE) + 1 <= cap_cr:
            gains.append(_eval(base_rolls.with_added_roll(SubstatKey.CRIT_RATE, 1)) - base_dps)
        if base_rolls.get(SubstatKey.CRIT_DMG) + 1 <= cap_cd:
            gains.append(_eval(base_rolls.with_added_roll(SubstatKey.CRIT_DMG, 1)) - base_dps)
        if not gains:
            return None
        return max(gains)

    candidate_stats = (
        member.candidate_weight_stats
        if member.candidate_weight_stats is not None
        else character.candidate_weight_stats
    )
    filtered_stats = [
        s
        for s in candidate_stats
        if s not in (SubstatKey.CRIT_RATE, SubstatKey.CRIT_DMG)
        and (s != SubstatKey.ER_PCT or character.has_er_damage_conversion)
    ]

    # CRIT_RATE and CRIT_DMG are assigned fixed normalized weight 1.0 per SPEC.md Section 4.3.
    entries: list[SubstatWeightEntry] = [
        SubstatWeightEntry(
            stat=SubstatKey.CRIT_RATE,
            normalized_weight=1.0,
            note="Fixed CRIT reference weight (1.0)",
        ),
        SubstatWeightEntry(
            stat=SubstatKey.CRIT_DMG,
            normalized_weight=1.0,
            note="Fixed CRIT reference weight (1.0)",
        ),
    ]

    if member.substat_mode == SubstatMode.CRIT_HIG:
        base_rolls = build.substat_rolls
        base_dps = _eval(base_rolls)
        delta_crit = _delta_dps_crit(base_rolls, base_dps)
        for stat in filtered_stats:
            cap_stat = max_rolls_for_substat(stat, main_stats, constants)
            if base_rolls.get(stat) + 1 > cap_stat:
                entries.append(
                    SubstatWeightEntry(
                        stat=stat,
                        normalized_weight=0.0,
                        feasible=False,
                        note=f"+1 roll exceeds max_rolls({stat.value})={cap_stat}",
                    )
                )
                continue
            probe_rolls = base_rolls.with_added_roll(stat, 1)
            dps_plus1 = _eval(probe_rolls)
            delta_stat = dps_plus1 - base_dps
            raw_pct = (delta_stat / base_dps) * 100.0 if base_dps > 0.0 else 0.0
            if delta_crit is None or delta_crit <= 0.0:
                entries.append(
                    SubstatWeightEntry(
                        stat=stat,
                        normalized_weight=0.0,
                        raw_pct_team_dps_gain=raw_pct,
                        delta_dps_stat=delta_stat,
                        delta_dps_crit=delta_crit,
                        base_team_dps=base_dps,
                        probe_total_rolls=probe_rolls.total_rolls(),
                        feasible=False,
                        note="Non-positive or infeasible CRIT reference gain",
                    )
                )
            else:
                entries.append(
                    SubstatWeightEntry(
                        stat=stat,
                        normalized_weight=delta_stat / delta_crit,
                        raw_pct_team_dps_gain=raw_pct,
                        delta_dps_stat=delta_stat,
                        delta_dps_crit=delta_crit,
                        base_team_dps=base_dps,
                        probe_total_rolls=probe_rolls.total_rolls(),
                        feasible=True,
                    )
                )
        return CharacterWeightTable(
            character_id=member.character_id,
            substat_mode=member.substat_mode,
            main_stats=main_stats,
            er_rolls_used=er_plan.r_er,
            baseline_total_rolls=base_rolls.total_rolls(),
            entries=entries,
        )

    # Mode B: CRIT_LOW (per-stat 1:2 baseline with N_total in {27, 28, 29}, probe = N_total + 1).
    _, _, n_total = crit_low_roll_split(er_plan.r_er, constants.artifact_budget.base_substat_rolls)
    min_cr_rolls = (
        required_min_crit_rate_rolls(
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
        or 0
    )

    for stat in filtered_stats:
        alloc = allocate_crit_low_for_stat(
            constants=constants,
            main_stats=main_stats,
            er_plan=er_plan,
            fill_stat=stat,
            min_cr_rolls=min_cr_rolls,
            evaluate=_eval,
        )
        if alloc is None:
            entries.append(
                SubstatWeightEntry(
                    stat=stat,
                    normalized_weight=0.0,
                    feasible=False,
                    note="Infeasible CRIT_LOW baseline for this stat under per-piece caps",
                )
            )
            continue

        base_rolls = alloc.substat_rolls
        base_dps = alloc.team_dps
        cap_stat = max_rolls_for_substat(stat, main_stats, constants)
        if base_rolls.get(stat) + 1 > cap_stat:
            entries.append(
                SubstatWeightEntry(
                    stat=stat,
                    normalized_weight=0.0,
                    base_team_dps=base_dps,
                    feasible=False,
                    note=f"+1 roll exceeds max_rolls({stat.value})={cap_stat}",
                )
            )
            continue

        delta_crit = _delta_dps_crit(base_rolls, base_dps)
        probe_rolls = base_rolls.with_added_roll(stat, 1)
        dps_plus1 = _eval(probe_rolls)
        delta_stat = dps_plus1 - base_dps
        raw_pct = (delta_stat / base_dps) * 100.0 if base_dps > 0.0 else 0.0
        if delta_crit is None or delta_crit <= 0.0:
            entries.append(
                SubstatWeightEntry(
                    stat=stat,
                    normalized_weight=0.0,
                    raw_pct_team_dps_gain=raw_pct,
                    delta_dps_stat=delta_stat,
                    delta_dps_crit=delta_crit,
                    base_team_dps=base_dps,
                    probe_total_rolls=probe_rolls.total_rolls(),
                    feasible=False,
                    note="Non-positive or infeasible CRIT reference gain",
                )
            )
        else:
            entries.append(
                SubstatWeightEntry(
                    stat=stat,
                    normalized_weight=delta_stat / delta_crit,
                    raw_pct_team_dps_gain=raw_pct,
                    delta_dps_stat=delta_stat,
                    delta_dps_crit=delta_crit,
                    base_team_dps=base_dps,
                    probe_total_rolls=probe_rolls.total_rolls(),
                    feasible=True,
                )
            )

    return CharacterWeightTable(
        character_id=member.character_id,
        substat_mode=member.substat_mode,
        main_stats=main_stats,
        er_rolls_used=er_plan.r_er,
        baseline_total_rolls=n_total,
        entries=entries,
    )
