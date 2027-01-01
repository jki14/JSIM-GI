"""End-to-end synthetic tests for CRIT_HIG, CRIT_LOW, SUPRE, weights, and weapon benchmarks."""

from __future__ import annotations

import math

import pytest

from genshin_sim.benchmarks.weapons import run_weapon_benchmark
from genshin_sim.mechanics.simulator import RotationSimulator
from genshin_sim.models.common import MainStatKey, SubstatKey, SubstatMode
from genshin_sim.models.constants import ConstantsConfig
from genshin_sim.optimizer.constraints import crit_low_roll_split, solve_er_budget
from genshin_sim.optimizer.main_stats import build_character_snapshot
from genshin_sim.optimizer.team_optimizer import optimize_team
from genshin_sim.reporting.formatters import (
    format_team_result_json,
    format_team_summary_markdown,
    format_weapon_benchmark_csv,
    format_weapon_benchmark_json,
    format_weapon_benchmark_markdown,
    format_weight_table_csv,
    format_weight_table_markdown,
)
from tests.conftest import build_synthetic_ecosystem


@pytest.mark.unit
def test_end_to_end_team_optimization_modes_and_roll_conservation(
    constants: ConstantsConfig,
) -> None:
    repo, profile, enemy, registry = build_synthetic_ecosystem(constants)
    result = optimize_team(
        repo=repo,
        profile=profile,
        enemy=enemy,
        registry=registry,
        compute_weights=True,
    )

    assert result.converged is True
    assert result.simulation.team_dps > 0.0
    assert math.isclose(
        sum(result.simulation.character_share_pct.values()), 100.0, rel_tol=1e-9
    )

    # 1. syn_carry (CRIT_LOW): roll count == r_er + 3*ceil((27 - r_er)/3) in {27, 28, 29}
    carry_build = result.builds["syn_carry"]
    _r_nc, r_c, expected_total = crit_low_roll_split(carry_build.er_rolls_used, 27)
    assert expected_total in (27, 28, 29)
    assert carry_build.substat_rolls.total_rolls() == expected_total
    assert (
        carry_build.substat_rolls.get(SubstatKey.CRIT_RATE)
        + carry_build.substat_rolls.get(SubstatKey.CRIT_DMG)
        == r_c
    )
    assert carry_build.total_er_pct >= carry_build.er_requirement_pct - 1e-9

    # 2. syn_subdps (CRIT_HIG): exact 27 rolls, all non-ER rolls in CRIT_RATE/CRIT_DMG
    subdps_build = result.builds["syn_subdps"]
    assert subdps_build.substat_rolls.total_rolls() == 27
    assert (
        subdps_build.substat_rolls.get(SubstatKey.CRIT_RATE)
        + subdps_build.substat_rolls.get(SubstatKey.CRIT_DMG)
        == 27 - subdps_build.er_rolls_used
    )
    assert subdps_build.total_er_pct >= subdps_build.er_requirement_pct - 1e-9

    # 3. syn_buffer (SUPRE <=4 stats + Favonius min CR 30%): exact 27 rolls, weights=None
    buffer_build = result.builds["syn_buffer"]
    assert buffer_build.substat_rolls.total_rolls() == 27
    assert buffer_build.stat_sheet.crit_rate * 100.0 >= 30.0 - 1e-9
    assert result.weight_tables["syn_buffer"] is None
    # Because syn_buffer shares 25% of its total ATK to teammates, it prioritizes ATK% on Goblet!
    assert buffer_build.main_stats.goblet == MainStatKey.ATK_PCT

    # 4. syn_support (SUPRE with 5 active stats -> coordinate ascent): exact 27 rolls, weights=None
    support_build = result.builds["syn_support"]
    assert support_build.substat_rolls.total_rolls() == 27
    assert result.weight_tables["syn_support"] is None


@pytest.mark.unit
def test_crit_low_high_er_no_nine_roll_cap(constants: ConstantsConfig) -> None:
    repo, profile, enemy, registry = build_synthetic_ecosystem(constants)
    # Require 180% ER on syn_carry with no ER Sands allowed -> needs ceil(80 / 5.508) = 15 ER rolls!
    carry_char = repo.characters["syn_carry"].model_copy(
        update={
            "relevant_main_stats": repo.characters["syn_carry"].relevant_main_stats.model_copy(
                update={"sands": [MainStatKey.ATK_PCT]}
            )
        }
    )
    repo.characters["syn_carry"] = carry_char
    high_er_members = [
        m.model_copy(update={"er_requirement_pct": 180.0})
        if m.character_id == "syn_carry"
        else m
        for m in profile.members
    ]
    high_er_profile = profile.model_copy(update={"members": high_er_members})

    result = optimize_team(
        repo=repo,
        profile=high_er_profile,
        enemy=enemy,
        registry=registry,
        compute_weights=True,
    )
    carry_build = result.builds["syn_carry"]
    assert carry_build.er_rolls_used == 15  # Exceeds 9 rolls cleanly without error!
    assert carry_build.substat_rolls.total_rolls() == 27  # 15 + 4 + 8 = 27


@pytest.mark.unit
def test_normalized_marginal_weights_match_manual_perturbation(
    constants: ConstantsConfig,
) -> None:
    repo, profile, enemy, registry = build_synthetic_ecosystem(constants)
    result = optimize_team(
        repo=repo,
        profile=profile,
        enemy=enemy,
        registry=registry,
        compute_weights=True,
    )

    # Check CRIT_HIG weights on syn_subdps manually.
    sub_table = result.weight_tables["syn_subdps"]
    assert sub_table is not None
    assert sub_table.substat_mode == SubstatMode.CRIT_HIG
    assert sub_table.baseline_total_rolls == 27

    by_stat = {e.stat: e for e in sub_table.entries}
    assert by_stat[SubstatKey.CRIT_RATE].normalized_weight == 1.0
    assert by_stat[SubstatKey.CRIT_DMG].normalized_weight == 1.0

    # Independently recompute ATK_PCT weight for syn_subdps.
    sim = RotationSimulator(
        constants=repo.constants,
        characters=repo.characters,
        weapons=repo.weapons,
        artifact_sets=repo.artifact_sets,
        registry=registry,
        enemy=enemy,
    )
    rotation = repo.rotations[profile.rotation_id]
    sub_member = next(m for m in profile.members if m.character_id == "syn_subdps")
    sub_build = result.builds["syn_subdps"]
    er_plan = solve_er_budget(
        constants=constants,
        character=repo.characters["syn_subdps"],
        constellation=sub_member.constellation,
        weapon=repo.weapons[sub_member.weapon.weapon_id],
        refinement=sub_member.weapon.refinement,
        artifact_set=repo.artifact_sets[sub_member.artifact_set_4pc],
        main_stats=sub_build.main_stats,
        er_requirement_pct=sub_member.er_requirement_pct,
        registry=registry,
    )

    def eval_sub(rolls_added: SubstatKey | None) -> float:
        rolls = (
            sub_build.substat_rolls
            if rolls_added is None
            else sub_build.substat_rolls.with_added_roll(rolls_added, 1)
        )
        trial = build_character_snapshot(
            constants=constants,
            member=sub_member,
            character=repo.characters["syn_subdps"],
            weapon=repo.weapons[sub_member.weapon.weapon_id],
            artifact_set=repo.artifact_sets[sub_member.artifact_set_4pc],
            main_stats=sub_build.main_stats,
            substat_rolls=rolls,
            er_plan=er_plan,
            registry=registry,
        )
        team = dict(result.builds)
        team["syn_subdps"] = trial
        return sim.evaluate_team_dps(team, rotation)

    base_dps = eval_sub(None)
    delta_crit = max(
        eval_sub(SubstatKey.CRIT_RATE) - base_dps,
        eval_sub(SubstatKey.CRIT_DMG) - base_dps,
    )
    delta_atk = eval_sub(SubstatKey.ATK_PCT) - base_dps
    atk_entry = by_stat[SubstatKey.ATK_PCT]
    assert atk_entry.probe_total_rolls == 28
    assert math.isclose(atk_entry.normalized_weight, delta_atk / delta_crit, rel_tol=1e-12)
    assert 0.0 < by_stat[SubstatKey.FLAT_ATK].normalized_weight < atk_entry.normalized_weight

    # Check CRIT_LOW weights on syn_carry.
    carry_table = result.weight_tables["syn_carry"]
    assert carry_table is not None
    carry_by_stat = {e.stat: e for e in carry_table.entries}
    assert carry_by_stat[SubstatKey.CRIT_RATE].normalized_weight == 1.0
    assert carry_by_stat[SubstatKey.CRIT_DMG].normalized_weight == 1.0
    expected_probe_rolls = carry_table.baseline_total_rolls + 1
    assert carry_by_stat[SubstatKey.ATK_PCT].probe_total_rolls == expected_probe_rolls
    assert carry_by_stat[SubstatKey.EM].normalized_weight > 0.0  # Carry triggers Vaporize!


@pytest.mark.unit
def test_weapon_benchmarks_reoptimize_and_rank_fairly(constants: ConstantsConfig) -> None:
    repo, profile, enemy, registry = build_synthetic_ecosystem(constants)
    baseline = optimize_team(
        repo=repo,
        profile=profile,
        enemy=enemy,
        registry=registry,
        compute_weights=True,
    )
    bench = run_weapon_benchmark(
        repo=repo,
        profile=profile,
        enemy=enemy,
        registry=registry,
        spec=profile.weapon_benchmarks[0],
        baseline_result=baseline,
    )

    assert len(bench.rows) == 3
    # Sorted descending by Team DPS.
    assert bench.rows[0].team_dps >= bench.rows[1].team_dps >= bench.rows[2].team_dps
    # 5-star signature CRIT sword should clearly beat the 4-star baseline sword.
    assert bench.rows[0].weapon_id == "syn_sword_crit"
    assert bench.rows[0].improvement_pct > 10.0

    # ER sword (55.1% ER) completely covers syn_carry's 155% ER -> 0 ER substat rolls!
    er_row = next(r for r in bench.rows if r.weapon_id == "syn_sword_er")
    base_row = next(r for r in bench.rows if r.is_baseline)
    assert er_row.er_rolls_used == 0
    assert er_row.optimal_main_stats.sands != MainStatKey.ER_PCT
    assert math.isclose(base_row.improvement_pct, 0.0, abs_tol=1e-12)

    # Smoke-test all report renderers (Markdown, CSV, JSON).
    assert "Team Summary" in format_team_summary_markdown(baseline)
    carry_table = baseline.weight_tables["syn_carry"]
    assert carry_table is not None
    assert "Normalized Weight" in format_weight_table_markdown(carry_table)
    assert "normalized_weight" in format_weight_table_csv(carry_table)
    assert "Weapon Benchmark" in format_weapon_benchmark_markdown(bench)
    assert "improvement_pct" in format_weapon_benchmark_csv(bench)
    assert '"team_dps"' in format_team_result_json(baseline)
    assert '"baseline_team_dps"' in format_weapon_benchmark_json(bench)
