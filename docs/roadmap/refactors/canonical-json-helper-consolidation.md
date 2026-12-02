# Consolidate canonical-JSON, hash and strict-validator helpers

**Risk:** H

## Scope

Private helpers are re-defined per module, under these names: `_canonical`, `_canonical_json`, `canonical`,
`_sha`, `_sha256`, `_hash`, `_digest`, `sha256_file`, `_text`, `_number`, `_object`, `_integer`, `_finite`,
`_utc` and `_reject_constant`. This command lists their definitions:

```sh
git grep -nE '^\s*def (_canonical|_canonical_json|canonical|_sha|_sha256|_hash|_digest|sha256_file|_text|_number|_object|_integer|_finite|_utc|_reject_constant)\(' -- '*.py'
```

Some modules also call `json.dumps(..., separators=(",", ":"))` inline. Same-named helpers are not all
equivalent (some sort keys, some reject NaN, some allow floats); each must be classified before merging.

## Why

Duplicated encoders and validators drift: a fix to one copy (for example NaN rejection or key
ordering) does not reach the others, and reviewers cannot tell which variant a hash used.

## Invariants at risk

- Every hash-bound output (receipts, manifests, execution traces, research contracts, fixture
  provenance) must stay byte-identical; changing an encoder silently breaks verification of stored
  artifacts.
- Worker copies (`workers/qlib`, `workers/literature`, `workers/rdagent`) stay separate by design:
  they are isolated projects with their own locks and may not import `alpha-*` packages.
- Every byte of the `alpha_research` tree feeds the research implementation hash frozen in approved
  contracts ([rule](../../reference/invariants/engineering.md#hash-bound-source-bytes)), and all
  execution packages feed `_identity.execution_fingerprint`; touching them changes those identities.

## Proof required before/after

- Before: golden tests that re-encode existing committed receipts and fixtures (for example
  `apps/alpha-web/frontend/e2e/fixtures/*.provenance.json`) with each
  current helper and assert byte equality, plus a classification table mapping each definition to
  one canonical variant.
- After: the same golden tests pass unchanged against the shared helper; bias guards, oracles and the
  full gate pass; identity-hash changes are listed and accepted by the owner where unavoidable.

## Suggested slicing

1. Inventory and classify all the definitions; add golden tests (no production change).
2. One shared home per helper ([rule](../../reference/invariants/engineering.md#one-home-per-helper)):
   done for canonical JSON and file hashes (`alpha_core.fingerprint`, semgrep rules
   `alpha-one-home-canonical-json` and `alpha-one-home-file-hash`) and atomic writes (`alpha_core.atomic`,
   `alpha-one-home-atomic-write`); old copies stay listed as exclusions in `.semgrep/alpha.yml`, and the
   validator helpers are open.
3. Migrate one package at a time, starting where no identity hash covers the file.
4. Leave worker copies and identity-bound files for last, each with an explicit owner decision.

## Recommendation

Next: [README.md](README.md#how-to-find-your-next-step).
