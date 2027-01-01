"""Typed 4-stage hook registry decoupling dynamic game mechanics from the pure damage kernel."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from genshin_sim.models.common import (
    DamageCategory,
    DamageElement,
    Element,
    HookParamValue,
    ReactionType,
    ScalingStat,
)
from genshin_sim.models.profile import EnemyConfig
from genshin_sim.models.results import StatSheet
from genshin_sim.models.rotation import BuffEvent, RotationEvent


class HookError(RuntimeError):
    """Base error for hook registration and lookup failures."""


class DuplicateHookError(HookError):
    """Raised when registering a hook_id that already exists."""


class UnknownHookError(HookError):
    """Raised when a YAML entity references a hook_id that is not registered."""


class HookStage(StrEnum):
    STATIC_STAT = "static_stat"
    BUFF_STATE = "buff_state"
    PRE_HIT = "pre_hit"
    EXTRA_HITS = "extra_hits"


@dataclass(frozen=True, slots=True)
class StatDelta:
    """Additive stat-sheet deltas applied statically or dynamically before a hit."""

    hp_pct: float = 0.0
    atk_pct: float = 0.0
    def_pct: float = 0.0
    flat_hp: float = 0.0
    flat_atk: float = 0.0
    flat_def: float = 0.0
    em: float = 0.0
    er: float = 0.0
    crit_rate: float = 0.0
    crit_dmg: float = 0.0
    healing_bonus: float = 0.0
    dmg_bonuses: Mapping[str, float] = field(default_factory=dict)

    def combine(self, other: StatDelta) -> StatDelta:
        merged_dmg: dict[str, float] = dict(self.dmg_bonuses)
        for key, value in other.dmg_bonuses.items():
            merged_dmg[key] = merged_dmg.get(key, 0.0) + float(value)
        return StatDelta(
            hp_pct=self.hp_pct + other.hp_pct,
            atk_pct=self.atk_pct + other.atk_pct,
            def_pct=self.def_pct + other.def_pct,
            flat_hp=self.flat_hp + other.flat_hp,
            flat_atk=self.flat_atk + other.flat_atk,
            flat_def=self.flat_def + other.flat_def,
            em=self.em + other.em,
            er=self.er + other.er,
            crit_rate=self.crit_rate + other.crit_rate,
            crit_dmg=self.crit_dmg + other.crit_dmg,
            healing_bonus=self.healing_bonus + other.healing_bonus,
            dmg_bonuses=merged_dmg,
        )


@dataclass(frozen=True, slots=True)
class ActiveBuffState:
    """Timed or stacked buff maintained in simulation combat state."""

    buff_id: str
    source_actor: str
    target_scope: str  # "self" | "active" | "team"
    expires_at_s: float
    stacks: int = 1
    stat_delta: StatDelta = field(default_factory=StatDelta)
    dmg_bonus_add: float = 0.0
    flat_dmg_add: float = 0.0
    reaction_dmg_bonus_add: float = 0.0
    base_reaction_dmg_bonus_add: float = 0.0
    polestar_mult: float = 1.0
    elevation_mult: float = 1.0
    stellar_crit_dmg_add: float = 0.0
    def_shred_add: float = 0.0
    def_ignore_add: float = 0.0
    res_shred_add: float = 0.0
    res_shred_elements: tuple[DamageElement, ...] = ()


@dataclass(frozen=True, slots=True)
class HitModifier:
    """Per-hit modifier deltas merged across all active PRE_HIT hooks."""

    stat_delta: StatDelta = field(default_factory=StatDelta)
    dmg_bonus_add: float = 0.0
    flat_dmg_add: float = 0.0
    reaction_dmg_bonus_add: float = 0.0
    base_reaction_dmg_bonus_add: float = 0.0
    polestar_mult: float = 1.0
    elevation_mult: float = 1.0
    stellar_crit_dmg_add: float = 0.0
    def_shred_add: float = 0.0
    def_ignore_add: float = 0.0
    res_shred_add: float = 0.0
    enemy_dmg_reduction_add: float = 0.0
    mv_add: float = 0.0
    mv_scale: float = 1.0
    override_can_crit: bool | None = None
    override_crit_rate: float | None = None
    override_crit_dmg: float | None = None

    def combine(self, other: HitModifier) -> HitModifier:
        if other is EMPTY_HIT_MODIFIER:
            return self
        if self is EMPTY_HIT_MODIFIER:
            return other
        return HitModifier(
            stat_delta=self.stat_delta.combine(other.stat_delta),
            dmg_bonus_add=self.dmg_bonus_add + other.dmg_bonus_add,
            flat_dmg_add=self.flat_dmg_add + other.flat_dmg_add,
            reaction_dmg_bonus_add=self.reaction_dmg_bonus_add + other.reaction_dmg_bonus_add,
            base_reaction_dmg_bonus_add=(
                self.base_reaction_dmg_bonus_add + other.base_reaction_dmg_bonus_add
            ),
            polestar_mult=max(self.polestar_mult, other.polestar_mult),
            elevation_mult=self.elevation_mult * other.elevation_mult,
            stellar_crit_dmg_add=self.stellar_crit_dmg_add + other.stellar_crit_dmg_add,
            def_shred_add=self.def_shred_add + other.def_shred_add,
            def_ignore_add=self.def_ignore_add + other.def_ignore_add,
            res_shred_add=self.res_shred_add + other.res_shred_add,
            enemy_dmg_reduction_add=self.enemy_dmg_reduction_add + other.enemy_dmg_reduction_add,
            mv_add=self.mv_add + other.mv_add,
            mv_scale=self.mv_scale * other.mv_scale,
            override_can_crit=(
                other.override_can_crit
                if other.override_can_crit is not None
                else self.override_can_crit
            ),
            override_crit_rate=(
                other.override_crit_rate
                if other.override_crit_rate is not None
                else self.override_crit_rate
            ),
            override_crit_dmg=(
                other.override_crit_dmg
                if other.override_crit_dmg is not None
                else self.override_crit_dmg
            ),
        )


EMPTY_STAT_DELTA = StatDelta()
EMPTY_HIT_MODIFIER = HitModifier()


@dataclass(frozen=True, slots=True)
class DamageInstanceSpec:
    """Extra hit emitted by EXTRA_HITS hooks (e.g., weapon procs or constellation bonus hits)."""

    actor: str
    action_id: str
    damage_element: DamageElement
    damage_categories: tuple[DamageCategory, ...]
    scaling_stat: ScalingStat
    multiplier: float
    hit_count: int = 1
    can_crit: bool = True
    reaction: ReactionType | None = None
    reaction_hit_count: int = 0
    flat_dmg_bonus: float = 0.0
    dmg_bonus_add: float = 0.0
    def_ignore_add: float = 0.0


@dataclass(frozen=True, slots=True)
class StaticHookContext:
    owner_id: str
    constellation: int
    refinement: int


@dataclass(frozen=True, slots=True)
class BuffEventContext:
    owner_id: str
    constellation: int
    refinement: int
    event: RotationEvent
    buff_event: BuffEvent
    team_stats: Mapping[str, StatSheet]
    team_elements: Mapping[str, Element] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PreHitContext:
    owner_id: str
    owner_constellation: int
    owner_refinement: int
    actor_id: str
    actor_stats: StatSheet
    team_stats: Mapping[str, StatSheet]
    event: RotationEvent
    damage_element: DamageElement
    damage_categories: tuple[DamageCategory, ...]
    active_buffs: tuple[ActiveBuffState, ...]
    enemy: EnemyConfig
    team_elements: Mapping[str, Element] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ExtraHitContext:
    owner_id: str
    owner_constellation: int
    owner_refinement: int
    actor_id: str
    team_stats: Mapping[str, StatSheet]
    event: RotationEvent
    active_buffs: tuple[ActiveBuffState, ...]
    enemy: EnemyConfig


class StaticStatHook(Protocol):
    def __call__(
        self, ctx: StaticHookContext, params: Mapping[str, HookParamValue]
    ) -> StatDelta: ...


class BuffStateHook(Protocol):
    def __call__(
        self, ctx: BuffEventContext, params: Mapping[str, HookParamValue]
    ) -> list[ActiveBuffState]: ...


class PreHitHook(Protocol):
    def __call__(
        self, ctx: PreHitContext, params: Mapping[str, HookParamValue]
    ) -> HitModifier: ...


class ExtraHitHook(Protocol):
    def __call__(
        self, ctx: ExtraHitContext, params: Mapping[str, HookParamValue]
    ) -> list[DamageInstanceSpec]: ...


@dataclass(frozen=True, slots=True)
class RegisteredStaticHook:
    hook_id: str
    priority: int
    fn: StaticStatHook


@dataclass(frozen=True, slots=True)
class RegisteredBuffHook:
    hook_id: str
    priority: int
    fn: BuffStateHook


@dataclass(frozen=True, slots=True)
class RegisteredPreHitHook:
    hook_id: str
    priority: int
    fn: PreHitHook


@dataclass(frozen=True, slots=True)
class RegisteredExtraHitHook:
    hook_id: str
    priority: int
    fn: ExtraHitHook


class HookRegistry:
    """Explicit registry mapping declarative hook_ids to typed mechanic callbacks."""

    def __init__(self) -> None:
        self._stages: dict[str, HookStage] = {}
        self._static: dict[str, RegisteredStaticHook] = {}
        self._buff_state: dict[str, RegisteredBuffHook] = {}
        self._pre_hit: dict[str, RegisteredPreHitHook] = {}
        self._extra_hits: dict[str, RegisteredExtraHitHook] = {}

    def _guard_unique(self, hook_id: str, stage: HookStage) -> None:
        if hook_id in self._stages:
            raise DuplicateHookError(f"Hook {hook_id!r} is already registered")
        self._stages[hook_id] = stage

    def register_static(
        self, hook_id: str, fn: StaticStatHook, *, priority: int = 100
    ) -> None:
        self._guard_unique(hook_id, HookStage.STATIC_STAT)
        self._static[hook_id] = RegisteredStaticHook(hook_id=hook_id, priority=priority, fn=fn)

    def register_buff_state(
        self, hook_id: str, fn: BuffStateHook, *, priority: int = 100
    ) -> None:
        self._guard_unique(hook_id, HookStage.BUFF_STATE)
        self._buff_state[hook_id] = RegisteredBuffHook(hook_id=hook_id, priority=priority, fn=fn)

    def register_pre_hit(
        self, hook_id: str, fn: PreHitHook, *, priority: int = 100
    ) -> None:
        self._guard_unique(hook_id, HookStage.PRE_HIT)
        self._pre_hit[hook_id] = RegisteredPreHitHook(hook_id=hook_id, priority=priority, fn=fn)

    def register_extra_hits(
        self, hook_id: str, fn: ExtraHitHook, *, priority: int = 100
    ) -> None:
        self._guard_unique(hook_id, HookStage.EXTRA_HITS)
        self._extra_hits[hook_id] = RegisteredExtraHitHook(
            hook_id=hook_id, priority=priority, fn=fn
        )

    def has_hook(self, hook_id: str) -> bool:
        return hook_id in self._stages

    def get_stage(self, hook_id: str) -> HookStage:
        try:
            return self._stages[hook_id]
        except KeyError as exc:
            raise UnknownHookError(f"Hook {hook_id!r} is not registered") from exc

    def get_static(self, hook_id: str) -> RegisteredStaticHook | None:
        stage = self.get_stage(hook_id)
        return self._static[hook_id] if stage == HookStage.STATIC_STAT else None

    def get_buff_state(self, hook_id: str) -> RegisteredBuffHook | None:
        stage = self.get_stage(hook_id)
        return self._buff_state[hook_id] if stage == HookStage.BUFF_STATE else None

    def get_pre_hit(self, hook_id: str) -> RegisteredPreHitHook | None:
        stage = self.get_stage(hook_id)
        return self._pre_hit[hook_id] if stage == HookStage.PRE_HIT else None

    def get_extra_hits(self, hook_id: str) -> RegisteredExtraHitHook | None:
        stage = self.get_stage(hook_id)
        return self._extra_hits[hook_id] if stage == HookStage.EXTRA_HITS else None

    def registered_ids(self) -> frozenset[str]:
        return frozenset(self._stages.keys())


def create_default_registry() -> HookRegistry:
    """Create a HookRegistry pre-populated with all built-in character, weapon, and set hooks."""
    from genshin_sim.mechanics.hooks import register_all_builtin_hooks

    return register_all_builtin_hooks(HookRegistry())
