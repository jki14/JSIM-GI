# Project Handoff, Changelog & Open Issues

This document tracks what has been built, verified, and left open so that maintainers or future AI sessions can immediately continue implementation and verification without losing context.

### Session Continuity
- **Antigravity Session ID:** `0de60f6a-8e5e-426a-a445-c97049b7b533` (pinned locally)
- **Quick Resume (`agy` CLI):**
  - `agy --conversation 0de60f6a-8e5e-426a-a445-c97049b7b533` (or `/resume 0de60f6a`)

---

## 1. Summary of Completed Work

### Phase 1: Core Simulation, Optimization & Benchmarking Engine
- **Strict Data Models (`src/genshin_sim/models/`):** Pydantic v2 schemas (`extra="forbid"`) covering constants, characters, weapons, artifact sets, rotations, team profiles, builds, weight tables, and weapon benchmarks. Enforces non-empty, non-TODO `source` citations on all data files.
- **Data Integrity Loader (`src/genshin_sim/data_loader.py`):** Loads all YAML registries and validates cross-references (`character_id`, `weapon_id`, `artifact_set_4pc`, `rotation_id`, `action_id`, weapon type compatibility, and registered `hook_id`s).
- **Pure Damage Kernel (`src/genshin_sim/mechanics/damage.py`):** Stateless `float64` implementation of Genshin Impact direct damage, DEF multiplier (`190/400 = 0.475` baseline), piecewise RES curve, clamped expected CRIT multiplier, amplifying (Vaporize/Melt), additive (Aggravate/Spread), transformative reactions, and **Direct Stellar-Conduct** damage (bypassing DEF and Elemental/All DMG%).
- **4-Stage Hook Registry & Rotation Engine (`registry.py`, `simulator.py`, `hooks/`):**
  - Supports `STATIC_STAT`, `BUFF_STATE`, `PRE_HIT`, and `EXTRA_HITS` hooks.
  - `PreparedRotationEvaluator` pre-binds hooks and event metadata for fast inner-loop evaluation.
  - `EXTRA_HITS` specs evaluate `PRE_HIT` hooks (ensuring constellation/weapon extra hits inherit full buff/debuff/A4/Stellar scaling).
  - `BuffEventContext` and `PreHitContext` expose `team_elements` so party-element-dependent mechanics (e.g., Anastasya Sealed Accolades) stay completely data-driven.
- **Optimizer & Reporting (`src/genshin_sim/optimizer/`, `benchmarks/`, `reporting/`, `cli.py`):**
  - Exact ER% substat budget solver raising `InsufficientERRollBudgetError` when infeasible across all valid main stat combinations.
  - Physical main-stat exclusion and per-piece roll cap (`6 * eligible_pieces`) enforcement.
  - Full `CRIT_HIG` (27 rolls), `CRIT_LOW` (27-29 rolls with 1:2 non-CRIT:CRIT split), and `SUPRE` (27-roll exact enumeration for `<=4` dims, multi-start discrete ascent for `>=5` dims) solvers.
  - Multi-pass team coordination (optimizes `SUPRE` buffers first, then carries, until `delta_rel < 1e-6`).
  - Normalized `+1` marginal substat weights (`delta_dps_stat / delta_dps_crit`, with `CRIT_RATE = CRIT_DMG = 1.00`).
  - Fair weapon comparison benchmark runner and Markdown/CSV/JSON CLI renderers.

### Phase 2: Initial Team Data & Theorycrafting Sheet Calibration
Cross-checked and calibrated all 5 characters, 5 weapons, 4 artifact sets, and both team rotations against two GxG Noir theorycrafting workbooks (**GN4C** and **GNCS**):
- **Direct Stellar-Conduct Formula Verified:** Matched both workbooks' exact formula (`Raw_MV * SC_Stacks * Stellar_Mult * (1 + 6*EM/(EM+2000) + Bonus_DMG%) * RES_Mult * Elevation * CRIT_Mult`) within `< 1e-4` in golden tests.
- **Anastasya (`data/characters/anastasya.yaml`):** Upgraded from Lv.1 community numbers to exact Lv.10 MVs (`212.76%` Tap, `283.68%` Hold, `112.86% / 59.13%*2 / 143.55%` Cryo N1-N3, `78.01% / 81.74% / 99.20%` SC N1-N3, `120.24% / 200.40% / 280.56%` Doom 1-3, `561.12%` Evernight); added Stellar Jubilee `+14%`, Honor base `+40%` Stellar CDMG, Sealed Accolades consolidation (`+48%` CDMG, C1 Cryo ATK% / non-Cryo EM consolidation + ally retention), and C2 (`1.30x` Honor SC scaling + `1.05x` teamwide Stellar Elevation).
- **Sandrone (`data/characters/sandrone.yaml`):** Verified Lv.10 MVs (`85.0%` Sweeping Fire, `161.5%` Stellar CA, `58.32%*2` Prism Shot, `38.8%*4` Stellar E, `158.79%*3` Bombardment, `397.0%*2.0` Stellar Q) and added `+160` self EM passive.
- **Odette (`data/characters/odette.yaml`):** Verified Lv.10 MVs including off-field `Featherstep SC` (`48.6%`) and `Wingstep SC` (`58.2%`), `Finale SC` (`550.37%`), and `C1` (`300%`); implemented active-character Marvelous Splendor (`4` stacks = `+60%` at C0, `6` stacks = `+90%` at C1/C2), C2 team ATK% (`+42%`) in `ActiveBuffState` + `-20%` Cryo/Electro RES shred, and combat-ATK-aware A4 (`1.30x` at 3,000 ATK).
- **Danica (`data/characters/danica.yaml`):** Updated to exact Lv.90 base stats (`13042` HP / `337` ATK / `776` DEF / `28.8%` ATK%) and Lv.10 MVs including `Entry Skill` SC (`122.11%`), `SC Burst 1` (`79.56%`), `SC Burst 2` (`119.33%`), and `Burst 1/2-4/5`.
- **Alyosha (`data/characters/alyosha.yaml`):** Updated to verified Lv.13 MVs (`609.6%` Tap, `761.6%` Hold, `159.3%` Thunder Hunting Ground, `106.7%` Tugarin), A4 (`0.25 * ER`, cap `75%`), and active-character scope for Hunter's Precision (`+50%` ATK, `+40%` SC DMG%, `+100` EM at C6).
- **Polestar Field (`src/genshin_sim/mechanics/hooks/characters.py`):** Models stack multiplier (`1.45x -> 1.90x`), teamwide Cryo/Electro DMG% (`28% -> 40%`), and teamwide Stellar-Conduct DMG% (`40% -> 50%`).
- **Rotations (`data/rotations/`):** Rebuilt with monotonic timestamps matching sheet sequences:
  - `anastasya_odette_danica_alyosha_standard.yaml` (**19.90s**): `Alyosha EQ -> Odette E[E] -> Danica Q -> Anastasya hE Q 2[N3D] 2[N3E] 2[N3D] N3`
  - `sandrone_odette_danica_alyosha_standard.yaml` (**21.25s**): `Odette E[E] -> Danica Q -> Alyosha EQ -> Sandrone 3[CE] Q`

### Current Baseline Simulation Results (`SPEC.md` 27-29 Roll Standard)
- **`team_profile_1`** (`Anastasya C2 / Odette C0 / Danica C1 / Alyosha C6`, `19.90s`):
  - **Team DPS:** `462,447.24` (`anastasya` 81.46%, `odette` 13.91%, `danica` 2.38%, `alyosha` 2.24%)
  - **Weights:** `anastasya` (`ATK%=0.690`, `EM=0.534`, `FLAT_ATK=0.240`); `odette` (`EM=0.588`, `ATK%=0.582`, `FLAT_ATK=0.243`)
- **`team_profile_2`** (`Sandrone C0 / Odette C2 / Danica C0 / Alyosha C6`, `21.25s`):
  - **Team DPS:** `316,452.99` (`sandrone` 74.61%, `odette` 20.46%, `alyosha` 2.68%, `danica` 2.25%)
  - **Weights:** `sandrone` (`ATK%=0.511`, `EM=0.350`, `FLAT_ATK=0.180`); `odette` (`ATK%=0.771`, `EM=0.639`, `FLAT_ATK=0.333`)
- **Quality Gates:** `ruff check src tests` (clean), `ty check src tests` (clean), `pytest -q` (**28 passed**).

---

## 2. Remaining Items Pending In-Game Verification (`TODO(verify)`)

Every remaining unconfirmed game-data item is tagged inline with `# TODO(verify):`:

| Location | Item Pending Verification | Current Value / Impact |
| :--- | :--- | :--- |
| `src/genshin_sim/mechanics/hooks/characters.py:77` | Exact per-stack curve for Polestar Field's Cryo/Electro DMG% (`28%->40%`) and Stellar-Conduct DMG% (`40%->50%`) at intermediate stacks | Linear interpolation across `stacks=1..10` (`stacks=8` in Team 1, `stacks=9` in Team 2) |
| `data/constants.yaml:94` | Confirm in-game Direct Stellar-Conduct EM formula constants | `6 * EM / (EM + 2000)` (already verified in GN4C & GNCS sheets; confirm on live client) |
| `data/characters/anastasya.yaml:19` | Confirm C3 and C5 talent boost mapping | `c3: ELEMENTAL_SKILL`, `c5: ELEMENTAL_BURST` (no impact at C2) |
| `data/characters/sandrone.yaml:10,21` | Confirm Lv.90 Base HP (`13226` Beebom vs `9895` sheet placeholder) and C3/C5 talent boost mapping | `hp: 13226.0`, `c3: NORMAL_ATTACK`, `c5: ELEMENTAL_BURST` (no impact at C0) |
| `data/characters/odette.yaml:19` | Confirm C3 and C5 talent boost mapping | `c3: ELEMENTAL_SKILL`, `c5: ELEMENTAL_BURST` (no impact at C0/C2) |
| `data/characters/danica.yaml:19` | Confirm C3 and C5 talent boost mapping | `c3: ELEMENTAL_SKILL`, `c5: ELEMENTAL_BURST` (no impact at C0/C1) |
| `data/characters/alyosha.yaml:15,29,85` | Confirm exact ER ascension (`26.7%` GameWith vs `26.5%` sheet DB), exact Lv.10 MVs (derived via `1.80/2.125` ratio from verified Lv.13 MVs), and A4 cap/scaling (`0.25 * ER` cap `75%` in latest tabs vs `0.35 * ER` in older tab) | `value: 0.267`, `dmg_per_er_ratio: 0.25`, `max_dmg_bonus: 0.75` |
| `data/artifacts/disenchantment_in_deep_shadow.yaml:13` | Confirm exact live 4pc CRIT Rate uptime condition (`+16%` vs Stellar-Conduct affected enemies) | Active whenever `stellar_conduct_aura` or `polestar_field` is active |
| `data/artifacts/heart_of_the_furnace.yaml:13` | Confirm exact live 4pc duration and non-stacking behavior (`+12%` self ATK 12s, `+50%` team Stellar Glimmer DMG) | Matches both GN4C & GNCS sheets |
| `data/weapons/favonius_lance.yaml:12` | Confirm desired minimum CRIT Rate floor for reliable Favonius R5 procs | `recommended_min_crit_rate_pct: 30.0` (not yet enforced as a hard constraint unless configured on profile) |

---

## 3. Open Issues & Recommended Next Steps

1. **Weapon Benchmark Catalog & Sweeps (High Priority):**
   - `weapon_benchmarks` in `data/profiles/initial_teams.yaml` is currently empty `[]`.
   - Add candidate weapons from the TC workbooks into `data/weapons/` + `src/genshin_sim/mechanics/hooks/weapons.py`:
     - Bows (Anastasya): `Silverdawn`, `Breezeborn Refrain`, `Aqua Simulacra`, `Polar Star`, `The First Great Magic`.
     - Claymores (Sandrone / Danica): `A Teaspoon of Transcendence`, `Tidal Shadow`, `Serpent Spine`, `Ultimate Overlord's Mega Magic Sword`, `Favonius Greatsword`.
     - Swords (Odette): `Wolf-Fang`, `Emberwell`, `Mistsplitter Reforged`, `Finale of the Deep`.
   - Populate `weapon_benchmarks` in `data/profiles/initial_teams.yaml` and verify `genshin-sim benchmark-weapons <profile_id>` rankings.
2. **Multi-Rotation / Fractional-Burst Support (Medium Priority):**
   - In GNCS (`Sandrone` tab), `0% ER` Sandrone bursts in **2 out of every 3 rotations** (`3[CE] Q` -> `3[CE]` -> `3[CE] Q`), whereas single-rotation `team_profile_2` currently includes 1 Burst per rotation (`21.25s`).
   - Consider supporting either multi-rotation YAML sequences (3-rot total duration) or fractional `hit_count` / `uptime_ratio` for partial-cycle actions.
3. **Favonius Minimum CRIT Rate Constraint Enforcement (Medium Priority):**
   - `WeaponData.recommended_min_crit_rate_pct` is stored in schema, and `ProfileMemberConfig` / `SUPRE` allocator can optionally enforce `min_crit_rate_pct` when a support uses Favonius weapons (currently Alyosha naturally hits ~75% CR in `SUPRE` for personal DPS, so Favonius procs reliably, but low-DPS Favonius holders may need an explicit floor).
4. **Optimizer Performance for `SUPRE` Exact Enumeration (Low-Medium Priority):**
   - Full 2-profile CLI optimization + weights currently takes ~2m45s (`pytest -q` takes ~3m45s) due to exact 4-dimensional simplex enumeration in `SUPRE` (`~2000+` evaluations per main stat combo for Danica/Alyosha).
   - Adding branch-and-bound pruning, vectorized NumPy batch evaluation, or caching pure personal-DPS characters' contributions when optimizing non-buffing stats could cut runtime by 5-10x without sacrificing exactness.
5. **Clear Remaining `TODO(verify)` Tags:**
   - Once live client / KQM TCL data is verified for the items in Section 2, update the YAML files, remove the inline `# TODO(verify):` comments, and re-run `ruff`, `ty`, and `pytest -q`.
