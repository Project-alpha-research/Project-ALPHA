# Reduce `# type: ignore` suppressions

**Risk:** L

## Scope

These commands print how many `# type: ignore` comments tracked Python holds, then the count by error code:

```sh
git grep -c 'type: ignore' -- '*.py' | awk -F: '{s += $2} END {print s}'
git grep -ho 'type: ignore\[[a-z-]*\]' -- '*.py' | sort | uniq -c | sort -rn
```

## Why

Blanket suppressions hide real typing errors under `mypy --strict`, mostly in tests that pass
deliberately malformed values.

## Invariants at risk

- Tests that intentionally pass wrong types (to prove validation) must keep doing so; use `cast` or
  typed helpers rather than weakening assertions.
- `alpha_data/pipeline.py` and other identity-bound files (see the canonical-JSON refactor) change
  runtime identities if edited.

## Proof required before/after

- Before/after: `uv run mypy` clean with fewer ignores; no test assertion changes; protected tiers
  untouched.

## Suggested slicing

1. Tests: replace `arg-type` ignores in malformed-input tests with typed `object` helpers.
2. Source: fix `import-untyped` with stubs where available.
3. Leave identity-bound files for a coordinated change.

## Recommendation

Next: [README.md](README.md#how-to-find-your-next-step).
