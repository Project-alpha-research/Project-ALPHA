---
owner: development tooling
sources:
  - .github/workflows/ci.yml
  - .github/workflows/nightly.yml
  - .github/workflows/mutation-weekly.yml
  - .github/actions/setup/action.yml
  - scripts/gate.py
  - scripts/gate_components.py
  - pyproject.toml
---

# Checks

Every automated check, the breakage it exists to catch, where it runs and how long it takes.
Pull requests merge on the one required check, `ci-ok`. Times are wall time on GitHub's
standard runners, measured on pull request #134 (run 43482233439, 2026-11-13) unless marked otherwise.
`tests/unit/test_checks_reference.py` fails when a CI job or a pytest marker is missing here.
A DRAFT pull request runs only `changes` and `static`, and its `ci-ok` fails on purpose with a message. The full run starts when the pull
request is marked ready (`gh pr ready <number>`). Nothing merges without a green `ci-ok`.

Tiers: **PR** runs on every pull request and in the merge queue. **main** runs in the merge queue,
on the commit that will land, and not on a pull request (owner decision 2026-11-22: a pull request runs
the light `quick` job). A push to main runs no CI: the queue already ran that commit, and the nightly
`backend-tests-full` job runs the whole suite on main again. **PR (paths)** runs on a pull
request only when its paths (or the workflow and gate files) change, and always in the merge queue.
**PR (quant)** runs when quant-tier source changes ([engineering § Quant tier](invariants/engineering.md#quant-tier)).
**Nightly** and **Weekly** run on main on a schedule. **Local** cannot run on GitHub.

## The table

| Check | Breakage it catches | Tier | Time |
|---|---|---|---|
| `changes` job: picks the conditional jobs | a path-filtered job silently skipped (unknown history selects all) | PR | 8 s |
| `static` job: `uv lock --check`, `uv sync --locked` | a dependency change without its lock file | PR | 7 s (job 1.4 min) |
| `static`: ruff lint and format | style and simple bug patterns (unused names, bad comparisons) | PR | 1 s |
| `static`: import contracts (`lint-imports`) | a layer import the DAG forbids; a kept feature reaching old research-case code | PR | 0.4 s |
| `static`: context coupling (also last in `gate.py check`) | a deleted or renamed file still named by an unchanged context page | PR | not measured here |
| `static`: mypy, one strict run over packages, apps, tests and harness scripts | type errors | PR | 45 s |
| `static`: harness lint and doctor | a removed deny rule, unwired hook, lowered coverage floor or `-x` in CI | PR | 0.2 s |
| `static`: semgrep over the whole repo, plus its rule contracts | wall clock, unseeded RNG, negative shifts, silent except, canonical JSON copies | PR | 13 s |
| `static`: OpenAPI freshness and authority | a web route changed without regenerating `openapi.json`, or an unsafe operation | PR | 3 s |
| `static`: wheel build and wheel smoke | a package that no longer builds or imports, or a web wheel without its SPA | PR | 5 s |
| `quick` job: `gate.py check --tests-only` (mapped tests only; `static` runs lint, types) | a failure near the change; guards, quick oracles | PR | ~7 min |
| `tests` job, six shards: all root tests but `network`, `slow_oracle` | any unit, integration, smoke or acceptance failure | main | 4.5-5.7 min each |
| `bias_guard` marker (inside `tests`) | look-ahead: output before the cutoff changes when later data is poisoned | PR | in `tests` |
| `oracle` marker (inside `tests`) | wrong statistics: metamorphic and differential checks fail | PR | in `tests` |
| `tests/acceptance` (inside `tests`, no marker) | the gauntlet, threshold and execution contracts break | PR | in `tests` |
| `smoke` marker (inside `tests`) | the installed `alpha` and `alpha-web` programs break end to end (crypto: offline recorded provider) | PR | in `tests` |
| `platform` marker (inside `tests`) | nothing extra: it only moves files out of the fast local check | PR | in `tests` |
| code size (`tests/unit/test_code_size.py`, in `tests`) | a new file over 1,500 lines or function over 150, growth, a baseline entry added | PR | 3 s |
| determinism, identity and golden tests (inside `tests`) | a result that is not byte-stable across fresh processes | PR | in `tests` |
| `coverage` job: changed product lines (`packages/*/src`, `apps/*/src`) | new or changed code without tests (below 85% of changed lines) | main | 30 s |
| `coverage`: whole-suite line coverage | nothing (reported in the job summary, never gated) | PR | in `coverage` |
| `quant` job: `slow_oracle` marker | a statistic that no longer recovers known truth | PR (quant) | not measured here |
| mutation gate (local `backend` run; weekly sweep) | weak tests (kill rate < 0.90), or a module not measured | Weekly | ~21 min per module |
| `frontend` job: lint, build with types, unit tests with coverage | TypeScript, lint and component failures | PR (paths) | 22 s (job 9.6 min) |
| `frontend`: API client freshness | `src/api/generated.ts` out of date with `openapi.json` | PR | in `frontend` |
| `frontend`: browser journeys at the reference viewport (plus reference-only ones) | broken Workstation screens and flows, real backend | PR | 8.6 min |
| `qlib-worker` job | the isolated Qlib worker's lint, types or tests | PR (paths) | 5.7 min |
| `literature-worker` job | the literature worker's lint, types or tests | PR (paths) | 0.5 min |
| `afml-worker` job | AFML worker lint, types, parity, look-ahead; root checks over it (`AFML_ROOT_TESTS`) | PR (paths) | ~3 min |
| `ci-ok` job | any job failing or cancelled; a skip counts only when `changes` said so | PR | 4 s |
| `harness-nightly` job: semgrep, determinism double-run, raise-site coverage | results that change with hash seed or time zone | Nightly | 13.4 min |
| `backend-tests-full` job: all root tests but `network`, `slow_oracle`, unsharded | any test a merge broke (main's full check) | Nightly | ~70 min |
| `slow-oracles` job: every `slow_oracle` test | the same as the `quant` job, for statistics not touched by a pull request | Nightly | 1.1 min |
| `frontend-full` job: browser journeys at all four viewports | layout breaking at the minimum or wide viewports | Nightly | 23.3 min |
| `mutation-sweep` job: dispatches the weekly sweep on demand | (see the weekly rows) | Nightly (manual) | — |
| `modules`, `mutate`, `aggregate` jobs: every quant module, every mutant | weak tests anywhere in the quant tier (report only) | Weekly | ~70 min |
| `network` marker | live vendor feeds changed | Local | — |
| tests that need stored runs or data (`tests/integration/test_figure_builders.py`) | figures over real stored runs | Local (skip on GitHub) | — |
| native browser lane (`ALPHA_RDAGENT_SOURCE`, `ALPHA_STOCK_PYTHON`) | the native RD-Agent result screen | Local (skip on GitHub) | — |

## How to change it

- `gh workflow run mutation-weekly.yml --ref <branch> -f module=<path>` runs one module's fragments
  and skips `aggregate` (a partial sweep is not a sweep).
- On CI the doctor's machine-readiness section (setup state of a development machine) is listed, never enforced.
- A new CI job or pytest marker needs a row here; the unit test names what is missing.
- Re-measure times from `gh run view <id> --json jobs` and update the column in the same change.
- Shard balance comes from `scripts/gate_test_durations.json`; refresh it from the `test-durations`
  artifact of a recent run (`gate.py durations`). Stale times unbalance shards but never drop tests.
- A shard stops after ten failed tests (`--maxfail=10`), so a broken run turns red early. The
  unsharded `backend-tests` run (local, nightly) runs to the end and lists every failure.
- Moving a check between tiers must not weaken bias guards, oracles, acceptance or determinism
  tests ([research integrity § Protected and hidden tests](invariants/research-integrity.md#protected-and-hidden-tests)).

## Scripts code map

The developer and CI tooling: the gate (`gate.py`: the fast local check, CI job steps, quant
sweeps), test selection, the file-system tools (`fs.py orient|search|map|see`), generators for
committed documents, OpenAPI checks and the agent hooks. Scripts are top-level modules on the
mypy and pytest path, not a package; the harness scripts are standard library only. They never
read owner data, credentials or hidden tests.

- Protected files (change only in a reviewed pull request that lists them): `scripts/gate*.py`,
  `scripts/git_guard.py`, `scripts/harness_*.py`.
- Where things are: `gate.py` + `gate_components.py` (CI job steps) + `gate_select.py` (tests that
  import a changed file through the grimp import graph, nearest first within `SELECTION_BUDGET_SECONDS`;
  a text search for scripts and test helpers); `fs.py` with `fs_orient.py`, `fs_search.py`; printers made on demand
  (nothing stored): `roadmap_index.py`, `status.py`, `commands_reference.py`; generators `generate_web_openapi.py`, `check_openapi_operations.py`;
  machine setup: `setup.sh` (wraps `setup_rdagent.sh`) and the machine section of `gate.py doctor`
  ([development loop](../operations/development-loop.md#set-up-a-fresh-machine)).
- Tests: `tests/unit/test_gate_*.py` (the doctor's machine section is `test_gate_machine_doctor.py`),
  `test_setup_script.py`, `test_git_guard.py`, `test_fs_*.py`, `test_roadmap_index.py`,
  `test_commands_reference.py`, `test_claude_harness_*.py`, `test_mutation_*.py`, `test_code_size.py` (the size limit,
  [engineering § Code size](invariants/engineering.md#code-size)) (all in `tests/unit/`).
- Check: `uv run python scripts/gate.py check` (its mypy step covers the harness scripts listed in
  `gate.HARNESS_SCRIPTS`; a new script is type-checked through its test's import).
- A stored generated file has a `--check` mode and a freshness test. Prefer a printer that stores nothing.
- A unit test for every new script or subcommand, with throwaway git repositories where it reads git.
- Stored generated outputs are committed with the change (the capability matrix, the OpenAPI classification).
