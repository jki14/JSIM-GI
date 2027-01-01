"""Unit tests for the pure Genshin Impact damage & reaction formula kernel."""

from __future__ import annotations

import math

import pytest

from genshin_sim.mechanics.damage import (
    additive_reaction_bonus,
    amplifying_multiplier,
    compute_direct_hit_damage,
    crit_multiplier,
    def_multiplier,
    res_multiplier,
    transformative_damage,
)
from genshin_sim.models.common import ReactionType
from genshin_sim.models.constants import ConstantsConfig


@pytest.mark.unit
def test_def_multiplier_lv90_vs_lv110_baseline() -> None:
    # SPEC.md Section 2.2 reference check: 190 / 400 == 0.475 exactly.
    assert math.isclose(def_multiplier(char_level=90, enemy_level=110), 0.475, rel_tol=1e-12)


@pytest.mark.unit
def test_def_multiplier_with_shred_and_ignore() -> None:
    # 190 / (190 + 210 * (1 - 0.30) * (1 - 0.60)) = 190 / (190 + 58.8)
    expected = 190.0 / (190.0 + 210.0 * 0.70 * 0.40)
    actual = def_multiplier(char_level=90, enemy_level=110, def_shred=0.30, def_ignore=0.60)
    assert math.isclose(actual, expected, rel_tol=1e-12)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("base_res", "res_shred", "expected"),
    [
        (0.10, 0.00, 0.90),  # 0 <= 0.10 < 0.75
        (0.10, 0.10, 1.00),  # boundary RES = 0.0
        (0.10, 0.40, 1.15),  # RES = -0.30 -> 1 - (-0.30)/2 = 1.15
        (0.75, 0.00, 0.25),  # boundary RES = 0.75 -> 1 / (4*0.75 + 1) = 0.25
        (0.90, 0.00, 1.0 / 4.6),  # RES >= 0.75
    ],
)
def test_res_multiplier_piecewise_curve(
    base_res: float, res_shred: float, expected: float
) -> None:
    assert math.isclose(
        res_multiplier(base_res=base_res, res_shred=res_shred),
        expected,
        rel_tol=1e-12,
    )


@pytest.mark.unit
def test_crit_multiplier_clamping_and_non_crit() -> None:
    assert math.isclose(crit_multiplier(crit_rate=-0.2, crit_dmg=2.0), 1.0, rel_tol=1e-12)
    assert math.isclose(crit_multiplier(crit_rate=0.75, crit_dmg=1.5), 2.125, rel_tol=1e-12)
    assert math.isclose(crit_multiplier(crit_rate=1.35, crit_dmg=1.5), 2.5, rel_tol=1e-12)
    assert math.isclose(
        crit_multiplier(crit_rate=0.80, crit_dmg=2.0, can_crit=False), 1.0, rel_tol=1e-12
    )


@pytest.mark.unit
def test_reactions_amp_additive_and_transformative(constants: ConstantsConfig) -> None:
    reactions = constants.reactions
    em = 200.0

    # Amplifying: 1.5 * (1 + 2.78*200/1600 + 0.15)
    amp_expected = 1.5 * (1.0 + (2.78 * em) / (em + 1400.0) + 0.15)
    assert math.isclose(
        amplifying_multiplier(
            reaction=ReactionType.VAPORIZE_REVERSE,
            em=em,
            reaction_dmg_bonus=0.15,
            reactions=reactions,
        ),
        amp_expected,
        rel_tol=1e-12,
    )

    # Additive: 1446.853458 * 1.15 * (1 + 5*200/1400)
    add_expected = reactions.level_90_base_multiplier * 1.15 * (1.0 + (5.0 * em) / (em + 1200.0))
    assert math.isclose(
        additive_reaction_bonus(
            reaction=ReactionType.AGGRAVATE,
            em=em,
            reaction_dmg_bonus=0.0,
            reactions=reactions,
        ),
        add_expected,
        rel_tol=1e-12,
    )

    # Transformative: 1446.853458 * 3.0 * (1 + 16*200/2200) * 0.90
    trans_expected = (
        reactions.level_90_base_multiplier * 3.0 * (1.0 + (16.0 * em) / (em + 2000.0)) * 0.90
    )
    assert math.isclose(
        transformative_damage(
            reaction=ReactionType.HYPERBLOOM,
            em=em,
            reaction_dmg_bonus=0.0,
            base_res=0.10,
            res_shred=0.0,
            reactions=reactions,
        ),
        trans_expected,
        rel_tol=1e-12,
    )


@pytest.mark.unit
def test_compute_direct_hit_damage_exact() -> None:
    # Base=4000, DMG_Mult=1.466, CRIT=1+0.7*1.4=1.98, Amp=1.5, DEF=0.475, RES=0.90
    expected = 4000.0 * 1.466 * 1.98 * 1.5 * 0.475 * 0.90
    actual = compute_direct_hit_damage(
        raw_talent_dmg=3500.0,
        flat_dmg_bonus=500.0,
        dmg_bonus=0.466,
        crit_rate=0.70,
        crit_dmg=1.40,
        amp_mult=1.5,
        char_level=90,
        enemy_level=110,
        base_res=0.10,
    )
    assert math.isclose(actual, expected, rel_tol=1e-12)
