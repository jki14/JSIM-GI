"""Pure stat-sheet aggregation for Lv.90 characters, weapons, artifacts, and combat buffs."""

from __future__ import annotations

from collections.abc import Sequence

from genshin_sim.mechanics.registry import (
    HookRegistry,
    StatDelta,
    StaticHookContext,
    StaticStatHook,
)
from genshin_sim.models.artifact import ArtifactSetData
from genshin_sim.models.character import CharacterData
from genshin_sim.models.common import (
    CATEGORY_TO_DMG_STAT,
    DAMAGE_ELEMENT_TO_DMG_STAT,
    ELEMENT_TO_DMG_STAT,
    DamageCategory,
    DamageElement,
    MainStatKey,
    ScalingStat,
    StatBonus,
    StatKey,
    SubstatKey,
    VariableSlot,
)
from genshin_sim.models.constants import ConstantsConfig
from genshin_sim.models.results import ArtifactMainStats, StatSheet, SubstatRolls
from genshin_sim.models.weapon import WeaponData


def _apply_stat_bonus(
    stat: StatKey,
    value: float,
    scalars: dict[str, float],
    dmg_bonuses: dict[str, float],
) -> None:
    val = float(value)
    match stat:
        case StatKey.HP_PCT:
            scalars["hp_pct"] += val
        case StatKey.ATK_PCT:
            scalars["atk_pct"] += val
        case StatKey.DEF_PCT:
            scalars["def_pct"] += val
        case StatKey.FLAT_HP:
            scalars["flat_hp"] += val
        case StatKey.FLAT_ATK:
            scalars["flat_atk"] += val
        case StatKey.FLAT_DEF:
            scalars["flat_def"] += val
        case StatKey.EM:
            scalars["em"] += val
        case StatKey.ER_PCT:
            scalars["er"] += val
        case StatKey.CRIT_RATE:
            scalars["crit_rate"] += val
        case StatKey.CRIT_DMG:
            scalars["crit_dmg"] += val
        case StatKey.HEALING_BONUS:
            scalars["healing_bonus"] += val
        case _:
            dmg_bonuses[stat.value] = dmg_bonuses.get(stat.value, 0.0) + val


def _main_stat_to_stat_key(main_stat: MainStatKey, character: CharacterData) -> StatKey:
    if main_stat == MainStatKey.ELEMENTAL_DMG_PCT:
        return ELEMENT_TO_DMG_STAT[character.element]
    return StatKey(main_stat.value)


def _apply_delta_inplace(
    delta: StatDelta,
    scalars: dict[str, float],
    dmg_bonuses: dict[str, float],
) -> None:
    scalars["hp_pct"] += float(delta.hp_pct)
    scalars["atk_pct"] += float(delta.atk_pct)
    scalars["def_pct"] += float(delta.def_pct)
    scalars["flat_hp"] += float(delta.flat_hp)
    scalars["flat_atk"] += float(delta.flat_atk)
    scalars["flat_def"] += float(delta.flat_def)
    scalars["em"] += float(delta.em)
    scalars["er"] += float(delta.er)
    scalars["crit_rate"] += float(delta.crit_rate)
    scalars["crit_dmg"] += float(delta.crit_dmg)
    scalars["healing_bonus"] += float(delta.healing_bonus)
    for key, val in delta.dmg_bonuses.items():
        dmg_bonuses[key] = dmg_bonuses.get(key, 0.0) + float(val)


def collect_static_hook_delta(
    *,
    character: CharacterData,
    constellation: int,
    weapon: WeaponData,
    refinement: int,
    artifact_set: ArtifactSetData,
    registry: HookRegistry,
) -> StatDelta:
    """Evaluate all registered STATIC_STAT hooks for a character build."""
    ctx = StaticHookContext(
        owner_id=character.id,
        constellation=constellation,
        refinement=refinement,
    )
    entries: list[tuple[int, StaticStatHook, dict[str, float | int | bool | str]]] = []
    for binding in character.hooks:
        if constellation < binding.min_constellation:
            continue
        reg = registry.get_static(binding.hook_id)
        if reg is not None:
            entries.append((reg.priority, reg.fn, dict(binding.params)))
    weapon_ref_params = weapon.params_for_refinement(refinement)
    for binding in weapon.hooks:
        reg = registry.get_static(binding.hook_id)
        if reg is not None:
            merged = {**weapon_ref_params, **binding.params}
            entries.append((reg.priority, reg.fn, merged))
    for binding in artifact_set.four_piece_hooks:
        reg = registry.get_static(binding.hook_id)
        if reg is not None:
            merged = {**artifact_set.four_piece_params, **binding.params}
            entries.append((reg.priority, reg.fn, merged))

    entries.sort(key=lambda item: item[0])
    total = StatDelta()
    for _, fn, params in entries:
        total = total.combine(fn(ctx, params))
    return total


def build_base_stat_sheet_without_substats(
    *,
    constants: ConstantsConfig,
    character: CharacterData,
    constellation: int,
    weapon: WeaponData,
    refinement: int,
    artifact_set: ArtifactSetData,
    main_stats: ArtifactMainStats,
    registry: HookRegistry,
) -> StatSheet:
    """Build deterministic float64 stat sheet for all non-substat sources."""
    base = character.base_stats_lv90
    scalars: dict[str, float] = {
        "hp_pct": 0.0,
        "atk_pct": 0.0,
        "def_pct": 0.0,
        "flat_hp": 0.0,
        "flat_atk": 0.0,
        "flat_def": 0.0,
        "em": float(base.em),
        "er": float(base.er),
        "crit_rate": float(base.crit_rate),
        "crit_dmg": float(base.crit_dmg),
        "healing_bonus": 0.0,
    }
    dmg_bonuses: dict[str, float] = {}

    static_bonuses: list[StatBonus] = [
        character.ascension_stat,
        *character.permanent_self_bonuses,
        *weapon.bonuses_for_refinement(refinement),
        *artifact_set.two_piece_bonuses,
        *artifact_set.four_piece_static_bonuses,
    ]
    if weapon.secondary_stat is not None:
        static_bonuses.append(weapon.secondary_stat)

    for bonus in static_bonuses:
        _apply_stat_bonus(bonus.stat, bonus.value, scalars, dmg_bonuses)

    # Fixed artifact main stats (Flower, Plume).
    _apply_stat_bonus(
        _main_stat_to_stat_key(constants.fixed_main_stats.flower.stat, character),
        constants.fixed_main_stats.flower.value,
        scalars,
        dmg_bonuses,
    )
    _apply_stat_bonus(
        _main_stat_to_stat_key(constants.fixed_main_stats.plume.stat, character),
        constants.fixed_main_stats.plume.value,
        scalars,
        dmg_bonuses,
    )

    # Variable artifact main stats (Sands, Goblet, Circlet).
    slot_choices = (
        (VariableSlot.SANDS, main_stats.sands),
        (VariableSlot.GOBLET, main_stats.goblet),
        (VariableSlot.CIRCLET, main_stats.circlet),
    )
    for slot, chosen in slot_choices:
        slot_table = constants.variable_main_stats[slot]
        if chosen not in slot_table:
            raise ValueError(f"Main stat {chosen.value} is invalid for slot {slot.value}")
        _apply_stat_bonus(
            _main_stat_to_stat_key(chosen, character),
            slot_table[chosen],
            scalars,
            dmg_bonuses,
        )

    # Registered STATIC_STAT hooks.
    hook_delta = collect_static_hook_delta(
        character=character,
        constellation=constellation,
        weapon=weapon,
        refinement=refinement,
        artifact_set=artifact_set,
        registry=registry,
    )
    _apply_delta_inplace(hook_delta, scalars, dmg_bonuses)

    return StatSheet.model_construct(
        base_hp=float(base.hp),
        base_atk=float(base.atk) + float(weapon.base_atk_lv90),
        base_def=float(base.def_),
        hp_pct=scalars["hp_pct"],
        atk_pct=scalars["atk_pct"],
        def_pct=scalars["def_pct"],
        flat_hp=scalars["flat_hp"],
        flat_atk=scalars["flat_atk"],
        flat_def=scalars["flat_def"],
        em=scalars["em"],
        er=scalars["er"],
        crit_rate=scalars["crit_rate"],
        crit_dmg=scalars["crit_dmg"],
        healing_bonus=scalars["healing_bonus"],
        dmg_bonuses=dmg_bonuses,
    )


def apply_substat_rolls(
    base_sheet: StatSheet,
    substat_rolls: SubstatRolls,
    constants: ConstantsConfig,
) -> StatSheet:
    """Fast pure addition of expected 85% substat rolls onto a precomputed base StatSheet."""
    rolls = substat_rolls.rolls
    if not rolls:
        return base_sheet
    expected = constants.substat_expected_rolls
    return StatSheet.model_construct(
        base_hp=base_sheet.base_hp,
        base_atk=base_sheet.base_atk,
        base_def=base_sheet.base_def,
        hp_pct=base_sheet.hp_pct
        + float(rolls.get(SubstatKey.HP_PCT, 0)) * expected[SubstatKey.HP_PCT],
        atk_pct=base_sheet.atk_pct
        + float(rolls.get(SubstatKey.ATK_PCT, 0)) * expected[SubstatKey.ATK_PCT],
        def_pct=base_sheet.def_pct
        + float(rolls.get(SubstatKey.DEF_PCT, 0)) * expected[SubstatKey.DEF_PCT],
        flat_hp=base_sheet.flat_hp
        + float(rolls.get(SubstatKey.FLAT_HP, 0)) * expected[SubstatKey.FLAT_HP],
        flat_atk=base_sheet.flat_atk
        + float(rolls.get(SubstatKey.FLAT_ATK, 0)) * expected[SubstatKey.FLAT_ATK],
        flat_def=base_sheet.flat_def
        + float(rolls.get(SubstatKey.FLAT_DEF, 0)) * expected[SubstatKey.FLAT_DEF],
        em=base_sheet.em + float(rolls.get(SubstatKey.EM, 0)) * expected[SubstatKey.EM],
        er=base_sheet.er + float(rolls.get(SubstatKey.ER_PCT, 0)) * expected[SubstatKey.ER_PCT],
        crit_rate=base_sheet.crit_rate
        + float(rolls.get(SubstatKey.CRIT_RATE, 0)) * expected[SubstatKey.CRIT_RATE],
        crit_dmg=base_sheet.crit_dmg
        + float(rolls.get(SubstatKey.CRIT_DMG, 0)) * expected[SubstatKey.CRIT_DMG],
        healing_bonus=base_sheet.healing_bonus,
        dmg_bonuses=base_sheet.dmg_bonuses,
    )


def build_stat_sheet(
    *,
    constants: ConstantsConfig,
    character: CharacterData,
    constellation: int,
    weapon: WeaponData,
    refinement: int,
    artifact_set: ArtifactSetData,
    main_stats: ArtifactMainStats,
    substat_rolls: SubstatRolls,
    registry: HookRegistry,
) -> StatSheet:
    """Build deterministic float64 stat sheet before dynamic combat buffs."""
    base_sheet = build_base_stat_sheet_without_substats(
        constants=constants,
        character=character,
        constellation=constellation,
        weapon=weapon,
        refinement=refinement,
        artifact_set=artifact_set,
        main_stats=main_stats,
        registry=registry,
    )
    return apply_substat_rolls(base_sheet, substat_rolls, constants)


def apply_stat_delta(sheet: StatSheet, delta: StatDelta) -> StatSheet:
    """Return a new StatSheet with a dynamic combat StatDelta applied."""
    if delta.dmg_bonuses:
        merged_dmg = dict(sheet.dmg_bonuses)
        for key, val in delta.dmg_bonuses.items():
            merged_dmg[key] = merged_dmg.get(key, 0.0) + float(val)
    else:
        merged_dmg = sheet.dmg_bonuses
    return StatSheet.model_construct(
        base_hp=sheet.base_hp,
        base_atk=sheet.base_atk,
        base_def=sheet.base_def,
        hp_pct=sheet.hp_pct + float(delta.hp_pct),
        atk_pct=sheet.atk_pct + float(delta.atk_pct),
        def_pct=sheet.def_pct + float(delta.def_pct),
        flat_hp=sheet.flat_hp + float(delta.flat_hp),
        flat_atk=sheet.flat_atk + float(delta.flat_atk),
        flat_def=sheet.flat_def + float(delta.flat_def),
        em=sheet.em + float(delta.em),
        er=sheet.er + float(delta.er),
        crit_rate=sheet.crit_rate + float(delta.crit_rate),
        crit_dmg=sheet.crit_dmg + float(delta.crit_dmg),
        healing_bonus=sheet.healing_bonus + float(delta.healing_bonus),
        dmg_bonuses=merged_dmg,
    )


def scaling_stat_value(sheet: StatSheet, stat: ScalingStat) -> float:
    match stat:
        case ScalingStat.ATK:
            return sheet.total_atk
        case ScalingStat.HP:
            return sheet.total_hp
        case ScalingStat.DEF:
            return sheet.total_def
        case ScalingStat.EM:
            return float(sheet.em)


def applicable_dmg_bonus(
    sheet: StatSheet,
    damage_element: DamageElement,
    categories: Sequence[DamageCategory],
) -> float:
    """Sum ALL_DMG_PCT + matching elemental/physical DMG% + matching category DMG%."""
    total = float(sheet.dmg_bonuses.get(StatKey.ALL_DMG_PCT.value, 0.0))
    elem_key = DAMAGE_ELEMENT_TO_DMG_STAT[damage_element]
    total += float(sheet.dmg_bonuses.get(elem_key.value, 0.0))
    for cat in categories:
        cat_key = CATEGORY_TO_DMG_STAT.get(cat)
        if cat_key is not None:
            total += float(sheet.dmg_bonuses.get(cat_key.value, 0.0))
    return total


def extract_substat_er_sources_pct(
    *,
    character: CharacterData,
    constellation: int,
    weapon: WeaponData,
    refinement: int,
    artifact_set: ArtifactSetData,
    registry: HookRegistry,
) -> tuple[float, float, float]:
    """Return (char_self_er_pct, weapon_er_pct, artifact_set_er_pct) in percentage points."""
    char_er = float(character.base_stats_lv90.er)
    if character.ascension_stat.stat == StatKey.ER_PCT:
        char_er += float(character.ascension_stat.value)
    for bonus in character.permanent_self_bonuses:
        if bonus.stat == StatKey.ER_PCT:
            char_er += float(bonus.value)

    weapon_er = 0.0
    if weapon.secondary_stat is not None and weapon.secondary_stat.stat == StatKey.ER_PCT:
        weapon_er += float(weapon.secondary_stat.value)
    for bonus in weapon.bonuses_for_refinement(refinement):
        if bonus.stat == StatKey.ER_PCT:
            weapon_er += float(bonus.value)

    set_er = 0.0
    for bonus in artifact_set.two_piece_bonuses:
        if bonus.stat == StatKey.ER_PCT:
            set_er += float(bonus.value)
    for bonus in artifact_set.four_piece_static_bonuses:
        if bonus.stat == StatKey.ER_PCT:
            set_er += float(bonus.value)

    # Credit any STATIC_STAT hooks that grant ER% to the corresponding source.
    ctx = StaticHookContext(
        owner_id=character.id,
        constellation=constellation,
        refinement=refinement,
    )
    for binding in character.hooks:
        if constellation >= binding.min_constellation:
            reg = registry.get_static(binding.hook_id)
            if reg is not None:
                char_er += float(reg.fn(ctx, binding.params).er)
    weapon_ref_params = weapon.params_for_refinement(refinement)
    for binding in weapon.hooks:
        reg = registry.get_static(binding.hook_id)
        if reg is not None:
            merged = {**weapon_ref_params, **binding.params}
            weapon_er += float(reg.fn(ctx, merged).er)
    for binding in artifact_set.four_piece_hooks:
        reg = registry.get_static(binding.hook_id)
        if reg is not None:
            merged = {**artifact_set.four_piece_params, **binding.params}
            set_er += float(reg.fn(ctx, merged).er)

    return (char_er * 100.0, weapon_er * 100.0, set_er * 100.0)


def expected_substat_value(constants: ConstantsConfig, key: SubstatKey) -> float:
    return float(constants.substat_expected_rolls[key])
