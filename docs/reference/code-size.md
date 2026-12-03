---
owner: engineering standards
sources:
  - pyproject.toml
  - tests/fixtures/code-size-baseline.json
  - tests/unit/test_code_size.py
  - apps/alpha-web/frontend/.oxlintrc.json
---

# Code size and readability

Split by heading from [engineering § Code size](invariants/engineering.md#code-size) to keep that
page in its byte budget.

## Code size

- No product source file (`packages`, `apps`, `workers`, `tools`, `scripts`; tests are not
  measured) over 800 lines, and no function over 80 lines (`def` line to last line), so an
  agent can hold any file or function in its head (owner decision, 2026-11-28).
- Longer files and functions that already existed are the entries in
  `tests/fixtures/code-size-baseline.json`. Each entry caps its code at its recorded size. A shrink
  lowers its entry and a deletion removes it, in the same change
  (`tests/unit/test_code_size_baseline_true_up.py`). Code that grows past its entry fails. An entry
  raised since `origin/main` fails, and so does an added one; split the code instead. Two additions
  pass. Code already over its cap at the merge base may be recorded at no larger size; on a green
  `main` every such item is recorded. A pure move may take an entry to a new key of its kind: the
  old key goes in the same change, the code is identical (equal `ast.dump`; a file may change only
  its imports) and the size does not grow. Same-name definitions
  (a property setter) are measured separately as `name#2`. Enforced by `tests/unit/test_code_size.py`.

## Readability (complexipy)

- No product function (`packages`, `apps`, `workers`, `scripts`; tests and vendored code are not
  measured) over cognitive complexity 60, measured by complexipy with `[tool.complexipy]` in
  `pyproject.toml`. 60 is a first rung, not the end: lowering it is a separate owner-approved step,
  split by scan path because the snapshot grows (owner decision, 2026-11-28). Cognitive complexity
  is not ruff's cyclomatic C901.
- The functions over 60 on 2026-12-01 that still exist are in `complexipy-snapshot.json`. The tool passes them
  while they get no worse and fails a new function over 60, a recorded one that got more complex,
  and one over 60 that moved or was renamed. Re-record (`complexipy --snapshot-create`) only with
  an owner yes; the config never sets `snapshot-create`.
- The snapshot only shrinks: compared with `origin/main` no entry is added or raised; only a pure
  move (same function name, same complexity, the old entry removed) may take a new key. Enforced by
  `tests/unit/test_complexipy_snapshot.py`.

## Frontend size and complexity (oxlint)

- The frontend lint (`npm run lint`: oxlint with `apps/alpha-web/frontend/.oxlintrc.json`, over the
  whole frontend folder, tests and browser specs included) fails a file over 800 lines, a function
  over 80 lines, cyclomatic complexity over 15, more than 8 parameters, blocks nested deeper than 4,
  an import cycle and an explicit `any`. Each is an error: the gate runs the lint with
  `--deny-warnings`, so a warning fails as well.
- The hits on 2026-12-01 (complexity in 40 files, function length in 51, file length in 1, `any`
  in 1) are recorded per file: one `overrides` entry per rule lists its files, sorted, and switches
  that rule off for those files only, so a listed file is not checked for that rule at all. The
  lists only shrink: a listed file with no hit fails, so a fixed file must leave its list.
  Enforced by `lintLimits.test.ts` in the frontend's `src`.
