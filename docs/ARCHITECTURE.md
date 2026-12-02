# Project ALPHA architecture map

## 1. Purpose and audience

This page is the map of Project ALPHA: the layers, the folders, the surfaces, the workers and the
data folders. Read it to find where a change belongs. The audience is a person or an AI agent that
changes the code. ALPHA is private, local research software in Python. It has no route to live
capital.

For what each part is for, read the [project layer](reference/project/overview.md). For the reasons
behind a decision, read the [ADR index](adr/README.md).

## 2. The Layered DAG

The packages form a directed graph with no cycles. An arrow `X --> Y` means "X may import Y".
The import-linter contracts in [`pyproject.toml`](../pyproject.toml) state the rules, and
`uv run lint-imports` checks them ([ADR-0001](adr/0001-strict-layered-dag.md)).

```mermaid
graph TD
    mcp[alpha_mcp] --> cli[alpha_cli] & core[alpha_core]
    web[alpha_web] --> cli & core
    cli --> backtest[alpha_backtest] & data[alpha_data] & strategies[alpha_strategies] & core
    cli --> validation[alpha_validation] & forecast[alpha_forecast] & patterns[alpha_patterns]
    cli --> research[alpha_research] & study[alpha_study]
    backtest --> data & core
    strategies --> patterns & core
    study --> research & core
    data & validation & forecast & research & patterns --> core
```

- `alpha_core` imports nothing internal.
- Only `alpha_cli` joins the engine, validation, data and model packages into commands
  ([ADR-0002](adr/0002-cli-sole-composer-subprocess-surfaces.md)).
- Nothing imports `alpha_web` or `alpha_mcp`. Neither one imports the other.
- Sibling modules form no import cycles. A module with a leading underscore stays inside its parent
  package. Recorded old exceptions only shrink ([ADR-0057](adr/0057-import-contracts-record-old-edges.md)).

### Layers inside `alpha_cli`

All paths in this table start at `apps/alpha-cli/src/alpha_cli/`. A higher layer may import a lower
one. A lower layer must not import a higher one.

| Layer, highest first | What it holds |
|---|---|
| Command files, `*_cmds.py` | The `alpha` commands. |
| `spine/` | The rule-test reading, honesty checks, trial ledger, setup study and idea cards ([notes](../apps/alpha-cli/src/alpha_cli/spine/CONTEXT.md)). |
| `toolbox/`, `figures/` | `alpha tool` checks ([notes](../apps/alpha-cli/src/alpha_cli/toolbox/CONTEXT.md)); figure specs ([notes](../apps/alpha-cli/src/alpha_cli/figures/CONTEXT.md)). |
| Core and store modules | The `_*.py` modules, `run_store.py`, `home_db.py`, `job_store.py`, `follow_store.py`, `crypto_bulk_store.py`. |

Some other modules are in no layer. `main.py` is the command registry. Engine imports are lazy, so light commands stay light.

### Surfaces: reads in process, actions in a subprocess

The web app and the MCP server run every action as an `alpha` subprocess. For reads and for the
job-lease reservation, they import light `alpha_cli` modules in process
([rule](reference/invariants/engineering.md#subprocess-boundary)). They do not run the engine or the
validation checks in process.

| Module in `apps/alpha-cli/src/alpha_cli/` | Used in process by | For |
|---|---|---|
| `run_store.py`, `artifact_contract.py`, `run_projection.py` | web, MCP | finding, verifying and showing stored runs |
| `catalog.py` | web, MCP | strategy and command facts |
| `durable_lease.py` | web, MCP | the job-lease reservation and heartbeat |
| `job_capacity.py`, `run_context.py` | web | job limits and the launch context |
| `figure_cache.py`, `spine/reading.py` | web | cached figures and the reading of a rule test |
| `ml_contract.py`, `ml_split.py`, `assistant_contracts.py` | web | model and assistant data shapes |

The web app also reads some stored files directly, bounded and read-only
([rule](reference/invariants/web-api-reads.md#reads-and-writes)).

## 3. Folders

Each folder below is a workspace with its own routing file.

| Folder | What it is |
|---|---|
| [`packages/alpha-core`](../packages/alpha-core/CONTEXT.md) | Domain types, typed errors, settings and protocols. |
| [`packages/alpha-data`](../packages/alpha-data/CONTEXT.md) | Vendor data, the raw store, point-in-time reads, snapshots, crypto and options data. |
| [`packages/alpha-patterns`](../packages/alpha-patterns/CONTEXT.md) | Chart patterns and causal indicators. |
| [`packages/alpha-strategies`](../packages/alpha-strategies/CONTEXT.md) | Signals, sizing, rules and the strategy classes. |
| [`packages/alpha-backtest`](../packages/alpha-backtest/CONTEXT.md) | The NautilusTrader harness: feed, fills, fees and results. |
| [`packages/alpha-validation`](../packages/alpha-validation/CONTEXT.md) | The statistics that judge a backtest. |
| [`packages/alpha-research`](../packages/alpha-research/CONTEXT.md) | Pure research primitives and event studies. |
| [`packages/alpha-forecast`](../packages/alpha-forecast/CONTEXT.md) | The Kronos forecasting model behind a typed interface. |
| [`packages/alpha-study`](../packages/alpha-study/CONTEXT.md) | Setup Lab specs and feature contracts. |
| [`apps/alpha-cli`](../apps/alpha-cli/CONTEXT.md) | The `alpha` command: it joins all packages. |
| [`apps/alpha-web`](../apps/alpha-web/CONTEXT.md) | Surface: the Workstation, a local API and a browser app. |
| [`apps/alpha-mcp`](../apps/alpha-mcp/CONTEXT.md) | Surface: the MCP server for an AI client. |
| [`workers/rdagent`](../workers/rdagent/CONTEXT.md) | Worker: RD-Agent, a core engine, runs the factor loop that ALPHA judges. |
| [`workers/qlib`](../workers/qlib/CONTEXT.md) | Worker: Qlib model training. |
| [`workers/afml`](../workers/afml/CONTEXT.md) | Worker: AFML labels and sample weights. |
| [`workers/literature`](../workers/literature/CONTEXT.md) | Worker: finds and screens research papers. |
| [`scripts`](../scripts/CONTEXT.md) | The gate, CI steps and developer tools. |
| [`tests`](../tests/CONTEXT.md) | The test suite for packages and apps. |
| [`docs`](CONTEXT.md) | Reference pages, decisions, runbooks and the roadmap. |
| [`research`](../research/CONTEXT.md) | The playbook, tool cards and lessons for testing an idea. |

A worker is a separate process with its own environment. No package or app imports a worker.

## 4. The three golden paths

Paths without a folder start at `apps/alpha-cli/src/alpha_cli/`.

| Command | Where it lives |
|---|---|
| `alpha test` | `test_cmds.py`, then `spine/run.py`, `spine/reading.py` and `spine/ledger.py` (try count); charts come from `figures_cmds.py`. |
| `alpha setup` (`find`, `study`, `trade`) | `setup_cmds.py`, then `spine/setup_find.py`, `spine/setup_study.py`, `spine/setup_trade.py`; specs in `packages/alpha-study`. |
| `alpha rdagent run` | `rdagent_cmds.py`, then `rdagent_run_config.py` starts `workers/rdagent/factor_loop_launch.py`; `rdagent_factor_eval.py` judges and counts each try. |

## 5. The two firewalls

1. **Point-in-time reads.** Data and strategy reads see only what was known at `as_of`. The reader is
   `packages/alpha-data/src/alpha_data/pit.py` ([ADR-0005](adr/0005-point-in-time-firewall.md)).
2. **Next-open fills.** Decide on the close of bar t and fill at the open of bar t+1. The feed in
   `packages/alpha-backtest/src/alpha_backtest/feed.py` encodes this
   ([ADR-0003](adr/0003-t+1-fill-encoding.md)).

All rules that must not break: [research integrity](reference/invariants/research-integrity.md).

## 6. Data folders

### Runtime data-directory layout

The data directory is the `data_dir` setting (`ALPHA_DATA_DIR`, default `data/`); git ignores the
default. Large public crypto data can live on another volume, set by `bulk_data_dir`. An old data
directory can also hold folders that no code writes now. Do not rename folders by hand.

Names in the first column are inside the data directory. Module paths without a folder start at
`apps/alpha-cli/src/alpha_cli/`.

| In the data directory | Owning module | Holds |
|---|---|---|
| `stores.toml` | `spine/stores.py` | Named data directories. |
| `store/`, `store-<timeframe>/` | `packages/alpha-data/src/alpha_data/store.py` | Daily and other-timeframe bars, actions, receipts and provenance. |
| `options/` | `packages/alpha-data/src/alpha_data/options/store.py` | Option-chain snapshots. |
| `context/` | `packages/alpha-data/src/alpha_data/context` | Filings, funding, positioning, short volume, macro and reference data. |
| `snapshots/` | `packages/alpha-data/src/alpha_data/snapshot.py` | Content-hashed data snapshots. |
| `crypto/` | `crypto_data_cmds.py` | Crypto manifests, snapshots, asset masters, ledgers and storage settings. |
| `runs/` | `_artifacts.py` | Immutable runs. `run_store.py` also lists the next five run folders. |
| `portfolio/`, `cross_sectional/` | `backtest_cmds.py`, `backtest_cross_sectional_cmds.py` | Portfolio and cross-sectional backtest runs. |
| `optim/`, `propfirm/` | `optim_cmds.py`, `propfirm_cmds.py` | Parameter sweeps and prop-firm rule checks. |
| `forecast/` | `forecast_cmds.py` | Kronos forecast evaluation runs. |
| `forecasts/` | `_forecast_cache.py` | Cached Kronos signals (not runs). |
| `runs/rdagent/` | `rdagent_run_config.py` | RD-Agent run folders. |
| `rdagent.toml`, `rdagent/` | `rdagent_cmds.py`, `rdagent_defaults.py` | RD-Agent settings, model gateway state and its trial ledger. |
| `rdagent-bench/` | `rdagent_bench_model.py` | Spend record of the model replay bench. |
| `ml_runs/` | `ml_run.py` | `alpha ml run` working folders. |
| `control/workstation.sqlite3` | `home_db.py`, `job_store.py`, `reserved_slots.py` | Durable jobs and reserved-period slots. |
| `control/ml/` | `apps/alpha-web/src/alpha_web/_ml_paths.py` | Model inputs, specs and worker exchanges started from the Workstation. |
| `ledger/trials.jsonl` | `spine/ledger.py` | Append-only record of every try, failed ones included. |
| `ledger/sources.toml` | `spine/trial_reader.py` | Optional path to another RD-Agent ledger. |
| `ledger/declarations/`, `ledger/tool-locks/` | `toolbox/declarations.py`, `toolbox/store.py` | Tool declarations and locks. |
| `diagnostics/` | `toolbox/store.py` | Stored `alpha tool` results. |
| `specs/` | `_setup_spec_build.py` | Setup specs written by `alpha setup new`. |
| `setups/`, `setup-studies/`, `setup-trades/` | `spine/setup_find.py`, `spine/setup_study.py`, `spine/setup_trade.py` | Setup matches, studies and trades. |
| `ideas/` | `spine/idea_card.py` | Idea cards, notes and links. |
| `library/` | `spine/library.py`, `spine/papers.py` | Private and imported idea records and papers. |
| `rules/` | `rules_cmds.py` | Saved rules. |
| `scans/` | `scan_cmds.py`, `_hypothesis_scan.py` | Rule scans, alerts and hypothesis screens. |
| `labels/` | `labels_cmds.py` | AFML labels and weights. |
| `lookalike/`, `unusual/` | `lookalike_cmds.py` | Lookalike and unusual-shape results. |
| `chart_patterns/` | `chart_cmds.py` | Chart pattern pictures. |
| `figures/` | `figure_cache.py` | Rendered figure cache. |
| `forward/` | `follow_store.py` | Forward paper tracking (`alpha follow`). |
| `nightly/` | `nightly_record.py` | Nightly run records. |
| `provider-checks/` | `provider_readiness.py` | Provider check receipts. |
| `assistant_advisory/` | `assistant_service.py` | Advisory assistant sessions. |
| `mcp-inputs/` | `apps/alpha-mcp/src/alpha_mcp/spine_tools.py` | Specs sent as text through MCP. |
| `timing_rates.json`, `ml_timing.json` | `_estimate.py`, `ml_progress.py` | Measured times for estimates. |
