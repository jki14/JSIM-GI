"""Pydantic schema for data/constants.yaml."""

from __future__ import annotations

import math
from typing import Literal

from pydantic import Field, field_validator, model_validator

from genshin_sim.models.common import (
    MainStatKey,
    ReactionType,
    StrictBaseModel,
    SubstatKey,
    VariableSlot,
    validate_source_string,
)


class ArtifactBudgetConfig(StrictBaseModel):
    base_substat_rolls: int = Field(default=27, ge=1)
    max_rolls_per_piece: int = Field(default=6, ge=1)
    substat_roll_quality: float = Field(default=0.85, gt=0.0, le=1.0)
    enforce_main_stat_exclusion: bool = True


class FixedMainStatEntry(StrictBaseModel):
    stat: MainStatKey
    value: float = Field(gt=0.0)


class FixedMainStats(StrictBaseModel):
    flower: FixedMainStatEntry
    plume: FixedMainStatEntry


class ReactionConstants(StrictBaseModel):
    level_90_base_multiplier: float = Field(gt=0.0)
    amplifying_multipliers: dict[ReactionType, float]
    additive_multipliers: dict[ReactionType, float]
    transformative_multipliers: dict[ReactionType, float]
    custom_reaction_multipliers: dict[str, float] = Field(default_factory=dict)
    stellar_em_numerator: float = Field(default=6.0, ge=0.0)
    stellar_em_denominator: float = Field(default=2000.0, gt=0.0)


class ConstantsConfig(StrictBaseModel):
    schema_version: Literal["1.0"]
    source: str
    character_level: Literal[90] = 90
    weapon_level: Literal[90] = 90
    default_enemy_level: int = Field(default=110, ge=1)
    default_enemy_all_res: float = 0.10
    artifact_budget: ArtifactBudgetConfig
    fixed_main_stats: FixedMainStats
    variable_main_stats: dict[VariableSlot, dict[MainStatKey, float]]
    substat_max_rolls: dict[SubstatKey, float]
    substat_expected_rolls: dict[SubstatKey, float]
    reactions: ReactionConstants

    @field_validator("source")
    @classmethod
    def _validate_source(cls, value: str) -> str:
        return validate_source_string(value)

    @model_validator(mode="after")
    def _validate_substats_and_slots(self) -> ConstantsConfig:
        required_slots = {VariableSlot.SANDS, VariableSlot.GOBLET, VariableSlot.CIRCLET}
        if set(self.variable_main_stats.keys()) != required_slots:
            expected_names = sorted(s.value for s in required_slots)
            raise ValueError(f"variable_main_stats must declare exactly {expected_names}")
        all_substats = set(SubstatKey)
        if set(self.substat_max_rolls.keys()) != all_substats:
            raise ValueError("substat_max_rolls must contain every SubstatKey")
        if set(self.substat_expected_rolls.keys()) != all_substats:
            raise ValueError("substat_expected_rolls must contain every SubstatKey")
        quality = self.artifact_budget.substat_roll_quality
        for key in all_substats:
            expected = self.substat_max_rolls[key] * quality
            actual = self.substat_expected_rolls[key]
            if not math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-12):
                raise ValueError(
                    f"substat_expected_rolls[{key.value}]={actual} does not equal "
                    f"{quality} * {self.substat_max_rolls[key]} = {expected}"
                )
        return self
