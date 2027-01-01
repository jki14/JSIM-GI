"""Artifact 4pc mechanic hooks registered via HookRegistry."""

from __future__ import annotations

from collections.abc import Mapping

from genshin_sim.mechanics.registry import (
    EMPTY_HIT_MODIFIER,
    ActiveBuffState,
    BuffEventContext,
    HitModifier,
    HookRegistry,
    PreHitContext,
    StatDelta,
)
from genshin_sim.models.common import (
    STELLAR_GLIMMER_CATEGORIES,
    DamageCategory,
    HookParamValue,
)


def noblesse_oblige_4pc(
    ctx: BuffEventContext, params: Mapping[str, HookParamValue]
) -> list[ActiveBuffState]:
    """4pc Noblesse Oblige: Using Elemental Burst increases all party ATK by 20% for 12s."""
    if ctx.buff_event.event_id != "noblesse_4pc_trigger":
        return []
    if ctx.buff_event.source_actor not in (None, ctx.owner_id):
        return []
    atk_pct = float(params.get("atk_pct", 0.20))
    duration_s = ctx.buff_event.duration_s or float(params.get("duration_s", 12.0))
    return [
        ActiveBuffState(
            buff_id="noblesse_oblige_4pc_atk",
            source_actor="team_shared",
            target_scope="team",
            expires_at_s=ctx.event.time_s + duration_s,
            stat_delta=StatDelta(atk_pct=atk_pct),
        )
    ]


def tenacity_of_the_millelith_4pc(
    ctx: BuffEventContext, params: Mapping[str, HookParamValue]
) -> list[ActiveBuffState]:
    """4pc Tenacity of the Millelith: Skill hits grant party +20% ATK for 3s (refreshable)."""
    if ctx.buff_event.event_id != "tenacity_4pc_trigger":
        return []
    if ctx.buff_event.source_actor not in (None, ctx.owner_id):
        return []
    atk_pct = float(params.get("atk_pct", 0.20))
    # Duration may represent a continuous off-field refresh window from Storm Anchor hits.
    duration_s = ctx.buff_event.duration_s or float(params.get("duration_s", 3.0))
    return [
        ActiveBuffState(
            buff_id="tenacity_4pc_atk",
            source_actor="team_shared",
            target_scope="team",
            expires_at_s=ctx.event.time_s + duration_s,
            stat_delta=StatDelta(atk_pct=atk_pct),
        )
    ]


def disenchantment_in_deep_shadow_4pc(
    ctx: PreHitContext, params: Mapping[str, HookParamValue]
) -> HitModifier:
    """4pc Disenchantment in Deep Shadow: +40% Stellar-Conduct DMG; +16% CRIT Rate vs affected."""
    if ctx.actor_id != ctx.owner_id:
        return EMPTY_HIT_MODIFIER
    stellar_bonus = (
        float(params.get("stellar_conduct_dmg_pct", 0.40))
        if DamageCategory.STELLAR_CONDUCT in ctx.damage_categories
        else 0.0
    )
    has_aura = "stellar_conduct_aura" in ctx.event.extra_tags or any(
        b.buff_id == "polestar_field" for b in ctx.active_buffs
    )
    crit_rate_add = float(params.get("crit_rate_bonus", 0.16)) if has_aura else 0.0
    return HitModifier(
        stat_delta=StatDelta(crit_rate=crit_rate_add),
        reaction_dmg_bonus_add=stellar_bonus,
    )


def heart_of_the_furnace_4pc(
    ctx: BuffEventContext, params: Mapping[str, HookParamValue]
) -> list[ActiveBuffState]:
    """4pc Heart of the Furnace: +12% self ATK (12s) and +50% team Stellar Glimmer DMG."""
    if ctx.buff_event.event_id != "heart_of_furnace_trigger":
        return []
    if ctx.buff_event.source_actor not in (None, ctx.owner_id):
        return []
    self_atk = float(params.get("self_atk_pct", 0.12))
    duration_s = ctx.buff_event.duration_s or float(params.get("duration_s", 12.0))
    return [
        ActiveBuffState(
            buff_id="heart_of_furnace_self_atk",
            source_actor=ctx.owner_id,
            target_scope="self",
            expires_at_s=ctx.event.time_s + duration_s,
            stat_delta=StatDelta(atk_pct=self_atk),
        ),
        ActiveBuffState(
            buff_id="heart_of_furnace_team_stellar_marker",
            source_actor="team_shared",
            target_scope="team",
            expires_at_s=ctx.event.time_s + duration_s,
        ),
    ]


def heart_of_the_furnace_4pc_pre_hit(
    ctx: PreHitContext, params: Mapping[str, HookParamValue]
) -> HitModifier:
    """Applies Heart of the Furnace's non-stacking +50% teamwide Stellar Glimmer DMG bonus."""
    if not any(cat in STELLAR_GLIMMER_CATEGORIES for cat in ctx.damage_categories):
        return EMPTY_HIT_MODIFIER
    active = any(b.buff_id == "heart_of_furnace_team_stellar_marker" for b in ctx.active_buffs)
    if not active:
        return EMPTY_HIT_MODIFIER
    # Non-stacking team bonus: only the first matching owner in priority order applies it.
    team_stellar_dmg = float(params.get("team_stellar_glimmer_dmg_pct", 0.50))
    return HitModifier(reaction_dmg_bonus_add=team_stellar_dmg)


def register_artifact_hooks(registry: HookRegistry) -> None:
    registry.register_buff_state("noblesse_oblige_4pc", noblesse_oblige_4pc, priority=10)
    registry.register_buff_state(
        "tenacity_of_the_millelith_4pc", tenacity_of_the_millelith_4pc, priority=10
    )
    registry.register_pre_hit(
        "disenchantment_in_deep_shadow_4pc", disenchantment_in_deep_shadow_4pc, priority=40
    )
    registry.register_buff_state(
        "heart_of_the_furnace_4pc_trigger", heart_of_the_furnace_4pc, priority=12
    )
    registry.register_pre_hit(
        "heart_of_the_furnace_4pc_bonus", heart_of_the_furnace_4pc_pre_hit, priority=42
    )
