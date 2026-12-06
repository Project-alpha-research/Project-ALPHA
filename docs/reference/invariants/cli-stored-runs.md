---
owner: command line runs and validation
sources:
  - apps/alpha-cli/src/alpha_cli/spine/reading_read.py
  - apps/alpha-cli/src/alpha_cli/run_store.py
  - apps/alpha-cli/src/alpha_cli/artifact_contract.py
  - apps/alpha-cli/src/alpha_cli/spine/run.py
  - apps/alpha-cli/src/alpha_cli/spine/confirm_run.py
  - apps/alpha-cli/src/alpha_cli/spine/setup_study.py
  - apps/alpha-cli/src/alpha_cli/spine/setup_trade.py
  - apps/alpha-cli/src/alpha_cli/ml_run.py
---

# Stored runs invariants

## Opening a stored run

- `StoredRuns(home).open(run_id)` (`alpha diagnose`, `alpha results show`): exact id; first manifest in `RUN_DIRS`,
  `setup-studies`, `setup-trades`, `setups`.
- `fact` and `flags` (`alpha results cite`, `check`, `compare`) and `correlate` use `open(ref, prefix=True)`: one
  unique hex prefix over the same folders without `setups`. `cite` itself takes an exact id.
- Fingerprints: schema 3 by artifact contract; study/trade by `files`; find or schema none/1/2 unchecked; others
  unreadable. The manifest's own SHA-256 is in its ledger row (Manifest fingerprint); opening does not read it.
- Check before parse, once per run per command, never across commands (cost accepted 2026-12-04).
- `checked`, `older run: no file fingerprints`, `setup find: no file fingerprints`; changed is `STORED_FILES_CHANGED`
  (no reading), under a test id `stored files changed`.
- `alpha results` and `alpha next` use `listed(run_id)`, which never raises: a failed run's row says `stored files
  changed` or `stored run unreadable`, with null JSON `reading` (`alpha results` adds `reasons.reading`).
- Reads of a run the command just wrote bypass it.

## Manifest fingerprint

- A row written by the call that stored a run adds `manifest_sha256`, the SHA-256 of that run's `manifest.json` bytes:
  a rule test (also the late row of a stored run that had none), a reserved confirmation, a setup study or trade that
  ran, and every `alpha ml run`. Repeats served from the stored run, error rows and every other kind add none.
  `alpha test --json` does not show it.
