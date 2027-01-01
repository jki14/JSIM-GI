"""Markdown, CSV, and JSON report renderers (rounding strictly at presentation layer)."""

from __future__ import annotations

import csv
import io
import json

from genshin_sim.models.results import (
    CharacterWeightTable,
    SubstatRolls,
    TeamOptimizationResult,
    WeaponBenchmarkResult,
)


def _format_rolls(rolls: SubstatRolls) -> str:
    if not rolls.rolls:
        return "-"
    parts = [f"{k.value}:{v}" for k, v in sorted(rolls.rolls.items(), key=lambda kv: kv[0].value)]
    return ", ".join(parts)


def format_team_summary_markdown(result: TeamOptimizationResult) -> str:
    """Render Team Summary + per-character stat sheets as GitHub-flavored Markdown."""
    sim = result.simulation
    lines: list[str] = [
        f"# Team Summary: {result.profile_name} (`{result.profile_id}`)",
        "",
        f"- **Team DPS:** `{sim.team_dps:,.2f}`",
        f"- **Total Rotation Damage:** `{sim.total_team_damage:,.2f}`",
        f"- **Rotation Duration:** `{sim.duration_s:.2f}s` (`{sim.rotation_id}`)",
        f"- **Optimizer Passes:** `{result.passes_run}` (converged: `{result.converged}`)",
        "",
        "## Per-Character Breakdown",
        "",
        "| Character | Mode | Weapon | Main Stats (S / G / C) | ER Rolls | Total ER% | "
        "Substat Allocation | Personal DPS | Share (%) |",
        "| :--- | :---: | :--- | :--- | ---: | ---: | :--- | ---: | ---: |",
    ]
    for char_id, build in result.builds.items():
        dps = sim.character_dps[char_id]
        share = sim.character_share_pct[char_id]
        lines.append(
            f"| `{char_id}` (C{build.constellation}) | `{build.substat_mode.value}` "
            f"| `{build.weapon_id}` R{build.refinement} "
            f"| {build.main_stats.short_label()} "
            f"| {build.er_rolls_used} "
            f"| {build.total_er_pct:.1f}% "
            f"| {_format_rolls(build.substat_rolls)} "
            f"| {dps:,.2f} "
            f"| {share:.2f}% |"
        )

    lines.extend(
        [
            "",
            "## Final Stat Sheets (Pre-Combat Buffs)",
            "",
            "| Character | HP | ATK | DEF | EM | ER% | CRIT Rate | CRIT DMG |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for char_id, build in result.builds.items():
        st = build.stat_sheet
        lines.append(
            f"| `{char_id}` | {st.total_hp:,.1f} | {st.total_atk:,.1f} | {st.total_def:,.1f} "
            f"| {st.em:.1f} | {st.er * 100.0:.1f}% | {st.crit_rate * 100.0:.1f}% "
            f"| {st.crit_dmg * 100.0:.1f}% |"
        )

    return "\n".join(lines)


def format_weight_table_markdown(
    table: CharacterWeightTable, *, include_raw_pct: bool = True
) -> str:
    """Render normalized marginal substat weight table for a CRIT_HIG / CRIT_LOW character."""
    lines: list[str] = [
        f"## Substat Weights: `{table.character_id}` (`{table.substat_mode.value}`)",
        "",
        f"- **Main Stats:** {table.main_stats.short_label()}",
        f"- **ER Rolls Used:** `{table.er_rolls_used}` | "
        f"**Baseline Rolls:** `{table.baseline_total_rolls}`",
        "",
    ]
    if include_raw_pct:
        lines.append("| Substat | Normalized Weight (vs. +1 CRIT) | Raw % Team DPS Gain | Notes |")
        lines.append("| :--- | ---: | ---: | :--- |")
    else:
        lines.append("| Substat | Normalized Weight (vs. +1 CRIT) | Notes |")
        lines.append("| :--- | ---: | :--- |")

    for entry in table.entries:
        weight_str = f"{entry.normalized_weight:.4f}" if entry.feasible else "N/A"
        note = entry.note or ""
        if include_raw_pct:
            raw_str = (
                f"{entry.raw_pct_team_dps_gain:+.4f}%"
                if entry.raw_pct_team_dps_gain is not None
                else "-"
            )
            lines.append(f"| `{entry.stat.value}` | {weight_str} | {raw_str} | {note} |")
        else:
            lines.append(f"| `{entry.stat.value}` | {weight_str} | {note} |")

    return "\n".join(lines)


def format_weapon_benchmark_markdown(result: WeaponBenchmarkResult) -> str:
    """Render ranked weapon comparison table sorted by Team DPS."""
    lines: list[str] = [
        f"## Weapon Benchmark: `{result.target_character_id}` (`{result.profile_id}`)",
        "",
        f"- **Baseline:** `{result.baseline_weapon_id}` R{result.baseline_refinement} "
        f"(`{result.baseline_team_dps:,.2f}` Team DPS)",
        f"- **Teammates Re-optimized:** `{result.reoptimize_teammates}`",
        "",
        "| Rank | Weapon | Ref | Optimal Main Stats (S / G / C) | ER Rolls | "
        "Substat Allocation | Team DPS | Personal Share | % vs. Baseline |",
        "| ---: | :--- | :---: | :--- | ---: | :--- | ---: | ---: | ---: |",
    ]
    for rank, row in enumerate(result.rows, start=1):
        label = f"{row.weapon_name} *(baseline)*" if row.is_baseline else row.weapon_name
        lines.append(
            f"| {rank} | {label} | R{row.refinement} "
            f"| {row.optimal_main_stats.short_label()} "
            f"| {row.er_rolls_used} "
            f"| {_format_rolls(row.substat_rolls)} "
            f"| {row.team_dps:,.2f} "
            f"| {row.personal_dps_share_pct:.2f}% "
            f"| {row.improvement_pct:+.2f}% |"
        )
    return "\n".join(lines)


def format_weight_table_csv(table: CharacterWeightTable) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "character_id",
            "substat_mode",
            "stat",
            "normalized_weight",
            "raw_pct_team_dps_gain",
            "delta_dps_stat",
            "delta_dps_crit",
            "probe_total_rolls",
            "feasible",
            "note",
        ]
    )
    for entry in table.entries:
        writer.writerow(
            [
                table.character_id,
                table.substat_mode.value,
                entry.stat.value,
                f"{entry.normalized_weight:.6f}",
                "" if entry.raw_pct_team_dps_gain is None else f"{entry.raw_pct_team_dps_gain:.6f}",
                "" if entry.delta_dps_stat is None else f"{entry.delta_dps_stat:.6f}",
                "" if entry.delta_dps_crit is None else f"{entry.delta_dps_crit:.6f}",
                "" if entry.probe_total_rolls is None else str(entry.probe_total_rolls),
                str(entry.feasible),
                entry.note or "",
            ]
        )
    return buf.getvalue()


def format_weapon_benchmark_csv(result: WeaponBenchmarkResult) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "rank",
            "weapon_id",
            "weapon_name",
            "refinement",
            "is_baseline",
            "sands",
            "goblet",
            "circlet",
            "er_rolls_used",
            "substat_rolls",
            "team_dps",
            "personal_dps",
            "personal_dps_share_pct",
            "delta_team_dps",
            "improvement_pct",
        ]
    )
    for rank, row in enumerate(result.rows, start=1):
        writer.writerow(
            [
                rank,
                row.weapon_id,
                row.weapon_name,
                row.refinement,
                row.is_baseline,
                row.optimal_main_stats.sands.value,
                row.optimal_main_stats.goblet.value,
                row.optimal_main_stats.circlet.value,
                row.er_rolls_used,
                _format_rolls(row.substat_rolls),
                f"{row.team_dps:.4f}",
                f"{row.personal_dps:.4f}",
                f"{row.personal_dps_share_pct:.4f}",
                f"{row.delta_team_dps:.4f}",
                f"{row.improvement_pct:.4f}",
            ]
        )
    return buf.getvalue()


def format_team_result_json(result: TeamOptimizationResult) -> str:
    return json.dumps(result.model_dump(mode="json"), indent=2)


def format_weapon_benchmark_json(result: WeaponBenchmarkResult) -> str:
    return json.dumps(result.model_dump(mode="json"), indent=2)
