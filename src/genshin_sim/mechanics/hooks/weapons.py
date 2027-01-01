"""Weapon passive mechanic hooks registered via HookRegistry."""

from __future__ import annotations

from collections.abc import Mapping

from genshin_sim.mechanics.registry import (
    EMPTY_HIT_MODIFIER,
    DamageInstanceSpec,
    ExtraHitContext,
    HitModifier,
    HookRegistry,
    PreHitContext,
    StatDelta,
)
from genshin_sim.models.common import (
    STELLAR_GLIMMER_CATEGORIES,
    DamageCategory,
    DamageElement,
    HookParamValue,
    ScalingStat,
)


def skyward_harp_passive(
    ctx: ExtraHitContext, params: Mapping[str, HookParamValue]
) -> list[DamageInstanceSpec]:
    """Skyward Harp AoE Physical proc (125% ATK * proc_chance on tagged ICD windows)."""
    if ctx.actor_id != ctx.owner_id:
        return []
    if "harp_proc" not in ctx.event.extra_tags:
        return []
    proc_chance = float(params.get("proc_chance", 0.60))
    mv = float(params.get("proc_mv", 1.25)) * proc_chance
    return [
        DamageInstanceSpec(
            actor=ctx.owner_id,
            action_id="skyward_harp_proc",
            damage_element=DamageElement.PHYSICAL,
            damage_categories=(DamageCategory.WEAPON_PROC,),
            scaling_stat=ScalingStat.ATK,
            multiplier=mv,
            hit_count=1,
            can_crit=True,
        )
    ]


def skyward_pride_passive(
    ctx: ExtraHitContext, params: Mapping[str, HookParamValue]
) -> list[DamageInstanceSpec]:
    """Skyward Pride vacuum blade proc (80%-160% ATK Physical on tagged NA/CA hits)."""
    if ctx.actor_id != ctx.owner_id:
        return []
    if "pride_blade" not in ctx.event.extra_tags:
        return []
    blade_mv = float(params.get("blade_mv", 0.80))
    return [
        DamageInstanceSpec(
            actor=ctx.owner_id,
            action_id="skyward_pride_vacuum_blade",
            damage_element=DamageElement.PHYSICAL,
            damage_categories=(DamageCategory.WEAPON_PROC,),
            scaling_stat=ScalingStat.ATK,
            multiplier=blade_mv,
            hit_count=1,
            can_crit=True,
        )
    ]


def new_bough_passive(
    ctx: PreHitContext, params: Mapping[str, HookParamValue]
) -> HitModifier:
    """New Bough (Wildgrowth): Up to 3 stacks of Verdant (enhanced under Radiance: Stellar)."""
    if ctx.actor_id != ctx.owner_id:
        return EMPTY_HIT_MODIFIER
    # Look for explicit stack count in event.active_buffs; default to max_stacks if Polestar active.
    stacks = 0
    for ref in ctx.event.active_buffs:
        if ref.buff_id == "new_bough_verdant":
            stacks = ref.stacks
            break
    if stacks == 0:
        has_polestar = any(b.buff_id == "polestar_field" for b in ctx.active_buffs)
        stacks = int(params.get("default_stacks", 3)) if has_polestar else 0
    stacks = min(stacks, int(params.get("max_stacks", 3)))
    if stacks <= 0:
        return EMPTY_HIT_MODIFIER

    is_stellar_mode = any(b.buff_id == "polestar_field" for b in ctx.active_buffs)
    if is_stellar_mode:
        atk_per_stack = float(params.get("radiance_atk_pct_per_stack", 0.06))
        stellar_per_stack = float(params.get("radiance_stellar_dmg_per_stack", 0.08))
        stellar_bonus = (
            stacks * stellar_per_stack
            if any(cat in STELLAR_GLIMMER_CATEGORIES for cat in ctx.damage_categories)
            else 0.0
        )
        return HitModifier(
            stat_delta=StatDelta(atk_pct=stacks * atk_per_stack),
            reaction_dmg_bonus_add=stellar_bonus,
        )

    atk_per_stack = float(params.get("base_atk_pct_per_stack", 0.04))
    em_per_stack = float(params.get("base_em_per_stack", 20.0))
    return HitModifier(
        stat_delta=StatDelta(atk_pct=stacks * atk_per_stack, em=stacks * em_per_stack)
    )


def verdict_passive(
    ctx: PreHitContext, params: Mapping[str, HookParamValue]
) -> HitModifier:
    """Verdict (Makeshift Strike): Seal stacks grant Elemental Skill DMG% (0 without Geo)."""
    if ctx.actor_id != ctx.owner_id:
        return EMPTY_HIT_MODIFIER
    if DamageCategory.ELEMENTAL_SKILL not in ctx.damage_categories:
        return EMPTY_HIT_MODIFIER
    seals = 0
    for ref in ctx.event.active_buffs:
        if ref.buff_id == "verdict_seal":
            seals = min(ref.stacks, 2)
            break
    if seals <= 0:
        return EMPTY_HIT_MODIFIER
    skill_dmg_per_seal = float(params.get("skill_dmg_per_seal", 0.18))
    return HitModifier(dmg_bonus_add=float(seals) * skill_dmg_per_seal)


def register_weapon_hooks(registry: HookRegistry) -> None:
    registry.register_extra_hits("skyward_harp_passive", skyward_harp_passive, priority=50)
    registry.register_extra_hits("skyward_pride_passive", skyward_pride_passive, priority=50)
    registry.register_pre_hit("new_bough_passive", new_bough_passive, priority=35)
    registry.register_pre_hit("verdict_passive", verdict_passive, priority=35)
