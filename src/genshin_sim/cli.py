"""Command-line interface for running team simulations, weight tables, and weapon benchmarks."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from genshin_sim.benchmarks.weapons import run_weapon_benchmark
from genshin_sim.data_loader import DataRepository
from genshin_sim.mechanics.registry import create_default_registry
from genshin_sim.optimizer.team_optimizer import optimize_team
from genshin_sim.reporting.formatters import (
    format_team_result_json,
    format_team_summary_markdown,
    format_weapon_benchmark_csv,
    format_weapon_benchmark_json,
    format_weapon_benchmark_markdown,
    format_weight_table_markdown,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="genshin-sim",
        description="Genshin Impact Team Damage Simulator and Artifact/Weapon Optimizer",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="Path to declarative YAML data directory (default: ./data)",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json", "csv"),
        default="markdown",
        help="Output format (default: markdown)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sim_p = sub.add_parser("simulate", help="Optimize a team profile and print summary + weights")
    sim_p.add_argument("profile_id", help="Profile ID defined in data/profiles/*.yaml")
    sim_p.add_argument(
        "--no-weights",
        action="store_true",
        help="Skip marginal substat weight calculation",
    )

    bench_p = sub.add_parser("benchmark-weapons", help="Run weapon comparison benchmarks")
    bench_p.add_argument("profile_id", help="Profile ID defined in data/profiles/*.yaml")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    registry = create_default_registry()
    repo = DataRepository.from_directory(args.data_dir, registry=registry)
    profile_file, profile = repo.get_profile(args.profile_id)

    if args.command == "simulate":
        result = optimize_team(
            repo=repo,
            profile=profile,
            enemy=profile_file.enemy,
            registry=registry,
            compute_weights=not args.no_weights,
        )
        if args.format == "json":
            print(format_team_result_json(result))
        else:
            blocks = [format_team_summary_markdown(result)]
            for table in result.weight_tables.values():
                if table is not None:
                    blocks.append(format_weight_table_markdown(table))
            print("\n\n".join(blocks))
        return 0

    if args.command == "benchmark-weapons":
        if not profile.weapon_benchmarks:
            print(f"No weapon_benchmarks configured for profile {profile.id!r}.")
            return 0
        baseline = optimize_team(
            repo=repo,
            profile=profile,
            enemy=profile_file.enemy,
            registry=registry,
            compute_weights=False,
        )
        outputs: list[str] = []
        for spec in profile.weapon_benchmarks:
            bench_res = run_weapon_benchmark(
                repo=repo,
                profile=profile,
                enemy=profile_file.enemy,
                registry=registry,
                spec=spec,
                baseline_result=baseline,
            )
            if args.format == "json":
                outputs.append(format_weapon_benchmark_json(bench_res))
            elif args.format == "csv":
                outputs.append(format_weapon_benchmark_csv(bench_res))
            else:
                outputs.append(format_weapon_benchmark_markdown(bench_res))
        print("\n\n".join(outputs))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
