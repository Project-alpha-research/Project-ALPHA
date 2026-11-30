---
owner: domain core
sources:
  - packages/alpha-core/src/**
  - tests/unit/test_core_types.py
  - tests/unit/test_bar_invariants.py
  - tests/unit/test_corporate_actions.py
  - tests/unit/test_universe_store.py
  - tests/unit/test_forecast_settings.py
---

# Core invariants

What must hold in `alpha_core` (`packages/alpha-core/src/alpha_core/`): the frozen domain values, typed
errors, settings and structural protocols that every other package imports. Project-wide rules live in
[research integrity](research-integrity.md) and [engineering](engineering.md); this file holds the core mechanics.

## Package boundary

- Never import another `alpha_*` package from `alpha_core`: it is layer 0 of the DAG. Enforced by the
  import-linter contract `alpha_core imports nothing internal` in `pyproject.toml` (`uv run lint-imports`).
  [engineering § Import layers](engineering.md#import-layers), [ADR-0001](../../adr/0001-strict-layered-dag.md).
- Concrete implementations of the protocols live in higher packages, never here (`protocols.py`).

## Domain values

- Keep every value type frozen (`ConfigDict(frozen=True)`): traces and hashes downstream assume values never
  change after construction. `tests/unit/test_core_types.py::test_bar_is_frozen`.
- `Bar` rejects non-finite fields, negative volume, any price <= 0, and an open or close outside `[low, high]`.
  Do not relax these checks to admit vendor data; repair or quarantine belongs in `alpha_data`.
  Enforced by `tests/unit/test_bar_invariants.py`.
  [research integrity § Invalid data fails loud](research-integrity.md#invalid-data-fails-loud).
- `Bar.ts` is timezone-aware. Daily bars are stamped at the session date 00:00 UTC, not at the close
  instant; the close-time stamp is added by the backtest feed ([backtest § Next-open fills](backtest.md#next-open-fills)).
- `DecisionTrace.signal` is -1, 0, 1 or None; `target_quantity` is finite; `instrument_id` and `reason`
  are non-empty.
- `IndicatorTrace.value` and `ChartAnchor.value` are finite. `ChartAnnotationTrace` needs at least two
  anchors and no anchor after `decision_ts`: annotations are emitted at decision time, never reconstructed.
- `ExecutionRejectionTrace` only describes an unaffordable CASH buy: side `BUY`, positive quantity and
  price, finite amounts, `required_cash > available_cash`.
  `tests/unit/test_core_types.py::test_execution_rejection_trace_requires_a_real_cash_shortfall`.

## Errors

- Raise `DataError` for ingestion, storage or integrity failures and `LookAheadError` when a read would see
  the future; both subclass `AlphaError`. Never raise bare `Exception` and never swallow these (`errors.py`).
  [engineering § Errors](engineering.md#errors).

## Protocols

- `DataSource.as_of(symbol, when)` takes an aware datetime and must never return a bar not knowable at
  `when`. [research integrity § Point-in-time reads](research-integrity.md#point-in-time-reads),
  [ADR-0005](../../adr/0005-point-in-time-firewall.md).
- `ExecutionEventSink` is for paper execution only. No command passes one today (the paper-session code was
  removed); the seam stays. Keep it out of deterministic run specifications and hashes;
  payloads are flat JSON scalars so no engine object, credential, tick or bar crosses it.
  [ADR-0012](../../adr/0012-operational-paper-sessions.md).

## Atomic publication

- `atomic.py` (`publish`, `write_text`) is the one place that writes a file by temp-file-then-replace, for every package
  above core; do not keep a private copy. A failed writer leaves the target untouched. `tests/unit/test_core_atomic.py`.

## Costs

- Convert basis points with `costs.py::bps_rate`: it rejects a non-finite or negative fee and divides by
  10,000 first. `BpsFeeModel` and the strategy CASH affordability check both call it, so the reserved fee
  and the charged fee use the identical operation. `tests/integration/test_frictions.py`,
  `tests/integration/test_order_rejection.py::test_fee_reserve_uses_the_identical_rate_operation_and_currency_rounding`.

## Settings

- `AlphaSettings` reads `ALPHA_*` environment variables and `.env`. No setting builds
  an execution client. [research integrity § No live capital](research-integrity.md#no-live-capital).
- `data_dir` stays the authority for manifests, control state and sensitive metadata; `bulk_data_dir` may
  live on a separately pinned volume for public bulk datasets only.
- `forecast_hub_cache` and `forecast_local_only` are machine-local
  execution details: never put them in run ids, manifests or signal-cache keys. Kronos weight identity is
  model id plus revision. [ADR-0010](../../adr/0010-local-kronos-weights-offline-policy.md).
- `random_seed` (default 7) is a setting; research D0/D1 seeds are frozen, not derived from settings.
  [research integrity § Deterministic seeds and identity](research-integrity.md#deterministic-seeds-and-identity).
- Forecast settings (device, revisions, pretrain cutoff) are covered in [forecast § Settings and leakage](forecast.md#settings-and-leakage).
- A new setting is a field on `AlphaSettings` (`TID251` bans `os.environ`/`os.getenv`; old ones
  carry noqa) and never enters a run id or manifest if machine-local.

## Source identity

- `alpha_core` source bytes feed the v3 run `execution_fingerprint` (`apps/alpha-cli/src/alpha_cli/_identity.py`)
  and the RD-Agent rule profiles ([rdagent § Install and runtimes](rdagent.md#install-and-runtimes)): any byte change,
  comments included, changes those identities. [engineering § Hash-bound source bytes](engineering.md#hash-bound-source-bytes).

## Code map

The bottom layer: frozen domain values (`Bar`, traces, outcomes), the typed error family, the
structural protocols, corporate-action types, the shared fee rate, atomic file publication
(`atomic.py`, for the packages above core) and the typed settings
(`AlphaSettings`, `ALPHA_*` environment variables). It imports nothing internal (import-linter
contract "alpha_core imports nothing internal") and every other package imports it, so a change
here reaches the whole repository.

- The package has no tests of its own; they live in the root suite.
- `fingerprint.py` (`canonical_json`) is the one home of canonical JSON: sorted keys, compact
  separators, NaN fails loud. `sha256_file` is the one home of hashing a whole file, read in
  1 MiB chunks. `tests/unit/test_core_fingerprint.py`;
  [engineering § One home per helper](engineering.md#one-home-per-helper).

<!-- generated: fs.py map packages/alpha-core --block -->
- Code:
  `packages/alpha-core/src/alpha_core/__init__.py`
  `packages/alpha-core/src/alpha_core/atomic.py`
  `packages/alpha-core/src/alpha_core/config.py`
  `packages/alpha-core/src/alpha_core/corporate.py`
  `packages/alpha-core/src/alpha_core/costs.py`
  `packages/alpha-core/src/alpha_core/errors.py`
  `packages/alpha-core/src/alpha_core/fingerprint.py`
  `packages/alpha-core/src/alpha_core/ids.py`
  `packages/alpha-core/src/alpha_core/protocols.py`
  `packages/alpha-core/src/alpha_core/reserve.py`
  `packages/alpha-core/src/alpha_core/types.py`
  `packages/alpha-core/src/alpha_core/universe.py`
- Tests:
  `tests/bias_guards/test_universe_survivorship.py`
  `tests/integration/test_reserve_forecast_eval.py`
  `tests/unit/test_atomic_publication.py`
  `tests/unit/test_corporate_actions.py`
  `tests/unit/test_reserve_crypto_research.py`
  `tests/unit/test_reserve_holdback.py`
  `tests/unit/test_reserve_holdback_commands.py`
  `tests/unit/test_reserve_labels_weights.py`
  `tests/unit/test_reserve_ml_input.py`
  `tests/unit/test_reserve_monte_carlo.py`
  `tests/unit/test_reserve_one_cutoff.py`
  `tests/unit/test_reserve_propfirm.py`
  `tests/unit/test_reserve_research_case.py`
  `tests/unit/test_reserve_research_compare.py`
  `tests/unit/test_reserve_scan_and_archive.py`
  `tests/unit/test_universe_store.py`
<!-- end generated -->

- Check: `uv run python scripts/gate.py check`. Because almost every test imports core, a change
  here maps to a large selection; run `uv run python scripts/gate.py check --all` for the fast tier.
- A unit test for every new value rule or error, and a bias guard if a protocol's read semantics change.

See also: [core-corporate-actions.md](core-corporate-actions.md)
