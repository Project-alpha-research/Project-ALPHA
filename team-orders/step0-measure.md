# Step 0 measurement (origin/main 5282088c, ruff 0.15.17 from Project-ALPHA/.venv, scratch worktree, removed after)

Method: `ruff check --isolated --target-version py312 --line-length 100`, excluding the vendored Kronos tree and the frontend (the repo's own extend-exclude), `--select <rules>` with `--config lint.mccabe.max-complexity=15 lint.pylint.max-args=8 lint.pylint.max-statements=80`. PLC2701 run separately with `--preview`. "hash" = packages/alpha-research/src, packages/alpha-validation/src, alpha_data pipeline.py/snapshot.py/adapters/tiingo_adapter.py. "pinned" = _gauntlet.py, _mcpt.py, _synth.py, chart_cmds.py and 43 .py files that grep positive for "neurotrader". Raw output: tmp/scratch/std0-out/*.json.

## Per rule (all of repo incl. tests)
| Rule | Limit | Hits | Files | Worst value | hash | pinned | workers/ | in tests | Non-test hits (files) |
|---|---|---|---|---|---|---|---|---|---|
| C901 | 15 | 116 | 79 | 58 | 4 | 3 | 15 | 2 | 114 |
| PLR0913 | 8 | 167 | 104 | 35 | 7 | 3 | 3 | 11 | 156 |
| PLR0912 | 12 (default) | 190 | 113 | 55 | 8 | 5 | 22 | 6 | 184 |
| PLR0915 | 80 | 34 | 27 | 151 | 1 | 0 | 6 | 7 | 27 |
| BLE001 | - | 60 | 28 | - | 1 | 0 | 16 | 12 | 48 (23) |
| S101 | - | 25,192 | 1,040 | - | 8 | 181 | 652 | 24,435 | product only: 168 (56 files); of these 63 workers/rdagent |
| ANN401 | - | 1,644 | 355 | - | 10 | 1 | 307 | 983 | 583 product (155 files) |
| PLW0603 | - | 6 | 4 | - | 0 | 0 | 1 | 0 | 6 |
| SLF001 | - | 1,190 | 226 | - | 0 | 0 | 82 | 923 | 215 product (52 files) |
| PLC2701 (preview) | - | 1,345 | 402 | - | 1 | 3 | 38 | 1,295 | 16 product (12 files) |
| TRY002 | - | 0 | 0 | - | 0 | 0 | 0 | 0 | 0 |
| TRY003 | - | 7,448 | 684 | - | 820 | 247 | 583 | 306 | 7,093 (546 files): far too noisy, do not turn on |

S101 "product only" = path not under tests/, not /tests/, not test_*.py, not conftest.py (workers have their own tests/ folders: they are the 652 vs 63 gap). S101 product by unit: workers/rdagent 63, alpha-cli 53, alpha-data 42, alpha-research 4 (hash), alpha-backtest 2, scripts 2, alpha-web 1, alpha-strategies 1. S101 "pinned" 181 is mostly tests of neurotrader files.

Ruff defaults (no config): max-complexity 10 -> C901 374 hits; max-args 5 -> PLR0913 572; max-branches 12 -> PLR0912 190; max-statements 50 -> PLR0915 163. At the strict limits the counts are the table above. PLR0912 at max-branches 15: 99 hits; at 20: 45. The owner did not set a branch limit; ask or use 12 (ruff default) and list it under needs_owner.
PLR0915 counts statements, not lines. It is a proxy for the 80-line rule, not the same: 34 hits at 80 statements vs 348 functions over 80 lines. The line limit still comes from tests/unit/test_code_size.py. Recommend PLR0915 at max-statements 50 later only if the owner wants it; at 80 it is almost redundant with C901 + the size test.
PLC2701 needs `preview = true` or `lint.explicit-preview-rules = true` plus selecting it. Not stable in 0.15.17 ("Selection has no effect because preview is not enabled"). Product-only hits are small (16) but the rule then flags 1,295 test hits, so it needs a tests/** ignore.

## Per unit: hits/files  (rule columns)
| unit | C901 | PLR0913 | PLR0912 | PLR0915 | BLE001 | S101 (all) | ANN401 | SLF001 | PLW0603 |
|---|---|---|---|---|---|---|---|---|---|
| apps/alpha-cli | 62/37 | 116/64 | 108/57 | 13/9 | 29/11 | 53/30 | 218/99 | 127/31 | 1/1 |
| apps/alpha-mcp | 1/1 | 2/2 | 1/1 | 0 | 0 | 0 | 34/3 | 2/2 | 0 |
| apps/alpha-web | 1/1 | 1/1 | 3/3 | 0 | 0 | 1/1 | 55/12 | 40/7 | 4/2 |
| packages/alpha-backtest | 1/1 | 1/1 | 2/1 | 1/1 | 0 | 2/2 | 3/1 | 0 | 0 |
| packages/alpha-core | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| packages/alpha-data | 15/8 | 14/8 | 20/10 | 4/3 | 0 | 42/12 | 14/4 | 0 | 0 |
| packages/alpha-forecast | 0 | 1/1 | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 |
| packages/alpha-patterns | 3/3 | 6/3 | 6/6 | 0 | 0 | 0 | 0 | 0 | 0 |
| packages/alpha-research | 3/2 | 3/2 | 5/2 | 1/1 | 0 | 4/3 | 1/1 | 0 | 0 |
| packages/alpha-strategies | 3/2 | 7/7 | 4/2 | 0 | 0 | 1/1 | 1/1 | 0 | 0 |
| packages/alpha-study | 0 | 0 | 1/1 | 0 | 0 | 0 | 7/2 | 0 | 0 |
| packages/alpha-validation | 0 | 2/2 | 1/1 | 0 | 1/1 | 0 | 6/4 | 0 | 0 |
| scripts | 10/9 | 0 | 11/8 | 2/2 | 1/1 | 2/2 | 14/8 | 16/5 | 0 |
| tests | 2/2 | 11/10 | 6/6 | 7/6 | 12/5 | 24,435/954 | 983/194 | 923/168 | 0 |
| workers/afml | 0 | 1/1 | 0 | 0 | 1/1 | 132/7 | 7/2 | 1/1 | 0 |
| workers/literature | 1/1 | 1/1 | 1/1 | 0 | 2/1 | 110/8 | 0 | 2/1 | 0 |
| workers/qlib | 6/6 | 0 | 6/5 | 5/4 | 2/2 | 347/15 | 122/10 | 50/5 | 1/1 |
| workers/rdagent | 8/6 | 1/1 | 15/9 | 1/1 | 11/5 | 63/5 | 178/13 | 29/6 | 0 |
| .claude | 0 | 0 | 0 | 0 | 1/1 | 0 | 0 | 0 | 0 |
(alpha-mcp, alpha-core have no other hits. workers/* S101 and ANN401 counts include their own tests/ folders.)

## Files in the hash/pinned set (these can only be recorded by per-file-ignores in pyproject.toml)
- C901 hash: alpha_data/pipeline.py, alpha_research/gate_packet.py, weekly_diagnostic.py. pinned: alpha_cli/chart_cmds.py, alpha_patterns/harmonics.py, market_structure.py.
- PLR0913 hash: alpha_data/adapters/tiingo_adapter.py, snapshot.py, alpha_research/boundary.py, power.py, alpha_validation/montecarlo.py, native_tearsheet.py. pinned: alpha_cli/_gauntlet.py, _synth.py.
- PLR0912 hash: tiingo_adapter.py, pipeline.py, gate_packet.py, weekly_diagnostic.py, alpha_validation/path_montecarlo.py. pinned: chart_cmds.py, alpha_patterns/flags.py, harmonics.py, head_shoulders.py, market_structure.py.
- PLR0915 hash: alpha_research/gate_packet.py. pinned: none.
- BLE001 hash: alpha_validation/regimes.py. pinned: none.
- S101 (product) hash: alpha_data/pipeline.py, alpha_research/figures/render.py, pip_miner.py (also neurotrader-positive), topology.py.
- ANN401 hash: tiingo_adapter.py, alpha_research/figures/render.py, alpha_validation/attribution.py, factor_attribution.py, regimes.py, tearsheet.py. pinned: chart_cmds.py.
- PLW0603, SLF001: none in hash or pinned files.
(package paths shortened: all under packages/<pkg>/src/<module>/ ; apps/alpha-cli/src/alpha_cli/ for the cli files.)

## Sizing the noqa orders (hits outside hash/pinned files, all units incl. tests)
Step-1 four rules together: 476 hits in 185 files. By rule: C901 109/73 files, PLR0913 157/96, PLR0912 177/103, PLR0915 33/26. Each --add-noqa hit is one changed line, so the four rules fit about 476 comment lines: split into two orders (alpha-cli vs everything else) or per rule. By unit (C901+PLR0913+PLR0912+PLR0915 approx): alpha-cli about 295, workers about 45, alpha-data about 48, scripts about 23, strategies 14, patterns 9, tests about 26, others few.
Alternative that is cheaper: for tests/** put per-file-ignores globs for PLR*, C901, ANN401, SLF001, PLC2701, BLE001 (tests may be loose; only S101 is already named in the plan). That removes about 983 ANN401 and 923 SLF001 test hits at no line change. This is a design choice: list under needs_owner.
BLE001: 59 hits in 27 files (alpha-cli 29, rdagent 11, tests 12); S101 product: 160 non-hash/pinned hits in 52 files (rdagent 63, alpha-cli 53, alpha-data 38); ANN401: 1,633 hits in 348 files (983 in tests): by package split needed, or do not turn on repo-wide (the plan puts ANN401 under mypy/basedpyright, not a step). Existing in-repo noqa count in quant packages: harness_metrics counts "# noqa" + "# type: ignore" in alpha-validation/src and alpha-research/src, baseline quant_suppressions = 5.
E501 note: ruff ignores a trailing pragma comment when measuring line length, so an appended `# noqa: X` does not create E501; the order's acceptance check should still run `ruff check` on the result.

## Size test (tests/unit/test_code_size.py), reused logic via a stub-pytest python snippet (pytest not run)
- Counts: tracked *.py under roots packages, apps, workers, tools, scripts; skips any path with a `tests`/`test` folder and conftest.py. File lines = len(source.splitlines()). Function size = end_lineno - lineno + 1 (decorators excluded), nested functions and methods each counted; repeated qualified names get `#2`, `#3`.
- Product files measured 842, functions 7,283.
- Limits today: FILE_LIMIT 1500, FUNCTION_LIMIT 150 -> 6 files over, 75 functions over (43 files hold one). Baseline holds exactly those: files 6 entries (max 13,703), functions 75 entries (max 394).
- At strict 800 / 80: 31 files over (25 NOT in baseline); 348 functions over (273 NOT in baseline); 187 files hold a long function.
  By unit, functions over 80: alpha-cli 238, rdagent 23, alpha-data 18, alpha-web 12, scripts 17, qlib 10, alpha-research 8, alpha-patterns 6, others 1-3. Files over 800: alpha-cli 16, alpha-research 4, rdagent 4, alpha-web 2, alpha-data 2, strategies 1, scripts 1, qlib 1.
  Hash-bound among them: 4 files over 800 (alpha_research boundary.py, crypto_crowding.py, figures/render.py, gate_packet.py), 13 functions over 80; pinned files: 0 files, 4 functions.
- Baseline shape: `{"files": {path: int}, "functions": {"path::Qualified.name[#n]": int}}`, only those two keys, whole positive ints. Entry is a ceiling.
- The test's own guards block the strict-limit recording: (a) `test_no_new_*_over_the_limit` fails for any over-limit name not in the baseline; (b) `test_baseline_never_grows_against_main` and `baseline_growth()` fail when an entry is ADDED or RAISED against the merge base with origin/main; (c) `test_baseline_entries_are_ceilings` uses `max(previous, limit)`. So lowering FILE_LIMIT/FUNCTION_LIMIT to 800/80 AND adding the 25 file + 273 function entries cannot pass test (b) unless (b) is told to accept additions in the one recording change. That is a loosening of a test guard and needs the owner's explicit yes (the standing yes covers lowering entries only). The recording order must be a single order that (1) lowers the two constants, (2) adds the 298 new entries at current size, (3) lets baseline_growth allow additions only for names whose current size is <= old limit (1500 / 150) i.e. previously unrecorded names that were legal under the old limit, keeping every other add/raise an error. That keeps the guard strict for anything that was over the old limit. Size: about 298 JSON lines + about 20 test lines: fits one order.

## scripts/gate.py guard for coverage (copy this shape)
- `harness_metrics(root)` (line 177) builds a dict of numbers: regex on pyproject.toml `^fail_under\s*=\s*(\d+)` -> `coverage_fail_under`; `--strict-markers` substring -> `strict_markers`; counts of `# noqa` + `# type: ignore` under alpha-validation/src and alpha-research/src -> `quant_suppressions`.
- `lint_harness(root)` (line 209) reads `.claude/harness-baseline.json` (BASELINE_FILE), calls harness_metrics, and appends a problem string when: `current["coverage_fail_under"] < int(baseline.get("coverage_fail_under", 0))` -> "coverage fail_under lowered: A -> B"; suppressions grew. Returns a list of strings; empty = ok.
- The baseline JSON is validated by `HarnessBaseline` in scripts/harness_models.py (pydantic, `extra="forbid"`), written by `gate.py baseline` (`write_baseline`). Tests: tests/unit/test_gate_components.py, test_gate_preflight.py, test_claude_harness_gate.py use lint_harness.
- PROBLEM for the plan: adding new keys to the baseline means editing .claude/harness-baseline.json and harness_models.py; the baseline json is on the do-not-touch list. RECOMMENDED copy: hard-code the strict ceilings as constants in gate.py (`RUFF_LIMIT_CEILINGS = {"max-complexity": 15, "max-args": 8, "max-statements": 80}`), have harness_metrics read the four numbers from pyproject.toml (use tomllib, or a regex like fail_under), and have lint_harness fail when a configured value is ABOVE the constant or the setting is missing, with message "ruff max-complexity raised: 15 -> N". No baseline file edit, no schema edit; the schema_version-2 baseline is untouched. The same constants make "the limits are the strict values" literal: a limit of 97 fails the gate at once.
- Also note `ruff check .` is the gate line (gate.py 311), so new rules in pyproject are enforced by the existing gate with no gate.py change; gate.py is only needed for the "may not loosen" guard.

## Findings that change the plan
1. Plan said "BLE001: 90 today": measured 60 (ruff skips handlers that re-raise or log). S101 144 -> 168 product. The plan's "233 over CC 20" and "127 over 8 args" differ from ruff: C901 at 15 is 116, PLR0913 at 8 is 167.
2. Existing pyproject per-file-ignores already carries RUF100 ignores for the alpha_research tree and the three alpha_data files; the new per-file-ignores entries go next to them.
3. TRY003 (7,448) and TRY002 (0) are not worth switching on. PLR0917 not available (preview before 0.16).
4. The std-wt folder tmp/scratch/std-wt is somebody else's old checkout (commit 634aa942); I used tmp/scratch/std0-wt and removed it.
