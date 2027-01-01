"""Substat roll allocators for CRIT_HIG, CRIT_LOW, and SUPRE modes."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

from genshin_sim.models.character import CharacterData
from genshin_sim.models.common import SubstatKey
from genshin_sim.models.constants import ConstantsConfig
from genshin_sim.models.results import ArtifactMainStats, SubstatRolls
from genshin_sim.optimizer.constraints import (
    ERBudgetPlan,
    crit_low_roll_split,
    max_rolls_for_substat,
)

TeamDpsEvaluator = Callable[[SubstatRolls], float]


@dataclass(frozen=True, slots=True)
class AllocationResult:
    substat_rolls: SubstatRolls
    team_dps: float
    er_plan: ERBudgetPlan
    fill_stat: SubstatKey | None = None


def _build_rolls_dict(base: dict[SubstatKey, int]) -> SubstatRolls:
    return SubstatRolls.model_construct(rolls={k: v for k, v in base.items() if v > 0})


def _enumerate_bounded_compositions(
    total: int,
    floors: Sequence[int],
    caps: Sequence[int],
) -> Iterator[tuple[int, ...]]:
    """Exact generator of all integer tuples x with sum(x)==total and floors[i]<=x[i]<=caps[i]."""
    k = len(caps)
    if k == 0:
        if total == 0:
            yield ()
        return

    suffix_min = [0] * (k + 1)
    suffix_max = [0] * (k + 1)
    for idx in range(k - 1, -1, -1):
        suffix_min[idx] = suffix_min[idx + 1] + floors[idx]
        suffix_max[idx] = suffix_max[idx + 1] + caps[idx]

    if total < suffix_min[0] or total > suffix_max[0]:
        return

    current = [0] * k

    def _recurse(pos: int, remaining: int) -> Iterator[tuple[int, ...]]:
        if pos == k - 1:
            if floors[pos] <= remaining <= caps[pos]:
                current[pos] = remaining
                yield tuple(current)
            return
        low = max(floors[pos], remaining - suffix_max[pos + 1])
        high = min(caps[pos], remaining - suffix_min[pos + 1])
        for val in range(low, high + 1):
            current[pos] = val
            yield from _recurse(pos + 1, remaining - val)

    yield from _recurse(0, total)


def allocate_crit_hig(
    *,
    constants: ConstantsConfig,
    main_stats: ArtifactMainStats,
    er_plan: ERBudgetPlan,
    min_cr_rolls: int,
    evaluate: TeamDpsEvaluator,
) -> AllocationResult | None:
    """Mode A (CRIT_HIG): r_er to ER%, remaining (27 - r_er) optimally split between CR and CD."""
    if not er_plan.feasible:
        return None
    r_er = er_plan.r_er
    r_crit = constants.artifact_budget.base_substat_rolls - r_er
    cap_cr = max_rolls_for_substat(SubstatKey.CRIT_RATE, main_stats, constants)
    cap_cd = max_rolls_for_substat(SubstatKey.CRIT_DMG, main_stats, constants)

    low_cr = max(min_cr_rolls, r_crit - cap_cd)
    high_cr = min(r_crit, cap_cr)
    if low_cr > high_cr:
        return None

    best_dps = -1.0
    best_rolls: SubstatRolls | None = None
    for r_cr in range(low_cr, high_cr + 1):
        r_cd = r_crit - r_cr
        rolls = _build_rolls_dict(
            {
                SubstatKey.ER_PCT: r_er,
                SubstatKey.CRIT_RATE: r_cr,
                SubstatKey.CRIT_DMG: r_cd,
            }
        )
        dps = evaluate(rolls)
        if dps > best_dps:
            best_dps = dps
            best_rolls = rolls

    if best_rolls is None:
        return None
    return AllocationResult(substat_rolls=best_rolls, team_dps=best_dps, er_plan=er_plan)


def allocate_crit_low_for_stat(
    *,
    constants: ConstantsConfig,
    main_stats: ArtifactMainStats,
    er_plan: ERBudgetPlan,
    fill_stat: SubstatKey,
    min_cr_rolls: int,
    evaluate: TeamDpsEvaluator,
) -> AllocationResult | None:
    """Mode B (CRIT_LOW) for a fixed non-CRIT fill stat with 1:2 non-CRIT:CRIT integer split."""
    if not er_plan.feasible:
        return None
    r_er = er_plan.r_er
    r_non_crit, r_crit, _ = crit_low_roll_split(r_er, constants.artifact_budget.base_substat_rolls)

    # Check fill_stat cap (accounting for r_er if fill_stat == ER_PCT).
    cap_fill = max_rolls_for_substat(fill_stat, main_stats, constants)
    existing_fill = r_er if fill_stat == SubstatKey.ER_PCT else 0
    if existing_fill + r_non_crit > cap_fill:
        return None

    cap_cr = max_rolls_for_substat(SubstatKey.CRIT_RATE, main_stats, constants)
    cap_cd = max_rolls_for_substat(SubstatKey.CRIT_DMG, main_stats, constants)
    low_cr = max(min_cr_rolls, r_crit - cap_cd)
    high_cr = min(r_crit, cap_cr)
    if low_cr > high_cr:
        return None

    best_dps = -1.0
    best_rolls: SubstatRolls | None = None
    for r_cr in range(low_cr, high_cr + 1):
        r_cd = r_crit - r_cr
        raw: dict[SubstatKey, int] = {
            SubstatKey.ER_PCT: r_er,
            SubstatKey.CRIT_RATE: r_cr,
            SubstatKey.CRIT_DMG: r_cd,
        }
        raw[fill_stat] = raw.get(fill_stat, 0) + r_non_crit
        rolls = _build_rolls_dict(raw)
        dps = evaluate(rolls)
        if dps > best_dps:
            best_dps = dps
            best_rolls = rolls

    if best_rolls is None:
        return None
    return AllocationResult(
        substat_rolls=best_rolls,
        team_dps=best_dps,
        er_plan=er_plan,
        fill_stat=fill_stat,
    )


def allocate_crit_low(
    *,
    constants: ConstantsConfig,
    character: CharacterData,
    main_stats: ArtifactMainStats,
    er_plan: ERBudgetPlan,
    candidate_stats: Sequence[SubstatKey],
    min_cr_rolls: int,
    evaluate: TeamDpsEvaluator,
) -> AllocationResult | None:
    """Mode B (CRIT_LOW) canonical baseline selecting optimal (s_fill*, r_cr*, r_cd*)."""
    if not er_plan.feasible:
        return None
    best: AllocationResult | None = None
    for stat in candidate_stats:
        if stat in (SubstatKey.CRIT_RATE, SubstatKey.CRIT_DMG):
            continue
        if stat == SubstatKey.ER_PCT and not character.has_er_damage_conversion:
            continue
        cand = allocate_crit_low_for_stat(
            constants=constants,
            main_stats=main_stats,
            er_plan=er_plan,
            fill_stat=stat,
            min_cr_rolls=min_cr_rolls,
            evaluate=evaluate,
        )
        if cand is not None and (best is None or cand.team_dps > best.team_dps):
            best = cand
    return best


def _vector_to_rolls(
    r_er: int,
    active_stats: Sequence[SubstatKey],
    counts: Sequence[int],
) -> SubstatRolls:
    raw: dict[SubstatKey, int] = {SubstatKey.ER_PCT: r_er}
    for stat, cnt in zip(active_stats, counts, strict=True):
        raw[stat] = raw.get(stat, 0) + cnt
    return _build_rolls_dict(raw)


def _coordinate_ascent_supre(
    *,
    r_er: int,
    r_rem: int,
    active_stats: Sequence[SubstatKey],
    floors: Sequence[int],
    caps: Sequence[int],
    evaluate: TeamDpsEvaluator,
) -> tuple[SubstatRolls, float]:
    """Multi-start discrete coordinate ascent with +1/-1 and +2/-2 pairwise transfers."""
    k = len(active_stats)
    cache: dict[tuple[int, ...], float] = {}

    def eval_vec(vec: tuple[int, ...]) -> float:
        cached = cache.get(vec)
        if cached is not None:
            return cached
        score = evaluate(_vector_to_rolls(r_er, active_stats, vec))
        cache[vec] = score
        return score

    # Build deterministic multi-start seeds.
    seeds: list[list[int]] = []

    # Seed 1: Greedy marginal-gain construction from floors up to r_rem.
    greedy = list(floors)
    rem_greedy = r_rem - sum(greedy)
    for _ in range(rem_greedy):
        best_idx = -1
        best_val = -1.0
        for i in range(k):
            if greedy[i] >= caps[i]:
                continue
            greedy[i] += 1
            val = eval_vec(tuple(greedy))
            greedy[i] -= 1
            if val > best_val:
                best_val = val
                best_idx = i
        if best_idx < 0:
            break
        greedy[best_idx] += 1
    seeds.append(greedy)

    # Seed 2: Uniform spread across active stats.
    uniform = list(floors)
    rem_u = r_rem - sum(uniform)
    idx = 0
    while rem_u > 0:
        progressed = False
        for offset in range(k):
            pos = (idx + offset) % k
            if uniform[pos] < caps[pos]:
                uniform[pos] += 1
                rem_u -= 1
                idx = (pos + 1) % k
                progressed = True
                break
        if not progressed:
            break
    seeds.append(uniform)

    # Seeds 3..k+2: Single-stat dominant starts.
    for primary in range(k):
        dom = list(floors)
        rem_d = r_rem - sum(dom)
        add_primary = min(rem_d, caps[primary] - dom[primary])
        dom[primary] += add_primary
        rem_d -= add_primary
        for other in range(k):
            if rem_d == 0:
                break
            if other == primary:
                continue
            add_o = min(rem_d, caps[other] - dom[other])
            dom[other] += add_o
            rem_d -= add_o
        seeds.append(dom)

    best_vec: tuple[int, ...] = tuple(seeds[0])
    best_dps = eval_vec(best_vec)

    for seed in seeds:
        cur = list(seed)
        cur_dps = eval_vec(tuple(cur))
        improved = True
        while improved:
            improved = False
            best_move: tuple[int, int, int] | None = None
            best_move_dps = cur_dps
            for step in (1, 2):
                for dec in range(k):
                    if cur[dec] - step < floors[dec]:
                        continue
                    for inc in range(k):
                        if inc == dec or cur[inc] + step > caps[inc]:
                            continue
                        cur[dec] -= step
                        cur[inc] += step
                        cand_dps = eval_vec(tuple(cur))
                        cur[dec] += step
                        cur[inc] -= step
                        if cand_dps > best_move_dps + 1e-12:
                            best_move_dps = cand_dps
                            best_move = (dec, inc, step)
                if best_move is not None:
                    break
            if best_move is not None:
                dec, inc, step = best_move
                cur[dec] -= step
                cur[inc] += step
                cur_dps = best_move_dps
                improved = True
        cur_tuple = tuple(cur)
        if cur_dps > best_dps:
            best_dps = cur_dps
            best_vec = cur_tuple

    return _vector_to_rolls(r_er, active_stats, best_vec), best_dps


def allocate_supre(
    *,
    constants: ConstantsConfig,
    character: CharacterData,
    main_stats: ArtifactMainStats,
    er_plan: ERBudgetPlan,
    min_cr_rolls: int,
    evaluate: TeamDpsEvaluator,
) -> AllocationResult | None:
    """Mode C (SUPRE): Optimize 27 - r_er rolls across active Team-DPS-impacting stats."""
    if not er_plan.feasible:
        return None
    r_er = er_plan.r_er
    r_rem = constants.artifact_budget.base_substat_rolls - r_er

    active_stats: list[SubstatKey] = []
    for stat in character.active_supre_stats:
        if stat == SubstatKey.ER_PCT and not character.has_er_damage_conversion:
            continue
        if stat not in active_stats:
            active_stats.append(stat)
    if min_cr_rolls > 0 and SubstatKey.CRIT_RATE not in active_stats:
        active_stats.append(SubstatKey.CRIT_RATE)

    if r_rem == 0:
        if min_cr_rolls > 0:
            return None
        rolls = _build_rolls_dict({SubstatKey.ER_PCT: r_er})
        return AllocationResult(substat_rolls=rolls, team_dps=evaluate(rolls), er_plan=er_plan)

    if not active_stats:
        return None

    floors = [min_cr_rolls if stat == SubstatKey.CRIT_RATE else 0 for stat in active_stats]
    caps = [
        max(
            0,
            max_rolls_for_substat(stat, main_stats, constants)
            - (r_er if stat == SubstatKey.ER_PCT else 0),
        )
        for stat in active_stats
    ]
    if any(fl > cp for fl, cp in zip(floors, caps, strict=True)):
        return None
    if sum(floors) > r_rem or sum(caps) < r_rem:
        return None

    if len(active_stats) <= 4:
        best_dps = -1.0
        best_rolls: SubstatRolls | None = None
        for vec in _enumerate_bounded_compositions(r_rem, floors, caps):
            rolls = _vector_to_rolls(r_er, active_stats, vec)
            dps = evaluate(rolls)
            if dps > best_dps:
                best_dps = dps
                best_rolls = rolls
        if best_rolls is None:
            return None
        return AllocationResult(substat_rolls=best_rolls, team_dps=best_dps, er_plan=er_plan)

    best_rolls, best_dps = _coordinate_ascent_supre(
        r_er=r_er,
        r_rem=r_rem,
        active_stats=active_stats,
        floors=floors,
        caps=caps,
        evaluate=evaluate,
    )
    return AllocationResult(substat_rolls=best_rolls, team_dps=best_dps, er_plan=er_plan)
