"""Pydantic schema for data/profiles/<profile_file>.yaml."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from genshin_sim.models.common import (
    DamageElement,
    StrictBaseModel,
    SubstatKey,
    SubstatMode,
)


class EnemyConfig(StrictBaseModel):
    level: int = Field(default=110, ge=1)
    all_res_pct: float = Field(default=10.0)
    res_overrides_pct: dict[DamageElement, float] = Field(default_factory=dict)

    def base_res_for(self, element: DamageElement) -> float:
        """Return base enemy RES as a decimal fraction (e.g. 0.10 for 10%)."""
        pct = self.res_overrides_pct.get(element, self.all_res_pct)
        return float(pct) / 100.0


class WeaponRef(StrictBaseModel):
    weapon_id: str = Field(min_length=1)
    refinement: int = Field(ge=1, le=5)


class TeamMemberConfig(StrictBaseModel):
    character_id: str = Field(min_length=1)
    constellation: int = Field(ge=0, le=6)
    weapon: WeaponRef
    artifact_set_4pc: str = Field(min_length=1)
    er_requirement_pct: float = Field(ge=0.0)
    substat_mode: SubstatMode
    min_crit_rate_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    exhaustive_main_stats: bool = False
    candidate_weight_stats: list[SubstatKey] | None = None


class WeaponBenchmarkSpec(StrictBaseModel):
    target_character_id: str = Field(min_length=1)
    reoptimize_teammates: bool = False
    candidates: list[WeaponRef] = Field(min_length=1)


class TeamProfile(StrictBaseModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    rotation_id: str = Field(min_length=1)
    members: list[TeamMemberConfig] = Field(min_length=4, max_length=4)
    weapon_benchmarks: list[WeaponBenchmarkSpec] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_members(self) -> TeamProfile:
        char_ids = [member.character_id for member in self.members]
        if len(set(char_ids)) != 4:
            raise ValueError(f"Profile {self.id!r} must have 4 unique character_ids")
        member_set = set(char_ids)
        for bench in self.weapon_benchmarks:
            if bench.target_character_id not in member_set:
                raise ValueError(
                    f"Weapon benchmark target {bench.target_character_id!r} "
                    f"not in profile {self.id!r}"
                )
        return self


class ProfileFile(StrictBaseModel):
    schema_version: Literal["1.0"]
    enemy: EnemyConfig = Field(default_factory=EnemyConfig)
    profiles: list[TeamProfile] = Field(min_length=1)
    source: str | None = None

    @model_validator(mode="after")
    def _validate_unique_profile_ids(self) -> ProfileFile:
        ids = [profile.id for profile in self.profiles]
        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate profile IDs found in profile file")
        return self
