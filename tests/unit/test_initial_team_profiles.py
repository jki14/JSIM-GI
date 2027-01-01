"""Integration tests for team_profile_1, team_profile_2, and Direct Stellar-Conduct math."""

from __future__ import annotations

import math

import pytest

from genshin_sim.data_loader import DataRepository
from genshin_sim.mechanics.damage import compute_direct_stellar_damage
from genshin_sim.mechanics.registry import create_default_registry
from genshin_sim.models.common import SubstatKey, SubstatMode
from genshin_sim.models.constants import ConstantsConfig
from genshin_sim.optimizer.constraints import crit_low_roll_split
from genshin_sim.optimizer.team_optimizer import optimize_team
from tests.conftest import DATA_DIR


@pytest.mark.unit
def test_direct_stellar_conduct_formula_bypasses_def(constants: ConstantsConfig) -> None:
    em = 200.0
    em_bonus = (6.0 * em) / (em + 2000.0)
    # raw=10000, polestar=1.9, base_bonus=0.28, stellar_dmg=0.90, elevation=1.25, CR=0.8, CD=1.5
    # RES = 0.10 - 0.30 = -0.20 -> RES_mult = 1.10
    expected = (
        (10000.0 * 1.9 * 1.28 * (1.0 + em_bonus + 0.90))
        * 1.25
        * (1.0 + 0.80 * 1.50)
        * 1.10
    )
    actual = compute_direct_stellar_damage(
        raw_talent_dmg=10000.0,
        polestar_mult=1.9,
        base_reaction_dmg_bonus=0.28,
        em=em,
        stellar_dmg_bonus=0.90,
        elevation_mult=1.25,
        crit_rate=0.80,
        crit_dmg=1.50,
        base_res=0.10,
        res_shred=0.30,
        reactions=constants.reactions,
    )
    assert math.isclose(actual, expected, rel_tol=1e-12)


@pytest.mark.unit
@pytest.mark.parametrize("profile_id", ["team_profile_1", "team_profile_2"])
def test_initial_team_profiles_load_and_optimize_end_to_end(profile_id: str) -> None:
    registry = create_default_registry()
    repo = DataRepository.from_directory(DATA_DIR, registry=registry)
    pfile, profile = repo.get_profile(profile_id)
    repo.validate_profile(profile, registry=registry)

    result = optimize_team(
        repo=repo,
        profile=profile,
        enemy=pfile.enemy,
        registry=registry,
        compute_weights=True,
    )

    assert result.converged is True
    assert result.simulation.team_dps > 0.0
    assert math.isclose(sum(result.simulation.character_share_pct.values()), 100.0, rel_tol=1e-9)

    for member in profile.members:
        build = result.builds[member.character_id]
        assert build.total_er_pct >= member.er_requirement_pct - 1e-9
        if member.substat_mode == SubstatMode.CRIT_LOW:
            _, _, expected_total = crit_low_roll_split(build.er_rolls_used, 27)
            assert build.substat_rolls.total_rolls() == expected_total
            table = result.weight_tables[member.character_id]
            assert table is not None
            by_stat = {e.stat: e for e in table.entries}
            assert by_stat[SubstatKey.CRIT_RATE].normalized_weight == 1.0
            assert by_stat[SubstatKey.CRIT_DMG].normalized_weight == 1.0
            assert by_stat[SubstatKey.ATK_PCT].normalized_weight > 0.0
        elif member.substat_mode == SubstatMode.SUPRE:
            assert build.substat_rolls.total_rolls() == 27
            assert result.weight_tables[member.character_id] is None


@pytest.mark.unit
def test_rotations_have_monotonic_timestamps_and_odette_c1_extra_hit_fires() -> None:
    registry = create_default_registry()
    repo = DataRepository.from_directory(DATA_DIR, registry=registry)
    for rot_id, rot in repo.rotations.items():
        times = [ev.time_s for ev in rot.sequence]
        assert times == sorted(times), f"Rotation {rot_id} has non-monotonic event timestamps"

    # Verify Odette C1 extra hit appears in team_profile_2 breakdown and gets Stellar hooks.
    pfile, profile = repo.get_profile("team_profile_2")
    result = optimize_team(
        repo=repo,
        profile=profile,
        enemy=pfile.enemy,
        registry=registry,
        compute_weights=False,
    )
    c1_hits = [h for h in result.simulation.hit_breakdowns if h.action_id == "odette_c1_duet_burst"]
    assert len(c1_hits) == 1
    assert c1_hits[0].total_damage > 100_000.0

