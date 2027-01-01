"""Mechanic hook subpackage registering verified character, weapon, and artifact hooks."""

from genshin_sim.mechanics.hooks.artifacts import register_artifact_hooks
from genshin_sim.mechanics.hooks.characters import register_character_hooks
from genshin_sim.mechanics.hooks.weapons import register_weapon_hooks
from genshin_sim.mechanics.registry import HookRegistry


def register_all_builtin_hooks(registry: HookRegistry) -> HookRegistry:
    """Register all declarative artifact, weapon, and character hooks."""
    register_artifact_hooks(registry)
    register_weapon_hooks(registry)
    register_character_hooks(registry)
    return registry


__all__ = [
    "register_all_builtin_hooks",
    "register_artifact_hooks",
    "register_character_hooks",
    "register_weapon_hooks",
]
