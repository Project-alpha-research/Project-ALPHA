---
owner: study projections
sources:
  - packages/alpha-study/src/**
  - tests/unit/study/test_*.py
---

# Study invariants

What must hold in `alpha_study` (`packages/alpha-study/src/alpha_study/`): Setup Lab's causal setup
specs, strict content-hashed feature contracts, reference-only authority records and the closed operator
registry. The package is not an authority. The event and factor tables, the workspace projections, the
double-bottom adapter and the blind semantic read are gone.

## Package boundary

- Import only `alpha_core` and `alpha_research`. Never import strategy,
  backtest, validation, forecast, CLI, MCP or web code. Enforced by the import-linter contract
  `alpha_study composes only research-plane primitives` in `pyproject.toml`; declared dependencies are
  pinned by `tests/unit/study/test_package_boundary.py`.
  [ADR-0035](../../adr/0035-generic-study-composition-and-external-capability-adapters.md).
- Lower layers and the MCP and web surfaces must not import `alpha_study`; their contracts forbid it.
  Only `alpha_cli` composes it. [engineering § Import layers](engineering.md#import-layers).
- The package owns no persistence, CLI commands, UI, external dependencies, approvals, D1/D2 transitions,
  promotion, paper, broker or order authority. D1 stays owner-launched.

## Projection only

- Every serialised contract carries `authority: "none"` and `lineage_verification: "unverified_reference"`;
  `from_dict` rejects any other claim. Keep records content-hashed references to existing
  authoritative records. [research integrity § Owner authority](research-integrity.md#owner-authority).
- Only an existing-authority CLI verifier may upgrade a reference into usable point-in-time
  lineage. Map any new analytical or authority-linked code to that seam before adding it.
- `authority.py` references (`OperatorRegistrationV1`, `DetectorValidationV1`, `ExplorationMandateV1`)
  are permanently `not_checked`. They perform no live lookup and create no D1 reservation, verdict or
  launch authority. `tests/unit/study/test_authority.py`.
- The id checks (`_project_id` canonical UUID, `_content_id` prefix plus hash) live once in `_contracts.py`.

## Clocks and canonical form

- A feature value is never available before it was observed, before its vintage or before any of its
  sources was. `tests/unit/study/test_values.py`.
- Timestamps must be timezone-aware and serialise as UTC; floats must be finite; key sets must match
  exactly. Hash with `canonical_study_sha256`, the `alpha_research` canonical JSON convention.
  [research integrity § Immutable, hash-bound artefacts](research-integrity.md#immutable-hash-bound-artefacts).

## Setup causality

- Daily `setup/` expressions read only the current and earlier rows: shifts of n ≥ 1, trailing
  full windows, causal EWM and row-wise logic. Non-finite values become null; text length, nesting
  and emitted size are bounded so a pathological expression fails loud.
- A spec's `[context]` aliases read `ctx_<alias>` columns the CLI attached ([rules](cli-setups-context.md#setup-context)).
  They add no warm-up and a null is never true.
  `alpha_study` reads no table.
- Exit direction defaults to long. Only short adds a direction key to the serialized spec, preserving the identity of earlier finds.
- Filters decide the reason in file order. A trigger window that runs past the last bar is
  `pending` / `pending-trigger`, never `no-trigger`. Entry is only the next bar's open.
- `tests/bias_guards/test_setup_future_poison.py` truncates and poisons later bars (x1000, huge,
  NaN, missing volume) and catches hand-built leaky twins at expression and evaluator level.
- `event_ts` is the bar on whose close the event became known, not the pattern's extreme. A swing
  low is written `prev(low, k) == lowest(low, 2k + 1)`, true only k bars after the low; a double
  bottom so written is never reported before its second low plus k bars, and replacing later bars
  changes nothing decided by then (`tests/unit/test_setup_known_on.py`).

## Operator registry

- `_operator_registry.py` is a closed, Git-owned registry. It holds only `double_bottom.v1`
  (`alpha_research.patterns.detect_double_bottom_events`), pinned by code, dependency-lock and environment
  hashes. An unregistered operator id raises `DataError`; mutable detector definitions never go to SQLite.
- Its declared `output_schema`, `EventTableV1`, names a table that is gone; the declaration is
  hash-pinned and unchanged (`tests/unit/study/test_study_contract_determinism.py`).

## External capabilities

- No generic-study dependency is adopted. Each external candidate (Qlib, RD-Agent, indicator libraries)
  stays deferred until separately approved and isolated; the Qlib worker stays outside `alpha_study`.
  [ADR-0011](../../adr/0011-evidence-gated-external-integrations.md),
  [research integrity § Models and isolated workers](research-integrity.md#models-and-isolated-workers).

## Code map

An additive research-plane seam: Setup Lab's setup specs, strict immutable feature contracts, one closed
operator registry and `not_checked` references to existing research records. It may import `alpha_core` and
`alpha_research` (import-linter contract "alpha_study composes only research-plane primitives").
It owns no persistence, commands, approvals, evidence or trading authority.
[ADR-0035](../../adr/0035-generic-study-composition-and-external-capability-adapters.md)

- Code: `packages/alpha-study/src/alpha_study/`.
- `setup/`: frozen daily idea specs, causal expressions and candidate inspection; no exits simulated.
  `setup/context.py`: the `[context]` alias rules and the true-bar and spell counts; it reads no table.
- Tests: `tests/unit/study/` (its own folder),
  `tests/unit/test_setup_{spec,expr,evaluate,known_on,context_spec}.py`; bias guard
  `tests/bias_guards/test_setup_future_poison.py`.
- Check: `uv run python scripts/gate.py check`; `uv run lint-imports` keeps the seam one-way.
- Tests: a round-trip determinism test for every new contract and a future-poison guard for any
  projection that reads time.
