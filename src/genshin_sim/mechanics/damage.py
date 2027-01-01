"""Pure, deterministic, stateless float64 Genshin Impact damage and reaction kernel."""

from __future__ import annotations

from genshin_sim.models.common import (
    ADDITIVE_REACTIONS,
    AMPLIFYING_REACTIONS,
    TRANSFORMATIVE_REACTIONS,
    ReactionType,
)
from genshin_sim.models.constants import ReactionConstants


def def_multiplier(
    *,
    char_level: int = 90,
    enemy_level: int = 110,
    def_shred: float = 0.0,
    def_ignore: float = 0.0,
) -> float:
    """Compute DEF multiplier: (Lc+100) / ((Lc+100) + (Le+100)*(1-shred)*(1-ignore))."""
    char_term = float(char_level + 100)
    enemy_term = (
        float(enemy_level + 100)
        * max(0.0, 1.0 - float(def_shred))
        * max(0.0, 1.0 - float(def_ignore))
    )
    return char_term / (char_term + enemy_term)


def res_multiplier(*, base_res: float = 0.10, res_shred: float = 0.0) -> float:
    """Compute piecewise Genshin Impact RES multiplier."""
    res = float(base_res) - float(res_shred)
    if res < 0.0:
        return 1.0 - (res / 2.0)
    if res < 0.75:
        return 1.0 - res
    return 1.0 / (4.0 * res + 1.0)


def crit_multiplier(*, crit_rate: float, crit_dmg: float, can_crit: bool = True) -> float:
    """Compute expected CRIT multiplier with effective CRIT Rate clamped to [0.0, 1.0]."""
    if not can_crit:
        return 1.0
    eff_cr = min(max(float(crit_rate), 0.0), 1.0)
    return 1.0 + eff_cr * float(crit_dmg)


def amplifying_multiplier(
    *,
    reaction: ReactionType,
    em: float,
    reaction_dmg_bonus: float,
    reactions: ReactionConstants,
) -> float:
    """Compute Vaporize/Melt amplifying multiplier."""
    if reaction not in AMPLIFYING_REACTIONS:
        raise ValueError(f"{reaction.value} is not an amplifying reaction")
    base = float(reactions.amplifying_multipliers[reaction])
    em_val = max(0.0, float(em))
    em_bonus = (2.78 * em_val) / (em_val + 1400.0)
    return base * (1.0 + em_bonus + float(reaction_dmg_bonus))


def additive_reaction_bonus(
    *,
    reaction: ReactionType,
    em: float,
    reaction_dmg_bonus: float,
    reactions: ReactionConstants,
) -> float:
    """Compute Aggravate/Spread flat Base DMG bonus."""
    if reaction not in ADDITIVE_REACTIONS:
        raise ValueError(f"{reaction.value} is not an additive reaction")
    base_mult = float(reactions.additive_multipliers[reaction])
    em_val = max(0.0, float(em))
    em_bonus = (5.0 * em_val) / (em_val + 1200.0)
    return (
        float(reactions.level_90_base_multiplier)
        * base_mult
        * (1.0 + em_bonus + float(reaction_dmg_bonus))
    )


def transformative_damage(
    *,
    reaction: ReactionType,
    em: float,
    reaction_dmg_bonus: float,
    base_res: float,
    res_shred: float,
    reactions: ReactionConstants,
    can_crit: bool = False,
    crit_rate: float = 0.0,
    crit_dmg: float = 0.0,
) -> float:
    """Compute Lv.90 transformative reaction damage (ignores DEF, scales with EM & RES)."""
    if reaction not in TRANSFORMATIVE_REACTIONS:
        raise ValueError(f"{reaction.value} is not a transformative reaction")
    base_mult = float(reactions.transformative_multipliers[reaction])
    em_val = max(0.0, float(em))
    em_bonus = (16.0 * em_val) / (em_val + 2000.0)
    res_m = res_multiplier(base_res=base_res, res_shred=res_shred)
    crit_m = crit_multiplier(crit_rate=crit_rate, crit_dmg=crit_dmg, can_crit=can_crit)
    return (
        float(reactions.level_90_base_multiplier)
        * base_mult
        * (1.0 + em_bonus + float(reaction_dmg_bonus))
        * res_m
        * crit_m
    )


def compute_direct_hit_damage(
    *,
    raw_talent_dmg: float,
    additive_bonus: float = 0.0,
    flat_dmg_bonus: float = 0.0,
    dmg_bonus: float = 0.0,
    enemy_dmg_reduction: float = 0.0,
    crit_rate: float = 0.05,
    crit_dmg: float = 0.50,
    can_crit: bool = True,
    amp_mult: float = 1.0,
    char_level: int = 90,
    enemy_level: int = 110,
    def_shred: float = 0.0,
    def_ignore: float = 0.0,
    base_res: float = 0.10,
    res_shred: float = 0.0,
) -> float:
    """Pure Genshin Impact direct damage formula for a single hit instance."""
    base_dmg = float(raw_talent_dmg) + float(additive_bonus) + float(flat_dmg_bonus)
    dmg_mult = 1.0 + float(dmg_bonus) - float(enemy_dmg_reduction)
    crit_m = crit_multiplier(crit_rate=crit_rate, crit_dmg=crit_dmg, can_crit=can_crit)
    def_m = def_multiplier(
        char_level=char_level,
        enemy_level=enemy_level,
        def_shred=def_shred,
        def_ignore=def_ignore,
    )
    res_m = res_multiplier(base_res=base_res, res_shred=res_shred)
    return base_dmg * dmg_mult * crit_m * float(amp_mult) * def_m * res_m


def compute_direct_stellar_damage(
    *,
    raw_talent_dmg: float,
    polestar_mult: float = 1.0,
    base_reaction_dmg_bonus: float = 0.0,
    em: float = 0.0,
    stellar_dmg_bonus: float = 0.0,
    additive_bonus: float = 0.0,
    elevation_mult: float = 1.0,
    crit_rate: float = 0.05,
    crit_dmg: float = 0.50,
    can_crit: bool = True,
    base_res: float = 0.10,
    res_shred: float = 0.0,
    reactions: ReactionConstants,
) -> float:
    """Pure Direct Stellar-Conduct / Stellar Swirl damage formula.

    Verified against GxG Noir GN4C & GNCS theorycrafting workbooks:
    bypasses standard enemy DEF and Elemental/All DMG% bonuses; scales with ATK*MV,
    Polestar Field multiplier (SC Stacks), Base Reaction DMG bonus (Stellar Mult),
    EM conversion (6*EM/(EM+2000)) + Stellar Reaction DMG bonus, Elevation multiplier,
    Enemy RES, and CRIT.
    """
    em_val = max(0.0, float(em))
    em_bonus = (float(reactions.stellar_em_numerator) * em_val) / (
        em_val + float(reactions.stellar_em_denominator)
    )
    scaled_base = (
        float(raw_talent_dmg)
        * float(polestar_mult)
        * (1.0 + float(base_reaction_dmg_bonus))
        * (1.0 + em_bonus + float(stellar_dmg_bonus))
    ) + float(additive_bonus)
    crit_m = crit_multiplier(crit_rate=crit_rate, crit_dmg=crit_dmg, can_crit=can_crit)
    res_m = res_multiplier(base_res=base_res, res_shred=res_shred)
    return scaled_base * float(elevation_mult) * crit_m * res_m
