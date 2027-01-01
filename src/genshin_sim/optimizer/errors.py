"""Custom exceptions for artifact feasibility and ER% budget violations."""

from __future__ import annotations


class InsufficientERRollBudgetError(ValueError):
    """Raised when no valid main-stat combination can meet er_requirement_pct within ER caps."""

    def __init__(
        self,
        *,
        character_id: str,
        weapon_id: str,
        er_requirement_pct: float,
        best_achievable_er_pct: float,
        min_er_deficit_pct: float,
        min_required_rolls: int,
        max_allowed_rolls: int,
    ) -> None:
        self.character_id = character_id
        self.weapon_id = weapon_id
        self.er_requirement_pct = float(er_requirement_pct)
        self.best_achievable_er_pct = float(best_achievable_er_pct)
        self.min_er_deficit_pct = float(min_er_deficit_pct)
        self.min_required_rolls = int(min_required_rolls)
        self.max_allowed_rolls = int(max_allowed_rolls)
        message = (
            f"Character {character_id!r} (weapon={weapon_id!r}) cannot meet "
            f"er_requirement_pct={er_requirement_pct:.2f}% across any valid main-stat "
            f"combination: best achievable ER={best_achievable_er_pct:.2f}%, "
            f"remaining deficit={min_er_deficit_pct:.2f}%, "
            f"min required ER rolls={min_required_rolls} > max allowed={max_allowed_rolls}."
        )
        super().__init__(message)
