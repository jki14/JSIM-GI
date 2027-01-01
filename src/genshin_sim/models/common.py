"""Common strict Pydantic base models, enums, and shared value types."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

HookParamValue = float | int | bool | str


class StrictBaseModel(BaseModel):
    """Base schema with strict validation, immutability, and no extra fields."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_default=True,
        populate_by_name=True,
    )


def validate_source_string(value: str) -> str:
    """Validate that a game-data source citation is non-empty and not a TODO stub."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("source must be a non-empty citation string")
    if "TODO" in cleaned.upper():
        raise ValueError(f"source contains unresolved TODO stub: {value!r}")
    return cleaned


class Element(StrEnum):
    PYRO = "PYRO"
    HYDRO = "HYDRO"
    ELECTRO = "ELECTRO"
    CRYO = "CRYO"
    ANEMO = "ANEMO"
    GEO = "GEO"
    DENDRO = "DENDRO"


class DamageElement(StrEnum):
    PYRO = "PYRO"
    HYDRO = "HYDRO"
    ELECTRO = "ELECTRO"
    CRYO = "CRYO"
    ANEMO = "ANEMO"
    GEO = "GEO"
    DENDRO = "DENDRO"
    PHYSICAL = "PHYSICAL"


class WeaponType(StrEnum):
    SWORD = "SWORD"
    CLAYMORE = "CLAYMORE"
    POLEARM = "POLEARM"
    BOW = "BOW"
    CATALYST = "CATALYST"


class TalentType(StrEnum):
    NORMAL_ATTACK = "NORMAL_ATTACK"
    CHARGED_ATTACK = "CHARGED_ATTACK"
    PLUNGING_ATTACK = "PLUNGING_ATTACK"
    ELEMENTAL_SKILL = "ELEMENTAL_SKILL"
    ELEMENTAL_BURST = "ELEMENTAL_BURST"
    PASSIVE = "PASSIVE"
    CONSTELLATION = "CONSTELLATION"


class DamageCategory(StrEnum):
    NORMAL_ATTACK = "NORMAL_ATTACK"
    CHARGED_ATTACK = "CHARGED_ATTACK"
    PLUNGING_ATTACK = "PLUNGING_ATTACK"
    ELEMENTAL_SKILL = "ELEMENTAL_SKILL"
    ELEMENTAL_BURST = "ELEMENTAL_BURST"
    STELLAR_CONDUCT = "STELLAR_CONDUCT"
    STELLAR_SWIRL = "STELLAR_SWIRL"
    TRANSFORMATIVE = "TRANSFORMATIVE"
    WEAPON_PROC = "WEAPON_PROC"
    OTHER = "OTHER"


STELLAR_GLIMMER_CATEGORIES: frozenset[DamageCategory] = frozenset(
    {
        DamageCategory.STELLAR_CONDUCT,
        DamageCategory.STELLAR_SWIRL,
    }
)


class ScalingStat(StrEnum):
    ATK = "ATK"
    HP = "HP"
    DEF = "DEF"
    EM = "EM"


class SubstatMode(StrEnum):
    CRIT_HIG = "CRIT_HIG"
    CRIT_LOW = "CRIT_LOW"
    SUPRE = "SUPRE"


class ArtifactSlot(StrEnum):
    FLOWER = "FLOWER"
    PLUME = "PLUME"
    SANDS = "SANDS"
    GOBLET = "GOBLET"
    CIRCLET = "CIRCLET"


class VariableSlot(StrEnum):
    SANDS = "sands"
    GOBLET = "goblet"
    CIRCLET = "circlet"


class SubstatKey(StrEnum):
    HP_PCT = "HP_PCT"
    ATK_PCT = "ATK_PCT"
    DEF_PCT = "DEF_PCT"
    FLAT_HP = "FLAT_HP"
    FLAT_ATK = "FLAT_ATK"
    FLAT_DEF = "FLAT_DEF"
    EM = "EM"
    ER_PCT = "ER_PCT"
    CRIT_RATE = "CRIT_RATE"
    CRIT_DMG = "CRIT_DMG"


class MainStatKey(StrEnum):
    HP_PCT = "HP_PCT"
    ATK_PCT = "ATK_PCT"
    DEF_PCT = "DEF_PCT"
    FLAT_HP = "FLAT_HP"
    FLAT_ATK = "FLAT_ATK"
    EM = "EM"
    ER_PCT = "ER_PCT"
    CRIT_RATE = "CRIT_RATE"
    CRIT_DMG = "CRIT_DMG"
    ELEMENTAL_DMG_PCT = "ELEMENTAL_DMG_PCT"
    PHYSICAL_DMG_PCT = "PHYSICAL_DMG_PCT"
    HEALING_BONUS = "HEALING_BONUS"


class StatKey(StrEnum):
    HP_PCT = "HP_PCT"
    ATK_PCT = "ATK_PCT"
    DEF_PCT = "DEF_PCT"
    FLAT_HP = "FLAT_HP"
    FLAT_ATK = "FLAT_ATK"
    FLAT_DEF = "FLAT_DEF"
    EM = "EM"
    ER_PCT = "ER_PCT"
    CRIT_RATE = "CRIT_RATE"
    CRIT_DMG = "CRIT_DMG"
    HEALING_BONUS = "HEALING_BONUS"
    ALL_DMG_PCT = "ALL_DMG_PCT"
    NORMAL_ATTACK_DMG_PCT = "NORMAL_ATTACK_DMG_PCT"
    CHARGED_ATTACK_DMG_PCT = "CHARGED_ATTACK_DMG_PCT"
    PLUNGING_ATTACK_DMG_PCT = "PLUNGING_ATTACK_DMG_PCT"
    ELEMENTAL_SKILL_DMG_PCT = "ELEMENTAL_SKILL_DMG_PCT"
    ELEMENTAL_BURST_DMG_PCT = "ELEMENTAL_BURST_DMG_PCT"
    PYRO_DMG_PCT = "PYRO_DMG_PCT"
    HYDRO_DMG_PCT = "HYDRO_DMG_PCT"
    ELECTRO_DMG_PCT = "ELECTRO_DMG_PCT"
    CRYO_DMG_PCT = "CRYO_DMG_PCT"
    ANEMO_DMG_PCT = "ANEMO_DMG_PCT"
    GEO_DMG_PCT = "GEO_DMG_PCT"
    DENDRO_DMG_PCT = "DENDRO_DMG_PCT"
    PHYSICAL_DMG_PCT = "PHYSICAL_DMG_PCT"
    STELLAR_CONDUCT_DMG_PCT = "STELLAR_CONDUCT_DMG_PCT"
    STELLAR_GLIMMER_DMG_PCT = "STELLAR_GLIMMER_DMG_PCT"


ELEMENT_TO_DMG_STAT: dict[Element, StatKey] = {
    Element.PYRO: StatKey.PYRO_DMG_PCT,
    Element.HYDRO: StatKey.HYDRO_DMG_PCT,
    Element.ELECTRO: StatKey.ELECTRO_DMG_PCT,
    Element.CRYO: StatKey.CRYO_DMG_PCT,
    Element.ANEMO: StatKey.ANEMO_DMG_PCT,
    Element.GEO: StatKey.GEO_DMG_PCT,
    Element.DENDRO: StatKey.DENDRO_DMG_PCT,
}

DAMAGE_ELEMENT_TO_DMG_STAT: dict[DamageElement, StatKey] = {
    DamageElement.PYRO: StatKey.PYRO_DMG_PCT,
    DamageElement.HYDRO: StatKey.HYDRO_DMG_PCT,
    DamageElement.ELECTRO: StatKey.ELECTRO_DMG_PCT,
    DamageElement.CRYO: StatKey.CRYO_DMG_PCT,
    DamageElement.ANEMO: StatKey.ANEMO_DMG_PCT,
    DamageElement.GEO: StatKey.GEO_DMG_PCT,
    DamageElement.DENDRO: StatKey.DENDRO_DMG_PCT,
    DamageElement.PHYSICAL: StatKey.PHYSICAL_DMG_PCT,
}

CATEGORY_TO_DMG_STAT: dict[DamageCategory, StatKey] = {
    DamageCategory.NORMAL_ATTACK: StatKey.NORMAL_ATTACK_DMG_PCT,
    DamageCategory.CHARGED_ATTACK: StatKey.CHARGED_ATTACK_DMG_PCT,
    DamageCategory.PLUNGING_ATTACK: StatKey.PLUNGING_ATTACK_DMG_PCT,
    DamageCategory.ELEMENTAL_SKILL: StatKey.ELEMENTAL_SKILL_DMG_PCT,
    DamageCategory.ELEMENTAL_BURST: StatKey.ELEMENTAL_BURST_DMG_PCT,
}


class ReactionType(StrEnum):
    VAPORIZE_FORWARD = "VAPORIZE_FORWARD"
    VAPORIZE_REVERSE = "VAPORIZE_REVERSE"
    MELT_FORWARD = "MELT_FORWARD"
    MELT_REVERSE = "MELT_REVERSE"
    AGGRAVATE = "AGGRAVATE"
    SPREAD = "SPREAD"
    SWIRL = "SWIRL"
    ELECTRO_CHARGED = "ELECTRO_CHARGED"
    OVERLOAD = "OVERLOAD"
    SUPERCONDUCT = "SUPERCONDUCT"
    SHATTER = "SHATTER"
    BLOOM = "BLOOM"
    BURGEON = "BURGEON"
    HYPERBLOOM = "HYPERBLOOM"
    BURNING = "BURNING"


AMPLIFYING_REACTIONS: frozenset[ReactionType] = frozenset(
    {
        ReactionType.VAPORIZE_FORWARD,
        ReactionType.VAPORIZE_REVERSE,
        ReactionType.MELT_FORWARD,
        ReactionType.MELT_REVERSE,
    }
)

ADDITIVE_REACTIONS: frozenset[ReactionType] = frozenset(
    {
        ReactionType.AGGRAVATE,
        ReactionType.SPREAD,
    }
)

TRANSFORMATIVE_REACTIONS: frozenset[ReactionType] = frozenset(
    {
        ReactionType.SWIRL,
        ReactionType.ELECTRO_CHARGED,
        ReactionType.OVERLOAD,
        ReactionType.SUPERCONDUCT,
        ReactionType.SHATTER,
        ReactionType.BLOOM,
        ReactionType.BURGEON,
        ReactionType.HYPERBLOOM,
        ReactionType.BURNING,
    }
)


class StatBonus(StrictBaseModel):
    """A single static stat bonus (decimal fraction for % stats, raw for flat/EM)."""

    stat: StatKey
    value: float


class HookBinding(StrictBaseModel):
    """Declarative reference linking a game entity to a registered mechanic hook."""

    hook_id: str = Field(min_length=1)
    min_constellation: int = Field(default=0, ge=0, le=6)
    params: dict[str, HookParamValue] = Field(default_factory=dict)

    @field_validator("hook_id")
    @classmethod
    def _strip_hook_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("hook_id must be non-empty")
        return cleaned
