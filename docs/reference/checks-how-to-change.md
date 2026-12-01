---
owner: development tooling
sources:
  - .github/workflows/ci.yml
  - .github/workflows/mutation-weekly.yml
  - scripts/gate.py
  - scripts/gate_test_durations.json
---

# How to change the checks

Split by heading from [checks § How to change it](checks.md#how-to-change-it) to keep that page in
its byte budget.

- `gh workflow run mutation-weekly.yml --ref <branch> -f module=<path>` runs one module's fragments
  and skips `aggregate` (a partial sweep is not a sweep).
- On CI the doctor's machine-readiness section is listed, never enforced.
- Re-measure times from `gh run view <id> --json jobs` and update the column in the same change.
- Shard balance comes from `scripts/gate_test_durations.json`; refresh it from the `test-durations`
  artifact of a recent run (`gate.py durations`). Stale times unbalance shards but never drop tests.
- A shard stops after ten failed tests (`--maxfail=10`), so a broken run turns red early. The
  unsharded `backend-tests` run (local, nightly) runs to the end and lists every failure.
- Moving a check between tiers must not weaken bias guards, oracles, acceptance or determinism
  tests ([research integrity § Protected and hidden tests](invariants/research-integrity.md#protected-and-hidden-tests)).
