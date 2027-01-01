"""Hand-calculated golden reference tests (single hit + full 4-character rotation)."""

from __future__ import annotations

import math
from collections.abc import Mapping

import pytest

from genshin_sim.mechanics.registry import (
    ActiveBuffState,
    BuffEventContext,
    HookRegistry,
    StatDelta,
)
from genshin_sim.mechanics.simulator import RotationSimulator
from genshin_sim.mechanics.stats import build_stat_sheet
from genshin_sim.models.artifact import ArtifactSetData
from genshin_sim.models.character import (
    BaseCharacterStats,
    CharacterData,
    RelevantMainStats,
    ScalingTerm,
    TalentActionSpec,
)
from genshin_sim.models.common import (
    DamageCategory,
    DamageElement,
    Element,
    HookBinding,
    HookParamValue,
    MainStatKey,
    ReactionType,
    ScalingStat,
    StatBonus,
    StatKey,
    SubstatKey,
    SubstatMode,
    TalentType,
    WeaponType,
)
from genshin_sim.models.constants import ConstantsConfig
from genshin_sim.models.profile import EnemyConfig
from genshin_sim.models.results import ArtifactMainStats, CharacterBuild, SubstatRolls
from genshin_sim.models.rotation import BuffEvent, RotationData, RotationEvent
from genshin_sim.models.weapon import WeaponData


@pytest.mark.golden
def test_golden_single_hit_vaporize_reverse(constants: ConstantsConfig) -> None:
    """Hand-calculated single reverse-Vaporize hit at Lv.90 vs Lv.110 enemy (rel_tol < 1e-4)."""
    registry = HookRegistry()

    def golden_res_def_shred(
        ctx: BuffEventContext, params: Mapping[str, HookParamValue]
    ) -> list[ActiveBuffState]:
        if ctx.buff_event.event_id != "golden_debuff":
            return []
        return [
            ActiveBuffState(
                buff_id="golden_shred",
                source_actor=ctx.owner_id,
                target_scope="team",
                expires_at_s=ctx.event.time_s + 10.0,
                def_shred_add=0.15,
                res_shred_add=0.20,
            )
        ]

    registry.register_buff_state("golden_res_def_shred", golden_res_def_shred)

    hero = CharacterData(
        schema_version="1.0",
        id="g_hero",
        name="Golden Pyro Hero",
        source="Hand-calculated golden fixture",
        element=Element.PYRO,
        weapon_type=WeaponType.SWORD,
        rarity=5,
        base_stats_lv90=BaseCharacterStats(hp=10000.0, atk=300.0, def_=700.0),
        ascension_stat=StatBonus(stat=StatKey.CRIT_DMG, value=0.384),
        talents={
            "burst": TalentActionSpec(
                talent_type=TalentType.ELEMENTAL_BURST,
                damage_element=DamageElement.PYRO,
                scaling=[ScalingTerm(stat=ScalingStat.ATK, mv_lv10=5.0)],
                damage_categories=[DamageCategory.ELEMENTAL_BURST],
            )
        },
        relevant_main_stats=RelevantMainStats(
            sands=[MainStatKey.ATK_PCT],
            goblet=[MainStatKey.ELEMENTAL_DMG_PCT],
            circlet=[MainStatKey.CRIT_RATE],
        ),
        candidate_weight_stats=[SubstatKey.ATK_PCT],
        active_supre_stats=[SubstatKey.ATK_PCT],
        hooks=[HookBinding(hook_id="golden_res_def_shred")],
    )
    sword = WeaponData(
        schema_version="1.0",
        id="g_sword",
        name="Golden Sword",
        source="Hand-calculated golden fixture",
        weapon_type=WeaponType.SWORD,
        rarity=5,
        base_atk_lv90=600.0,
        secondary_stat=StatBonus(stat=StatKey.EM, value=100.0),
    )
    art_set = ArtifactSetData(
        schema_version="1.0",
        id="g_set",
        name="Golden Set",
        source="Hand-calculated golden fixture",
        two_piece_bonuses=[StatBonus(stat=StatKey.PYRO_DMG_PCT, value=0.15)],
    )
    main_stats = ArtifactMainStats(
        sands=MainStatKey.ATK_PCT,
        goblet=MainStatKey.ELEMENTAL_DMG_PCT,
        circlet=MainStatKey.CRIT_RATE,
    )
    rolls = SubstatRolls(
        rolls={
            SubstatKey.ATK_PCT: 4,
            SubstatKey.EM: 2,
            SubstatKey.CRIT_RATE: 10,
            SubstatKey.CRIT_DMG: 11,
        }
    )
    sheet = build_stat_sheet(
        constants=constants,
        character=hero,
        constellation=0,
        weapon=sword,
        refinement=1,
        artifact_set=art_set,
        main_stats=main_stats,
        substat_rolls=rolls,
        registry=registry,
    )
    build = CharacterBuild(
        character_id="g_hero",
        constellation=0,
        weapon_id="g_sword",
        refinement=1,
        artifact_set_4pc="g_set",
        er_requirement_pct=0.0,
        substat_mode=SubstatMode.CRIT_HIG,
        main_stats=main_stats,
        substat_rolls=rolls,
        er_rolls_used=0,
        total_er_pct=sheet.er * 100.0,
        stat_sheet=sheet,
    )

    # Hand-calculated exact values:
    # Base ATK = 300 + 600 = 900
    # ATK% = 0.466 (Sands) + 4 * 0.049555 = 0.66422
    # Flat ATK = 311 (Plume) -> Total ATK = 900 * 1.66422 + 311 = 1808.798
    # Raw Talent DMG = 1808.798 * 5.0 = 9043.99
    # DMG% = 0.15 (2pc Pyro) + 0.466 (Pyro Goblet) = 0.616 -> DMG_Mult = 1.616
    # CR = 0.05 + 0.311 (Circlet) + 10 * 0.033065 = 0.69165
    # CD = 0.50 + 0.384 (Asc) + 11 * 0.066045 = 1.610495
    # CRIT_Mult = 1 + 0.69165 * 1.610495 = 2.11389886675
    # EM = 100 + 2 * 19.8135 = 139.627
    # Amp_Mult = 1.5 * (1 + (2.78 * 139.627) / (139.627 + 1400)) = 1.8781523054192837
    # DEF_Mult = 190 / (190 + 210 * (1 - 0.15)) = 190 / 368.5
    # RES = 0.10 - 0.20 = -0.10 -> RES_Mult = 1 - (-0.10)/2 = 1.05
    expected_atk = 900.0 * (1.0 + 0.466 + 4 * 0.049555) + 311.0
    expected_cr = 0.05 + 0.311 + 10 * 0.033065
    expected_cd = 0.50 + 0.384 + 11 * 0.066045
    expected_em = 100.0 + 2 * 19.8135
    expected_amp = 1.5 * (1.0 + (2.78 * expected_em) / (expected_em + 1400.0))
    expected_def = 190.0 / (190.0 + 210.0 * 0.85)
    expected_res = 1.05
    expected_dmg = (
        (expected_atk * 5.0)
        * 1.616
        * (1.0 + expected_cr * expected_cd)
        * expected_amp
        * expected_def
        * expected_res
    )

    # Dummy 3 teammates with 0 actions to satisfy 4-character rotation schema.
    chars = {"g_hero": hero}
    builds = {"g_hero": build}
    for idx in (2, 3, 4):
        cid = f"g_filler_{idx}"
        chars[cid] = hero.model_copy(update={"id": cid, "element": Element.GEO, "hooks": []})
        builds[cid] = build.model_copy(update={"character_id": cid})

    rotation = RotationData(
        schema_version="1.0",
        id="golden_single_hit",
        name="Golden Single Hit",
        source="Hand-calculated golden fixture",
        duration_s=1.0,
        team_characters=["g_hero", "g_filler_2", "g_filler_3", "g_filler_4"],
        resonance_enabled=False,
        sequence=[
            RotationEvent(
                time_s=0.0,
                actor="g_hero",
                action_id="burst",
                hit_count=1,
                reaction=ReactionType.VAPORIZE_REVERSE,
                reaction_hit_count=1,
                buff_events=[BuffEvent(event_id="golden_debuff", source_actor="g_hero")],
            )
        ],
    )
    sim = RotationSimulator(
        constants=constants,
        characters=chars,
        weapons={"g_sword": sword},
        artifact_sets={"g_set": art_set},
        registry=registry,
        enemy=EnemyConfig(level=110, all_res_pct=10.0),
    )
    res = sim.simulate(builds, rotation)
    assert math.isclose(res.total_team_damage, expected_dmg, rel_tol=1e-10)
    assert math.isclose(res.team_dps, expected_dmg, rel_tol=1e-10)


@pytest.mark.golden
def test_golden_full_team_rotation_buff_window_and_snapshot(constants: ConstantsConfig) -> None:
    """Hand-calculated 20s team rotation verifying timed buff expiry and snapshotting (<1e-4)."""
    registry = HookRegistry()

    def golden_team_buff(
        ctx: BuffEventContext, params: Mapping[str, HookParamValue]
    ) -> list[ActiveBuffState]:
        if ctx.buff_event.event_id != "atk_buff_12s":
            return []
        return [
            ActiveBuffState(
                buff_id="atk_20",
                source_actor=ctx.owner_id,
                target_scope="team",
                expires_at_s=ctx.event.time_s + 12.0,
                stat_delta=StatDelta(atk_pct=0.20),
            )
        ]

    registry.register_buff_state("golden_team_buff", golden_team_buff)

    def make_char(cid: str, elem: Element, mv: float, hooks: list[HookBinding]) -> CharacterData:
        return CharacterData(
            schema_version="1.0",
            id=cid,
            name=cid,
            source="Hand-calculated golden fixture",
            element=elem,
            weapon_type=WeaponType.SWORD,
            rarity=5,
            base_stats_lv90=BaseCharacterStats(hp=10000.0, atk=300.0, def_=700.0),
            ascension_stat=StatBonus(stat=StatKey.ATK_PCT, value=0.0),
            talents={
                "hit": TalentActionSpec(
                    talent_type=TalentType.ELEMENTAL_SKILL,
                    damage_element=DamageElement(elem.value),
                    scaling=[ScalingTerm(stat=ScalingStat.ATK, mv_lv10=mv)],
                    damage_categories=[DamageCategory.ELEMENTAL_SKILL],
                )
            },
            relevant_main_stats=RelevantMainStats(
                sands=[MainStatKey.ATK_PCT],
                goblet=[MainStatKey.ATK_PCT],
                circlet=[MainStatKey.ATK_PCT],
            ),
            candidate_weight_stats=[SubstatKey.ATK_PCT],
            active_supre_stats=[SubstatKey.ATK_PCT],
            hooks=hooks,
        )

    sword = WeaponData(
        schema_version="1.0",
        id="g_plain_sword",
        name="Plain Sword",
        source="Hand-calculated golden fixture",
        weapon_type=WeaponType.SWORD,
        rarity=4,
        base_atk_lv90=500.0,
    )
    art_set = ArtifactSetData(
        schema_version="1.0",
        id="g_plain_set",
        name="Plain Set",
        source="Hand-calculated golden fixture",
    )
    main_stats = ArtifactMainStats(
        sands=MainStatKey.HP_PCT,
        goblet=MainStatKey.HP_PCT,
        circlet=MainStatKey.HP_PCT,
    )
    empty_rolls = SubstatRolls()

    chars = {
        "m1": make_char("m1", Element.PYRO, 2.0, []),
        "m2": make_char("m2", Element.HYDRO, 1.5, []),
        "m3": make_char("m3", Element.ANEMO, 1.0, [HookBinding(hook_id="golden_team_buff")]),
        "m4": make_char("m4", Element.GEO, 1.0, []),
    }
    builds: dict[str, CharacterBuild] = {}
    for cid, char in chars.items():
        sheet = build_stat_sheet(
            constants=constants,
            character=char,
            constellation=0,
            weapon=sword,
            refinement=1,
            artifact_set=art_set,
            main_stats=main_stats,
            substat_rolls=empty_rolls,
            registry=registry,
        )
        builds[cid] = CharacterBuild(
            character_id=cid,
            constellation=0,
            weapon_id="g_plain_sword",
            refinement=1,
            artifact_set_4pc="g_plain_set",
            er_requirement_pct=0.0,
            substat_mode=SubstatMode.SUPRE,
            main_stats=main_stats,
            substat_rolls=empty_rolls,
            er_rolls_used=0,
            total_er_pct=sheet.er * 100.0,
            stat_sheet=sheet,
        )

    # Rotation (20.0s):
    # t=0.0: m3 casts hit (1 hit, triggers +20% ATK for 12s -> active on [0, 12]).
    # t=2.0: m2 casts hit (1 hit, snapshots +20% ATK as "m2_snap").
    # t=4.0: m1 casts hit (2 hits, inside buff window -> +20% ATK).
    # t=15.0: m1 casts hit (1 hit, AFTER buff expired -> 0% ATK buff).
    # t=16.0: m2 off-field tick (2 hits, uses "m2_snap" -> STILL has +20% ATK!).
    rotation = RotationData(
        schema_version="1.0",
        id="golden_rot_20s",
        name="Golden 20s Rotation",
        source="Hand-calculated golden fixture",
        duration_s=20.0,
        team_characters=["m1", "m2", "m3", "m4"],
        resonance_enabled=False,
        sequence=[
            RotationEvent(
                time_s=0.0,
                actor="m3",
                action_id="hit",
                hit_count=1,
                buff_events=[BuffEvent(event_id="atk_buff_12s", source_actor="m3")],
            ),
            RotationEvent(
                time_s=2.0,
                actor="m2",
                action_id="hit",
                hit_count=1,
                snapshot_id="m2_snap",
            ),
            RotationEvent(time_s=4.0, actor="m1", action_id="hit", hit_count=2),
            RotationEvent(time_s=15.0, actor="m1", action_id="hit", hit_count=1),
            RotationEvent(
                time_s=16.0,
                actor="m2",
                action_id="hit",
                hit_count=2,
                use_snapshot_id="m2_snap",
                is_on_field=False,
            ),
        ],
    )

    sim = RotationSimulator(
        constants=constants,
        characters=chars,
        weapons={"g_plain_sword": sword},
        artifact_sets={"g_plain_set": art_set},
        registry=registry,
        enemy=EnemyConfig(level=110, all_res_pct=10.0),
    )
    res = sim.simulate(builds, rotation)

    # Hand-calculated constants:
    # Base ATK = 300 + 500 = 800; Plume = 311
    # Unbuffed ATK = 800 + 311 = 1111
    # Buffed ATK (+20%) = 800 * 1.2 + 311 = 1271
    # Common multiplier = DMG(1.0) * CRIT(1 + 0.05*0.50 = 1.025) * DEF(0.475) * RES(0.90)
    common = 1.025 * 0.475 * 0.90
    exp_m3 = 1271.0 * 1.0 * common * 1.0
    exp_m2 = 1271.0 * 1.5 * common * 3.0  # 1 cast + 2 snapshotted ticks
    exp_m1 = (1271.0 * 2.0 * 2.0 + 1111.0 * 2.0 * 1.0) * common
    exp_total = exp_m1 + exp_m2 + exp_m3
    exp_dps = exp_total / 20.0

    assert math.isclose(res.character_damage["m1"], exp_m1, rel_tol=1e-10)
    assert math.isclose(res.character_damage["m2"], exp_m2, rel_tol=1e-10)
    assert math.isclose(res.character_damage["m3"], exp_m3, rel_tol=1e-10)
    assert res.character_damage["m4"] == 0.0
    assert math.isclose(res.total_team_damage, exp_total, rel_tol=1e-10)
    assert math.isclose(res.team_dps, exp_dps, rel_tol=1e-10)


@pytest.mark.golden
def test_golden_direct_stellar_conduct_matches_gxg_noir_sheets(
    constants: ConstantsConfig,
) -> None:
    """Verify Direct Stellar-Conduct kernel against exact GxG Noir GN4C sheet outputs (<1e-4).

    Reference 1 (sheet1.xlsx:Anastasya C2, SC N1 cell D28 / 21 = 153,320.176):
      ATK=3374, MV=78.01%, O11(SC Stacks)=1.75, O12(Stellar Mult)=1.28, C2 Honor=1.30,
      EM=403, Bonus DMG%=214% (2.14), CR=100%, CD=284.66% + 40% Stellar CD = 324.66%,
      Cryo RES = 10% - 26.4% = -16.4% (RES_mult = 1.082), C2 Elevation = 1.05.
    Reference 2 (sheet1.xlsx:Sandrone C0, Stellar Q cell H28 / 3 = 1,040,742.191):
      ATK=4053, MV=397%, O11=1.84, O12=1.28, Refined Tactics=2.0,
      EM=280, Bonus DMG%=270% (2.70), CR=98.23%, CD=198.26%,
      Cryo RES = 10% - 20% = -10% (RES_mult = 1.05), Elevation = 1.0.
    """
    from genshin_sim.mechanics.damage import compute_direct_stellar_damage

    anastasya_sc_n1 = compute_direct_stellar_damage(
        raw_talent_dmg=3374.0 * 0.7801 * 1.30,
        polestar_mult=1.75,
        base_reaction_dmg_bonus=0.28,
        em=403.0,
        stellar_dmg_bonus=2.14,
        elevation_mult=1.05,
        crit_rate=1.00,
        crit_dmg=2.8466 + 0.40,
        base_res=0.10,
        res_shred=0.264,
        reactions=constants.reactions,
    )
    sheet_anastasya_sc_n1 = 3219723.697 / 21.0
    assert math.isclose(anastasya_sc_n1, sheet_anastasya_sc_n1, rel_tol=1e-4)

    sandrone_stellar_q = compute_direct_stellar_damage(
        raw_talent_dmg=4053.0 * 3.97 * 2.0,
        polestar_mult=1.84,
        base_reaction_dmg_bonus=0.28,
        em=280.0,
        stellar_dmg_bonus=2.70,
        elevation_mult=1.0,
        crit_rate=0.9823,
        crit_dmg=1.9826,
        base_res=0.10,
        res_shred=0.20,
        reactions=constants.reactions,
    )
    sheet_sandrone_stellar_q = 3122226.574 / 3.0
    assert math.isclose(sandrone_stellar_q, sheet_sandrone_stellar_q, rel_tol=1e-4)

