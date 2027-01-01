"""YAML loader and cross-reference integrity validator for declarative game data."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from genshin_sim.mechanics.registry import HookRegistry
from genshin_sim.models.artifact import ArtifactSetData
from genshin_sim.models.character import CharacterData
from genshin_sim.models.common import StrictBaseModel
from genshin_sim.models.constants import ConstantsConfig
from genshin_sim.models.profile import ProfileFile, TeamProfile
from genshin_sim.models.rotation import RotationData
from genshin_sim.models.weapon import WeaponData


class DataIntegrityError(ValueError):
    """Raised when YAML cross-references, IDs, hooks, or talent MVs are inconsistent."""


def _load_yaml_model[ModelT: StrictBaseModel](path: Path, model_cls: type[ModelT]) -> ModelT:
    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    if not isinstance(raw, dict):
        raise DataIntegrityError(f"Expected YAML mapping in {path}")
    return model_cls.model_validate(raw)


def _load_directory[ModelT: StrictBaseModel](
    directory: Path, model_cls: type[ModelT], *, id_attr: str = "id"
) -> dict[str, ModelT]:
    items: dict[str, ModelT] = {}
    if not directory.exists():
        return items
    for path in sorted(directory.glob("*.yaml")):
        obj = _load_yaml_model(path, model_cls)
        obj_id: str = getattr(obj, id_attr)
        if obj_id != path.stem:
            raise DataIntegrityError(
                f"ID mismatch in {path}: declared id={obj_id!r} != filename stem={path.stem!r}"
            )
        items[obj_id] = obj
    return items


@dataclass(frozen=True)
class DataRepository:
    """Validated in-memory repository of all declarative YAML game data."""

    constants: ConstantsConfig
    characters: dict[str, CharacterData]
    weapons: dict[str, WeaponData]
    artifact_sets: dict[str, ArtifactSetData]
    rotations: dict[str, RotationData]
    profile_files: dict[str, ProfileFile]

    @classmethod
    def from_directory(
        cls, data_dir: Path, *, registry: HookRegistry | None = None
    ) -> DataRepository:
        constants_path = data_dir / "constants.yaml"
        if not constants_path.exists():
            raise DataIntegrityError(f"Missing required constants file: {constants_path}")

        constants = _load_yaml_model(constants_path, ConstantsConfig)
        characters = _load_directory(data_dir / "characters", CharacterData)
        weapons = _load_directory(data_dir / "weapons", WeaponData)
        artifact_sets = _load_directory(data_dir / "artifacts", ArtifactSetData)
        rotations = _load_directory(data_dir / "rotations", RotationData)

        profile_files: dict[str, ProfileFile] = {}
        profiles_dir = data_dir / "profiles"
        if profiles_dir.exists():
            for path in sorted(profiles_dir.glob("*.yaml")):
                profile_files[path.stem] = _load_yaml_model(path, ProfileFile)

        repo = cls(
            constants=constants,
            characters=characters,
            weapons=weapons,
            artifact_sets=artifact_sets,
            rotations=rotations,
            profile_files=profile_files,
        )
        if registry is not None:
            repo.validate_hooks(registry)
        return repo

    def get_profile(self, profile_id: str) -> tuple[ProfileFile, TeamProfile]:
        for pfile in self.profile_files.values():
            for profile in pfile.profiles:
                if profile.id == profile_id:
                    return pfile, profile
        raise DataIntegrityError(f"Team profile {profile_id!r} not found")

    def validate_hooks(self, registry: HookRegistry) -> None:
        """Verify every hook_id declared in loaded characters, weapons, and sets exists."""
        for char in self.characters.values():
            for binding in char.hooks:
                if not registry.has_hook(binding.hook_id):
                    raise DataIntegrityError(
                        f"Character {char.id!r} references unregistered hook {binding.hook_id!r}"
                    )
        for weapon in self.weapons.values():
            for binding in weapon.hooks:
                if not registry.has_hook(binding.hook_id):
                    raise DataIntegrityError(
                        f"Weapon {weapon.id!r} references unregistered hook {binding.hook_id!r}"
                    )
        for art_set in self.artifact_sets.values():
            for binding in art_set.four_piece_hooks:
                if not registry.has_hook(binding.hook_id):
                    raise DataIntegrityError(
                        f"Artifact set {art_set.id!r} references unregistered hook "
                        f"{binding.hook_id!r}"
                    )

    def validate_profile(
        self, profile: TeamProfile, *, registry: HookRegistry | None = None
    ) -> None:
        """Validate full cross-reference integrity for a TeamProfile before simulation."""
        if profile.rotation_id not in self.rotations:
            raise DataIntegrityError(
                f"Profile {profile.id!r} references missing rotation {profile.rotation_id!r}"
            )
        rotation = self.rotations[profile.rotation_id]
        member_ids = [m.character_id for m in profile.members]
        if set(member_ids) != set(rotation.team_characters):
            raise DataIntegrityError(
                f"Profile {profile.id!r} members {sorted(member_ids)} do not match "
                f"rotation {rotation.id!r} team_characters {sorted(rotation.team_characters)}"
            )

        constellation_by_char: dict[str, int] = {}
        for member in profile.members:
            if member.character_id not in self.characters:
                raise DataIntegrityError(
                    f"Profile {profile.id!r} references missing character {member.character_id!r}"
                )
            if member.weapon.weapon_id not in self.weapons:
                raise DataIntegrityError(
                    f"Profile {profile.id!r} references missing weapon {member.weapon.weapon_id!r}"
                )
            if member.artifact_set_4pc not in self.artifact_sets:
                raise DataIntegrityError(
                    f"Profile {profile.id!r} references missing artifact set "
                    f"{member.artifact_set_4pc!r}"
                )
            char = self.characters[member.character_id]
            weapon = self.weapons[member.weapon.weapon_id]
            if char.weapon_type != weapon.weapon_type:
                raise DataIntegrityError(
                    f"Weapon type mismatch for {char.id!r} ({char.weapon_type.value}) "
                    f"and {weapon.id!r} ({weapon.weapon_type.value})"
                )
            constellation_by_char[char.id] = member.constellation

        # Verify weapon benchmark candidates exist and match character weapon_type.
        for bench in profile.weapon_benchmarks:
            char = self.characters[bench.target_character_id]
            for cand in bench.candidates:
                if cand.weapon_id not in self.weapons:
                    raise DataIntegrityError(
                        f"Benchmark candidate weapon {cand.weapon_id!r} not found"
                    )
                cand_weapon = self.weapons[cand.weapon_id]
                if cand_weapon.weapon_type != char.weapon_type:
                    raise DataIntegrityError(
                        f"Benchmark weapon {cand_weapon.id!r} ({cand_weapon.weapon_type.value}) "
                        f"incompatible with {char.id!r} ({char.weapon_type.value})"
                    )

        # Verify rotation actions exist and have defined MVs for each character's constellation.
        for idx, event in enumerate(rotation.sequence):
            if event.action_id in ("buff_only", "transformative"):
                continue
            char = self.characters[event.actor]
            if event.action_id not in char.talents:
                raise DataIntegrityError(
                    f"Rotation {rotation.id!r} event[{idx}] references unknown action "
                    f"{event.action_id!r} on character {char.id!r}"
                )
            talent = char.talents[event.action_id]
            lvl = char.effective_talent_level(talent.talent_type, constellation_by_char[char.id])
            for term in talent.scaling:
                try:
                    term.multiplier_for_level(lvl)
                except ValueError as exc:
                    raise DataIntegrityError(
                        f"Character {char.id!r} action {event.action_id!r} missing multiplier "
                        f"for Lv.{lvl} (constellation C{constellation_by_char[char.id]})"
                    ) from exc

        if registry is not None:
            self.validate_hooks(registry)
