"""Pydantic schema for data/artifacts/<set_id>.yaml."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator

from genshin_sim.models.common import (
    HookBinding,
    HookParamValue,
    StatBonus,
    StrictBaseModel,
    validate_source_string,
)


class ArtifactSetData(StrictBaseModel):
    schema_version: Literal["1.0"]
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    source: str
    two_piece_bonuses: list[StatBonus] = Field(default_factory=list)
    four_piece_static_bonuses: list[StatBonus] = Field(default_factory=list)
    four_piece_params: dict[str, HookParamValue] = Field(default_factory=dict)
    four_piece_hooks: list[HookBinding] = Field(default_factory=list)

    @field_validator("source")
    @classmethod
    def _validate_source(cls, value: str) -> str:
        return validate_source_string(value)
