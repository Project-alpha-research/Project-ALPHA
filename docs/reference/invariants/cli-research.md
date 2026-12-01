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

What must not break when changing the `research_*` modules that remain of the governed Research Case lane and
the store's contract rules. The alpha research command group is gone; no command captures, approves or runs a
case any more. The D0, D1 and D2 engines, the gate-packet projections and the verified blind semantic read are gone
too, so the store fails loud wherever only they could re-verify evidence (`_research_engine_gone` in
`control_store.py`): a completed D0, D1 or D2 attempt, a decision on a consumed D2, the close of an
`advance_to_strategy` case and every semantic source.
The project-wide rule lives in [research integrity § Research before strategy](research-integrity.md#research-before-strategy);
this file holds the command-line specifics.

## Phases and words used here

- A Research Case is the finite, governed study a project starts with. `ControlStore.capture_research_case`
  creates one and enters triage atomically. [ADR-0019](../../adr/0019-governed-research-cases-before-strategy-development.md)
- D0 is the synthetic pilot: canned fixture data, no market claim. D1 is registered discovery on real research-only
  data. D2 is the one-shot sealed confirmation. D3 is the final holdout share; research never reads it.
- Gate 1 was the D0 gate: the contract-bound canonical `double_bottom` detector with `second_trough_confirmable`
  availability. Its engine is gone, so a case can no longer pass it.
- The 60/20/20 group-atomic split of the evidence shares is owned by `alpha_research` and pinned by
  `tests/unit/test_research_d2_boundary.py`.

## Contracts and approvals

- Never approve a contract with unresolved material: approval requires schema `ResearchContractV1`,
  `approval_ready=true` and zero `blocking_questions` (`control_store.py`).
- Approval freezes an `analysis_plan` (`research_analysis_plan.py`: registered families, bounded grids, one primary
  plus frozen Holm/falsification multiplicity; blanket batteries rejected).
  [ADR-0025](../../adr/0025-empirical-d1-research-runner-admission.md)
- The confirmation contract must keep the exploration parent's D2 boundary hash (`control_store.py`).
- Approving the confirmation authorises the sealed D2 share and enters `sealed_confirmation`. D2 needs
  an `empirical_dataset` boundary authority; a synthetic acceptance boundary can never authorise it.
  [ADR-0026](../../adr/0026-d2-confirmation-readiness-gate-promotion-override.md)
- A revision before D2 may reuse a D2 boundary only as `unopened_sealed_reuse`, and only while no D2 share in the
  project was ever authorised. Otherwise it must use `non_overlapping_future` or `external_replication` data with a
  distinct boundary (`ControlStore._require_revision_d2_reuse`).

## Implementation hash

- Every approved contract froze `code`, `dependency_lock`, `environment` and `evaluator` fingerprints. The run
  commands that recomputed them, refused to start on drift and marked D2 contaminated went with alpha research.
- `code` was the structural digest (scheme 2, [ADR-0045](../../adr/0045-approvals-bind-code-structure.md),
  `_structural_digest.py`) of every file under `packages/alpha-research/src/alpha_research` plus
  the research intake module, `research_runtime.py` and `research_crypto_runtime.py` (all since deleted) and
  `research_crypto_data.py`;
  approvals before ADR-0045 froze exact bytes (scheme 1). `dependency_lock` was the repository `uv.lock` bytes.
- General rule: [engineering § Hash-bound source bytes](engineering.md#hash-bound-source-bytes).

## Mechanical evidence

- Never treat a producer flag as authority. Completed D0, D1 and D2 evidence was admitted and read only after the
  engine that wrote it recomputed it; those engines are gone, so the store refuses that evidence rather than trust its
  stored bytes or flags.
- A D2 run reads its sealed share exactly once and consumes D2; a consumed D2 can no longer reach `research_decision`.
- Research runs carried an EXPLORATORY (D1) or REGISTERED CONFIRMATORY (D2) watermark and no orders, fills, sizing or
  costs; the store still checks a run's manifest against its contract before it reads any attempt.
- Statistical method rules: [research integrity § Statistical evidence](research-integrity.md#statistical-evidence).

## Launch budgets and recovery

- D0 has at most three lifetime launches per contract (`_D0_MAX_LAUNCHES`). The store's D0 launch reservation went with
  the D0 engine; an existing reservation still terminalises only through its own attempt and is never refunded or
  reset.
- Never auto-reconcile a stale D1/D2 job from a local PID check: `ALPHA_DATA_DIR` may be shared and there is no trusted
  owner-host identity. Stale-job reconciliation skips `research:event-study` jobs (`ControlStore`), and
  `alpha project job-status` refuses to set a terminal status on them (`jobs_cmds.py`).
- The store finds failed D1 journals by project plus exact contract, stage and attempt in one SQLite read snapshot
  (`list_failed_d1_recovery_journals`), so unrelated job volume cannot hide a match.

## Owner decisions

- Approving, rejecting and deciding a case are owner actions; with alpha research gone no surface reaches them, and
  they are absent from MCP forever.
  See [research integrity § Owner authority](research-integrity.md#owner-authority).
- The recorded actor string is audit text, not cryptographic identity or proof of presence; never claim otherwise.
- `record_research_decision` requires `actor_kind="human"`, and `advance_to_strategy` requires outcome SUPPORTED.
- A decision after a consumed D2 needed the mechanical D2 classification; its engine is gone, so that decision fails
  loud. A contaminated D2 can only be recorded as INVALID with revise, park or reject.
- An early decision (D2 still sealed) may only be INCONCLUSIVE or INVALID with revise, park or reject. CONTRADICTED is
  always refused on that path; no code path yet accepts the lineage-bound non-synthetic evidence it would need.
- A contaminated D2 (it was marked so on implementation drift, sealed-dataset byte drift or an integrity error while
  loading the sealed share) has INVALID as its only exit.

## Strategy promotion and overrides

- A governed strategy version must link the approved confirmation contract and the owner's `advance_to_strategy`
  decision (`ControlStore` strategy-version creation). Only migrated pre-launch projects are grandfathered, and normal
  APIs can never grant grandfathering.
- An `advance_to_strategy` case cannot close: its closing step recorded a strategy promotion packet bound to the
  research gate packet, and the gate packet is gone.
- `override-research-gate` is trusted-local, needs actor and reason, fails on grandfathered or already-passed gates, and
  a later pass re-locks the gate.
- Runs under an override carry the permanent `EXPLORATORY / RESEARCH GATE NOT COMPLETED` watermark, which forks run
  identity (`run_store.RESEARCH_GATE_OVERRIDE_WATERMARK`, `_artifacts.research_gate_override_identity`). Enforced by
  `tests/integration/test_research_gate_watermark_cli.py`.

## Projections and dossiers

- The scorecard, checklist, evidence hub and decision-view projections went with `research_gate_packet.py`.
  `research_readiness.py` keeps the tiered readiness derivation; it reports enumerated states, never a numeric total.
  [ADR-0027](../../adr/0027-tiered-research-readiness-semantics.md)
- The dossier-embedded `research_case_summary` shape never gains keys (its bytes are hash-pinned in the dossier).
- Dossiers under `data_dir/research/projects/<project_id>/` were deterministic, tamper-checked projections (the
  research dossier module that wrote and checked them is gone). Never parse them back into control state; SQLite is the
  only mutable authority.
- The verified blind semantic read (`study_semantic.py`) is gone; the semantic ledger fails loud where it needed a
  verified semantic source.
- Research protocols are git-owned under `.agents/skills/alpha-research-protocols/`. `research_protocols.py` checks
  every file against its indexed hash and fails loud on drift; context packets cite `protocol_content_hash`.

## Research data and crypto research

- A registered dataset is a `research_only` `rd_<sha256>` reference bound to exact snapshot-manifest or provenance bytes
  (kind `snapshot` or `store_slice`; QuantPad registration was removed 2026-11-14, existing `quantpad_receipt` rows
  stay readable). [ADR-0023](../../adr/0023-research-dataset-registration-and-quantpad-lane.md) The data audit, the
  registered-dataset bar loader and the crypto crowding engines and snapshot binding went with the D1 and D2 engines.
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
