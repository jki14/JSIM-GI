"""Unit tests for ER% accounting, roll conservation, main-stat exclusion, and schemas."""

from __future__ import annotations

import math

import pytest
import yaml
from pydantic import ValidationError

from genshin_sim.models.common import MainStatKey, StatBonus, StatKey, SubstatKey
from genshin_sim.models.constants import ConstantsConfig
from genshin_sim.models.profile import ProfileFile
from genshin_sim.models.results import ArtifactMainStats
from genshin_sim.optimizer.constraints import (
    crit_low_roll_split,
    eligible_piece_count,
    max_rolls_for_substat,
    solve_er_budget,
)
from genshin_sim.optimizer.errors import InsufficientERRollBudgetError
from genshin_sim.optimizer.main_stats import initialize_feasible_build
from tests.conftest import DATA_DIR, build_synthetic_ecosystem


@pytest.mark.unit
def test_initial_teams_yaml_validates_strictly() -> None:
    with (DATA_DIR / "profiles" / "initial_teams.yaml").open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    parsed = ProfileFile.model_validate(raw)
    assert parsed.enemy.level == 110
    assert parsed.enemy.all_res_pct == 10.0
    assert [p.id for p in parsed.profiles] == ["team_profile_1", "team_profile_2"]


@pytest.mark.unit
def test_strict_extra_forbid_and_todo_source_rejected() -> None:
    with pytest.raises(ValidationError):
        ProfileFile.model_validate(
            {
                "schema_version": "1.0",
                "profiles": [],
                "unexpected_extra_key": True,
            }
        )
    with pytest.raises(ValidationError):
        ConstantsConfig.model_validate({"schema_version": "1.0", "source": "TODO fill me"})


@pytest.mark.unit
def test_main_stat_exclusion_and_per_piece_caps(constants: ConstantsConfig) -> None:
    # Flower=FLAT_HP, Plume=FLAT_ATK, Sands=ATK_PCT, Goblet=ATK_PCT, Circlet=ATK_PCT
    triple_atk = ArtifactMainStats(
        sands=MainStatKey.ATK_PCT,
        goblet=MainStatKey.ATK_PCT,
        circlet=MainStatKey.ATK_PCT,
    )
    assert eligible_piece_count(SubstatKey.ATK_PCT, triple_atk, constants) == 2
    assert max_rolls_for_substat(SubstatKey.ATK_PCT, triple_atk, constants) == 12
    assert eligible_piece_count(SubstatKey.FLAT_HP, triple_atk, constants) == 4
    assert max_rolls_for_substat(SubstatKey.FLAT_HP, triple_atk, constants) == 24
    assert eligible_piece_count(SubstatKey.FLAT_ATK, triple_atk, constants) == 4
    assert max_rolls_for_substat(SubstatKey.ER_PCT, triple_atk, constants) == 30

    er_sands = ArtifactMainStats(
        sands=MainStatKey.ER_PCT,
        goblet=MainStatKey.ELEMENTAL_DMG_PCT,
        circlet=MainStatKey.CRIT_RATE,
    )
    assert eligible_piece_count(SubstatKey.ER_PCT, er_sands, constants) == 4
    assert max_rolls_for_substat(SubstatKey.ER_PCT, er_sands, constants) == 24
    assert max_rolls_for_substat(SubstatKey.CRIT_RATE, er_sands, constants) == 24
    assert max_rolls_for_substat(SubstatKey.CRIT_DMG, er_sands, constants) == 30


@pytest.mark.unit
def test_er_accounting_self_weapon_set_sands_substats(constants: ConstantsConfig) -> None:
    repo, _, _, registry = build_synthetic_ecosystem(constants)
    # syn_buffer has 100% base + 26.7% ascension = 126.7% self ER
    # syn_polearm_fav has 30.6% weapon ER
    # syn_er_set has 20.0% 2pc ER
    # ER Sands adds 51.8%
    char = repo.characters["syn_buffer"]
    weapon = repo.weapons["syn_polearm_fav"]
    er_set = repo.artifact_sets["syn_er_set"]

    # Without ER Sands: 126.7 + 30.6 + 20.0 = 177.3%;
    # target 200.0 -> deficit 22.7 -> ceil(22.7 / 5.508) = 5 rolls.
    atk_sands = ArtifactMainStats(
        sands=MainStatKey.ATK_PCT,
        goblet=MainStatKey.ATK_PCT,
        circlet=MainStatKey.CRIT_RATE,
    )
    plan_no_sands = solve_er_budget(
        constants=constants,
        character=char,
        constellation=0,
        weapon=weapon,
        refinement=5,
        artifact_set=er_set,
        main_stats=atk_sands,
        er_requirement_pct=200.0,
        registry=registry,
    )
    assert math.isclose(plan_no_sands.char_self_er_pct, 126.7, rel_tol=1e-9)
    assert math.isclose(plan_no_sands.weapon_er_pct, 30.6, rel_tol=1e-9)
    assert math.isclose(plan_no_sands.artifact_set_er_pct, 20.0, rel_tol=1e-9)
    assert math.isclose(plan_no_sands.non_substat_er_pct, 177.3, rel_tol=1e-9)
    assert plan_no_sands.r_er == 5
    assert plan_no_sands.feasible is True

    # With ER Sands: 177.3 + 51.8 = 229.1% >= 200.0 -> r_er = 0
    er_sands = ArtifactMainStats(
        sands=MainStatKey.ER_PCT,
        goblet=MainStatKey.ATK_PCT,
        circlet=MainStatKey.CRIT_RATE,
    )
    plan_er_sands = solve_er_budget(
        constants=constants,
        character=char,
        constellation=0,
        weapon=weapon,
        refinement=5,
        artifact_set=er_set,
        main_stats=er_sands,
        er_requirement_pct=200.0,
        registry=registry,
    )
    assert plan_er_sands.r_er == 0
    assert plan_er_sands.max_er_rolls == 24  # min(27, 4*6)

    # er_requirement_pct == 0.0 -> r_er == 0
    plan_zero = solve_er_budget(
        constants=constants,
        character=char,
        constellation=0,
        weapon=weapon,
        refinement=5,
        artifact_set=er_set,
        main_stats=atk_sands,
        er_requirement_pct=0.0,
        registry=registry,
    )
    assert plan_zero.r_er == 0


@pytest.mark.unit
def test_crit_low_roll_split_invariants_across_all_er_rolls() -> None:
    for r_er in range(0, 28):
        r_non_crit, r_crit, n_total = crit_low_roll_split(r_er, base_budget=27)
        assert r_crit == 2 * r_non_crit
        assert n_total == r_er + 3 * math.ceil((27 - r_er) / 3)
        assert n_total in (27, 28, 29)
    # Explicit check with r_er > 9 (verifying no 9-roll ER cap):
    assert crit_low_roll_split(14, 27) == (5, 10, 29)
    assert crit_low_roll_split(15, 27) == (4, 8, 27)
    assert crit_low_roll_split(16, 27) == (4, 8, 28)


@pytest.mark.unit
def test_insufficient_er_roll_budget_raises_with_diagnostics(constants: ConstantsConfig) -> None:
    repo, profile, _, registry = build_synthetic_ecosystem(constants)
    carry_member = profile.members[0].model_copy(update={"er_requirement_pct": 400.0})
    char = repo.characters["syn_carry"]
    weapon = repo.weapons["syn_sword_base"]
    art_set = repo.artifact_sets["syn_dps_set"]

    # Best non-substat ER is 100% + 51.8% (ER Sands) = 151.8%, max 24 rolls -> 283.992%
    # vs 100% + 27 ER rolls (ATK Sands) = 248.716%. Best achievable is 283.992% < 400%.
    with pytest.raises(InsufficientERRollBudgetError) as exc_info:
        initialize_feasible_build(
            constants=constants,
            member=carry_member,
            character=char,
            weapon=weapon,
            artifact_set=art_set,
            registry=registry,
        )

    err = exc_info.value
    assert err.character_id == "syn_carry"
    assert err.weapon_id == "syn_sword_base"
    assert math.isclose(err.er_requirement_pct, 400.0, rel_tol=1e-9)
    assert math.isclose(err.best_achievable_er_pct, 100.0 + 51.8 + 24 * 5.508, rel_tol=1e-9)
    assert err.min_required_rolls > err.max_allowed_rolls


@pytest.mark.unit
def test_weapon_static_passive_er_credited(constants: ConstantsConfig) -> None:
    repo, _, _, registry = build_synthetic_ecosystem(constants)
    char = repo.characters["syn_carry"]
    art_set = repo.artifact_sets["syn_dps_set"]
    er_sword = repo.weapons["syn_sword_er"].model_copy(
        update={"static_passive_bonuses": {1: [StatBonus(stat=StatKey.ER_PCT, value=0.10)]}}
    )
    atk_sands = ArtifactMainStats(
        sands=MainStatKey.ATK_PCT,
        goblet=MainStatKey.ELEMENTAL_DMG_PCT,
        circlet=MainStatKey.CRIT_RATE,
    )
    plan = solve_er_budget(
        constants=constants,
        character=char,
        constellation=0,
        weapon=er_sword,
        refinement=1,
        artifact_set=art_set,
        main_stats=atk_sands,
        er_requirement_pct=165.1,
        registry=registry,
    )
    assert math.isclose(plan.weapon_er_pct, 65.1, rel_tol=1e-9)
    assert plan.r_er == 0
