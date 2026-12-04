# ADR-0058: `alpha_cli` is grouped into folders by domain

**Status:** Proposed
**Date:** 2026-12-03
**Deciders:** the AI agents that build and review the platform

## Context

The removal of the old research-case machinery is done. At commit `91bba184c`:

- `ls apps/alpha-cli/src/alpha_cli/*.py | wc -l` prints 228.
- `uv run python scripts/fs.py map apps/alpha-cli` lists those 228 top-level modules, then
  `figures/` (30), `spine/` (65) and `toolbox/`.

A flat package of this size does not show which modules belong together. This record is what the
Phase 4 move orders of the [refactor page](../roadmap/refactors/README.md#phases-and-the-critical-path)
are written from.

## Decision

### Layout

`spine/`, `toolbox/` and `figures/` stay. Each top-level module has one row below. A "top level" row
means the module does not move. The groups follow the name prefixes, corrected by the import graph
(`uv run lint-imports`, including the `alpha_cli` layers contract): no folder may add a cycle between
sibling modules, or an import of an `_` module from outside its folder
([ADR-0057](0057-import-contracts-record-old-edges.md)).

| Folder | Modules | Holds, or why it stays |
|---|---|---|
| top level: pinned | `_gauntlet`, `_mcpt`, `_synth`, `chart_cmds`, `rdagent_factor_eval` | Never moved: see Pinned files. |
| top level: public seams | `artifact_contract`, `assistant_contracts`, `catalog`, `durable_lease`, `figure_cache`, `job_capacity`, `main`, `ml_contract`, `ml_split`, `run_context`, `run_projection`, `run_store` | Web or MCP import or start them. |
| top level: package and worker | `__init__`, `assistant_worker` | The package file and a `-m` target. |
| top level: RD-Agent judge | `_factor_eval_replay`, `_factor_eval_screen`, `_factor_eval_series`, `_rdagent_checks`, `_rdagent_clocks`, `_rdagent_costs`, `_rdagent_freeze`, `_rdagent_identity`, `_rdagent_judge`, `_rdagent_judge_replay`, `_rdagent_ledger`, `_rdagent_membership`, `_rdagent_stability`, `_rdagent_stats`, `_rdagent_twins`, `_rdagent_universe`, `rdagent_exposure`, `rdagent_rule_family` | The pinned evaluator imports the `_` modules and reads many by file name; the other two import it, and it imports `rdagent_exposure`. |
| top level: cross-domain commands | `confirm_cmds`, `info_cmds`, `next_cmds`, `partner_cmds`, `research_analysis_plan`, `research_protocols`, `reserved_slots`, `system_status`, `test_cmds`, `tool_cmds` | No single domain: front door, rule test, tools, final check, catalogs. |
| top level: charts, prices, screens | `_crypto_panel`, `_hypothesis_scan`, `_lookalike_figures`, `_run_window_bars`, `_screen_trials`, `chart_pattern_picture`, `figures_cmds`, `lookalike_cmds`, `pattern_event_base`, `pattern_events`, `rdagent_journey_words`, `run_price`, `run_price_cmds` | Tied to `spine/`, `figures/`, pinned files or more than one folder. |
| top level: shared core | `_analytics_artifacts`, `_artifacts`, `_chart_data`, `_cli_json`, `_context_gate`, `_context_plan`, `_crypto_bulk_access`, `_data_health`, `_estimate`, `_execution_trace_schemas`, `_forecast`, `_forecast_cache`, `_identity`, `_mc_reading`, `_native_rule_environment`, `_native_tearsheet`, `_optim`, `_portfolio`, `_progress`, `_run_bar_store`, `_run_oos_scope`, `_run_options`, `_run_sidecars`, `_runner`, `_schemas`, `_seeds`, `_strategies`, `_surrogate`, `crypto_bulk_store`, `home_db`, `home_disk` | Imported across folders, or by `spine/`, `toolbox/`, scripts or other top-level modules. |
| `assistant/` | `assistant_cmds`, `assistant_context`, `assistant_runtime`, `assistant_service` | Advisory assistant sessions. |
| `backtest/` | `_archive_bars`, `_backtest_holdout_parts`, `_backtest_portfolio_parts`, `_backtest_run_inputs`, `_cross_sectional`, `backtest_cmds`, `backtest_cross_sectional_cmds`, `optim_cmds`, `validate_cmds` | `backtest`, `validate` and `optim` commands. |
| `crypto/` | `_crypto_acquire_ingest`, `_crypto_acquisition`, `_crypto_acquisition_errors`, `_crypto_analysis`, `_crypto_asset_master_sources`, `_crypto_backfill`, `_crypto_backfill_evidence`, `_crypto_backfill_inspection`, `_crypto_backfill_state`, `_crypto_bar_coverage`, `_crypto_binance_tail`, `_crypto_cli_io`, `_crypto_fetch_binance`, `_crypto_fetch_bybit`, `_crypto_fetch_coinbase`, `_crypto_fetch_coingecko`, `_crypto_fetch_coinmetrics`, `_crypto_fetch_defillama_chain`, `_crypto_fetch_geckoterminal`, `_crypto_fetch_result`, `_crypto_persistence`, `_crypto_research_snapshots`, `_crypto_snapshot_files`, `_crypto_snapshot_members`, `crypto_catalog_cmds`, `crypto_data_cmds`, `crypto_feature_cmds`, `crypto_price_snapshot_query`, `crypto_quality_cmds`, `crypto_snapshot_cmds`, `crypto_storage_cmds`, `research_crypto_data`, `research_crypto_strategy`, `strategy_candidate`, `strategy_candidate_cmds`, `strategy_candidate_runtime` | Crypto data and crowding research. |
| `follow/` | `follow_book`, `follow_chain`, `follow_cmds`, `follow_counts`, `follow_journal`, `follow_labels`, `follow_lookalike`, `follow_replay`, `follow_session`, `follow_setup`, `follow_setup_update`, `follow_show`, `follow_source`, `follow_store`, `follow_today`, `follow_update`, `follow_update_check` | Paper follows. |
| `home/` | `home_backup`, `home_cmds`, `home_restore` | Data home backup and restore. |
| `ideas/` | `idea_cmds`, `library_cmds`, `library_papers_cmds`, `literature_call` | Idea cards and the library. |
| `jobs/` | `job_rows`, `job_store`, `jobs_cmds` | Durable job commands and rows. |
| `market_data/` | `context_cmds`, `context_derived_cmds`, `context_free_cmds`, `context_rows`, `context_sources_cmds`, `data_cmds`, `data_display_cmds`, `data_snapshots_cmds`, `data_universe_cmds`, `data_update_cmds`, `market_overview_cmds`, `options_cmds`, `provider_cmds`, `provider_readiness`, `providers` | Stored data, context series and providers. Not `data/`: `.gitignore` ignores it. |
| `ml/` | `_ml_replay`, `labels_cmds`, `ml_cmds`, `ml_compare`, `ml_glosses`, `ml_input`, `ml_progress`, `ml_reading`, `ml_refit`, `ml_replay_signal`, `ml_result_validation`, `ml_run` | Model runs and labels. |
| `nightly/` | `nightly_alert`, `nightly_cmds`, `nightly_config`, `nightly_follow`, `nightly_recheck`, `nightly_record`, `nightly_refresh`, `nightly_run`, `nightly_status`, `nightly_steps` | The nightly run. |
| `rdagent/` | `rdagent_bench_clients`, `rdagent_bench_cmds`, `rdagent_bench_model`, `rdagent_bench_run`, `rdagent_bench_score`, `rdagent_cmds`, `rdagent_defaults`, `rdagent_discussion`, `rdagent_init`, `rdagent_journey`, `rdagent_run_config`, `rdagent_run_status` | RD-Agent run, bench, discussion and journey. |
| `results/` | `ledger_cmds`, `report_cmds`, `results_cmds`, `results_other_runs`, `results_summary` | Reading stored results and the ledger. |
| `rules/` | `rules_cmds`, `scan_cmds` | Saved rule sets and scans. |
| `setup/` | `_setup_spec_build`, `setup_cmds` | Setup Lab commands. |
| `simulation/` | `_forecast_eval`, `_monte_carlo_frames`, `_monte_carlo_kronos_report`, `_monte_carlo_sources`, `_monte_carlo_steps`, `_propfirm`, `forecast_cmds`, `monte_carlo_cmds`, `propfirm_cmds`, `risk_cmds` | Forecast, Monte Carlo, prop-firm and risk. |

`_run_bar_store`, `_run_oos_scope` and `_run_options` were split from `_runner.py` after `91bba184c`.
`_runner.py` imports private names from the first two, and `_run_options` imports `_runner.py`, so
they move with `_runner.py` or not at all.

A module added later goes in its domain's folder. It stays at the top level only for a reason that a
"top level" row gives.

### Command files

A `*_cmds.py` file goes in its domain's folder. There is no folder for command files, because:

- Command files import their domain's `_` modules. The private-modules contract lets only the same
  folder import an `_` module, so a separate folder would force those modules to be renamed.
- The layers contract names each module, so a command file stays in the top layer in any folder.
- One domain is then found in one place.

A command file stays at the top level when it is pinned or its row says why.

### Public seams

These are the modules that
[Allowed alpha_cli imports](../reference/invariants/mcp.md#allowed-alpha_cli-imports) lists, and
those that this command shows `alpha_web` and `alpha_mcp` importing or starting:
`git grep -h 'from alpha_cli' -- apps/alpha-web/src apps/alpha-mcp/src | sort -u`.
At `91bba184c` they are the "public seams" row and `spine.reading`. Each stays at its path, or moves
with all its importers in one step. This layout moves none.

### Pinned files

`_gauntlet.py`, `_mcpt.py`, `_synth.py` and `chart_cmds.py` never move (owner, 2026-11-26). Nor does
`rdagent_factor_eval.py`: the guarded RD-Agent worker files `workers/rdagent/alpha_factor_runner.py`
and `factor_loop_launch.py` start it as `alpha_cli.rdagent_factor_eval`. A pinned file keeps its
path; its import lines still follow a module that moves (`chart_cmds.py` imports two).

### Move rules

1. One domain (one folder row) per order. A moved file keeps its file name. A new folder's
   `__init__.py` holds a docstring only.
2. No re-export shim.
3. Importers, test patch strings and module strings (the registry in `main.py`) change in the same
   order.
4. Rename each moved module in the import-rule lists of `pyproject.toml` in the same order. The
   layers contract lists every `*_cmds` module, the two command fences list command files too, and the
   kept-features contract lists `durable_lease`, `job_capacity`, `home_db`, `job_store` and
   `job_rows`, so a move that skips this fails `uv run lint-imports`. The owner allowed that edit on 2026-11-27 ("Yes, for that edit only"); a
   new command file adds its name (owner, 2026-11-28, "Yes, add its own new names"). A move adds no
   `ignore_imports` line; a renamed line keeps the list sorted.
5. Fix every path built from `__file__` in a moved file, for example `parents[4]` in `ml_cmds.py` or
   the engine files that `follow_replay.py` and `follow_setup.py` hash.
6. Fix every other place that names a moved file by path: `git grep` it. This includes tests,
   `.semgrep/alpha.yml`, `scripts/gate_components.py`, `complexipy-snapshot.json`, doc pages and
   their `sources:` lists. A protected or baseline file keeps its own owner rule.
7. `tests/unit/test_import_cli_layers.py` checks only top-level files for a missing layer entry. The
   first move order extends it to the new folders, so that moved files stay checked.
8. A moved file re-keys or lowers its own entries in `tests/fixtures/code-size-baseline.json`, as
   the [size rules](../reference/code-size.md) allow.
9. Proof: `tests/unit/test_cli_registry.py` passes, `alpha --help` is identical before and after,
   and `uv run lint-imports` passes.

## Options considered

| Option | Verdict |
|---|---|
| Folders by domain, command files with their domain | Chosen |
| One folder for command files and one for stores | Rejected: splits a domain and breaks the private-modules contract |
| Move the RD-Agent judge into `rdagent/` | Rejected: renames its `_` modules and edits the paths the pinned evaluator reads |
| Keep the package flat | Rejected: a domain is found only by search |

## Consequences

- Every move changes the execution fingerprint of new runs, because
  `_identity.execution_fingerprint` labels files by package path. Stored runs are untouched.
- The `rdagent/` move edits an import in `_rdagent_ledger.py`, so the judge's code fingerprint
  changes.
- The `follow/` move edits `follow_setup.py`, which its own code hash covers, so an existing setup
  follow reports "engine code changed since the entry".
- At `91bba184c` an in-memory rename of the import graph to this layout added no sibling cycle and
  no private import, for all folders together and for each folder alone. A later import can change
  that: `uv run lint-imports` decides.
- The top level keeps the pinned files, the seams and the shared modules; it does not become empty.
