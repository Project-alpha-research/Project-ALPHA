# Product refactor: why, target, order and state

The one page for the product refactor; the build team does every step as an order.

## Why we refactor

AI agents build all of ALPHA. They fail in known ways on big, flat code:

| What the code has | How a builder fails |
|---|---|
| Files over 800 lines | It cannot read the file whole. Orders conflict there. |
| 246 flat modules in `alpha_cli` | It finds a domain only by grep. It misses a registration a test enforces. |
| One helper copied in many files (`_canonical`, `_sha`) | It fixes one copy; the others keep the fault. |
| Tests that patch `module.name` | It moves a function; the patch stops working, the test may still pass. |
| Plans that store numbers | It follows a stale plan that names deleted files. |
| Approval bindings that find files by flat name | It cannot move a bound file into a folder. |

Owner direction, 2026-11-26: refactor the whole product through the team, so AI agents can find, change and extend it.

## Target shape

| Rule | Target | Enforced by |
|---|---|---|
| File size | at most 800 lines | `tests/unit/test_code_size.py` (today 1,500; order code-size-strict-limits sets 800) |
| Function size | at most 80 lines | the same test (today 150) |
| Old offenders | recorded once; the list only shrinks | [size baseline](../../../tests/fixtures/code-size-baseline.json), `test_code_size_baseline_true_up.py` |
| Imports | one layered graph | `uv run lint-imports`; [§ Import layers](../../reference/invariants/engineering.md#import-layers) |
| Helpers | one home each | semgrep; [§ One home per helper](../../reference/invariants/engineering.md#one-home-per-helper) |
| File purpose | its first docstring or comment line says what it holds | `fs.py map` prints it |

| Workspace | End state |
|---|---|
| `packages/alpha-core` | Domain values and errors; one home for canonical JSON, file hashes and atomic writes. |
| `apps/alpha-cli` | Commands and composition; jobs in `job_store.py`, data home in `home_db.py`; folders by domain (an ADR sets them). |
| other `packages/*`, `workers/*`, `scripts` | The same jobs; big files split by pure moves into sibling files. |

## Phases and the critical path

| Phase | Goal | State |
|---|---|---|
| 0 Rails | size baseline, command registry test, layer fences, folder notes | done |
| 1 Removal | `control_store.py` is gone; the rest of the research-case machinery deleted | in progress |
| 2 Dead code, copies | unused code deleted; one home per helper | in progress |
| 3 Splits | every file under 800 lines, then long functions | in progress |
| 4 Folders and layers | `alpha_cli` by domain; a layers contract inside it | not started |
| 5 Frontend | dead exports gone; `index.css` split | in progress |
| 6 Map | task routes, code maps and plans true | in progress |

1. Phase 1 first ([owner decisions, 2026-11-23](../../reference/project/owner-decisions-6.md#2026-11-23-remove-the-old-research-case-machinery-export-first)).
   It deletes 11 of the 26 files over 800 lines; a split of them is wasted work.
2. Phase 1 ends the flat-name bindings (native-binding-gone, done; research-commands-gone, done); Phase 4 waits for both.
3. A Phase 3 split runs beside Phase 1 only if removed code neither binds nor imports its file:
   `_runner.py` waited for control-store-gone (done).
4. Phase 4 starts with the folder ADR; control-store-gone, which it waited for, is done.

The critical path ran through `control_store.py`, which is deleted. These orders cleared its imports:

| Order | Removes the import from |
|---|---|
| research-commands-gone (done) | `research_cmds.py`, `_research_cmd_parts.py`, `local_pdf_cmds.py`; deletes `research_stage_completion.py` (only `research_cmds.py` imports it) |
| research-helpers-gone (done) | `research_study_status.py` |
| jobs-without-projects, job-tests-use-job-store | `jobs_cmds.py`, `literature_call.py`, the kept job tests |
| control-store-gone (done) | the store, its schema, `_ml_observation_store.py` |

## Current state

Measured at commit `43c8148c`, 2026-11-30: in a checkout of it each command prints the value.
The commands win over the numbers.

| Reading | Value | Command |
|---|---|---|
| Python lines outside tests | 220,348 | 1 |
| Source files over 800 lines (Python, TypeScript, CSS) | 26 | 2 |
| Python functions over 80 lines | 326 | 3 |
| Top-level modules in `alpha_cli` | 246 | 4 |

```sh
git grep -c '' HEAD -- '*.py' | grep -v -e tests/ -e e2e/ | awk -F: '{s += $3} END {print s}'  # 1
git grep -c '' HEAD -- '*.py' '*.ts' '*.tsx' '*.css' \
  | grep -v -e tests/ -e e2e/ -e '\.test\.' -e /generated. | awk -F: '$3 > 800' | wc -l  # 2
uv run python -c "from tests.unit.test_code_size import measure_tree; print(sum(n > 80 for n in measure_tree()[1].values()))"  # 3
ls apps/alpha-cli/src/alpha_cli/*.py | wc -l  # 4
```

Of the 26: Phase 1 deletes 11; open split orders cover 12, but leave `model_gateway.py` and
`index.css` over 800. New orders take those two and `crypto_crowding.py` under 800.
`figures/render.py` gets no split order: it stays at about 900 lines by the owner's choice of 2026-11-30.
`gate.py` has no pure move yet: a test runs it with `python -I`, which finds no sibling module.

## Rules for every refactor change

1. One order: one outcome, about 400 changed lines. A pure move may move about 380 lines.
   Its proof is the name map (old and new module of each name) and no behaviour change.
2. Protected files change by pure moves only (no logic, prompt, memory or guard change). The owner
   approved these on 2026-11-26: Qlib `real.py`, `tabular_adapters.py`; RD-Agent `research_memory.py`,
   `model_gateway.py`, `alpha_factor_judge.py`, `factor_loop_launch.py`, `discussion.py`;
   `crypto_crowding.py`, `figures/render.py`; `gate.py`, `gate_preflight.py`, `harness_quant.py`.
   Since 2026-11-28 it also covers the new files a split makes and import lines in guarded worker files.
3. Point importers and test patches at the new module; no re-export shim. A patch works only where
   the code looks the name up. An importer that may not change keeps an explicit `import x as x`.
4. Never split a file that an open order deletes.
5. Make the map true in the same change: `git grep` each moved or deleted name and fix every page.
   The names test and `gate.py check` catch the pages in their scope.
6. A shrink lowers its size-baseline entry; a deletion removes it. Lowering has a standing owner yes.
   Never add or raise an entry.
7. Tests of removed code go with it, also a guard that exists only for it (owner yes, 2026-11-26).
   Tests of kept code stay and pass unchanged.
8. Never change a research-integrity guard, an oracle, a bias guard or a baseline file without the
   owner's yes for that file ([protected tests](../../reference/invariants/research-integrity.md#protected-and-hidden-tests)).
9. Bytes under `packages/alpha-research/src` and `packages/alpha-validation/src` feed hashes and the
   quant tier: no cosmetic edits ([§ Hash-bound source bytes](../../reference/invariants/engineering.md#hash-bound-source-bytes)).
10. Pinned files never move: `_gauntlet.py`, `_mcpt.py`, `_synth.py`, `chart_cmds.py` (owner, 2026-11-26),
    and `rdagent_factor_eval.py`, a `-m` target that guarded RD-Agent worker files name.

## How to find your next step

1. Take an open order on the build team's board whose `after` orders have landed.
2. Find the code: `uv run python scripts/fs.py map <workspace> --find <words>`.
3. Read the plan for the topic. Run the commands it names; a number in a plan is history.
   - The old control store (done, history only): [control-store-split.md](control-store-split.md).
   - Folders in `alpha_cli`: [alpha-cli-subpackages.md](alpha-cli-subpackages.md), Phase 4; waits for the folder ADR.
   - Long functions: [oversized-functions.md](oversized-functions.md), Phase 3.
   - Helper copies: [canonical-json-helper-consolidation.md](canonical-json-helper-consolidation.md), Phase 2.
   - `type: ignore` comments: [type-ignore-reduction.md](type-ignore-reduction.md), open.
