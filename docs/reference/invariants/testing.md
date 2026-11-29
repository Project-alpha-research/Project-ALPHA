---
owner: test suite and quant sweeps
sources:
  - tests/_tiers.py
  - tests/conftest.py
  - tests/bias_guards/test_future_poison_pattern.py
  - tests/bias_guards/test_poison_variants.py
  - tests/acceptance/**
  - tests/unit/test_gate_process_supervisor.py
  - scripts/gate.py
  - scripts/gate_select.py
  - scripts/harness_quant.py
  - scripts/run_owned_test.py
  - scripts/claude_hooks.py
  - pyproject.toml
  - .semgrep/alpha.yml
---

# Testing invariants

How the root test suite under `tests/` is laid out, marked, tiered and swept. The isolated workers have
their own suites ([workers](workers.md)). The general rule on
protected and hidden tests is [research integrity § Protected and hidden tests](research-integrity.md#protected-and-hidden-tests);
this file holds the mechanics.

## Test layers

- `tests/unit/` pure units; `tests/integration/` CLI and engine; `tests/bias_guards/` future-poison
  guards; `tests/oracles/` metamorphic, calibration and differential oracles (shared reference code and
  named tolerances in `tests/oracles/_reference/`); `tests/fixtures/` goldens; `tests/acceptance/`
  17 visible behaviour tests of the gauntlet, threshold and execution contracts; `tests/smoke/` end-to-end
  workflow checks run through the installed `alpha` and `alpha-web` programs (marker `smoke`, left out of the
  fast local tier, run by CI).
- Statistical goldens carry named tolerances (`tests/oracles/_reference/tolerances.py`), never exact float
  equality. Semgrep rule `alpha-float-literal-equality` flags literal float equality.
- Warnings are errors (`filterwarnings = ["error", ...]` in `pyproject.toml`): a new warning fails the test.
- An error test asserts the error type plus one stable token of its message (an identifier, a field name,
  a code), for example `pytest.raises(DataError, match="non-finite")`, never the full message text: a
  reworded message must not fail a test whose behaviour still holds. Existing full-text pins are fixed
  when a change touches them for another reason, not rewritten in bulk.
- `tests/conftest.py` sets `NO_COLOR` and removes `GITHUB_ACTIONS`, `FORCE_COLOR` and `PY_COLORS` before
  typer loads, so CLI output assertions match on every terminal.

The root test suite for every package and app: unit, integration, bias guards (look-ahead
detectors), oracles (statistical correctness checks), fixtures and visible acceptance tests. The
isolated workers keep their own suites. Tests must never read the guarded
`tests/holdout/` path, and guards and oracles must never be weakened to make a change pass.

- Layout: `tests/unit/` (pure units; `tests/unit/study/` for alpha-study), `tests/integration/`
  (CLI and engine), `tests/bias_guards/`, `tests/oracles/` (tolerances in `_reference/`),
  `tests/fixtures/` (goldens), `tests/acceptance/` (17 visible acceptance tests, always run), `tests/smoke/` (end-to-end
  workflows through the installed programs; marker `smoke`, not in the fast tier; crypto downloads go through
  the offline recorded provider `tests/smoke/_recorded_provider.py`, a loopback TLS proxy).
- The test itself, in the layer its subject belongs to, named after the module it tests (test
  selection maps tests by the names they import).

## Markers and tiers

- Markers are strict (`--strict-markers`): `bias_guard`, `network`, `oracle`, `slow_oracle`,
  `smoke`, `platform`. An unregistered marker fails collection, and `gate.py lint-harness` fails if strict markers
  are turned off.
- Never add `platform` by hand. `tests/conftest.py` applies it at collection from
  `tests/_tiers.py::classify_platform`, which defaults to fast and opts files out by directory-scoped
  filename prefix (`PLATFORM_PREFIXES`), by measured slow file (`SLOW_FILES`, about ten seconds or more),
  with `ALPHA_ALLOWLIST` pulling statistical modules back into the fast tier. A new file's name decides
  its tier.
- What runs where:
  - `gate.py check --all`: `-m "not platform and not network and not slow_oracle"`.
  - `gate.py check`: `-m "not network and not slow_oracle"` over the `gate_select.py` selection.
  - CI in the merge queue (`gate.py component backend-tests --shard I/6`, six shards of whole files;
    each stops after ten failures). A pull request runs the `gate.py check --tests-only` selection instead (the `quick` job):
    `pytest -q -n auto --dist worksteal -m "not network and not slow_oracle" --cov`. Changed lines of
    product source must be 85% covered (`[tool.diff_cover]`); the global figure is reported, not gated.
    The `quant` job adds `-m slow_oracle` only when a quant source module changed; the mutation gate runs weekly.
    Every job and tier: [checks](../checks.md).
  - `network` tests never run in CI.
- `gate_select.py` always runs `tests/bias_guards`, `tests/oracles` and `tests/acceptance`, plus changed
  test files, test files that import a changed package or app module directly or through others (grimp
  import graph), and last failures (each id cut back to `file::function`, kept only while its file still
  defines it: a renamed parametrised case makes pytest refuse the run). A changed script or test
  helper, or any change when grimp fails (with a note), maps by a text search of test imports.
  Importers join nearest first while their seconds in `scripts/gate_test_durations.json` (unmeasured:
  the median) fit `SELECTION_BUDGET_SECONDS` (2400); a note counts files left to the full run. A changed
  `conftest.py` is left to the full run. It also always runs fast whole-repository rules (for example
  `tests/unit/test_context_names_exist.py`: context pages name only what exists), and the guard, golden and drift
  tests that read files they do not import (the list is `ALWAYS` in `gate_select.py`).
  Every test runs in the merge queue and nightly on main.
- Keep fixes in the test file for the behaviour they cover. New test filenames must avoid `fixups` and numbered suffixes.
- A new file's name decides its tier: `tests/_tiers.py` moves files with listed prefixes out of
  the fast local tier. Never add the `platform` marker by hand.
- Run one file: `uv run pytest -q tests/unit/test_x.py`; the fast check:
  `uv run python scripts/gate.py check`; the fast tier: `uv run python scripts/gate.py check --all`;
  bias guards: `uv run pytest -q -m bias_guard`; smoke:
  `uv run python scripts/run_owned_test.py --timeout 900 -- uv run pytest -q -m smoke -n 0`.

## Bias guards

- Every data or strategy unit gets a future-poison test marked `@pytest.mark.bias_guard`.
  [research integrity § Point-in-time reads](research-integrity.md#point-in-time-reads).
- The template is `tests/bias_guards/test_future_poison_pattern.py`: poisoning data after the cutoff must
  leave every output up to the cutoff identical, and must change at least one later output, or the guard
  has no discriminating power.
- The hardened form (`tests/bias_guards/test_poison_variants.py`) adds non-finite poison that must fail
  loud, and a must-fail leaky twin (a deliberately non-causal version) that the same predicate must reject.
- A guard over an isolated worker skips where the worker is not installed and runs in that worker's
  CI job (`test_afml_labels_future_poison.py` in `afml-worker`).
- The marker comes from `pytestmark` in each module, not from the directory: an unmarked file in
  `tests/bias_guards/` is skipped by `pytest -m bias_guard`. Guards may live elsewhere if marked
  (`tests/unit/test_rules_bias_guard.py`).

## Oracles

- `oracle` marks fast metamorphic and differential checks; `slow_oracle` marks known-truth calibration and
  coverage oracles. Every module in `tests/oracles/` carries one of the two.
- Slow oracles run in CI on a quant-source change and every night, or locally with `uv run pytest -q -m slow_oracle`.

## Protected and hidden tests

- `tests/unit/test_claude_harness_*.py`, `tests/bias_guards/**` and `tests/oracles/**` are protected control
  plane: change them only in a reviewed pull request. No hook blocks these edits; review does.
- The path `tests/holdout/` does not exist. Its guards remain: `.claude/settings.json`
  denies Read, Edit and Write on `tests/holdout/**`, and `scripts/claude_hooks.py` blocks file tools on any
  path containing `tests/holdout`. Never create, read or shell-write that path.
- There is no hidden test suite ([ADR-0041](../../adr/0041-no-hidden-test-suite.md)). The 17 tests in
  `tests/acceptance/` (`test_acceptance_*.py`, no marker) are ordinary visible tests in the fast tier and in
  every `gate.py check`; anyone may read and extend them (`tests/acceptance/README.md`).
- The research final holdout (`tests/integration/test_backtest_holdout_cli.py`)
  is a different thing: an owner-authority research control that agents are denied.

## Page budget

- `tests/unit/test_reference_page_budget.py` holds each `docs/reference/` page to the byte budget in
  [documentation § Document lifecycle](documentation.md#document-lifecycle). `gate_select.py` always runs it.

## Owned test processes

- A Linux test whose spawned descendants can outlive their parent must use
  `@pytest.mark.usefixtures("owned_test_process")` before spawning. The fixture fails setup unless the run
  is owned by `scripts/run_owned_test.py` (an `ALPHA_TEST_OWNER` identity matching a live ancestor).
- `gate.py` wraps every `uv run pytest` in that owner on Linux. By hand:
  `uv run python scripts/run_owned_test.py -- uv run pytest <selection>`.
- Add each such node id to `ORPHAN_NODES` in `tests/unit/test_gate_process_supervisor.py`. Ordinary
  subprocess tests, tests whose parents reap their own children, and tests of the wrapper do not need it.
- Never install the reaping loop inside pytest or the application; only the dedicated owner process reaps.

## Quant sweeps

- The quant tier is `gate.py::matches_quant`: every `.py` under `packages/alpha-validation/src/` and
  `packages/alpha-research/src/`, plus package source files whose name contains dsr, psr, pbo, deflated,
  bootstrap, reality_check, spa, montecarlo, walkforward, cpcv, multiple_testing or overfitting.
  [engineering § Quant tier](engineering.md#quant-tier).
- `gate.py mutate`: mutmut per module in a staged tree. Kill rate = killed / (total - skipped); a module
  passes when rate + 0.005 >= min(0.90, its floor in `.claude/mutation-baseline.json`). `--write-baseline`
  changes are reviewed in the pull request.
- A module the gate cannot measure (mutmut missing, a staging fault, no stats, zero mutants, a requested
  path that is not a quant module) is `unavailable:<cause>`. The `backend-quant` step (the pull-request
  `quant` job, and local `gate.py component backend`) runs `gate.py mutate --require-measured`, so there
  "unavailable" fails and prints the module and the cause: a guard that cannot run never passes. Without
  the flag (a plain local `gate.py mutate`, the weekly sweep) it is only reported.
- The weekly exhaustive sweep (`.github/workflows/mutation-weekly.yml`, owner-selected cadence) runs frozen,
  deterministic mutant fragments in at most eight isolated jobs of two mutmut workers each and aggregates
  them exactly; `timeout` and `no_tests` mutants are never counted as kills. Its scores are report-only, and the
  0.90 minimum, 0.005 tolerance and baseline floors stay as above.
- The staged tree runs mutmut 3 with `process_isolation = "forkserver"`. Its default fork mode runs the
  suite in mutmut's own process, which starts Polars' thread pool there; every forked mutant that then
  calls Polars waits forever, so such mutants were timeouts that measured nothing (run 43483950887:
  2,983 of 15,066 `alpha_research` mutants). The staged tree also carries `docs/` and all of `scripts/`
  so tests reading them run; a test that still fails only in staging is excluded, recorded in the
  report and printed in the job log, and a failing sweep job prints its error and log tails.
  The clean run before mutmut repeats with its exclusions applied (at most four times): ignoring one
  test file can break a test that imported it, and only the next clean run shows that.
- `gate.py semgrep`: fail-closed Semgrep through `scripts/semgrep_runner.py`, which pins `SEMGREP_VERSION` and
  checks the installed version before every scan, with `.semgrep/alpha.yml` over
  `packages`, `apps`, `scripts` and `tests` (`--changed` for changed files). Rules ban silent `except: pass`,
  negative shifts, wall-clock reads in packages, unseeded RNG, pandas outside sanctioned edges, literal
  float equality, bare `# type: ignore` and reasonless skips.
- `gate.py determinism`: runs every `tests/**/test_*determinism*.py`, `*identity*` and `*golden*` file twice,
  with `PYTHONHASHSEED=0 TZ=UTC` and `PYTHONHASHSEED=31337 TZ=Pacific/Kiritimati` (`OMP_NUM_THREADS=1`).
  Name a byte-stability test with one of those words or the sweep never sees it.
- `gate.py raise-cov`: lists `raise` lines in quant modules that the unit, oracle and bias-guard tests never
  reach. Nightly runs it report-only (no `--fail`).
- `.github/workflows/nightly.yml` runs the whole-repo Semgrep, determinism and raise-cov sweeps and every slow
  oracle; its `backend-tests-full` job runs the whole root test suite unsharded on main (the full
  post-merge check). CI's `static` job runs Semgrep over the whole repo on every pull request.
- `gate.py lint-harness` fails when a deny rule is removed, a hook is unwired, the coverage `fail_under` drops,
  strict markers are off, quant-module `# noqa` / `# type: ignore` counts grow, or CI pytest uses `-x` or
  `--maxfail`. [engineering § Checks and commits](engineering.md#checks-and-commits). That last rule reads
  `ci.yml` only. The test shard's `--maxfail=10` comes from `gate_components.py` and is the one approved
  exception ([checks § How to change it](../checks.md#how-to-change-it)).
