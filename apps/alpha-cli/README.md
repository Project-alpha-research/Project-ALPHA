---
owner: command line application
sources:
  - apps/alpha-cli/src/**
  - apps/alpha-cli/pyproject.toml
---

# alpha-cli: code map and change loop

Where things are in the `alpha` command line, and how a change to it is checked. The routing page is [CONTEXT.md](CONTEXT.md).

## Code map

The `alpha` CLI composes data, strategies, the engine, validation, research and models, and owns the SQLite file of the data home (durable jobs and the reserved-period slots). It may import every package below it; nothing but the surfaces' public seams may import it, and the web app and MCP server call it as a subprocess
for actions. Their reads and job-lease reservation import named `alpha_cli` modules in process.
It must never grant authority the owner did not give, and never route live capital.

Code: `apps/alpha-cli/src/alpha_cli/` (`_<name>.py` = private helper; `*_cmds.py` = command group, wired in `main.py`).
The module list is made from the code, never written here: `uv run python scripts/fs.py map apps/alpha-cli [--find WORDS]`
prints each module's path, line count and docstring line. Many tests in `tests/unit/` start with the module's name. Spine tests may start `test_spine_`, and some modules have only a topic test. Find a module's tests: `git grep -l <module> -- tests/`.
Folder notes: [spine/CONTEXT.md](src/alpha_cli/spine/CONTEXT.md), [toolbox/CONTEXT.md](src/alpha_cli/toolbox/CONTEXT.md),
[figures/CONTEXT.md](src/alpha_cli/figures/CONTEXT.md).

- Forward follow (`follow_*`) writes only `<home>/forward/`; no research module may import it. Nightly steps run real commands in child processes.
- Idea cards live under `<home>/ideas/`; the spec link is in no identity. Published: `research/library/published/`; private notes: `<home>/library/private/`.
- The research-case removal is done (owner decision 2026-11-23; [ADR-0058](../../docs/adr/0058-alpha-cli-folders.md)). Four `research_*` modules stay in use: `research_analysis_plan` and `research_protocols` at the top level, and `research_crypto_data` and `research_crypto_strategy` for `crypto/`. `ml_progress` keeps its own time file.
- Rule-test reading text is built in `spine/reading`, `spine/report_plain`, `spine/report_readings`, `spine/tries` and `spine/owner_reading`. The commands `test_cmds`, `results_cmds` (with `results_summary`), `report_cmds`, `validate_cmds`, `ledger_cmds`, `next_cmds` and `nightly_run` print it. `spine/reading` and `spine/book` are pure: they open no file and run no engine.

Many integration tests in `tests/integration/` use the same prefixes. Shared helpers live once: `_cli_json` (JSON emit and
option parsing) and `alpha_core.atomic` (atomic file writes);
do not add a private copy.

- Check: `uv run python scripts/gate.py check`. Engine imports stay lazy; `import alpha_cli` stays light (`test_public_seams.py`).
  RD-Agent: thirds, ties, gaps `_rdagent_membership`; identity, rescaling `_rdagent_identity`; inference `_rdagent_{stats,twins}`; `_rdagent_stability`.
- [Rule-test periods](../../research/tools/rule-test.md) · [Data health](../../research/tools/data-health.md)
  · [Tools](../../docs/reference/project/components/toolbox.md): market, risk, trades, costs, intervals.
- Setup trades report percent and stop-risk returns. [RD-Agent journeys](../../research/tools/rdagent-journey.md) and proposals explain verdicts and checks.
- Tests for the changed sub-area (above); a bias guard for any new data read; an integration test through the real command for any new command.

## Change loop

- A new or changed command: the command reference is made on demand (`uv run python scripts/commands_reference.py`).
  If the web or MCP surface exposes it, also run `uv run python scripts/check_openapi_operations.py --write`.
- The owning document: the sub-area's `docs/reference/invariants/cli-*.md` file (`alpha context` includes offline Bybit import/read:
  [data layer § Context data](../../docs/reference/project/components/data-layer.md#context-data));
  no stored command page to update.
- Register a new root:
  - add it to the `GROUPS` or `COMMANDS` tuple in `src/alpha_cli/main.py` (`tests/unit/test_cli_registry.py` imports every entry);
  - give it a class in `src/alpha_cli/catalog.py`: one of `_SAFE_ROOTS`, `_EMPIRICAL_ROOTS` or `_OWNER_ONLY_ROOTS`, or its own branch in
    `classify_generic_command` when its verbs differ (`tests/unit/test_generic_command_catalog.py::test_every_served_root_is_classified`);
  - if `alpha info commands` lists it (group or single command), add it to `GROUP_MENU` in
    `apps/alpha-web/frontend/src/shell/menuModel.ts` (`tests/unit/test_web_menu_groups.py`; an unmapped one blanks the menu bar);
  - add its `*_cmds.py` to the front-matter `sources` of the owning page, and name `alpha <root>` above the first `##` heading of
    one routed `cli-*.md` page. The [invariants router](../../docs/reference/invariants/README.md) is full: add no row there.

## Remove a module

All of this goes in the same change as the deletion. The
[rules for every refactor change](../../docs/roadmap/refactors/README.md#rules-for-every-refactor-change) hold too.

- First: `git grep -n` the module name over the whole tree.
- The import-linter lists in `pyproject.toml`: remove only the deleted names (owner yes, 2026-11-27: "Yes, for that edit only").
- A removed root: `GROUPS` or `COMMANDS` in `src/alpha_cli/main.py`, the root sets in `src/alpha_cli/catalog.py` and `GROUP_MENU` in
  `apps/alpha-web/frontend/src/shell/menuModel.ts`.
- Its entries in `docs/roadmap/capabilities.toml` (`tests/unit/test_capabilities.py`).
- Its entries in `tests/fixtures/code-size-baseline.json` (`tests/unit/test_code_size_baseline_true_up.py`); lowering or removing has a
  standing owner yes.
- Its one-home exclusion lines in `.semgrep/alpha.yml` (`tests/unit/test_semgrep_one_home.py` fails on a stale line).
- A frontend file: its name in the file list of `apps/alpha-web/frontend/vitest.config.ts` (owner yes, 2026-11-28: remove or rename the
  names of deleted or moved files, nothing else in that file).
- A deleted quant module: its entry in `.claude/mutation-baseline.json`, only with an owner's yes named in the order.
- Tests that list modules or commands by name (`git grep` finds them), such as `tests/unit/test_cli_entry_lazy_groups.py`,
  `tests/unit/test_cli_registry.py` and `tests/unit/test_cards_name_real_commands.py`.
- Delete the tests of removed code; keep the tests of kept code.
- Pages: the owning `cli-*.md` page and its front-matter `sources`, the `docs/operations` pages and the refactor plans in
  `docs/roadmap/refactors`. The names test (`tests/unit/test_context_names_exist.py`) and the coupling step of `gate.py check` catch only the
  pages in their scope.

What stays: `scripts/gate_test_durations.json` is guarded (`scripts/gate*`) and its stale keys only unbalance shards, so leave it
(order #154 refreshes it).

## Approvals bind structure

- The approved contracts that bound code structure ([ADR-0045](../../docs/adr/0045-approvals-bind-code-structure.md))
  were removed, and so was the digest module. No approval binds an `alpha_cli` file.

## Also read
| Read | Section | When |
|---|---|---|
| [architecture](../../docs/ARCHITECTURE.md) | Runtime data-directory layout | adding a folder under the data directory |
| [bounded discovery workflow](../../docs/operations/bounded-research-workflow.md) | — | the daily acquisition budget; its alpha research diagnostic steps are gone |
| [local operations runbook](../../docs/operations/README.md) | — | daily Tiingo data |
| [toolbox](../../docs/reference/project/components/toolbox.md) | — | `alpha tool`, `toolbox/`: adding a test, its honesty rules, what is not built yet |
