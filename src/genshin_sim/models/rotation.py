"""Pydantic schema for data/rotations/<rotation_id>.yaml."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator

from genshin_sim.models.common import (
    Element,
    ReactionType,
    StrictBaseModel,
    validate_source_string,
)


class BuffInstanceRef(StrictBaseModel):
    """Explicit active buff reference attached to a rotation event."""

    buff_id: str = Field(min_length=1)
    stacks: int = Field(default=1, ge=0)
    uptime_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    source_actor: str | None = None


class BuffEvent(StrictBaseModel):
    """State transition triggered during a rotation event (e.g., Noblesse 12s, Tenacity 3s)."""

    event_id: str = Field(min_length=1)
    source_actor: str | None = None
    duration_s: float = Field(default=0.0, ge=0.0)
    stacks: int = Field(default=1, ge=0)
    target_scope: Literal["self", "active", "team"] = "team"


class RotationEvent(StrictBaseModel):
    time_s: float = Field(ge=0.0)
    actor: str = Field(min_length=1)
    action_id: str = Field(min_length=1)
    hit_count: int = Field(default=1, ge=0)
    reaction: ReactionType | None = None
    reaction_hit_count: int | None = Field(default=None, ge=0)
    snapshot_id: str | None = None
    use_snapshot_id: str | None = None
    active_buffs: list[BuffInstanceRef] = Field(default_factory=list)
    buff_events: list[BuffEvent] = Field(default_factory=list)
    is_on_field: bool = True
    enemy_aura: Element | None = None
    extra_tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_reaction_hits(self) -> RotationEvent:
        if self.reaction is None and self.reaction_hit_count is not None:
            raise ValueError("reaction_hit_count cannot be set when reaction is None")
        if self.reaction_hit_count is not None and self.reaction_hit_count > self.hit_count:
            raise ValueError(
                f"reaction_hit_count ({self.reaction_hit_count}) cannot exceed "
                f"hit_count ({self.hit_count})"
            )
        return self


class RotationData(StrictBaseModel):
    schema_version: Literal["1.0"]
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    source: str
    duration_s: float = Field(gt=0.0)
    team_characters: list[str] = Field(min_length=4, max_length=4)
    resonance_enabled: bool = True
    sequence: list[RotationEvent] = Field(min_length=1)

    @field_validator("source")
    @classmethod
    def _validate_source(cls, value: str) -> str:
        return validate_source_string(value)

    @model_validator(mode="after")
    def _validate_sequence_and_team(self) -> RotationData:
        if len(set(self.team_characters)) != 4:
            raise ValueError("team_characters must contain 4 unique character IDs")
        team_set = set(self.team_characters)
        for idx, event in enumerate(self.sequence):
            if event.actor not in team_set:
                raise ValueError(
                    f"sequence[{idx}].actor {event.actor!r} is not in team_characters"
                )
            if event.time_s > self.duration_s:
                raise ValueError(
                    f"sequence[{idx}].time_s ({event.time_s}) exceeds "
                    f"duration_s ({self.duration_s})"
                )
        return self
