"""Structured runtime and result models for builds, stat sheets, simulations, and reports."""

from __future__ import annotations

from pydantic import Field

from genshin_sim.models.common import (
    DamageCategory,
    DamageElement,
    MainStatKey,
    ReactionType,
    StrictBaseModel,
    SubstatKey,
    SubstatMode,
)


class ArtifactMainStats(StrictBaseModel):
    sands: MainStatKey
    goblet: MainStatKey
    circlet: MainStatKey

    def short_label(self) -> str:
        return f"{self.sands.value} / {self.goblet.value} / {self.circlet.value}"


class SubstatRolls(StrictBaseModel):
    """Integer roll counts per substat across all 5 artifacts."""

    rolls: dict[SubstatKey, int] = Field(default_factory=dict)

    def get(self, key: SubstatKey) -> int:
        return self.rolls.get(key, 0)

    def total_rolls(self) -> int:
        return sum(self.rolls.values())

    def with_added_roll(self, key: SubstatKey, delta: int = 1) -> SubstatRolls:
        updated = dict(self.rolls)
        new_val = updated.get(key, 0) + delta
        if new_val < 0:
            raise ValueError(f"Roll count for {key.value} cannot become negative ({new_val})")
        if new_val == 0:
            updated.pop(key, None)
        else:
            updated[key] = new_val
        return SubstatRolls(rolls=updated)


class StatSheet(StrictBaseModel):
    """Computed float64 character stat sheet (percentage stats as decimal fractions)."""

    base_hp: float
    base_atk: float
    base_def: float
    hp_pct: float = 0.0
    atk_pct: float = 0.0
    def_pct: float = 0.0
    flat_hp: float = 0.0
    flat_atk: float = 0.0
    flat_def: float = 0.0
    em: float = 0.0
    er: float = 1.0
    crit_rate: float = 0.05
    crit_dmg: float = 0.50
    healing_bonus: float = 0.0
    dmg_bonuses: dict[str, float] = Field(default_factory=dict)

    @property
    def total_hp(self) -> float:
        return float(self.base_hp * (1.0 + self.hp_pct) + self.flat_hp)

    @property
    def total_atk(self) -> float:
        return float(self.base_atk * (1.0 + self.atk_pct) + self.flat_atk)

    @property
    def total_def(self) -> float:
        return float(self.base_def * (1.0 + self.def_pct) + self.flat_def)


class CharacterBuild(StrictBaseModel):
    character_id: str
    constellation: int
    weapon_id: str
    refinement: int
    artifact_set_4pc: str
    er_requirement_pct: float
    substat_mode: SubstatMode
    main_stats: ArtifactMainStats
    substat_rolls: SubstatRolls
    er_rolls_used: int
    total_er_pct: float
    stat_sheet: StatSheet


class HitBreakdown(StrictBaseModel):
    time_s: float
    actor: str
    action_id: str
    damage_element: DamageElement
    damage_categories: list[DamageCategory]
    hit_count: int
    reaction: ReactionType | None
    reaction_hit_count: int
    total_damage: float


class SimulationResult(StrictBaseModel):
    rotation_id: str
    duration_s: float
    total_team_damage: float
    team_dps: float
    character_damage: dict[str, float]
    character_dps: dict[str, float]
    character_share_pct: dict[str, float]
    hit_breakdowns: list[HitBreakdown] = Field(default_factory=list)


class SubstatWeightEntry(StrictBaseModel):
    stat: SubstatKey
    normalized_weight: float
    raw_pct_team_dps_gain: float | None = None
    delta_dps_stat: float | None = None
    delta_dps_crit: float | None = None
    base_team_dps: float | None = None
    probe_total_rolls: int | None = None
    feasible: bool = True
    note: str | None = None


class CharacterWeightTable(StrictBaseModel):
    character_id: str
    substat_mode: SubstatMode
    main_stats: ArtifactMainStats
    er_rolls_used: int
    baseline_total_rolls: int
    entries: list[SubstatWeightEntry]


class TeamOptimizationResult(StrictBaseModel):
    profile_id: str
    profile_name: str
    passes_run: int
    converged: bool
    simulation: SimulationResult
    builds: dict[str, CharacterBuild]
    weight_tables: dict[str, CharacterWeightTable | None]


class WeaponBenchmarkRow(StrictBaseModel):
    weapon_id: str
    weapon_name: str
    refinement: int
    is_baseline: bool
    optimal_main_stats: ArtifactMainStats
    er_rolls_used: int
    substat_rolls: SubstatRolls
    team_dps: float
    personal_dps: float
    personal_dps_share_pct: float
    delta_team_dps: float
    improvement_pct: float


class WeaponBenchmarkResult(StrictBaseModel):
    profile_id: str
    target_character_id: str
    baseline_weapon_id: str
    baseline_refinement: int
    baseline_team_dps: float
    reoptimize_teammates: bool
    rows: list[WeaponBenchmarkRow]
