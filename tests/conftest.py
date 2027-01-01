"""Shared synthetic fixtures for deterministic unit and golden tests."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest
import yaml

from genshin_sim.data_loader import DataRepository
from genshin_sim.mechanics.registry import (
    ActiveBuffState,
    BuffEventContext,
    HitModifier,
    HookRegistry,
    PreHitContext,
    StatDelta,
)
from genshin_sim.models.artifact import ArtifactSetData
from genshin_sim.models.character import (
    BaseCharacterStats,
    CharacterData,
    ConstellationTalentBoosts,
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
from genshin_sim.models.profile import (
    EnemyConfig,
    ProfileFile,
    TeamMemberConfig,
    TeamProfile,
    WeaponBenchmarkSpec,
    WeaponRef,
)
from genshin_sim.models.rotation import BuffEvent, RotationData, RotationEvent
from genshin_sim.models.weapon import WeaponData

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"


@pytest.fixture(scope="session")
def constants() -> ConstantsConfig:
    with (DATA_DIR / "constants.yaml").open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    return ConstantsConfig.model_validate(raw)


def build_synthetic_registry() -> HookRegistry:
    """Register purely synthetic test hooks demonstrating all decoupling mechanics."""
    registry = HookRegistry()

    def syn_team_atk_buff(
        ctx: BuffEventContext, params: Mapping[str, HookParamValue]
    ) -> list[ActiveBuffState]:
        if ctx.buff_event.event_id != "syn_noblesse_proc":
            return []
        if ctx.buff_event.source_actor not in (None, ctx.owner_id):
            return []
        atk_pct = float(params.get("atk_pct", 0.20))
        duration = ctx.buff_event.duration_s or float(params.get("duration_s", 12.0))
        return [
            ActiveBuffState(
                buff_id="syn_team_atk_20",
                source_actor=ctx.owner_id,
                target_scope="team",
                expires_at_s=ctx.event.time_s + duration,
                stat_delta=StatDelta(atk_pct=atk_pct),
            )
        ]

    def syn_atk_sharing_pre_hit(
        ctx: PreHitContext, params: Mapping[str, HookParamValue]
    ) -> HitModifier:
        # Support grants flat ATK to teammates equal to `share_ratio * owner.total_atk`.
        if ctx.actor_id == ctx.owner_id:
            return HitModifier()
        owner_stats = ctx.team_stats[ctx.owner_id]
        ratio = float(params.get("share_ratio", 0.25))
        return HitModifier(stat_delta=StatDelta(flat_atk=owner_stats.total_atk * ratio))

    def syn_weapon_dmg_hook(
        ctx: PreHitContext, params: Mapping[str, HookParamValue]
    ) -> HitModifier:
        if ctx.actor_id != ctx.owner_id:
            return HitModifier()
        return HitModifier(dmg_bonus_add=float(params.get("dmg_bonus", 0.0)))

    def syn_res_shred_buff(
        ctx: BuffEventContext, params: Mapping[str, HookParamValue]
    ) -> list[ActiveBuffState]:
        if ctx.buff_event.event_id != "syn_res_shred":
            return []
        shred = float(params.get("res_shred", 0.20))
        duration = ctx.buff_event.duration_s or 10.0
        return [
            ActiveBuffState(
                buff_id="syn_res_shred_active",
                source_actor=ctx.owner_id,
                target_scope="team",
                expires_at_s=ctx.event.time_s + duration,
                res_shred_add=shred,
            )
        ]

    registry.register_buff_state("syn_team_atk_buff", syn_team_atk_buff, priority=10)
    registry.register_buff_state("syn_res_shred_buff", syn_res_shred_buff, priority=15)
    registry.register_pre_hit("syn_atk_sharing_pre_hit", syn_atk_sharing_pre_hit, priority=20)
    registry.register_pre_hit("syn_weapon_dmg_hook", syn_weapon_dmg_hook, priority=30)
    return registry


def build_synthetic_ecosystem(
    constants: ConstantsConfig,
) -> tuple[DataRepository, TeamProfile, EnemyConfig, HookRegistry]:
    """Create a complete synthetic 4-character DataRepository for optimizer/benchmark tests."""
    registry = build_synthetic_registry()

    syn_carry = CharacterData(
        schema_version="1.0",
        id="syn_carry",
        name="Synthetic Pyro Carry",
        source="Synthetic unit test fixture",
        element=Element.PYRO,
        weapon_type=WeaponType.SWORD,
        rarity=5,
        base_stats_lv90=BaseCharacterStats(hp=12000.0, atk=320.0, def_=750.0),
        ascension_stat=StatBonus(stat=StatKey.CRIT_DMG, value=0.384),
        constellation_talent_boosts=ConstellationTalentBoosts(
            c3=TalentType.ELEMENTAL_BURST,
            c5=TalentType.ELEMENTAL_SKILL,
        ),
        talents={
            "skill": TalentActionSpec(
                talent_type=TalentType.ELEMENTAL_SKILL,
                damage_element=DamageElement.PYRO,
                scaling=[ScalingTerm(stat=ScalingStat.ATK, mv_lv10=3.0, mv_lv13=3.54)],
                damage_categories=[DamageCategory.ELEMENTAL_SKILL],
            ),
            "burst": TalentActionSpec(
                talent_type=TalentType.ELEMENTAL_BURST,
                damage_element=DamageElement.PYRO,
                scaling=[ScalingTerm(stat=ScalingStat.ATK, mv_lv10=6.0, mv_lv13=7.08)],
                damage_categories=[DamageCategory.ELEMENTAL_BURST],
            ),
            "na_combo": TalentActionSpec(
                talent_type=TalentType.NORMAL_ATTACK,
                damage_element=DamageElement.PYRO,
                scaling=[ScalingTerm(stat=ScalingStat.ATK, mv_lv10=1.5)],
                damage_categories=[DamageCategory.NORMAL_ATTACK],
            ),
        },
        relevant_main_stats=RelevantMainStats(
            sands=[MainStatKey.ATK_PCT, MainStatKey.EM, MainStatKey.ER_PCT],
            goblet=[MainStatKey.ELEMENTAL_DMG_PCT, MainStatKey.ATK_PCT],
            circlet=[MainStatKey.CRIT_RATE, MainStatKey.CRIT_DMG],
        ),
        candidate_weight_stats=[SubstatKey.ATK_PCT, SubstatKey.FLAT_ATK, SubstatKey.EM],
        active_supre_stats=[
            SubstatKey.CRIT_RATE,
            SubstatKey.CRIT_DMG,
            SubstatKey.ATK_PCT,
            SubstatKey.EM,
        ],
    )

    syn_subdps = CharacterData(
        schema_version="1.0",
        id="syn_subdps",
        name="Synthetic Hydro Sub-DPS",
        source="Synthetic unit test fixture",
        element=Element.HYDRO,
        weapon_type=WeaponType.BOW,
        rarity=5,
        base_stats_lv90=BaseCharacterStats(hp=13000.0, atk=280.0, def_=700.0),
        ascension_stat=StatBonus(stat=StatKey.CRIT_RATE, value=0.192),
        talents={
            "burst_tick": TalentActionSpec(
                talent_type=TalentType.ELEMENTAL_BURST,
                damage_element=DamageElement.HYDRO,
                scaling=[ScalingTerm(stat=ScalingStat.ATK, mv_lv10=2.0)],
                damage_categories=[DamageCategory.ELEMENTAL_BURST],
                snapshots=True,
            ),
        },
        relevant_main_stats=RelevantMainStats(
            sands=[MainStatKey.ATK_PCT, MainStatKey.ER_PCT],
            goblet=[MainStatKey.ELEMENTAL_DMG_PCT, MainStatKey.ATK_PCT],
            circlet=[MainStatKey.CRIT_RATE, MainStatKey.CRIT_DMG],
        ),
        candidate_weight_stats=[SubstatKey.ATK_PCT, SubstatKey.FLAT_ATK],
        active_supre_stats=[SubstatKey.CRIT_RATE, SubstatKey.CRIT_DMG, SubstatKey.ATK_PCT],
    )

    syn_buffer = CharacterData(
        schema_version="1.0",
        id="syn_buffer",
        name="Synthetic ATK-Sharing Buffer",
        source="Synthetic unit test fixture",
        element=Element.PYRO,
        weapon_type=WeaponType.POLEARM,
        rarity=4,
        base_stats_lv90=BaseCharacterStats(hp=11000.0, atk=220.0, def_=680.0),
        ascension_stat=StatBonus(stat=StatKey.ER_PCT, value=0.267),
        talents={
            "burst": TalentActionSpec(
                talent_type=TalentType.ELEMENTAL_BURST,
                damage_element=DamageElement.PYRO,
                scaling=[ScalingTerm(stat=ScalingStat.ATK, mv_lv10=1.2)],
                damage_categories=[DamageCategory.ELEMENTAL_BURST],
            ),
        },
        relevant_main_stats=RelevantMainStats(
            sands=[MainStatKey.ATK_PCT, MainStatKey.ER_PCT],
            goblet=[MainStatKey.ATK_PCT, MainStatKey.ELEMENTAL_DMG_PCT],
            circlet=[MainStatKey.ATK_PCT, MainStatKey.CRIT_RATE],
        ),
        candidate_weight_stats=[SubstatKey.ATK_PCT, SubstatKey.FLAT_ATK],
        active_supre_stats=[
            SubstatKey.ATK_PCT,
            SubstatKey.FLAT_ATK,
            SubstatKey.CRIT_RATE,
            SubstatKey.CRIT_DMG,
        ],
        hooks=[HookBinding(hook_id="syn_atk_sharing_pre_hit", params={"share_ratio": 0.25})],
    )

    syn_support = CharacterData(
        schema_version="1.0",
        id="syn_support",
        name="Synthetic Utility Support",
        source="Synthetic unit test fixture",
        element=Element.ANEMO,
        weapon_type=WeaponType.CATALYST,
        rarity=5,
        base_stats_lv90=BaseCharacterStats(hp=11500.0, atk=250.0, def_=650.0),
        ascension_stat=StatBonus(stat=StatKey.EM, value=115.2),
        talents={
            "skill": TalentActionSpec(
                talent_type=TalentType.ELEMENTAL_SKILL,
                damage_element=DamageElement.ANEMO,
                scaling=[ScalingTerm(stat=ScalingStat.ATK, mv_lv10=1.5)],
                damage_categories=[DamageCategory.ELEMENTAL_SKILL],
            ),
        },
        relevant_main_stats=RelevantMainStats(
            sands=[MainStatKey.ER_PCT, MainStatKey.ATK_PCT, MainStatKey.EM],
            goblet=[MainStatKey.ELEMENTAL_DMG_PCT, MainStatKey.ATK_PCT],
            circlet=[MainStatKey.CRIT_RATE, MainStatKey.CRIT_DMG],
        ),
        candidate_weight_stats=[SubstatKey.ATK_PCT, SubstatKey.EM],
        active_supre_stats=[
            SubstatKey.CRIT_RATE,
            SubstatKey.CRIT_DMG,
            SubstatKey.ATK_PCT,
            SubstatKey.FLAT_ATK,
            SubstatKey.EM,
        ],
        hooks=[HookBinding(hook_id="syn_res_shred_buff", params={"res_shred": 0.20})],
    )

    weapons = {
        "syn_sword_base": WeaponData(
            schema_version="1.0",
            id="syn_sword_base",
            name="Synthetic Base Sword",
            source="Synthetic unit test fixture",
            weapon_type=WeaponType.SWORD,
            rarity=4,
            base_atk_lv90=510.0,
            secondary_stat=StatBonus(stat=StatKey.ATK_PCT, value=0.413),
        ),
        "syn_sword_crit": WeaponData(
            schema_version="1.0",
            id="syn_sword_crit",
            name="Synthetic Signature Crit Sword",
            source="Synthetic unit test fixture",
            weapon_type=WeaponType.SWORD,
            rarity=5,
            base_atk_lv90=674.0,
            secondary_stat=StatBonus(stat=StatKey.CRIT_DMG, value=0.441),
            passive_params={1: {"dmg_bonus": 0.24}, 5: {"dmg_bonus": 0.48}},
            hooks=[HookBinding(hook_id="syn_weapon_dmg_hook")],
        ),
        "syn_sword_er": WeaponData(
            schema_version="1.0",
            id="syn_sword_er",
            name="Synthetic ER Sword",
            source="Synthetic unit test fixture",
            weapon_type=WeaponType.SWORD,
            rarity=5,
            base_atk_lv90=608.0,
            secondary_stat=StatBonus(stat=StatKey.ER_PCT, value=0.551),
            static_passive_bonuses={1: [StatBonus(stat=StatKey.CRIT_RATE, value=0.04)]},
        ),
        "syn_bow": WeaponData(
            schema_version="1.0",
            id="syn_bow",
            name="Synthetic Bow",
            source="Synthetic unit test fixture",
            weapon_type=WeaponType.BOW,
            rarity=5,
            base_atk_lv90=608.0,
            secondary_stat=StatBonus(stat=StatKey.CRIT_RATE, value=0.331),
        ),
        "syn_polearm_fav": WeaponData(
            schema_version="1.0",
            id="syn_polearm_fav",
            name="Synthetic Favonius Polearm",
            source="Synthetic unit test fixture",
            weapon_type=WeaponType.POLEARM,
            rarity=4,
            base_atk_lv90=565.0,
            secondary_stat=StatBonus(stat=StatKey.ER_PCT, value=0.306),
            recommended_min_crit_rate_pct=30.0,
        ),
        "syn_catalyst": WeaponData(
            schema_version="1.0",
            id="syn_catalyst",
            name="Synthetic Catalyst",
            source="Synthetic unit test fixture",
            weapon_type=WeaponType.CATALYST,
            rarity=4,
            base_atk_lv90=510.0,
            secondary_stat=StatBonus(stat=StatKey.ER_PCT, value=0.459),
        ),
    }

    artifact_sets = {
        "syn_dps_set": ArtifactSetData(
            schema_version="1.0",
            id="syn_dps_set",
            name="Synthetic DPS 4pc",
            source="Synthetic unit test fixture",
            two_piece_bonuses=[StatBonus(stat=StatKey.ATK_PCT, value=0.18)],
            four_piece_static_bonuses=[StatBonus(stat=StatKey.ALL_DMG_PCT, value=0.15)],
        ),
        "syn_er_set": ArtifactSetData(
            schema_version="1.0",
            id="syn_er_set",
            name="Synthetic ER 4pc",
            source="Synthetic unit test fixture",
            two_piece_bonuses=[StatBonus(stat=StatKey.ER_PCT, value=0.20)],
        ),
        "syn_noblesse_set": ArtifactSetData(
            schema_version="1.0",
            id="syn_noblesse_set",
            name="Synthetic Team ATK 4pc",
            source="Synthetic unit test fixture",
            two_piece_bonuses=[StatBonus(stat=StatKey.ELEMENTAL_BURST_DMG_PCT, value=0.20)],
            four_piece_params={"atk_pct": 0.20, "duration_s": 12.0},
            four_piece_hooks=[HookBinding(hook_id="syn_team_atk_buff")],
        ),
    }

    rotation = RotationData(
        schema_version="1.0",
        id="syn_rotation_20s",
        name="Synthetic 20s Team Rotation",
        source="Synthetic unit test fixture",
        duration_s=20.0,
        team_characters=["syn_carry", "syn_subdps", "syn_buffer", "syn_support"],
        resonance_enabled=True,
        sequence=[
            RotationEvent(
                time_s=0.0,
                actor="syn_buffer",
                action_id="burst",
                hit_count=1,
                buff_events=[
                    BuffEvent(
                        event_id="syn_noblesse_proc",
                        source_actor="syn_buffer",
                        duration_s=12.0,
                    )
                ],
            ),
            RotationEvent(
                time_s=1.5,
                actor="syn_support",
                action_id="skill",
                hit_count=1,
                reaction=ReactionType.SWIRL,
                reaction_hit_count=1,
                buff_events=[
                    BuffEvent(
                        event_id="syn_res_shred",
                        source_actor="syn_support",
                        duration_s=10.0,
                    )
                ],
            ),
            RotationEvent(
                time_s=3.0,
                actor="syn_subdps",
                action_id="burst_tick",
                hit_count=1,
                snapshot_id="subdps_q",
            ),
            RotationEvent(
                time_s=5.0,
                actor="syn_carry",
                action_id="burst",
                hit_count=1,
                reaction=ReactionType.VAPORIZE_REVERSE,
                reaction_hit_count=1,
            ),
            RotationEvent(
                time_s=6.5,
                actor="syn_carry",
                action_id="skill",
                hit_count=2,
                reaction=ReactionType.VAPORIZE_REVERSE,
                reaction_hit_count=1,
            ),
            RotationEvent(
                time_s=8.0,
                actor="syn_carry",
                action_id="na_combo",
                hit_count=6,
                reaction=ReactionType.VAPORIZE_REVERSE,
                reaction_hit_count=2,
            ),
            RotationEvent(
                time_s=14.0,
                actor="syn_subdps",
                action_id="burst_tick",
                hit_count=5,
                use_snapshot_id="subdps_q",
                is_on_field=False,
            ),
        ],
    )

    profile = TeamProfile(
        id="syn_team_profile",
        name="Synthetic Carry / Sub-DPS / Buffer / Support",
        rotation_id="syn_rotation_20s",
        members=[
            TeamMemberConfig(
                character_id="syn_carry",
                constellation=3,
                weapon=WeaponRef(weapon_id="syn_sword_base", refinement=1),
                artifact_set_4pc="syn_dps_set",
                er_requirement_pct=155.0,
                substat_mode=SubstatMode.CRIT_LOW,
            ),
            TeamMemberConfig(
                character_id="syn_subdps",
                constellation=0,
                weapon=WeaponRef(weapon_id="syn_bow", refinement=1),
                artifact_set_4pc="syn_er_set",
                er_requirement_pct=160.0,
                substat_mode=SubstatMode.CRIT_HIG,
            ),
            TeamMemberConfig(
                character_id="syn_buffer",
                constellation=0,
                weapon=WeaponRef(weapon_id="syn_polearm_fav", refinement=5),
                artifact_set_4pc="syn_noblesse_set",
                er_requirement_pct=200.0,
                substat_mode=SubstatMode.SUPRE,
            ),
            TeamMemberConfig(
                character_id="syn_support",
                constellation=0,
                weapon=WeaponRef(weapon_id="syn_catalyst", refinement=1),
                artifact_set_4pc="syn_er_set",
                er_requirement_pct=170.0,
                substat_mode=SubstatMode.SUPRE,
            ),
        ],
        weapon_benchmarks=[
            WeaponBenchmarkSpec(
                target_character_id="syn_carry",
                reoptimize_teammates=False,
                candidates=[
                    WeaponRef(weapon_id="syn_sword_crit", refinement=1),
                    WeaponRef(weapon_id="syn_sword_er", refinement=1),
                ],
            )
        ],
    )

    enemy = EnemyConfig(level=110, all_res_pct=10.0)
    profile_file = ProfileFile(schema_version="1.0", enemy=enemy, profiles=[profile])

    repo = DataRepository(
        constants=constants,
        characters={
            "syn_carry": syn_carry,
            "syn_subdps": syn_subdps,
            "syn_buffer": syn_buffer,
            "syn_support": syn_support,
        },
        weapons=weapons,
        artifact_sets=artifact_sets,
        rotations={"syn_rotation_20s": rotation},
        profile_files={"synthetic": profile_file},
    )
    return repo, profile, enemy, registry
