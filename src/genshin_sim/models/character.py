"""Pydantic schema for data/characters/<char_id>.yaml."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator

from genshin_sim.models.common import (
    DamageCategory,
    DamageElement,
    Element,
    HookBinding,
    MainStatKey,
    ScalingStat,
    StatBonus,
    StrictBaseModel,
    SubstatKey,
    TalentType,
    WeaponType,
    validate_source_string,
)


class BaseCharacterStats(StrictBaseModel):
    hp: float = Field(gt=0.0)
    atk: float = Field(gt=0.0)
    def_: float = Field(alias="def", gt=0.0)
    crit_rate: float = Field(default=0.05, ge=0.0, le=1.0)
    crit_dmg: float = Field(default=0.50, ge=0.0)
    er: float = Field(default=1.0, ge=1.0)
    em: float = Field(default=0.0, ge=0.0)


class ConstellationTalentBoosts(StrictBaseModel):
    """Per-character constellation talent level boosts (never hardcoded globally)."""

    c3: TalentType | None = None
    c5: TalentType | None = None
    passive_bonus: dict[TalentType, int] = Field(default_factory=dict)


class ScalingTerm(StrictBaseModel):
    """Single stat-scaling term for a talent hit (supports split scaling via lists)."""

    stat: ScalingStat
    mv_lv10: float = Field(ge=0.0)
    mv_lv11: float | None = Field(default=None, ge=0.0)
    mv_lv13: float | None = Field(default=None, ge=0.0)
    mv_lv14: float | None = Field(default=None, ge=0.0)

    def multiplier_for_level(self, level: int) -> float:
        mapping: dict[int, float | None] = {
            10: self.mv_lv10,
            11: self.mv_lv11,
            13: self.mv_lv13,
            14: self.mv_lv14,
        }
        mv = mapping.get(level)
        if mv is None:
            raise ValueError(
                f"Talent multiplier for level {level} (stat {self.stat.value}) is not defined"
            )
        return mv


class TalentActionSpec(StrictBaseModel):
    talent_type: TalentType
    damage_element: DamageElement
    scaling: list[ScalingTerm] = Field(min_length=1)
    damage_categories: list[DamageCategory] = Field(min_length=1)
    can_crit: bool = True
    ignores_def_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    snapshots: bool = False


class RelevantMainStats(StrictBaseModel):
    sands: list[MainStatKey] = Field(min_length=1)
    goblet: list[MainStatKey] = Field(min_length=1)
    circlet: list[MainStatKey] = Field(min_length=1)


class CharacterData(StrictBaseModel):
    schema_version: Literal["1.0"]
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    source: str
    element: Element
    weapon_type: WeaponType
    rarity: Literal[4, 5]
    base_stats_lv90: BaseCharacterStats
    ascension_stat: StatBonus
    permanent_self_bonuses: list[StatBonus] = Field(default_factory=list)
    constellation_talent_boosts: ConstellationTalentBoosts = Field(
        default_factory=ConstellationTalentBoosts
    )
    talents: dict[str, TalentActionSpec] = Field(min_length=1)
    relevant_main_stats: RelevantMainStats
    candidate_weight_stats: list[SubstatKey] = Field(min_length=1)
    active_supre_stats: list[SubstatKey] = Field(min_length=1)
    has_er_damage_conversion: bool = False
    hooks: list[HookBinding] = Field(default_factory=list)

    @field_validator("source")
    @classmethod
    def _validate_source(cls, value: str) -> str:
        return validate_source_string(value)

    @model_validator(mode="after")
    def _validate_weight_stats(self) -> CharacterData:
        crit_keys = {SubstatKey.CRIT_RATE, SubstatKey.CRIT_DMG}
        if any(stat in crit_keys for stat in self.candidate_weight_stats):
            raise ValueError(
                "candidate_weight_stats must contain only non-CRIT substats "
                "(CRIT_RATE and CRIT_DMG are assigned fixed weight 1.0)"
            )
        return self

    def effective_talent_level(self, talent_type: TalentType, constellation: int) -> int:
        """Compute maxed talent level (Lv.10 base + C3/C5 +3 + passive +1 if declared)."""
        if talent_type in (TalentType.PASSIVE, TalentType.CONSTELLATION):
            return 10
        # Normal, Charged, and Plunging share the Normal Attack talent level.
        lookup_type = (
            TalentType.NORMAL_ATTACK
            if talent_type in (TalentType.CHARGED_ATTACK, TalentType.PLUNGING_ATTACK)
            else talent_type
        )
        level = 10
        if constellation >= 3 and self.constellation_talent_boosts.c3 == lookup_type:
            level += 3
        if constellation >= 5 and self.constellation_talent_boosts.c5 == lookup_type:
            level += 3
        level += self.constellation_talent_boosts.passive_bonus.get(lookup_type, 0)
        return level
