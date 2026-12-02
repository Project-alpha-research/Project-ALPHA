---
owner: command line models and forecasts
sources:
  - apps/alpha-cli/src/alpha_cli/ml_*.py
  - apps/alpha-cli/src/alpha_cli/_ml_*.py
  - apps/alpha-cli/src/alpha_cli/_forecast*.py
  - apps/alpha-cli/src/alpha_cli/forecast_cmds.py
  - apps/alpha-cli/src/alpha_cli/monte_carlo_cmds.py
  - tests/unit/test_ml_*.py
  - tests/unit/test_qlib_isolation.py
  - tests/unit/test_forecast_*.py
  - tests/integration/test_ml_cli.py
  - tests/integration/test_forecast_*.py
---

# Command line model invariants

What must not break when changing the isolated Qlib exchange (`alpha ml ...`, `ml_*` and `_ml_*` modules) and the
Kronos forecast composition (`alpha forecast ...`, `_forecast*` modules). Project-wide rule:
[research integrity § Models and isolated workers](research-integrity.md#models-and-isolated-workers).

This page also routes `alpha monte-carlo` ([Monte Carlo](../project/components/monte-carlo.md)) and `alpha labels`
([worker rules](workers.md)).

## Qlib worker boundary

- The root runtime never imports Qlib, LightGBM or the worker package, and never deserialises a model object.
  `workers/qlib` has its own project and lock and is absent from the root lock. Enforced by
  `tests/unit/test_qlib_isolation.py`. [ADR-0016](../../adr/0016-isolated-qlib-worker.md)
- The worker runs through `uv run --locked` with a credential-free environment (`ml_cmds._worker_environment`):
  an allow-listed set of variables, a fixed `PYTHONHASHSEED`, and single-threaded numeric libraries.
- The request's `worker_lock_hash` must equal the selected worker's `uv.lock` bytes, or training refuses to start.
- The worker gets only immutable snapshot, fold and config inputs; only validated JSON and Parquet come back
  (`ml_result_validation.validate_result_bundle`). A worker that rewrites its inputs, or a result whose
  claims do not match the control record, fails validation. Enforced by `tests/unit/test_ml_boundary_guards.py`.
- Workstation-managed exchanges live below `data_dir/control/ml/`.
- `alpha ml export-input OUTPUT --spec FILE` reads the experiment spec from a file (snapshot, universe, splits, costs, seeds); it reads no project.
  The Workstation stores the spec it receives as `control/ml/specs/<sha256>.json` and passes that path.
- `alpha ml run SPEC.toml` (`ml_run.py`) is the plain path: no project or experiment. It freezes the stored bars of the assets
  into snapshot `ml-<hash>`, then runs export-input, prepare, the same `ml_cmds.train_exchange` worker call and the replay.
  The label horizon is 1 day (the worker's only value); costs are fixed. Each new run is one `ml_run` ledger row in family `qlib`.
  A missing worker `.venv` fails with the one step to run: `bash scripts/setup.sh`.
  It prints the expected time first and a line about every 10 seconds (`ml_progress.py`); the worker reports no fold, so
  "about fold k of n" is estimated from the time so far, and the seconds per asset and fold of each finished run are kept
  in `data_dir/ml_timing.json` for the next estimate.
- A new model run stores the equal-weight basket line (`benchmark_comparison.parquet`, kind
  `equal_weight_basket_open_to_open_price_only`) and per-period costs (`gross_return`, `cost_return` in `equity_curve.parquet`).
  Runs made before that say "made before ... run `alpha ml run` again". Its reading (`ml_glosses.py`) says which returned more
  and counts held-back bars per asset. A model run replays one stored prediction and holds no random-data test, so its
  evidence word is "too little to read" under 100 test days and "no chance test run" at 100 or more; it never borrows a
  rule-test word.

## Exchange contract

- Daily panel rows and predictions are available at the canonical close, `session_ts + 23h`
  (`ml_contract.DECISION_CLOSE_OFFSET`); any other `available_at` fails. Never stamp at session midnight.
- Fold test windows may not overlap, and a zero buffer still needs the label-horizon gap. Enforced by
  `tests/unit/test_ml_contract.py`.
- Every supported request version rejects a new `point_in_time` membership claim, because none carries a membership
  schedule. `current_membership` must carry its permanent survivorship warning.
- Frozen legacy point-in-time results stay readable as `declared_unverified`; training and replay-signal generation
  refuse them.
- Request bytes are canonical; unsafe paths, hash drift and non-canonical JSON fail loud.
- The `alpha158` feature recipe is version 1, 2 or 3 (3 is opt-in; 1 stays the default). Version 3 takes all 158 columns and the fold
  processors from upstream Qlib and needs the worker's ten-file source inventory (`ml_refit.py`). Frozen inventories of 7 and 9 files
  are never reinterpreted, and a partly present tier fails. [ADR-0042](../../adr/0042-qlib-worker-delegates-data-layer-to-upstream.md)

## Replay is authoritative

- ALPHA re-executes validated predictions in one synchronized, costed, long-only multi-asset replay through
  `alpha_backtest.portfolio_replay` (`_ml_replay.py`). Its engine metrics and causal artifacts are the evidence; Qlib
  diagnostics are advisory.
- The replay is labelled `not_run_model_not_recomputed_under_counterfactual` for null validation: randomized paths do
  not retrain the model, so it is not a full counterfactual gauntlet. Never drop that label.
- `ml_compare.py` compares lineage-bound predictions only; it runs no economic simulation.

## Kronos forecasts

- Model, tokenizer, revisions and device come from `ALPHA_FORECAST_*` settings, never from strategy parameters.
- The Kronos signal cache key (`_forecast_cache.cache_key`) hashes bars, model identity from settings, Kronos parameters,
  cadence and seed. The cache directory `data_dir/forecasts/<key>` is reused across runs and is not a run directory.
- The local weights path and offline switch never enter run ids or manifests; missing offline weights fail before any
  network access. [ADR-0010](../../adr/0010-local-kronos-weights-offline-policy.md)
- Every forecast records `pretrain` overlap against the assumed training cutoff (`_forecast.pretrain_overlap`), warns
  loudly when windows overlap, and evaluation splits metrics pre and post cutoff.
  [ADR-0009](../../adr/0009-forecast-leakage-and-tier2-cost-policy.md)
- Rolling-origin evaluation seeds each origin independently of stride (`_forecast_eval.py`).
- `alpha forecast eval` and `alpha ml export-input` hold the [reserved period](../project/reserved-period.md) back,
  and `alpha ml replay` records a held bundle's hold-back; `alpha forecast run` is forward use and records `use: forward`.
- `--model fake` is the offline test double; never use it as evidence.
- For `alpha validate` on `kronos`, Tier 1 and default Tier 2 replay the observed signal cache (an association test,
  recorded as `tier2_policy`); `--tier2-mode model` re-forecasts each synthetic path.
- Kronos and Qlib jobs share the single heavyweight capacity slot; see
  `job_store.py`, `durable_lease.py` and [command line control plane § Jobs, leases and capacity](cli-control-store.md#jobs-leases-and-capacity).
