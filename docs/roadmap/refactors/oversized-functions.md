# Break up oversized functions

**Risk:** M

## Scope

The `functions` map of [`tests/fixtures/code-size-baseline.json`](../../../tests/fixtures/code-size-baseline.json)
caps each function over `FUNCTION_LIMIT` in `tests/unit/test_code_size.py` (`def` line to last line; the same
test enforces it). This command prints how many there are, their lines in all and the ten largest:

```sh
python3 -c "import json; f = json.load(open('tests/fixtures/code-size-baseline.json'))['functions']; print(len(f), sum(f.values())); [print(v, k) for k, v in sorted(f.items(), key=lambda i: -i[1])[:10]]"
```

| Group | What a change costs |
|---|---|
| former approval-bound files (`_artifacts.py`, `artifact_contract.py`) | run fingerprints only: the bindings ended (plan step 4) |
| isolated workers (`workers/qlib`, `workers/rdagent`) | worker tests and CI jobs; no approval for Qlib |
| harness scripts (`scripts/gate*.py`, `harness_quant.py`, `mutation_sweep.py`, browser lanes) | protected files: reviewed pull request |
| `alpha_data` | owned by the data stream while it works there |
| everything else (command modules, backtest, strategies, web) | run fingerprints only |

## Why

A function over the limit cannot be reviewed or tested in isolation; the worst have many parameters.

## Invariants at risk

- Seeds and execution fingerprints are deterministic: refactoring must not change any seed, ordering or
  output byte.
- Any `alpha_cli` edit changes `_identity.execution_fingerprint` for new runs (expected; state it).
- Crypto acquisition receipts and bounded transport behaviour (timeouts, page limits, refusals)
  stay identical.

## Proof required at each step

- Before: a characterisation test of the function's observable output on representative inputs
  (for example recorded receipts with an injected transport for the crypto fetchers), unless an
  existing golden already pins it.
- After: identical outputs, exit codes and receipts; the baseline entry lowered or removed in the
  same change; oracle and bias-guard tiers pass.

## Plan

1. **Done in #153.** The suite-plan builder was split first, on its own; its file has since been deleted.
2. **Done on main:** no `research_cmds.py` function has a baseline entry; research-commands-gone deleted
   the file.
3. **The rest** only when a feature edits the function: the feature's pull request splits it to within
   `FUNCTION_LIMIT` in `tests/unit/test_code_size.py` (the size test then requires removing its baseline entry).
4. **Former bound functions** follow step 3: the approval bindings ended with native-binding-gone and
   research-commands-gone.

## Recommendation

Steps 1 and 2 are done. Next: [README.md](README.md#how-to-find-your-next-step).
