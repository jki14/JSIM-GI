"""Rotation execution engine computing per-character damage and Team DPS."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from genshin_sim.mechanics.damage import (
    additive_reaction_bonus,
    amplifying_multiplier,
    compute_direct_hit_damage,
    compute_direct_stellar_damage,
    transformative_damage,
)
from genshin_sim.mechanics.registry import (
    EMPTY_HIT_MODIFIER,
    ActiveBuffState,
    BuffEventContext,
    BuffStateHook,
    DamageInstanceSpec,
    ExtraHitContext,
    ExtraHitHook,
    HitModifier,
    HookRegistry,
    PreHitContext,
    PreHitHook,
    StatDelta,
)
from genshin_sim.mechanics.stats import applicable_dmg_bonus, apply_stat_delta, scaling_stat_value
from genshin_sim.models.artifact import ArtifactSetData
from genshin_sim.models.character import CharacterData
from genshin_sim.models.common import (
    ADDITIVE_REACTIONS,
    AMPLIFYING_REACTIONS,
    CATEGORY_TO_DMG_STAT,
    DAMAGE_ELEMENT_TO_DMG_STAT,
    STELLAR_GLIMMER_CATEGORIES,
    TRANSFORMATIVE_REACTIONS,
    DamageCategory,
    DamageElement,
    Element,
    HookParamValue,
    ReactionType,
    ScalingStat,
    StatKey,
)
from genshin_sim.models.constants import ConstantsConfig
from genshin_sim.models.profile import EnemyConfig
from genshin_sim.models.results import CharacterBuild, HitBreakdown, SimulationResult, StatSheet
from genshin_sim.models.rotation import RotationData, RotationEvent
from genshin_sim.models.weapon import WeaponData


@dataclass(frozen=True, slots=True)
class _BoundBuffHook:
    owner_id: str
    constellation: int
    refinement: int
    priority: int
    fn: BuffStateHook
    params: dict[str, HookParamValue]


@dataclass(frozen=True, slots=True)
class _BoundPreHitHook:
    owner_id: str
    constellation: int
    refinement: int
    priority: int
    fn: PreHitHook
    params: dict[str, HookParamValue]


@dataclass(frozen=True, slots=True)
class _BoundExtraHitHook:
    owner_id: str
    constellation: int
    refinement: int
    priority: int
    fn: ExtraHitHook
    params: dict[str, HookParamValue]


@dataclass(frozen=True, slots=True)
class _PreparedEvent:
    event: RotationEvent
    actor_id: str
    action_kind: int  # 0=buff_only/zero-hit, 1=transformative, 2=talent
    damage_element: DamageElement
    damage_categories: tuple[DamageCategory, ...]
    dmg_bonus_keys: tuple[str, ...]
    is_stellar: bool
    has_stellar_conduct: bool
    can_crit: bool
    ignores_def_ratio: float
    base_res: float
    scaling_mvs: tuple[tuple[ScalingStat, float], ...]
    react_hits: int
    res_crit_rate_add: float
    res_dmg_bonus_add: float


@dataclass(frozen=True, slots=True)
class PreparedRotationEvaluator:
    """Pre-bound team hooks, resonance, and resolved event metadata for fast inner loops."""

    simulator: RotationSimulator
    rotation: RotationData
    constellations: Mapping[str, int]
    team_elements: Mapping[str, Element]
    resonance_delta: StatDelta
    base_team_stats: Mapping[str, StatSheet]
    prepared_events: tuple[_PreparedEvent, ...]
    buff_hooks: tuple[_BoundBuffHook, ...]
    pre_hit_hooks: tuple[_BoundPreHitHook, ...]
    extra_hit_hooks: tuple[_BoundExtraHitHook, ...]

    def evaluate_with_override(self, actor_id: str, raw_stat_sheet: StatSheet) -> float:
        team_stats = dict(self.base_team_stats)
        team_stats[actor_id] = apply_stat_delta(raw_stat_sheet, self.resonance_delta)
        char_damage, _ = self.simulator._execute_core(
            prepared_events=self.prepared_events,
            constellations=self.constellations,
            team_elements=self.team_elements,
            team_stats=team_stats,
            buff_hooks=self.buff_hooks,
            pre_hit_hooks=self.pre_hit_hooks,
            extra_hit_hooks=self.extra_hit_hooks,
            record_breakdowns=False,
        )
        return float(sum(char_damage.values())) / float(self.rotation.duration_s)


class RotationSimulator:
    """Executes declarative rotations against 4 CharacterBuilds and aggregates Team DPS."""

    def __init__(
        self,
        *,
        constants: ConstantsConfig,
        characters: Mapping[str, CharacterData],
        weapons: Mapping[str, WeaponData],
        artifact_sets: Mapping[str, ArtifactSetData],
        registry: HookRegistry,
        enemy: EnemyConfig | None = None,
    ) -> None:
        self._constants = constants
        self._characters = characters
        self._weapons = weapons
        self._artifact_sets = artifact_sets
        self._registry = registry
        self._enemy = enemy or EnemyConfig(
            level=constants.default_enemy_level,
            all_res_pct=constants.default_enemy_all_res * 100.0,
        )

    def _collect_team_hooks(
        self, builds: Mapping[str, CharacterBuild]
    ) -> tuple[list[_BoundBuffHook], list[_BoundPreHitHook], list[_BoundExtraHitHook]]:
        buff_hooks: list[_BoundBuffHook] = []
        pre_hit_hooks: list[_BoundPreHitHook] = []
        extra_hit_hooks: list[_BoundExtraHitHook] = []

        for char_id, build in builds.items():
            char = self._characters[char_id]
            weapon = self._weapons[build.weapon_id]
            art_set = self._artifact_sets[build.artifact_set_4pc]

            bindings: list[tuple[str, dict[str, HookParamValue]]] = []
            for binding in char.hooks:
                if build.constellation >= binding.min_constellation:
                    bindings.append((binding.hook_id, dict(binding.params)))
            weapon_ref_params = weapon.params_for_refinement(build.refinement)
            for binding in weapon.hooks:
                bindings.append((binding.hook_id, {**weapon_ref_params, **binding.params}))
            for binding in art_set.four_piece_hooks:
                bindings.append(
                    (binding.hook_id, {**art_set.four_piece_params, **binding.params})
                )

            for hook_id, params in bindings:
                buff_reg = self._registry.get_buff_state(hook_id)
                if buff_reg is not None:
                    buff_hooks.append(
                        _BoundBuffHook(
                            owner_id=char_id,
                            constellation=build.constellation,
                            refinement=build.refinement,
                            priority=buff_reg.priority,
                            fn=buff_reg.fn,
                            params=params,
                        )
                    )
                    continue
                pre_reg = self._registry.get_pre_hit(hook_id)
                if pre_reg is not None:
                    pre_hit_hooks.append(
                        _BoundPreHitHook(
                            owner_id=char_id,
                            constellation=build.constellation,
                            refinement=build.refinement,
                            priority=pre_reg.priority,
                            fn=pre_reg.fn,
                            params=params,
                        )
                    )
                    continue
                extra_reg = self._registry.get_extra_hits(hook_id)
                if extra_reg is not None:
                    extra_hit_hooks.append(
                        _BoundExtraHitHook(
                            owner_id=char_id,
                            constellation=build.constellation,
                            refinement=build.refinement,
                            priority=extra_reg.priority,
                            fn=extra_reg.fn,
                            params=params,
                        )
                    )

        buff_hooks.sort(key=lambda h: (h.priority, h.owner_id))
        pre_hit_hooks.sort(key=lambda h: (h.priority, h.owner_id))
        extra_hit_hooks.sort(key=lambda h: (h.priority, h.owner_id))
        return buff_hooks, pre_hit_hooks, extra_hit_hooks

    def _element_counts(self, char_ids: Mapping[str, object]) -> dict[Element, int]:
        counts: dict[Element, int] = {}
        for char_id in char_ids:
            elem = self._characters[char_id].element
            counts[elem] = counts.get(elem, 0) + 1
        return counts

    def _resonance_static_delta(
        self, counts: Mapping[Element, int], enabled: bool
    ) -> StatDelta:
        if not enabled:
            return StatDelta()
        return StatDelta(
            atk_pct=0.25 if counts.get(Element.PYRO, 0) >= 2 else 0.0,
            hp_pct=0.25 if counts.get(Element.HYDRO, 0) >= 2 else 0.0,
            em=50.0 if counts.get(Element.DENDRO, 0) >= 2 else 0.0,
        )

    @staticmethod
    def _applies_to_actor(buff: ActiveBuffState, actor_id: str, is_on_field: bool) -> bool:
        scope = buff.target_scope
        if scope == "team":
            return True
        if scope == "self":
            return buff.source_actor == actor_id
        if scope == "active":
            return is_on_field
        return False

    def _prepare_events(
        self,
        rotation: RotationData,
        constellations: Mapping[str, int],
        counts: Mapping[Element, int],
    ) -> tuple[_PreparedEvent, ...]:
        cryo_res = rotation.resonance_enabled and counts.get(Element.CRYO, 0) >= 2
        geo_res = rotation.resonance_enabled and counts.get(Element.GEO, 0) >= 2
        prepared: list[_PreparedEvent] = []

        for event in rotation.sequence:
            actor_id = event.actor
            actor_char = self._characters[actor_id]
            res_cr = 0.15 if (cryo_res and event.enemy_aura == Element.CRYO) else 0.0
            res_dmg = 0.15 if (geo_res and "shielded" in event.extra_tags) else 0.0

            if event.action_id == "buff_only" or event.hit_count <= 0:
                dmg_elem = DamageElement(actor_char.element.value)
                prepared.append(
                    _PreparedEvent(
                        event=event,
                        actor_id=actor_id,
                        action_kind=0,
                        damage_element=dmg_elem,
                        damage_categories=(),
                        dmg_bonus_keys=(),
                        is_stellar=False,
                        has_stellar_conduct=False,
                        can_crit=False,
                        ignores_def_ratio=0.0,
                        base_res=self._enemy.base_res_for(dmg_elem),
                        scaling_mvs=(),
                        react_hits=0,
                        res_crit_rate_add=res_cr,
                        res_dmg_bonus_add=res_dmg,
                    )
                )
            elif event.action_id == "transformative":
                dmg_elem = DamageElement(actor_char.element.value)
                prepared.append(
                    _PreparedEvent(
                        event=event,
                        actor_id=actor_id,
                        action_kind=1,
                        damage_element=dmg_elem,
                        damage_categories=(DamageCategory.TRANSFORMATIVE,),
                        dmg_bonus_keys=(),
                        is_stellar=False,
                        has_stellar_conduct=False,
                        can_crit=False,
                        ignores_def_ratio=0.0,
                        base_res=self._enemy.base_res_for(dmg_elem),
                        scaling_mvs=(),
                        react_hits=event.hit_count,
                        res_crit_rate_add=res_cr,
                        res_dmg_bonus_add=res_dmg,
                    )
                )
            else:
                talent = actor_char.talents[event.action_id]
                talent_lvl = actor_char.effective_talent_level(
                    talent.talent_type, constellations[actor_id]
                )
                dmg_cats = tuple(talent.damage_categories)
                keys: list[str] = [
                    StatKey.ALL_DMG_PCT.value,
                    DAMAGE_ELEMENT_TO_DMG_STAT[talent.damage_element].value,
                ]
                for cat in dmg_cats:
                    cat_key = CATEGORY_TO_DMG_STAT.get(cat)
                    if cat_key is not None:
                        keys.append(cat_key.value)
                scaling_mvs = tuple(
                    (term.stat, term.multiplier_for_level(talent_lvl)) for term in talent.scaling
                )
                react_hits = (
                    0
                    if event.reaction is None
                    else (
                        event.reaction_hit_count
                        if event.reaction_hit_count is not None
                        else event.hit_count
                    )
                )
                is_stellar = any(cat in STELLAR_GLIMMER_CATEGORIES for cat in dmg_cats)
                prepared.append(
                    _PreparedEvent(
                        event=event,
                        actor_id=actor_id,
                        action_kind=2,
                        damage_element=talent.damage_element,
                        damage_categories=dmg_cats,
                        dmg_bonus_keys=tuple(keys),
                        is_stellar=is_stellar,
                        has_stellar_conduct=DamageCategory.STELLAR_CONDUCT in dmg_cats,
                        can_crit=talent.can_crit,
                        ignores_def_ratio=talent.ignores_def_ratio,
                        base_res=self._enemy.base_res_for(talent.damage_element),
                        scaling_mvs=scaling_mvs,
                        react_hits=react_hits,
                        res_crit_rate_add=res_cr,
                        res_dmg_bonus_add=res_dmg,
                    )
                )

        return tuple(prepared)

    def prepare(
        self, builds: Mapping[str, CharacterBuild], rotation: RotationData
    ) -> PreparedRotationEvaluator:
        """Pre-bind team hooks, resonance, and resolved event metadata for fast probes."""
        counts = self._element_counts(builds)
        resonance_delta = self._resonance_static_delta(counts, rotation.resonance_enabled)
        base_team_stats = {
            char_id: apply_stat_delta(build.stat_sheet, resonance_delta)
            for char_id, build in builds.items()
        }
        constellations = {char_id: build.constellation for char_id, build in builds.items()}
        team_elements = {char_id: self._characters[char_id].element for char_id in builds}
        buff_hooks, pre_hit_hooks, extra_hit_hooks = self._collect_team_hooks(builds)
        prepared_events = self._prepare_events(rotation, constellations, counts)
        return PreparedRotationEvaluator(
            simulator=self,
            rotation=rotation,
            constellations=constellations,
            team_elements=team_elements,
            resonance_delta=resonance_delta,
            base_team_stats=base_team_stats,
            prepared_events=prepared_events,
            buff_hooks=tuple(buff_hooks),
            pre_hit_hooks=tuple(pre_hit_hooks),
            extra_hit_hooks=tuple(extra_hit_hooks),
        )

    def _buff_modifier_for_hit(
        self,
        active_buffs: tuple[ActiveBuffState, ...],
        actor_id: str,
        is_on_field: bool,
        damage_element: DamageElement,
    ) -> HitModifier:
        mod = EMPTY_HIT_MODIFIER
        for buff in active_buffs:
            if not self._applies_to_actor(buff, actor_id, is_on_field):
                continue
            res_shred = (
                buff.res_shred_add
                if (not buff.res_shred_elements or damage_element in buff.res_shred_elements)
                else 0.0
            )
            mod = mod.combine(
                HitModifier(
                    stat_delta=buff.stat_delta,
                    dmg_bonus_add=buff.dmg_bonus_add,
                    flat_dmg_add=buff.flat_dmg_add,
                    reaction_dmg_bonus_add=buff.reaction_dmg_bonus_add,
                    base_reaction_dmg_bonus_add=buff.base_reaction_dmg_bonus_add,
                    polestar_mult=buff.polestar_mult,
                    elevation_mult=buff.elevation_mult,
                    stellar_crit_dmg_add=buff.stellar_crit_dmg_add,
                    def_shred_add=buff.def_shred_add,
                    def_ignore_add=buff.def_ignore_add,
                    res_shred_add=res_shred,
                )
            )
        return mod

    def _evaluate_direct_damage_fast(
        self,
        *,
        raw_talent_dmg: float,
        em: float,
        dmg_bonus: float,
        stellar_sheet_bonus: float,
        is_stellar: bool,
        can_crit: bool,
        ignores_def_ratio: float,
        base_res: float,
        hit_count: int,
        reaction: ReactionType | None,
        reaction_hit_count: int,
        flat_dmg_add: float,
        reaction_dmg_bonus_add: float,
        base_reaction_dmg_bonus_add: float,
        polestar_mult: float,
        elevation_mult: float,
        stellar_crit_dmg_add: float,
        def_shred_add: float,
        def_ignore_add: float,
        res_shred_add: float,
        enemy_dmg_reduction_add: float,
        eff_cr: float,
        eff_cd: float,
    ) -> float:
        reactions = self._constants.reactions
        if is_stellar:
            per_hit = compute_direct_stellar_damage(
                raw_talent_dmg=raw_talent_dmg,
                polestar_mult=polestar_mult,
                base_reaction_dmg_bonus=base_reaction_dmg_bonus_add,
                em=em,
                stellar_dmg_bonus=stellar_sheet_bonus + reaction_dmg_bonus_add,
                additive_bonus=flat_dmg_add,
                elevation_mult=elevation_mult,
                crit_rate=eff_cr,
                crit_dmg=eff_cd + stellar_crit_dmg_add,
                can_crit=can_crit,
                base_res=base_res,
                res_shred=res_shred_add,
                reactions=reactions,
            )
            return per_hit * float(hit_count)

        def_ignore = min(1.0, ignores_def_ratio + def_ignore_add)
        char_lvl = self._constants.character_level
        enemy_lvl = self._enemy.level

        if reaction is None or reaction_hit_count == 0:
            per_hit = compute_direct_hit_damage(
                raw_talent_dmg=raw_talent_dmg,
                flat_dmg_bonus=flat_dmg_add,
                dmg_bonus=dmg_bonus,
                enemy_dmg_reduction=enemy_dmg_reduction_add,
                crit_rate=eff_cr,
                crit_dmg=eff_cd,
                can_crit=can_crit,
                amp_mult=1.0,
                char_level=char_lvl,
                enemy_level=enemy_lvl,
                def_shred=def_shred_add,
                def_ignore=def_ignore,
                base_res=base_res,
                res_shred=res_shred_add,
            )
            return per_hit * float(hit_count)

        non_react_hits = hit_count - reaction_hit_count
        total = 0.0
        if non_react_hits > 0:
            normal_hit = compute_direct_hit_damage(
                raw_talent_dmg=raw_talent_dmg,
                flat_dmg_bonus=flat_dmg_add,
                dmg_bonus=dmg_bonus,
                enemy_dmg_reduction=enemy_dmg_reduction_add,
                crit_rate=eff_cr,
                crit_dmg=eff_cd,
                can_crit=can_crit,
                amp_mult=1.0,
                char_level=char_lvl,
                enemy_level=enemy_lvl,
                def_shred=def_shred_add,
                def_ignore=def_ignore,
                base_res=base_res,
                res_shred=res_shred_add,
            )
            total += normal_hit * float(non_react_hits)

        if reaction in AMPLIFYING_REACTIONS:
            amp_m = amplifying_multiplier(
                reaction=reaction,
                em=em,
                reaction_dmg_bonus=reaction_dmg_bonus_add,
                reactions=reactions,
            )
            react_hit = compute_direct_hit_damage(
                raw_talent_dmg=raw_talent_dmg,
                flat_dmg_bonus=flat_dmg_add,
                dmg_bonus=dmg_bonus,
                enemy_dmg_reduction=enemy_dmg_reduction_add,
                crit_rate=eff_cr,
                crit_dmg=eff_cd,
                can_crit=can_crit,
                amp_mult=amp_m,
                char_level=char_lvl,
                enemy_level=enemy_lvl,
                def_shred=def_shred_add,
                def_ignore=def_ignore,
                base_res=base_res,
                res_shred=res_shred_add,
            )
            total += react_hit * float(reaction_hit_count)
        elif reaction in ADDITIVE_REACTIONS:
            add_bonus = additive_reaction_bonus(
                reaction=reaction,
                em=em,
                reaction_dmg_bonus=reaction_dmg_bonus_add,
                reactions=reactions,
            )
            react_hit = compute_direct_hit_damage(
                raw_talent_dmg=raw_talent_dmg,
                additive_bonus=add_bonus,
                flat_dmg_bonus=flat_dmg_add,
                dmg_bonus=dmg_bonus,
                enemy_dmg_reduction=enemy_dmg_reduction_add,
                crit_rate=eff_cr,
                crit_dmg=eff_cd,
                can_crit=can_crit,
                amp_mult=1.0,
                char_level=char_lvl,
                enemy_level=enemy_lvl,
                def_shred=def_shred_add,
                def_ignore=def_ignore,
                base_res=base_res,
                res_shred=res_shred_add,
            )
            total += react_hit * float(reaction_hit_count)
        elif reaction in TRANSFORMATIVE_REACTIONS:
            normal_hit = compute_direct_hit_damage(
                raw_talent_dmg=raw_talent_dmg,
                flat_dmg_bonus=flat_dmg_add,
                dmg_bonus=dmg_bonus,
                enemy_dmg_reduction=enemy_dmg_reduction_add,
                crit_rate=eff_cr,
                crit_dmg=eff_cd,
                can_crit=can_crit,
                amp_mult=1.0,
                char_level=char_lvl,
                enemy_level=enemy_lvl,
                def_shred=def_shred_add,
                def_ignore=def_ignore,
                base_res=base_res,
                res_shred=res_shred_add,
            )
            proc_dmg = transformative_damage(
                reaction=reaction,
                em=em,
                reaction_dmg_bonus=reaction_dmg_bonus_add,
                base_res=base_res,
                res_shred=res_shred_add,
                reactions=reactions,
            )
            total += (normal_hit + proc_dmg) * float(reaction_hit_count)
        else:
            raise ValueError(f"Unsupported reaction type: {reaction.value}")

        return total

    def _execute_core(
        self,
        *,
        prepared_events: tuple[_PreparedEvent, ...],
        constellations: Mapping[str, int],
        team_elements: Mapping[str, Element],
        team_stats: Mapping[str, StatSheet],
        buff_hooks: tuple[_BoundBuffHook, ...],
        pre_hit_hooks: tuple[_BoundPreHitHook, ...],
        extra_hit_hooks: tuple[_BoundExtraHitHook, ...],
        record_breakdowns: bool,
    ) -> tuple[dict[str, float], list[HitBreakdown]]:
        active_buffs: dict[tuple[str, str], ActiveBuffState] = {}
        current_buffs: tuple[ActiveBuffState, ...] = ()
        buffs_dirty = False
        snapshots: dict[str, StatSheet] = {}
        char_damage: dict[str, float] = {char_id: 0.0 for char_id in constellations}
        breakdowns: list[HitBreakdown] = []

        for pe in prepared_events:
            event = pe.event
            # 1. Expire timed buffs that elapsed before this event's timestamp.
            if active_buffs:
                t_cutoff = event.time_s - 1e-12
                expired = [
                    key for key, state in active_buffs.items() if state.expires_at_s < t_cutoff
                ]
                if expired:
                    for key in expired:
                        del active_buffs[key]
                    buffs_dirty = True

            # 2. Fire BUFF_STATE hooks for any buff_events on this event.
            if event.buff_events and buff_hooks:
                for b_event in event.buff_events:
                    for b_hook in buff_hooks:
                        b_ctx = BuffEventContext(
                            owner_id=b_hook.owner_id,
                            constellation=b_hook.constellation,
                            refinement=b_hook.refinement,
                            event=event,
                            buff_event=b_event,
                            team_stats=team_stats,
                            team_elements=team_elements,
                        )
                        produced = b_hook.fn(b_ctx, b_hook.params)
                        if produced:
                            for buff_state in produced:
                                active_buffs[(buff_state.buff_id, buff_state.source_actor)] = (
                                    buff_state
                                )
                            buffs_dirty = True

            if buffs_dirty:
                current_buffs = tuple(active_buffs.values())
                buffs_dirty = False

            actor_id = pe.actor_id
            base_actor_stats = (
                snapshots[event.use_snapshot_id]
                if event.use_snapshot_id is not None
                else team_stats[actor_id]
            )

            # 3. Compute main action damage.
            if pe.action_kind == 2:
                # Accumulate buff & PRE_HIT scalar deltas inline to avoid intermediate objects.
                hp_pct_add = 0.0
                atk_pct_add = 0.0
                def_pct_add = 0.0
                flat_hp_add = 0.0
                flat_atk_add = 0.0
                flat_def_add = 0.0
                em_add = 0.0
                er_add = 0.0
                cr_add = pe.res_crit_rate_add
                cd_add = 0.0
                dmg_bonus_add = pe.res_dmg_bonus_add
                flat_dmg_add = 0.0
                reaction_dmg_bonus_add = 0.0
                base_reaction_dmg_bonus_add = 0.0
                polestar_mult = 1.0
                elevation_mult = 1.0
                stellar_crit_dmg_add = 0.0
                def_shred_add = 0.0
                def_ignore_add = 0.0
                res_shred_add = 0.0
                enemy_dmg_reduction_add = 0.0
                mv_add = 0.0
                mv_scale = 1.0
                override_can_crit: bool | None = None
                override_crit_rate: float | None = None
                override_crit_dmg: float | None = None
                extra_dmg_map: dict[str, float] | None = None

                is_on_field = event.is_on_field
                dmg_elem = pe.damage_element
                for buff in current_buffs:
                    scope = buff.target_scope
                    if scope == "self":
                        if buff.source_actor != actor_id:
                            continue
                    elif scope == "active":
                        if not is_on_field:
                            continue
                    elif scope != "team":
                        continue
                    sd = buff.stat_delta
                    hp_pct_add += sd.hp_pct
                    atk_pct_add += sd.atk_pct
                    def_pct_add += sd.def_pct
                    flat_hp_add += sd.flat_hp
                    flat_atk_add += sd.flat_atk
                    flat_def_add += sd.flat_def
                    em_add += sd.em
                    er_add += sd.er
                    cr_add += sd.crit_rate
                    cd_add += sd.crit_dmg
                    if sd.dmg_bonuses:
                        if extra_dmg_map is None:
                            extra_dmg_map = dict(sd.dmg_bonuses)
                        else:
                            for k, v in sd.dmg_bonuses.items():
                                extra_dmg_map[k] = extra_dmg_map.get(k, 0.0) + v
                    dmg_bonus_add += buff.dmg_bonus_add
                    flat_dmg_add += buff.flat_dmg_add
                    reaction_dmg_bonus_add += buff.reaction_dmg_bonus_add
                    base_reaction_dmg_bonus_add += buff.base_reaction_dmg_bonus_add
                    if buff.polestar_mult > polestar_mult:
                        polestar_mult = buff.polestar_mult
                    elevation_mult *= buff.elevation_mult
                    stellar_crit_dmg_add += buff.stellar_crit_dmg_add
                    def_shred_add += buff.def_shred_add
                    def_ignore_add += buff.def_ignore_add
                    if not buff.res_shred_elements or dmg_elem in buff.res_shred_elements:
                        res_shred_add += buff.res_shred_add

                for p_hook in pre_hit_hooks:
                    p_ctx = PreHitContext(
                        owner_id=p_hook.owner_id,
                        owner_constellation=p_hook.constellation,
                        owner_refinement=p_hook.refinement,
                        actor_id=actor_id,
                        actor_stats=base_actor_stats,
                        team_stats=team_stats,
                        event=event,
                        damage_element=dmg_elem,
                        damage_categories=pe.damage_categories,
                        active_buffs=current_buffs,
                        enemy=self._enemy,
                        team_elements=team_elements,
                    )
                    mod = p_hook.fn(p_ctx, p_hook.params)
                    if mod is EMPTY_HIT_MODIFIER:
                        continue
                    sd = mod.stat_delta
                    hp_pct_add += sd.hp_pct
                    atk_pct_add += sd.atk_pct
                    def_pct_add += sd.def_pct
                    flat_hp_add += sd.flat_hp
                    flat_atk_add += sd.flat_atk
                    flat_def_add += sd.flat_def
                    em_add += sd.em
                    er_add += sd.er
                    cr_add += sd.crit_rate
                    cd_add += sd.crit_dmg
                    if sd.dmg_bonuses:
                        if extra_dmg_map is None:
                            extra_dmg_map = dict(sd.dmg_bonuses)
                        else:
                            for k, v in sd.dmg_bonuses.items():
                                extra_dmg_map[k] = extra_dmg_map.get(k, 0.0) + v
                    dmg_bonus_add += mod.dmg_bonus_add
                    flat_dmg_add += mod.flat_dmg_add
                    reaction_dmg_bonus_add += mod.reaction_dmg_bonus_add
                    base_reaction_dmg_bonus_add += mod.base_reaction_dmg_bonus_add
                    if mod.polestar_mult > polestar_mult:
                        polestar_mult = mod.polestar_mult
                    elevation_mult *= mod.elevation_mult
                    stellar_crit_dmg_add += mod.stellar_crit_dmg_add
                    def_shred_add += mod.def_shred_add
                    def_ignore_add += mod.def_ignore_add
                    res_shred_add += mod.res_shred_add
                    enemy_dmg_reduction_add += mod.enemy_dmg_reduction_add
                    mv_add += mod.mv_add
                    mv_scale *= mod.mv_scale
                    if mod.override_can_crit is not None:
                        override_can_crit = mod.override_can_crit
                    if mod.override_crit_rate is not None:
                        override_crit_rate = mod.override_crit_rate
                    if mod.override_crit_dmg is not None:
                        override_crit_dmg = mod.override_crit_dmg

                if event.snapshot_id is not None:
                    snap_delta = StatDelta(
                        hp_pct=hp_pct_add,
                        atk_pct=atk_pct_add,
                        def_pct=def_pct_add,
                        flat_hp=flat_hp_add,
                        flat_atk=flat_atk_add,
                        flat_def=flat_def_add,
                        em=em_add,
                        er=er_add,
                        crit_rate=cr_add,
                        crit_dmg=cd_add,
                        dmg_bonuses=extra_dmg_map or {},
                    )
                    snapshots[event.snapshot_id] = apply_stat_delta(base_actor_stats, snap_delta)

                # Compute effective scaling stats directly without allocating a new StatSheet.
                eff_em = base_actor_stats.em + em_add
                raw_talent_dmg = 0.0
                for stat_kind, base_mv in pe.scaling_mvs:
                    mv = base_mv * mv_scale + mv_add
                    if stat_kind == ScalingStat.ATK:
                        sval = (
                            base_actor_stats.base_atk
                            * (1.0 + base_actor_stats.atk_pct + atk_pct_add)
                            + base_actor_stats.flat_atk
                            + flat_atk_add
                        )
                    elif stat_kind == ScalingStat.HP:
                        sval = (
                            base_actor_stats.base_hp
                            * (1.0 + base_actor_stats.hp_pct + hp_pct_add)
                            + base_actor_stats.flat_hp
                            + flat_hp_add
                        )
                    elif stat_kind == ScalingStat.DEF:
                        sval = (
                            base_actor_stats.base_def
                            * (1.0 + base_actor_stats.def_pct + def_pct_add)
                            + base_actor_stats.flat_def
                            + flat_def_add
                        )
                    else:
                        sval = eff_em
                    raw_talent_dmg += sval * mv

                sheet_dmg_map = base_actor_stats.dmg_bonuses
                if pe.is_stellar:
                    stellar_sheet_bonus = float(
                        sheet_dmg_map.get(StatKey.STELLAR_GLIMMER_DMG_PCT.value, 0.0)
                    )
                    if extra_dmg_map is not None:
                        stellar_sheet_bonus += float(
                            extra_dmg_map.get(StatKey.STELLAR_GLIMMER_DMG_PCT.value, 0.0)
                        )
                    if pe.has_stellar_conduct:
                        stellar_sheet_bonus += float(
                            sheet_dmg_map.get(StatKey.STELLAR_CONDUCT_DMG_PCT.value, 0.0)
                        )
                        if extra_dmg_map is not None:
                            stellar_sheet_bonus += float(
                                extra_dmg_map.get(StatKey.STELLAR_CONDUCT_DMG_PCT.value, 0.0)
                            )
                    total_dmg_bonus = 0.0
                else:
                    stellar_sheet_bonus = 0.0
                    total_dmg_bonus = dmg_bonus_add
                    for key in pe.dmg_bonus_keys:
                        total_dmg_bonus += sheet_dmg_map.get(key, 0.0)
                        if extra_dmg_map is not None:
                            total_dmg_bonus += extra_dmg_map.get(key, 0.0)

                eff_can_crit = override_can_crit if override_can_crit is not None else pe.can_crit
                eff_cr = (
                    override_crit_rate
                    if override_crit_rate is not None
                    else base_actor_stats.crit_rate + cr_add
                )
                eff_cd = (
                    override_crit_dmg
                    if override_crit_dmg is not None
                    else base_actor_stats.crit_dmg + cd_add
                )

                hit_total = self._evaluate_direct_damage_fast(
                    raw_talent_dmg=raw_talent_dmg,
                    em=eff_em,
                    dmg_bonus=total_dmg_bonus,
                    stellar_sheet_bonus=stellar_sheet_bonus,
                    is_stellar=pe.is_stellar,
                    can_crit=eff_can_crit,
                    ignores_def_ratio=pe.ignores_def_ratio,
                    base_res=pe.base_res,
                    hit_count=event.hit_count,
                    reaction=event.reaction,
                    reaction_hit_count=pe.react_hits,
                    flat_dmg_add=flat_dmg_add,
                    reaction_dmg_bonus_add=reaction_dmg_bonus_add,
                    base_reaction_dmg_bonus_add=base_reaction_dmg_bonus_add,
                    polestar_mult=polestar_mult,
                    elevation_mult=elevation_mult,
                    stellar_crit_dmg_add=stellar_crit_dmg_add,
                    def_shred_add=def_shred_add,
                    def_ignore_add=def_ignore_add,
                    res_shred_add=res_shred_add,
                    enemy_dmg_reduction_add=enemy_dmg_reduction_add,
                    eff_cr=eff_cr,
                    eff_cd=eff_cd,
                )
                char_damage[actor_id] += hit_total
                if record_breakdowns:
                    breakdowns.append(
                        HitBreakdown(
                            time_s=event.time_s,
                            actor=actor_id,
                            action_id=event.action_id,
                            damage_element=dmg_elem,
                            damage_categories=list(pe.damage_categories),
                            hit_count=event.hit_count,
                            reaction=event.reaction,
                            reaction_hit_count=pe.react_hits,
                            total_damage=hit_total,
                        )
                    )
            elif pe.action_kind == 1:
                if event.reaction is None or event.reaction not in TRANSFORMATIVE_REACTIONS:
                    raise ValueError(
                        "action_id='transformative' requires a transformative ReactionType"
                    )
                buff_mod = self._buff_modifier_for_hit(
                    current_buffs, actor_id, event.is_on_field, pe.damage_element
                )
                proc_dmg = transformative_damage(
                    reaction=event.reaction,
                    em=base_actor_stats.em + buff_mod.stat_delta.em,
                    reaction_dmg_bonus=buff_mod.reaction_dmg_bonus_add,
                    base_res=pe.base_res,
                    res_shred=buff_mod.res_shred_add,
                    reactions=self._constants.reactions,
                )
                hit_total = proc_dmg * float(event.hit_count)
                char_damage[actor_id] += hit_total
                if record_breakdowns:
                    breakdowns.append(
                        HitBreakdown(
                            time_s=event.time_s,
                            actor=actor_id,
                            action_id=event.action_id,
                            damage_element=pe.damage_element,
                            damage_categories=[DamageCategory.TRANSFORMATIVE],
                            hit_count=event.hit_count,
                            reaction=event.reaction,
                            reaction_hit_count=event.hit_count,
                            total_damage=hit_total,
                        )
                    )
            elif event.snapshot_id is not None:
                buff_mod = self._buff_modifier_for_hit(
                    current_buffs, actor_id, event.is_on_field, pe.damage_element
                )
                snapshots[event.snapshot_id] = apply_stat_delta(
                    base_actor_stats, buff_mod.stat_delta
                )

            # 4. Evaluate EXTRA_HITS hooks (e.g., weapon procs, constellation bonus hits).
            if extra_hit_hooks:
                for e_hook in extra_hit_hooks:
                    e_ctx = ExtraHitContext(
                        owner_id=e_hook.owner_id,
                        owner_constellation=e_hook.constellation,
                        owner_refinement=e_hook.refinement,
                        actor_id=actor_id,
                        team_stats=team_stats,
                        event=event,
                        active_buffs=current_buffs,
                        enemy=self._enemy,
                    )
                    specs: list[DamageInstanceSpec] = e_hook.fn(e_ctx, e_hook.params)
                    for spec in specs:
                        spec_stats = team_stats[spec.actor]
                        spec_on_field = spec.actor == actor_id and event.is_on_field
                        spec_mod = self._buff_modifier_for_hit(
                            current_buffs,
                            spec.actor,
                            spec_on_field,
                            spec.damage_element,
                        )
                        if pre_hit_hooks:
                            spec_event = event.model_copy(
                                update={
                                    "actor": spec.actor,
                                    "action_id": spec.action_id,
                                    "is_on_field": spec_on_field,
                                }
                            )
                            for p_hook in pre_hit_hooks:
                                p_ctx = PreHitContext(
                                    owner_id=p_hook.owner_id,
                                    owner_constellation=p_hook.constellation,
                                    owner_refinement=p_hook.refinement,
                                    actor_id=spec.actor,
                                    actor_stats=spec_stats,
                                    team_stats=team_stats,
                                    event=spec_event,
                                    damage_element=spec.damage_element,
                                    damage_categories=spec.damage_categories,
                                    active_buffs=current_buffs,
                                    enemy=self._enemy,
                                    team_elements=team_elements,
                                )
                                mod = p_hook.fn(p_ctx, p_hook.params)
                                if mod is not EMPTY_HIT_MODIFIER:
                                    spec_mod = spec_mod.combine(mod)
                        eff_spec_stats = apply_stat_delta(spec_stats, spec_mod.stat_delta)
                        spec_is_stellar = any(
                            cat in STELLAR_GLIMMER_CATEGORIES for cat in spec.damage_categories
                        )
                        spec_mv = spec.multiplier * spec_mod.mv_scale + spec_mod.mv_add
                        raw_extra = scaling_stat_value(eff_spec_stats, spec.scaling_stat) * spec_mv
                        stellar_sheet_b = (
                            float(
                                eff_spec_stats.dmg_bonuses.get(
                                    StatKey.STELLAR_GLIMMER_DMG_PCT.value, 0.0
                                )
                            )
                            + (
                                float(
                                    eff_spec_stats.dmg_bonuses.get(
                                        StatKey.STELLAR_CONDUCT_DMG_PCT.value, 0.0
                                    )
                                )
                                if DamageCategory.STELLAR_CONDUCT in spec.damage_categories
                                else 0.0
                            )
                            if spec_is_stellar
                            else 0.0
                        )
                        extra_dmg = self._evaluate_direct_damage_fast(
                            raw_talent_dmg=raw_extra,
                            em=eff_spec_stats.em,
                            dmg_bonus=(
                                applicable_dmg_bonus(
                                    eff_spec_stats, spec.damage_element, spec.damage_categories
                                )
                                + spec_mod.dmg_bonus_add
                                + spec.dmg_bonus_add
                                + pe.res_dmg_bonus_add
                            ),
                            stellar_sheet_bonus=stellar_sheet_b,
                            is_stellar=spec_is_stellar,
                            can_crit=(
                                spec_mod.override_can_crit
                                if spec_mod.override_can_crit is not None
                                else spec.can_crit
                            ),
                            ignores_def_ratio=0.0,
                            base_res=self._enemy.base_res_for(spec.damage_element),
                            hit_count=spec.hit_count,
                            reaction=spec.reaction,
                            reaction_hit_count=spec.reaction_hit_count,
                            flat_dmg_add=spec_mod.flat_dmg_add + spec.flat_dmg_bonus,
                            reaction_dmg_bonus_add=spec_mod.reaction_dmg_bonus_add,
                            base_reaction_dmg_bonus_add=spec_mod.base_reaction_dmg_bonus_add,
                            polestar_mult=spec_mod.polestar_mult,
                            elevation_mult=spec_mod.elevation_mult,
                            stellar_crit_dmg_add=spec_mod.stellar_crit_dmg_add,
                            def_shred_add=spec_mod.def_shred_add,
                            def_ignore_add=spec_mod.def_ignore_add + spec.def_ignore_add,
                            res_shred_add=spec_mod.res_shred_add,
                            enemy_dmg_reduction_add=spec_mod.enemy_dmg_reduction_add,
                            eff_cr=(
                                spec_mod.override_crit_rate
                                if spec_mod.override_crit_rate is not None
                                else eff_spec_stats.crit_rate + pe.res_crit_rate_add
                            ),
                            eff_cd=(
                                spec_mod.override_crit_dmg
                                if spec_mod.override_crit_dmg is not None
                                else eff_spec_stats.crit_dmg
                            ),
                        )
                        char_damage[spec.actor] += extra_dmg
                        if record_breakdowns:
                            breakdowns.append(
                                HitBreakdown(
                                    time_s=event.time_s,
                                    actor=spec.actor,
                                    action_id=spec.action_id,
                                    damage_element=spec.damage_element,
                                    damage_categories=list(spec.damage_categories),
                                    hit_count=spec.hit_count,
                                    reaction=spec.reaction,
                                    reaction_hit_count=spec.reaction_hit_count,
                                    total_damage=extra_dmg,
                                )
                            )

        return char_damage, breakdowns

    def simulate(
        self,
        builds: Mapping[str, CharacterBuild],
        rotation: RotationData,
        *,
        record_breakdowns: bool = True,
    ) -> SimulationResult:
        """Execute a full rotation and return per-character damage and Team DPS."""
        prepared = self.prepare(builds, rotation)
        char_damage, breakdowns = self._execute_core(
            prepared_events=prepared.prepared_events,
            constellations=prepared.constellations,
            team_elements=prepared.team_elements,
            team_stats=prepared.base_team_stats,
            buff_hooks=prepared.buff_hooks,
            pre_hit_hooks=prepared.pre_hit_hooks,
            extra_hit_hooks=prepared.extra_hit_hooks,
            record_breakdowns=record_breakdowns,
        )

        total_team_damage = float(sum(char_damage.values()))
        duration = float(rotation.duration_s)
        team_dps = total_team_damage / duration
        char_dps = {cid: dmg / duration for cid, dmg in char_damage.items()}
        char_share = {
            cid: ((dmg / total_team_damage) * 100.0 if total_team_damage > 0.0 else 0.0)
            for cid, dmg in char_damage.items()
        }
        return SimulationResult(
            rotation_id=rotation.id,
            duration_s=duration,
            total_team_damage=total_team_damage,
            team_dps=team_dps,
            character_damage=char_damage,
            character_dps=char_dps,
            character_share_pct=char_share,
            hit_breakdowns=breakdowns,
        )

    def evaluate_team_dps(
        self, builds: Mapping[str, CharacterBuild], rotation: RotationData
    ) -> float:
        """Fast Team DPS evaluation for inner optimization loops."""
        prepared = self.prepare(builds, rotation)
        char_damage, _ = self._execute_core(
            prepared_events=prepared.prepared_events,
            constellations=prepared.constellations,
            team_elements=prepared.team_elements,
            team_stats=prepared.base_team_stats,
            buff_hooks=prepared.buff_hooks,
            pre_hit_hooks=prepared.pre_hit_hooks,
            extra_hit_hooks=prepared.extra_hit_hooks,
            record_breakdowns=False,
        )
        return float(sum(char_damage.values())) / float(rotation.duration_s)
