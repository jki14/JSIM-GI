"""Character kit & constellation mechanic hooks verified against GxG Noir TC workbooks."""

from __future__ import annotations

from collections.abc import Mapping

from genshin_sim.mechanics.registry import (
    EMPTY_HIT_MODIFIER,
    ActiveBuffState,
    BuffEventContext,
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
    Element,
    HookParamValue,
    ScalingStat,
    StatKey,
)


def _combat_atk_from_buffs(
    owner_id: str,
    ctx: PreHitContext,
    *,
    extra_atk_pct: float = 0.0,
    extra_flat_atk: float = 0.0,
) -> float:
    """Estimate owner's effective combat ATK including active team/self/active buffs."""
    owner_stats = ctx.team_stats[owner_id]
    atk_pct_sum = extra_atk_pct
    flat_atk_sum = extra_flat_atk
    is_owner_on_field = ctx.actor_id == owner_id and ctx.event.is_on_field
    for buff in ctx.active_buffs:
        scope = buff.target_scope
        if scope == "team" or (scope == "self" and buff.source_actor == owner_id) or (
            scope == "active" and is_owner_on_field
        ):
            atk_pct_sum += buff.stat_delta.atk_pct
            flat_atk_sum += buff.stat_delta.flat_atk
    return owner_stats.total_atk + owner_stats.base_atk * atk_pct_sum + flat_atk_sum


def polestar_field_buff(
    ctx: BuffEventContext, params: Mapping[str, HookParamValue]
) -> list[ActiveBuffState]:
    """Establish Polestar Field for Stellar-Conduct teams.

    Verified against GxG Noir GN4C & GNCS sheets:
    - Stack multiplier O11 scales from 1.45x (1 stack) up to 1.90x (10 stacks):
      stacks=8 -> 1.80x (matches sheet2:Anastasya 1.79), stacks=9 -> 1.85x
      (matches sheet1:Sandrone 1.84), stacks=10 -> 1.90x (matches sheet2:Danica 1.89).
    - Grants teamwide Cryo & Electro DMG% (28% baseline scaling up to 40% at max stacks;
      matches G88=38%-40% across all sheet tabs).
    - Grants teamwide Stellar-Conduct DMG% (40% baseline scaling up to 50% at max stacks;
      matches sheet1:Sandrone & sheet2:Anastasya/Sandrone/Danica Bonus DMG% sums).
    """
    if ctx.buff_event.event_id != "polestar_field_trigger":
        return []
    duration_s = ctx.buff_event.duration_s or float(params.get("duration_s", 20.0))
    stacks = ctx.buff_event.stacks or int(params.get("default_stacks", 9))
    if stacks <= 0:
        mult = 1.0
        elem_dmg = 0.0
        sc_dmg = 0.0
    else:
        clamped = min(stacks, 10)
        frac = float(clamped) / 10.0
        mult = 1.45 + (0.45 * float(clamped - 1) / 9.0)
        # TODO(verify): Confirm exact intermediate stack steps for Polestar Field's
        # Cryo/Electro DMG% (28%->40%) and Stellar-Conduct DMG% (40%->50%) bonuses.
        elem_dmg = 0.28 + 0.12 * frac
        sc_dmg = 0.40 + 0.10 * frac
    return [
        ActiveBuffState(
            buff_id="polestar_field",
            source_actor="team_shared",
            target_scope="team",
            expires_at_s=ctx.event.time_s + duration_s,
            stacks=stacks,
            polestar_mult=mult,
            stat_delta=StatDelta(
                dmg_bonuses={
                    StatKey.CRYO_DMG_PCT.value: elem_dmg,
                    StatKey.ELECTRO_DMG_PCT.value: elem_dmg,
                    StatKey.STELLAR_CONDUCT_DMG_PCT.value: sc_dmg,
                }
            ),
        )
    ]


# ---------------------------------------------------------------------------
# Anastasya (Cryo Archon / Tsaritsa)
# ---------------------------------------------------------------------------

_ANASTASYA_C2_HONOR_ACTIONS = frozenset(
    {
        "sc_n1",
        "sc_n2",
        "sc_n3",
        "burst_evernight_stellar",
        "palestar_edict_doom_1_stellar",
        "palestar_edict_doom_2_stellar",
    }
)


def anastasya_accolades_buff(
    ctx: BuffEventContext, params: Mapping[str, HookParamValue]
) -> list[ActiveBuffState]:
    """Anastasya A1 Accolades (Sealed consolidation), C1 ATK%/EM retention, & C2 Honor/Love.

    Verified against sheet1:Anastasya (C2) & sheet2:Anastasya (C0):
    - Honor mode seals 3 allies and consolidates all 4x12% = +48% CRIT DMG onto Anastasya.
    - At C1+: Anastasya also consolidates Cryo allies' +15% ATK each (2 Cryo -> +30% ATK%)
      and non-Cryo allies' +60 EM each (2 non-Cryo -> +120 EM), while allies retain their
      own +12% CDMG and +15% ATK% (Cryo) / +60 EM (non-Cryo) via anastasya_kit_pre_hit.
    - Love mode grants teamwide +12% CDMG (and C2 +50% Stellar Glimmer CDMG).
    """
    if ctx.buff_event.event_id not in (
        "anastasya_skill_honor",
        "anastasya_skill_love",
        "anastasya_accolades",
    ):
        return []
    if ctx.buff_event.source_actor not in (None, ctx.owner_id):
        return []

    duration_s = ctx.buff_event.duration_s or float(params.get("accolade_duration_s", 20.0))
    accolade_cd = float(params.get("accolade_crit_dmg", 0.12))
    c1_cryo_atk = float(params.get("c1_cryo_atk_pct", 0.15))
    c1_non_cryo_em = float(params.get("c1_non_cryo_em", 60.0))

    n_team = max(1, len(ctx.team_elements)) if ctx.team_elements else 4
    n_cryo = sum(1 for elem in ctx.team_elements.values() if elem == Element.CRYO)
    n_non_cryo = max(0, n_team - n_cryo) if ctx.team_elements else 0

    buffs: list[ActiveBuffState] = []

    if ctx.buff_event.event_id == "anastasya_skill_honor":
        self_atk_pct = float(n_cryo) * c1_cryo_atk if ctx.constellation >= 1 else 0.0
        self_em = float(n_non_cryo) * c1_non_cryo_em if ctx.constellation >= 1 else 0.0
        buffs.append(
            ActiveBuffState(
                buff_id="anastasya_honor_active",
                source_actor=ctx.owner_id,
                target_scope="self",
                expires_at_s=ctx.event.time_s + duration_s,
                stat_delta=StatDelta(
                    crit_dmg=float(n_team) * accolade_cd,
                    atk_pct=self_atk_pct,
                    em=self_em,
                ),
            )
        )
        if ctx.constellation >= 1:
            buffs.append(
                ActiveBuffState(
                    buff_id="anastasya_c1_ally_accolades",
                    source_actor=ctx.owner_id,
                    target_scope="team",
                    expires_at_s=ctx.event.time_s + duration_s,
                )
            )
    else:
        # Love / generic Accolades mode: unsealed teamwide +12% CDMG.
        buffs.append(
            ActiveBuffState(
                buff_id="anastasya_accolades_cd",
                source_actor=ctx.owner_id,
                target_scope="team",
                expires_at_s=ctx.event.time_s + duration_s,
                stat_delta=StatDelta(crit_dmg=accolade_cd),
            )
        )
        if ctx.constellation >= 1:
            buffs.append(
                ActiveBuffState(
                    buff_id="anastasya_c1_unsealed_accolades",
                    source_actor=ctx.owner_id,
                    target_scope="team",
                    expires_at_s=ctx.event.time_s + duration_s,
                )
            )
        if ctx.constellation >= 2 and ctx.buff_event.event_id == "anastasya_skill_love":
            love_cd = float(params.get("c2_love_stellar_cd", 0.50))
            buffs.append(
                ActiveBuffState(
                    buff_id="anastasya_c2_love",
                    source_actor=ctx.owner_id,
                    target_scope="team",
                    expires_at_s=ctx.event.time_s + 30.0,
                    stellar_crit_dmg_add=love_cd,
                )
            )

    return buffs


def anastasya_kit_pre_hit(
    ctx: PreHitContext, params: Mapping[str, HookParamValue]
) -> HitModifier:
    """Anastasya Stellar Jubilee (+14% Base Stellar), Honor +40% Stellar CDMG, C1 allies, & C2."""
    is_stellar = any(cat in STELLAR_GLIMMER_CATEGORIES for cat in ctx.damage_categories)
    is_sc = DamageCategory.STELLAR_CONDUCT in ctx.damage_categories

    # Stellar Jubilee passive (O12): +0.7% Base Stellar-Conduct DMG per 100 ATK (max +14%).
    base_bonus = 0.0
    if is_sc:
        combat_atk = _combat_atk_from_buffs(ctx.owner_id, ctx)
        per_100 = float(params.get("stellar_mult_per_100_atk", 0.007))
        cap = float(params.get("stellar_mult_cap", 0.14))
        base_bonus = min(cap, (combat_atk / 100.0) * per_100)

    honor_active = any(b.buff_id == "anastasya_honor_active" for b in ctx.active_buffs)
    c1_ally_active = any(b.buff_id == "anastasya_c1_ally_accolades" for b in ctx.active_buffs)
    c1_unsealed_active = any(
        b.buff_id == "anastasya_c1_unsealed_accolades" for b in ctx.active_buffs
    )

    # Base kit Honor mode grants +40% Stellar Glimmer CRIT DMG on Anastasya's own Stellar hits
    # (verified in both C0 sheet2:Anastasya D224 and C2 sheet1:Anastasya D224).
    stellar_cd_add = 0.0
    if ctx.actor_id == ctx.owner_id and is_stellar and honor_active:
        stellar_cd_add = float(params.get("honor_stellar_crit_dmg", 0.40))

    # C1 ally Accolades: in Honor mode allies retain +12% CDMG + (+15% ATK Cryo / +60 EM other).
    # In unsealed mode everyone gets +15% ATK (Cryo) / +60 EM (non-Cryo).
    atk_pct_add = 0.0
    em_add = 0.0
    cd_add = 0.0
    if ctx.owner_constellation >= 1:
        actor_elem = ctx.team_elements.get(ctx.actor_id)
        is_cryo_actor = (
            actor_elem == Element.CRYO
            if actor_elem is not None
            else ctx.damage_element == DamageElement.CRYO
        )
        if c1_ally_active and ctx.actor_id != ctx.owner_id:
            cd_add = float(params.get("accolade_crit_dmg", 0.12))
            if is_cryo_actor:
                atk_pct_add = float(params.get("c1_cryo_atk_pct", 0.15))
            else:
                em_add = float(params.get("c1_non_cryo_em", 60.0))
        elif c1_unsealed_active:
            if is_cryo_actor:
                atk_pct_add = float(params.get("c1_cryo_atk_pct", 0.15))
            else:
                em_add = float(params.get("c1_non_cryo_em", 60.0))

    # C2 effects verified in sheet1:Anastasya:
    # 1) Teamwide +5% Stellar Glimmer Elevation (R241=1.05 on Anastasya & R790=1.05 on Odette).
    # 2) 1.30x multiplier on Anastasya's Honor Stellar-Conduct hits (R216: *1.3).
    elevation = 1.0
    mv_scale = 1.0
    if ctx.owner_constellation >= 2:
        if is_stellar:
            elevation = float(params.get("c2_stellar_elevation", 1.05))
        if (
            ctx.actor_id == ctx.owner_id
            and honor_active
            and ctx.event.action_id in _ANASTASYA_C2_HONOR_ACTIONS
        ):
            mv_scale = float(params.get("c2_honor_mv_scale", 1.30))

    if (
        base_bonus == 0.0
        and stellar_cd_add == 0.0
        and atk_pct_add == 0.0
        and em_add == 0.0
        and cd_add == 0.0
        and elevation == 1.0
        and mv_scale == 1.0
    ):
        return EMPTY_HIT_MODIFIER

    return HitModifier(
        stat_delta=StatDelta(atk_pct=atk_pct_add, em=em_add, crit_dmg=cd_add),
        base_reaction_dmg_bonus_add=base_bonus,
        elevation_mult=elevation,
        stellar_crit_dmg_add=stellar_cd_add,
        mv_scale=mv_scale,
    )


# ---------------------------------------------------------------------------
# Sandrone (The Marionette)
# ---------------------------------------------------------------------------


def sandrone_passives_pre_hit(
    ctx: PreHitContext, params: Mapping[str, HookParamValue]
) -> HitModifier:
    """Sandrone A1 (+14% Base Stellar), Self +160 EM passive, & Burst Refined Tactics."""
    base_bonus = 0.0
    if DamageCategory.STELLAR_CONDUCT in ctx.damage_categories:
        # 0.7% Base Stellar-Conduct DMG per 100 ATK, max 14% at 2,000 ATK (teamwide O12).
        combat_atk = _combat_atk_from_buffs(ctx.owner_id, ctx)
        per_100 = float(params.get("a1_per_100_atk", 0.007))
        cap = float(params.get("a1_cap", 0.14))
        base_bonus = min(cap, (combat_atk / 100.0) * per_100)

    em_add = 0.0
    mv_scale = 1.0
    if ctx.actor_id == ctx.owner_id:
        # Verified in both sheet1:Sandrone (N82=160) & sheet2:Sandrone (G84=160).
        em_add = float(params.get("self_em_bonus", 160.0))
        if ctx.event.action_id == "burst_ray_stellar":
            # Verified in both sheets (F216: (397%*ATK)*O11*O12*2 -> 10 stacks * 10% = 2.0x).
            stacks = int(params.get("default_refined_tactics_stacks", 10))
            for ref in ctx.event.active_buffs:
                if ref.buff_id == "sandrone_refined_tactics":
                    stacks = min(ref.stacks, 10)
                    break
            per_stack = float(params.get("refined_tactics_per_stack", 0.10))
            mv_scale = 1.0 + float(stacks) * per_stack

    if base_bonus == 0.0 and em_add == 0.0 and mv_scale == 1.0:
        return EMPTY_HIT_MODIFIER
    return HitModifier(
        stat_delta=StatDelta(em=em_add),
        base_reaction_dmg_bonus_add=base_bonus,
        mv_scale=mv_scale,
    )


# ---------------------------------------------------------------------------
# Odette
# ---------------------------------------------------------------------------


def odette_brilliance_buff(
    ctx: BuffEventContext, params: Mapping[str, HookParamValue]
) -> list[ActiveBuffState]:
    """Odette Skill trigger establishing C2 teamwide ATK% buff in ActiveBuffState.

    Putting Odette C2's team ATK% (6 stacks * 7% = +42% ATK) in ActiveBuffState ensures
    stat-scaling teammates (e.g., Danica's Burst flat ATK share) and Odette's own A4
    ATK threshold see the exact buffed combat ATK.
    """
    if ctx.buff_event.event_id != "odette_skill_trigger":
        return []
    if ctx.buff_event.source_actor not in (None, ctx.owner_id):
        return []
    if ctx.constellation < 2:
        return []
    duration_s = ctx.buff_event.duration_s or float(params.get("brilliance_duration_s", 22.0))
    stacks = ctx.buff_event.stacks or (6 if ctx.constellation >= 1 else 4)
    atk_per_stack = float(params.get("c2_atk_pct_per_stack", 0.07))
    return [
        ActiveBuffState(
            buff_id="odette_c2_team_atk",
            source_actor=ctx.owner_id,
            target_scope="team",
            expires_at_s=ctx.event.time_s + duration_s,
            stacks=stacks,
            stat_delta=StatDelta(atk_pct=float(stacks) * atk_per_stack),
        )
    ]


def odette_kit_pre_hit(
    ctx: PreHitContext, params: Mapping[str, HookParamValue]
) -> HitModifier:
    """Odette A1 (+14% Base Stellar), A4 (1.30x at 3k ATK), Marvelous Splendor, & C2.

    Verified across sheet1:Anastasya, sheet1:Sandrone, sheet2:Anastasya, sheet2:Sandrone:
    - A1 (Dance of Aurore): +0.7% Base Stellar DMG per 100 ATK, max +14% (teamwide O12).
    - Marvelous Splendor (Brilliance): 4 stacks at C0 (+60% Stellar DMG), 6 stacks at C1+
      (+90% Stellar DMG), applied to the active on-field character's Stellar hits.
    - A4 (Pathetique): +1.5% per 100 combat ATK above 1,000 (max 1.30x at 3,000 ATK)
      on Odette's own Direct Stellar-Conduct hits (Finale SC, Featherstep SC, Wingstep SC, C1).
    - C2: +7% team ATK per Marvelous Splendor stack (+42% at C2) and -20% Cryo/Electro RES.
    """
    is_stellar = any(cat in STELLAR_GLIMMER_CATEGORIES for cat in ctx.damage_categories)

    # C1 raises Marvelous Splendor from 4 stacks to 6 stacks.
    default_stacks = (
        int(params.get("marvelous_splendor_stacks_c1", 6))
        if ctx.owner_constellation >= 1
        else int(params.get("marvelous_splendor_stacks", 4))
    )
    stacks = default_stacks
    for ref in ctx.event.active_buffs:
        if ref.buff_id == "odette_marvelous_splendor":
            stacks = ref.stacks
            break

    has_c2_atk_buff = any(b.buff_id == "odette_c2_team_atk" for b in ctx.active_buffs)
    c2_atk_pct = 0.0
    c2_res_shred = 0.0
    if ctx.owner_constellation >= 2:
        if not has_c2_atk_buff:
            c2_atk_pct = float(stacks) * float(params.get("c2_atk_pct_per_stack", 0.07))
        if ctx.damage_element in (DamageElement.CRYO, DamageElement.ELECTRO):
            c2_res_shred = float(params.get("c2_res_shred", 0.20))

    # Compute Odette's combat ATK for A1 (2,000 cap) and A4 (3,000 cap).
    combat_atk = _combat_atk_from_buffs(ctx.owner_id, ctx, extra_atk_pct=c2_atk_pct)

    base_bonus = 0.0
    if is_stellar:
        base_bonus = min(0.14, (combat_atk / 100.0) * 0.007)

    # Marvelous Splendor applies to active (on-field) character's Stellar hits
    # (verified by sheet1:Anastasya O768 vs P768 and sheet1:Sandrone E768 vs F768).
    stellar_dmg_add = 0.0
    if is_stellar and ctx.event.is_on_field:
        stellar_dmg_add = float(stacks) * float(
            params.get("splendor_stellar_dmg_per_stack", 0.15)
        )

    mv_scale = 1.0
    if ctx.actor_id == ctx.owner_id and is_stellar:
        atk_above_1k = max(0.0, combat_atk - 1000.0)
        mv_scale = 1.0 + min(0.30, (atk_above_1k / 100.0) * 0.015)

    if (
        base_bonus == 0.0
        and stellar_dmg_add == 0.0
        and mv_scale == 1.0
        and c2_atk_pct == 0.0
        and c2_res_shred == 0.0
    ):
        return EMPTY_HIT_MODIFIER

    return HitModifier(
        stat_delta=StatDelta(atk_pct=c2_atk_pct),
        base_reaction_dmg_bonus_add=base_bonus,
        reaction_dmg_bonus_add=stellar_dmg_add,
        mv_scale=mv_scale,
        res_shred_add=c2_res_shred,
    )


def odette_c1_extra_hit(
    ctx: ExtraHitContext, params: Mapping[str, HookParamValue]
) -> list[DamageInstanceSpec]:
    """Odette C1: Extra 300% ATK AoE Stellar-Conduct hit upon completing Finale/Coda skill."""
    if ctx.owner_constellation < 1:
        return []
    if ctx.actor_id != ctx.owner_id or ctx.event.action_id != "skill_coda_stellar":
        return []
    mv = float(params.get("c1_stellar_conduct_mv", 3.00))
    return [
        DamageInstanceSpec(
            actor=ctx.owner_id,
            action_id="odette_c1_duet_burst",
            damage_element=DamageElement.CRYO,
            damage_categories=(DamageCategory.ELEMENTAL_SKILL, DamageCategory.STELLAR_CONDUCT),
            scaling_stat=ScalingStat.ATK,
            multiplier=mv,
            hit_count=1,
            can_crit=True,
        )
    ]


# ---------------------------------------------------------------------------
# Danica (Electro Claymore Shielder / ATK-Sharing Buffer)
# ---------------------------------------------------------------------------


def danica_kit_pre_hit(
    ctx: PreHitContext, params: Mapping[str, HookParamValue]
) -> HitModifier:
    """Danica A1 (-30% Electro & Cryo RES), A3 (+14% Base Stellar), & Burst Flat ATK Share."""
    effective_danica_atk = _combat_atk_from_buffs(ctx.owner_id, ctx)

    # Passive 1 (Hymn of Ancient Waves): -15% Electro RES base, plus -15% Electro / -30% Cryo RES
    # under Radiance: Stellar-Conduct (Polestar Field).
    has_polestar = any(b.buff_id == "polestar_field" for b in ctx.active_buffs)
    res_shred = 0.0
    if ctx.damage_element == DamageElement.ELECTRO:
        res_shred = 0.30 if has_polestar else 0.15
    elif ctx.damage_element == DamageElement.CRYO and has_polestar:
        res_shred = 0.30

    # Passive 3 (Stellar Jubilee): +0.7% Base Stellar-Conduct DMG per 100 ATK, max 14% at 2,000 ATK.
    base_bonus = 0.0
    if DamageCategory.STELLAR_CONDUCT in ctx.damage_categories:
        base_bonus = min(0.14, (effective_danica_atk / 100.0) * 0.007)

    # Elemental Burst (Rite to Cleanse the World) flat ATK sharing:
    # C0: 10% of Danica's combat ATK (capped at 400 flat ATK at 4,000 ATK).
    # C1: Doubled -> 20% of Danica's combat ATK (capped at 800 flat ATK at 4,000 ATK).
    flat_atk_share = 0.0
    burst_active = any(b.buff_id == "danica_burst_atk_share_active" for b in ctx.active_buffs)
    if burst_active:
        ratio = float(params.get("burst_atk_share_ratio", 0.10))
        cap = float(params.get("burst_atk_share_cap", 400.0))
        if ctx.owner_constellation >= 1:
            ratio *= 2.0
            cap *= 2.0
        flat_atk_share = min(cap, effective_danica_atk * ratio)

    return HitModifier(
        stat_delta=StatDelta(flat_atk=flat_atk_share),
        base_reaction_dmg_bonus_add=base_bonus,
        res_shred_add=res_shred,
    )


def danica_burst_buff_trigger(
    ctx: BuffEventContext, params: Mapping[str, HookParamValue]
) -> list[ActiveBuffState]:
    """Marks Danica's Elemental Burst flat-ATK share window active in CombatState."""
    if ctx.buff_event.event_id != "danica_burst_trigger":
        return []
    if ctx.buff_event.source_actor not in (None, ctx.owner_id):
        return []
    duration_s = ctx.buff_event.duration_s or float(params.get("burst_duration_s", 18.0))
    return [
        ActiveBuffState(
            buff_id="danica_burst_atk_share_active",
            source_actor=ctx.owner_id,
            target_scope="team",
            expires_at_s=ctx.event.time_s + duration_s,
        )
    ]


# ---------------------------------------------------------------------------
# Alyosha (4-Star Electro Polearm Support / Healer / Buffer)
# ---------------------------------------------------------------------------


def alyosha_hunters_precision_buff(
    ctx: BuffEventContext, params: Mapping[str, HookParamValue]
) -> list[ActiveBuffState]:
    """Alyosha Hunter's Precision (active character ATK%, SC DMG%, & C6 +100 EM).

    Verified in sheet1:Anastasya (O768 vs P768) & sheet1:Sandrone (E768 vs F768):
    Both ATK%/EM and Stellar-Conduct DMG% (+40% at C6 2 stacks) apply to the active
    on-field character (on-field Finale SC gets +40%; off-field Featherstep/Wing SC get 0%).
    """
    if ctx.buff_event.event_id != "alyosha_hunters_precision":
        return []
    if ctx.buff_event.source_actor not in (None, ctx.owner_id):
        return []
    duration_s = ctx.buff_event.duration_s or float(params.get("duration_s", 16.0))
    max_stacks = 2 if ctx.constellation >= 6 else 1
    stacks = min(max_stacks, ctx.buff_event.stacks or max_stacks)
    atk_per_stack = (
        float(params.get("atk_pct_lv13", 0.2502))
        if ctx.constellation >= 3
        else float(params.get("atk_pct_lv10", 0.212))
    )
    sc_dmg_per_stack = float(params.get("stellar_conduct_dmg_per_stack", 0.20))
    c6_em = (
        float(params.get("c6_em_bonus", 100.0))
        if (ctx.constellation >= 6 and stacks >= 2)
        else 0.0
    )

    return [
        ActiveBuffState(
            buff_id="alyosha_hunters_precision_active",
            source_actor=ctx.owner_id,
            target_scope="active",
            expires_at_s=ctx.event.time_s + duration_s,
            stacks=stacks,
            stat_delta=StatDelta(
                atk_pct=float(stacks) * atk_per_stack,
                em=c6_em,
                dmg_bonuses={
                    StatKey.STELLAR_CONDUCT_DMG_PCT.value: float(stacks) * sc_dmg_per_stack
                },
            ),
        )
    ]


def alyosha_a4_er_dmg(
    ctx: PreHitContext, params: Mapping[str, HookParamValue]
) -> HitModifier:
    """Alyosha A4 (Suffer the Winter Wheat Will): +0.25% Skill/Burst DMG per 1% ER (cap 75%)."""
    if ctx.actor_id != ctx.owner_id:
        return EMPTY_HIT_MODIFIER
    if not (
        DamageCategory.ELEMENTAL_SKILL in ctx.damage_categories
        or DamageCategory.ELEMENTAL_BURST in ctx.damage_categories
    ):
        return EMPTY_HIT_MODIFIER
    er_ratio = ctx.actor_stats.er
    # Verified in sheet1:Anastasya & sheet2:Danica (J266 * 25%).
    scale = float(params.get("dmg_per_er_ratio", 0.25))
    cap = float(params.get("max_dmg_bonus", 0.75))
    return HitModifier(dmg_bonus_add=min(cap, er_ratio * scale))


def register_character_hooks(registry: HookRegistry) -> None:
    registry.register_buff_state("polestar_field_buff", polestar_field_buff, priority=5)
    registry.register_buff_state("anastasya_accolades_buff", anastasya_accolades_buff, priority=15)
    registry.register_pre_hit("anastasya_kit_pre_hit", anastasya_kit_pre_hit, priority=25)
    registry.register_pre_hit("sandrone_passives_pre_hit", sandrone_passives_pre_hit, priority=30)
    registry.register_buff_state("odette_brilliance_buff", odette_brilliance_buff, priority=12)
    registry.register_pre_hit("odette_kit_pre_hit", odette_kit_pre_hit, priority=25)
    registry.register_extra_hits("odette_c1_extra_hit", odette_c1_extra_hit, priority=55)
    registry.register_buff_state(
        "danica_burst_buff_trigger", danica_burst_buff_trigger, priority=14
    )
    registry.register_pre_hit("danica_kit_pre_hit", danica_kit_pre_hit, priority=28)
    registry.register_buff_state(
        "alyosha_hunters_precision_buff", alyosha_hunters_precision_buff, priority=16
    )
    registry.register_pre_hit("alyosha_a4_er_dmg", alyosha_a4_er_dmg, priority=35)
