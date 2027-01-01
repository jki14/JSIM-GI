# JSIM-GI: Genshin Impact Team Damage Simulator

A deterministic, maintainability-first **Genshin Impact Team Damage Simulator**, artifact optimizer, normalized substat weight calculator, and weapon comparison engine built around **Team DPS** (`Total Team Rotation Damage / Rotation Duration`).

All static game data (characters, weapons, artifact sets, constants, rotations, and team profiles) lives declaratively in `data/`, while combat passives and constellation mechanics are registered through typed hooks in `src/genshin_sim/mechanics/hooks/`.

---

## Key Capabilities

1. **Full-Team Rotation Simulation:** Executes declarative timestamped rotations with timed buff windows (`Noblesse`, `Tenacity`, `Heart of the Furnace`, character buffs), snapshotting, elemental resonances, amplifying/additive/transformative reactions, and Direct Stellar-Conduct mechanics.
2. **Joint Main Stat & Substat Optimization:**
   - Enforces exact total stat-sheet `er_requirement_pct` (`Character Self + Weapon + Artifacts`) and physical artifact feasibility (main-stat exclusion & per-piece roll caps).
   - Supports three allocation modes: `CRIT_HIG` (27 rolls), `CRIT_LOW` (27-29 rolls with exact 1:2 non-CRIT:CRIT split), and `SUPRE` (27-roll full Team-DPS optimization for stat-scaling supports).
   - Coordinates all 4 team members across multi-pass optimization until Team DPS converges.
3. **Normalized Marginal Substat Weights:** Computes `+1` marginal roll Team DPS gain normalized against `+1` CRIT roll (`CRIT_RATE = CRIT_DMG = 1.00`) for `CRIT_HIG` and `CRIT_LOW` characters.
4. **Fair Weapon Benchmarking:** Swaps candidate `(weapon_id, refinement)` pairs while keeping `er_requirement_pct` fixed, re-optimizing main stats and substats independently for every candidate weapon.

---

## Global Simulation Standards

Full math and schema rules are defined in [SPEC.md](SPEC.md) and [AGENTS.md](AGENTS.md):

| Parameter | Standard Value |
| :--- | :--- |
| Character & Weapon Level | Lv. 90/90 (Ascension 6) |
| Talents | Maxed: Lv. 10 base, Lv. 13 where boosted by Constellations |
| Default Enemy | Lv. 110, 10% All RES (`DEF_mult = 0.475` at 0% shred/ignore) |
| Artifacts | 5-star Lv. 20; 85% of max 5-star substat roll values |
| Free Sub Hits Budget | `27` (`CRIT_HIG`/`SUPRE`); `r_er + 3 * ceil((27 - r_er) / 3)` in `{27, 28, 29}` (`CRIT_LOW`) |
| ER% Requirement | Total stat-sheet ER% target; raises `InsufficientERRollBudgetError` if infeasible |
| Precision | `float64` throughout; rounded only in report output |

---

## Quickstart

### Prerequisites
- Python **3.12+**
- Dependencies: `numpy`, `pydantic>=2.0`, `PyYAML` (dev tools: `pytest`, `ruff`, `ty`)

### Installation

```bash
# Editable install (recommended)
pip install -e ".[dev]"
```

If you prefer not to install the package into your environment, prefix commands with `PYTHONPATH=src` and invoke `python -m genshin_sim.cli`.

---

## CLI Usage

### Simulate & Optimize a Team Profile

Run full team optimization, per-character DPS breakdown, optimal artifact main stats/substats, and normalized substat weight tables:

```bash
# Using installed entrypoint:
genshin-sim simulate team_profile_1
genshin-sim simulate team_profile_2

# Or directly via module without editable install:
PYTHONPATH=src python -m genshin_sim.cli simulate team_profile_1
```

Options:
- `--format markdown|json|csv` (default: `markdown`)
- `--no-weights` to skip marginal substat weight calculation for faster runs
- `--data-dir PATH` to point at an alternate YAML data directory (default: `./data`)

### Run Weapon Improvement Benchmarks

Add candidate `(weapon_id, refinement)` entries under `weapon_benchmarks:` in [data/profiles/initial_teams.yaml](data/profiles/initial_teams.yaml), then run:

```bash
genshin-sim benchmark-weapons team_profile_1
genshin-sim --format csv benchmark-weapons team_profile_1
```

Example `weapon_benchmarks` entry in a profile YAML:

```yaml
weapon_benchmarks:
  - target_character: anastasya
    reoptimize_teammates: false
    candidates:
      - weapon_id: skyward_harp
        refinement: 1
      - weapon_id: silverdawn
        refinement: 1
```

---

## Repository Structure

```text
JSIM-GI/
├── README.md                         # Project overview & usage guide
├── HANDOFF.md                        # Change log, verification TODOs, and open issues
├── SPEC.md                           # Full mathematical & architecture specification
├── AGENTS.md                         # Engineering invariants & domain rules
├── pyproject.toml                    # Project metadata, ruff, ty, and pytest config
├── data/
│   ├── constants.yaml                # Lv.20 main stats, 85% substat rolls, reaction constants
│   ├── characters/<char_id>.yaml     # Base Lv.90 stats, ascension, Lv.10/13 MVs, hooks
│   ├── weapons/<weapon_id>.yaml      # Base ATK, secondary stat, R1-R5 passive params
│   ├── artifacts/<set_id>.yaml       # 2pc static bonuses & 4pc hook bindings
│   ├── rotations/<rotation_id>.yaml  # Timestamped team rotation sequence & buff events
│   └── profiles/initial_teams.yaml   # Team profiles (team_profile_1, team_profile_2)
├── src/genshin_sim/
│   ├── models/                       # Strict Pydantic v2 schemas (extra="forbid")
│   ├── data_loader.py                # YAML loader + cross-reference integrity validator
│   ├── mechanics/
│   │   ├── damage.py                 # Pure float64 damage & reaction formulas
│   │   ├── stats.py                  # Stat sheet builder (character + weapon + artifacts)
│   │   ├── registry.py               # 4-stage typed hook registry
│   │   ├── simulator.py              # Rotation executor & fast PreparedRotationEvaluator
│   │   └── hooks/                    # Character, weapon, and artifact passive hooks
│   ├── optimizer/                    # Constraints, allocators, main stats, team pass, weights
│   ├── benchmarks/weapons.py         # Fair weapon comparison runner
│   ├── reporting/formatters.py       # Markdown, CSV, and JSON renderers
│   └── cli.py                        # Command-line entrypoint
└── tests/
    ├── unit/                         # Formula, ER, roll budget, optimizer, and profile tests
    └── golden/                       # Hand-calculated & TC-sheet-verified reference tests
```

---

## Extending the Simulator

1. **Add a Character / Weapon / Artifact Set:** Create a YAML file under `data/characters/`, `data/weapons/`, or `data/artifacts/` following existing schemas with a verified `source:` citation.
2. **Add Dynamic Mechanics:** Register typed `STATIC_STAT`, `BUFF_STATE`, `PRE_HIT`, or `EXTRA_HITS` callbacks in `src/genshin_sim/mechanics/hooks/` and reference them by `hook_id` in YAML. Never hardcode character IDs inside `damage.py` or `simulator.py`.
3. **Add a Rotation or Team Profile:** Add a monotonic timestamped rotation under `data/rotations/` and reference it from `data/profiles/`.

---

## Development & Verification

Run all quality gates before committing:

```bash
ruff check src tests
ty check src tests
pytest -q
```

Fast unit + golden tests only (excluding full 4-character profile optimization sweeps):

```bash
pytest -q -k "not initial_team_profiles"
```

For a detailed log of recent changes, pending in-game verification items, and follow-up engineering tasks, see [HANDOFF.md](HANDOFF.md).
