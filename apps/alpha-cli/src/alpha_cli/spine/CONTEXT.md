---
owner: command line application
sources:
  - apps/alpha-cli/src/alpha_cli/spine/**
---

# alpha-cli spine folder
## Purpose
The spine holds the rule test from start to end. It runs the test, writes its run folder and ledger row, and builds the
reading. It also holds the honesty checks, the trial ledger, idea cards, Setup Lab (`setup_*`), the reserved-period
confirmation (`confirm`, `confirm_run`, `reserve`) and the library (`library*`, `papers`). About half of its modules
read or write files or run the engine. `reading`, `book` and the `check*` modules are pure.

## Read first
| Read | Section | When |
|---|---|---|
| [research integrity](../../../../../docs/reference/invariants/research-integrity.md) | Point-in-time reads | always |
| [command line runs](../../../../../docs/reference/invariants/cli-runs.md) | General rule trials | a change to the reading or the book |
| [trial counting](../../../../../docs/reference/invariants/cli-trial-count.md) | Rule-test counting | a change to `ledger`, `deflation` or the try count |
| [alpha-cli README](../../../README.md) | Code map | finding a module |

## How to change it
- Find a module: `uv run python scripts/fs.py map apps/alpha-cli --find WORDS`.
- Check: `uv run python scripts/gate.py check`.

## Outputs
- Tests in `tests/unit/`. Many start `test_<module>_`, some start `test_spine_<module>`, and some modules have only a
  topic test. Find a module's tests: `git grep -l <module> -- tests/`.
