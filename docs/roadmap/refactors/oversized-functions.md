# Break up oversized functions

**Risk:** M

## Scope

On 2026-11-14 `tests/fixtures/code-size-baseline.json` capped 94 functions over the then 150-line limit (`def` line
to last line; `tests/unit/test_code_size.py` now enforces 80): 52 of 151-200 lines, 31 of 201-300,
11 over 300, 20,661 lines in all. Largest: `_suite.py::build_suite_plan` 889,
`alpha_qlib_worker/real.py::_fold_model` 394, `tabular_adapters.py::fit_tabular` 329,
`research_intake.py::draft_exploration_contract` 325, `_artifacts.py::write_execution_trace` 325,
`portfolio_replay.py::run_weight_replay` 321, `alpha_research/gate_packet.py::build_research_gate_packet`
319 (since deleted).

| Group | Functions | What a change costs |
|---|---:|---|
| `control_store.py` (since deleted) | 18 | none: nothing left to split |
| other approval-bound files (`research_intake.py`, `alpha_research/gate_packet.py` (since deleted), `_artifacts.py`, `artifact_contract.py`) | 6 | research or daily-rule approvals; `alpha_research` is also quant tier (mutation gate) |
| isolated workers (`workers/qlib`, `workers/rdagent`) | 5 | worker tests and CI jobs; no approval for Qlib |
| harness scripts (`scripts/gate*.py`, `harness_quant.py`, `mutation_sweep.py`, browser lanes) | 5 | protected files: reviewed pull request |
| `alpha_data` | 3 | owned by the data stream while it works there |
| everything else (`research_cmds.py` 6, `research_gate_packet.py` 4, command modules, `_suite.py`, backtest, strategies, web) | 56 | run fingerprints only |

## Why

A function over 150 lines cannot be reviewed or tested in isolation; the worst have many
parameters (`crypto_data_cmds.py::_acquire_result` takes 22).

## Invariants at risk

- D1/D2 seeds, suite plans and execution fingerprints are frozen: refactoring must not change any
  planned seed, ordering or serialized plan byte.
- Any `alpha_cli` edit changes `_identity.execution_fingerprint` for new runs (expected; state it).
- Crypto acquisition receipts and bounded transport behaviour (timeouts, page limits, refusals)
  stay identical.

## Proof required at each step

- Before: a characterisation test of the function's observable output on representative inputs
  (serialized suite plans for `build_suite_plan`; full D1/D2 command outputs on fixtures; recorded
  receipts with an injected transport for the crypto fetchers), unless an existing golden already
  pins it.
- After: identical outputs, exit codes and receipts; the baseline entry lowered or removed in the
  same change; oracle and bias-guard tiers pass.

## Plan

1. **Done in #153.** **`build_suite_plan` (889 lines)** first, on its own: a characterisation test over the suite
   specs in the tests, then extract one stage at a time. It is 889 of the unbound group's 12,700 lines and
   touches no approval.
2. **Done on branch `m6/research-cmds-split` (golden `tests/integration/test_research_cmds_golden.py`).**
   **`research_cmds.py`'s six** (`_run_confirm`, `_run_deep`, `run_research`, `_approval_payload`,
   `draft_confirmation`, `draft`): share the confirm and deep scaffolding; covered by the existing
   research CLI tests. `research_cmds.py` is not itself hashed: it computes the research binding
   of `alpha_research` and four other modules. Leave `_research_code_paths`,
   `_implementation_hashes` and `_byte_code_hash` untouched, and no research approval changes.
   Superseded: `research_cmds.py`, those functions and the golden test were deleted by research-commands-gone.
3. **The rest of the unbound group** only when a feature edits the function: the feature's pull
   request splits it to 80 lines or fewer (the size test then requires removing its baseline entry).
4. **Bound groups** in a renewal window the owner chooses (`_artifacts.py`,
   `artifact_contract.py`, native files) or a research re-approval the owner schedules
   (`alpha_research`; `research_intake.py` was deleted by research-helpers-gone).

## Recommendation

Steps 1 and 2 now: together about 2,300 lines in two files that most of the waiting features
read, no approval cost. Everything else as features touch it; the size test already stops growth,
and bound functions wait for a renewal window the owner chooses.
