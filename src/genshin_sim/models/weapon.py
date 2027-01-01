"""Pydantic schema for data/weapons/<weapon_id>.yaml."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator

from genshin_sim.models.common import (
    HookBinding,
    HookParamValue,
    StatBonus,
    StrictBaseModel,
    WeaponType,
    validate_source_string,
)


class WeaponData(StrictBaseModel):
    schema_version: Literal["1.0"]
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    source: str
    weapon_type: WeaponType
    rarity: Literal[3, 4, 5]
    base_atk_lv90: float = Field(gt=0.0)
    secondary_stat: StatBonus | None = None
    static_passive_bonuses: dict[int, list[StatBonus]] = Field(default_factory=dict)
    passive_params: dict[int, dict[str, HookParamValue]] = Field(default_factory=dict)
    hooks: list[HookBinding] = Field(default_factory=list)
    recommended_min_crit_rate_pct: float = Field(default=0.0, ge=0.0, le=100.0)

    @field_validator("source")
    @classmethod
    def _validate_source(cls, value: str) -> str:
        return validate_source_string(value)

    @model_validator(mode="after")
    def _validate_refinement_keys(self) -> WeaponData:
        valid_refs = {1, 2, 3, 4, 5}
        for ref in self.static_passive_bonuses:
            if ref not in valid_refs:
                raise ValueError(f"Invalid refinement key {ref} in static_passive_bonuses")
        for ref in self.passive_params:
            if ref not in valid_refs:
                raise ValueError(f"Invalid refinement key {ref} in passive_params")
        return self

    def bonuses_for_refinement(self, refinement: int) -> list[StatBonus]:
        return list(self.static_passive_bonuses.get(refinement, []))

    def params_for_refinement(self, refinement: int) -> dict[str, HookParamValue]:
        return dict(self.passive_params.get(refinement, {}))
