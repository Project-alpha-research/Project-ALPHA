---
owner: command line runs and validation
sources:
  - apps/alpha-cli/src/alpha_cli/spine/setup_context.py
  - tests/unit/test_setup_context_*.py
---

# Command line setup context invariants

This page also routes `alpha context` ([context data](data-context.md)) and `alpha options`
([option series](data-options.md#derived-series)).

## Setup context
- A spec may add `[context]`: alias → `series@key` (a [derived series](data-derived.md#derived-series-and-the-one-join); the key is declared, `SELF` is the
  asset's own symbol). A chart-pattern series binds only with `SELF`
  ([rule gate](cli-rule-context-gate.md#context-gate-plan)). Aliases are number sources in `event`, `filters`, `trigger` and
  `reference`, not in `[exit]`. An alias may not be a price
  source, a function or a filter or reference name. Without `[context]` the spec keeps its old identity, ids and files.
- `spine/setup_context.py` makes the only call to `attach_context` (cut 2023-12-31) and hands plain `ctx_<alias>` columns to `alpha_study`, which
  imports no data code. The rule-test gate (`_context_gate`) uses the same `attach_bindings` call. The used rows hash includes the
  alias name, so in Setup Lab a renamed alias gives a new context fingerprint; the rule gate hashes under canonical names.
  Context holds its own warm-up as null, so aliases add no warm-up. A null never makes a condition true:
  `for_bars` and `within_bars` over context are three-valued, so `not` of a window with a missing value is not true.
  `[exit]` refuses an alias with a plain error: exits run on the price bars alone (a current limit, not a safety rule).
- A filter that reads a context value older than its limit rejects the event as `context-stale`. Other nulls (not yet known, delayed release,
  series warm-up) are `warm-up` and are not drawn. Each find asset records `context`: nulls by reason and bars with a value
  (they add up to the bars), the span with a value, and for each condition the bars where it was true and its separate spells.
  The text always says days overstate the sample.
- Label `short-context-history` when the span with a value is under 3 years. Study and trade carry the label, the block and the sentence.
- Identity: a context spec adds the hash of the rows used and the recipe version to each asset's data key, never a table file hash, so rows added after
  the reserved day do not make a new find or test. The spec change itself is a new test in the same `setup:<idea>` family.
- Study and trade attach again and compare that hash with the find's. A difference is `DATA_CHANGED_SINCE_FIND`; `--recheck` raises it too.
  Random controls sit in each asset's own span: from its first to its last bar where every alias has a value. A short stale
  gap inside the span stays drawable for controls (the draw needs one unbroken run of bars); the block counts those bars.
- Reading only: no pass or fail, no advice, never `clear of chance`. [Tool card](../../../research/tools/setup-find.md).
