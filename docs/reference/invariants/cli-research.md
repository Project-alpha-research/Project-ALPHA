---
owner: command line research
sources:
  - apps/alpha-cli/src/alpha_cli/research_*.py
  - apps/alpha-cli/src/alpha_cli/strategy_candidate*.py
  - tests/unit/test_research_*.py
  - tests/integration/test_research_*.py
---

# Command line research invariants

Being removed (owner decision 2026-11-23): see
[owner-decisions-6.md](../project/owner-decisions-6.md#2026-11-23-remove-the-old-research-case-machinery-export-first).

What must not break when changing the `research_*` modules that remain of the removed Research Case lane. The alpha
research command group is gone; no command captures, approves or runs a case. The D0, D1 and D2 engines were removed, as were the
gate-packet projections, the verified blind semantic read and the store that held the cases, contracts, attempts and
decisions. The sections below that describe the store's rules are the dated record of the lane.
The project-wide rule lives in [research integrity § Research before strategy](research-integrity.md#research-before-strategy);
this file holds the command-line specifics.

## Phases and words used here

- A Research Case (removed) was the finite, governed study a project started with.
  [ADR-0019](../../adr/0019-governed-research-cases-before-strategy-development.md)
- D0 (removed) was the synthetic pilot on canned data. D1 (removed) was registered discovery on research-only data.
- D2 (removed) was the one-shot sealed confirmation. D3 (removed) was the final holdout share.
- Gate 1 was the removed D0 gate on the `double_bottom` detector with `second_trough_confirmable` availability.
- The 60/20/20 group-atomic split of the evidence shares is owned by `alpha_research` and pinned by
  `tests/unit/test_research_topology.py`.

## Contracts and approvals

- An approval froze an `analysis_plan` (`research_analysis_plan.py`: registered families, bounded grids, one primary
  plus frozen Holm/falsification multiplicity; blanket batteries rejected).
  [ADR-0025](../../adr/0025-empirical-d1-research-runner-admission.md)
- The store that approved contracts and authorised the sealed D2 share was removed; the dated rules are in
  [ADR-0026](../../adr/0026-d2-confirmation-readiness-gate-promotion-override.md).

## Implementation hash

- Every approved contract froze `code`, `dependency_lock`, `environment` and `evaluator` fingerprints. The run
  commands that recomputed them, refused to start on drift and marked D2 contaminated were removed.
- `code` was the structural digest (scheme 2, [ADR-0045](../../adr/0045-approvals-bind-code-structure.md); the
  digest module is gone) of every file under `packages/alpha-research/src/alpha_research` plus
  the research intake module, the research runtime and the crypto research runtime (all since deleted) and
  `research_crypto_data.py`;
  approvals before ADR-0045 froze exact bytes (scheme 1). `dependency_lock` was the repository `uv.lock` bytes.
- General rule: [engineering § Hash-bound source bytes](engineering.md#hash-bound-source-bytes).

## Mechanical evidence

- Never treat a producer flag as authority. Completed evidence of the removed D0, D1 and D2 engines was read only after
  the engine that wrote it recomputed it; those engines and the store that admitted it are gone, so no code trusts that
  evidence's stored bytes or flags.
- A removed D2 run read its sealed share exactly once.
- Research runs carried an EXPLORATORY or REGISTERED CONFIRMATORY watermark and no orders, fills, sizing or costs.
- Statistical method rules: [research integrity § Statistical evidence](research-integrity.md#statistical-evidence).

## Launch budgets and recovery

- Never auto-reconcile a stale job of the removed D1/D2 runs from a local PID check: `ALPHA_DATA_DIR` may be shared and there is no trusted
  owner-host identity. Stale-job reconciliation skips `research:event-study` jobs (`job_store.py`), and
  `alpha project job-status` refuses to set a terminal status on them (`jobs_cmds.py`).

## Owner decisions

- Approving, rejecting and deciding a case were owner actions; they were removed with alpha research, and they are
  absent from MCP forever.
  See [research integrity § Owner authority](research-integrity.md#owner-authority).
- The recorded actor string is audit text, not cryptographic identity or proof of presence; never claim otherwise.
- The decision records (`record_research_decision` and the rules on outcomes, early decisions and a contaminated D2)
  went with the store; no code records or reads a case decision any more.

## Strategy promotion and overrides

- The strategy-version link to a confirmation contract and an `advance_to_strategy` decision were removed with the store.
- The `override-research-gate` command was removed. Backtest commands still take `--research-gate-override`.
- Runs under an override carry the permanent `EXPLORATORY / RESEARCH GATE NOT COMPLETED` watermark, which forks run
  identity (`run_store.RESEARCH_GATE_OVERRIDE_WATERMARK`, `_artifacts.research_gate_override_identity`). Enforced by
  `tests/integration/test_research_gate_watermark_cli.py`.

## Projections and dossiers

- The scorecard, checklist, evidence hub and decision-view projections went with the CLI research gate packet module.
  The tiered readiness derivation went with the store; its dated rule is in
  [ADR-0027](../../adr/0027-tiered-research-readiness-semantics.md).
- Dossiers under `data_dir/research/projects/<project_id>/` were deterministic, tamper-checked projections (the
  research dossier module that wrote and checked them is gone). Never parse them back into control state; SQLite is the
  only mutable authority.
- The verified blind semantic read is gone; the semantic ledger fails loud where it needed a
  verified semantic source.
- Research protocols are git-owned under `.agents/skills/alpha-research-protocols/`. `research_protocols.py` checks
  every file against its indexed hash and fails loud on drift; context packets cite `protocol_content_hash`.

## Research data and crypto research

- A registered dataset is a `research_only` `rd_<sha256>` reference bound to exact snapshot-manifest or provenance bytes
  (kind `snapshot` or `store_slice`; QuantPad registration was removed 2026-11-14, existing `quantpad_receipt` rows
  stay readable). [ADR-0023](../../adr/0023-research-dataset-registration-and-quantpad-lane.md) The data audit, the
  registered-dataset bar loader and the crypto crowding engines and snapshot binding were removed with the D1 and D2 engines.
  [ADR-0033](../../adr/0033-governed-crypto-crowding-research-and-sandbox-basis.md)
- The crypto crowding reads (`research_crypto_data.py`) and `strategy-candidate run` cut at the reserved boundary
  ([reserved period](../project/reserved-period.md)).
- The hedged-basis development candidate is sandbox-only: `hedged_basis_paper_preflight` always returns BLOCKED with
  no connection, order or readiness credit (`strategy_candidate.py`).

## Process boundaries

- The literature worker (`_run_literature_worker`) starts with a fixed minimal environment (no inherited credentials),
  `uv run --locked --no-sync`, `UV_OFFLINE=1`, its own session and resource limits. It keeps a valid explicit
  `UV_CACHE_DIR`, else uses a temporary cache removed afterwards; an invalid explicit cache fails before start.
  [ADR-0024](../../adr/0024-literature-acquisition-worker-and-claim-model.md)
- Worker isolation in general: [research integrity § Models and isolated workers](research-integrity.md#models-and-isolated-workers).
