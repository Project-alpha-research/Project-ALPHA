---
owner: strategy layer
sources:
  - packages/alpha-strategies/src/alpha_strategies/rules.py
  - packages/alpha-strategies/src/alpha_strategies/rule_strategy.py
  - packages/alpha-strategies/src/alpha_strategies/signal_replay.py
  - packages/alpha-strategies/src/alpha_strategies/hedged_basis.py
  - tests/unit/test_rules*.py
  - tests/unit/test_signal*.py
  - tests/unit/test_run_identity_rules.py
---

# Strategy rule spec and replay invariants

## Rule specs

- A `RuleSpec` (version 1) is strict JSON: unknown keys fail, at most 12 conditions per side, name at most
  80 characters, `history` a whole number between the longest indicator warm-up and 2,000 bars.
- A rule describes a state on the decision bar (`left op right`, ops `> < >= <=`); there is no "crosses"
  and no order state. Both sides true, or neither, means flat.
- `evaluate_rules` takes exactly `history` trailing bars and raises otherwise. The fixed window keeps the
  decision point-in-time and makes the engine, the Tier-1 surrogate and scans agree bar for bar.
- A non-finite operand on the decision bar (warm-up or undefined statistic) is a `DataError`, never zero.
- Indicator operands are `rules.RULE_ARITY`: `INDICATOR_ARITY`, the table `alpha chart overlays` accepts (every chart
  indicator except `rsi_pc1`, whose PCA lives in `alpha_research`), plus the rule-only channels `highest` and
  `lowest` (`CHANNEL_FIELDS`: `field` is the price source). The chart mirrors only
  `INDICATOR_ARITY` and `INDICATOR_FIELDS` (the multi-series fields); `FLOAT_FIRST` marks `hawkes`, whose first
  parameter is a decay rate, not a window. A channel includes the bar it is read on; `lag = 1` excludes it.
- `RuleStrategy` sets `min_history = spec.history`, and its indicator snapshot records every operand's value on
  the decision bar. It computes each operand once per bar (`evaluate_values`); the decision and the snapshot read
  the same value. A non-finite snapshot value fails the run (`IndicatorTrace` requires finite values), also when
  the decision did not reach that condition.
- Sources are `high`, `low`, `close` only (the history the base keeps). A source or indicator `lag` is a
  non-negative integer: bar t reads bar t - lag, on the same decision window, so warm-up grows by the lag. An omitted
  or zero lag keeps the original bytes. `tests/unit/test_rules_source_lag.py`, `test_rules_indicator_lag.py`.
- `canonical_json` (sorted keys, compact separators, no NaN) is the run-identity byte string and
  `spec_sha256` hashes it. Never change how an existing spec serialises: it changes run ids.
  `tests/unit/test_run_identity_rules.py`. Bias guard: `tests/unit/test_rules_bias_guard.py`.

## Replay and sandbox strategies

- `SignalReplay` replays a precomputed per-bar signal by bar index; an index the cache does not cover is a
  `DataError`, so a schedule mismatch aborts the run. `tests/unit/test_signal_replay.py`.
  [ADR-0009](../../adr/0009-forecast-leakage-and-tier2-cost-policy.md).
- `hedged_basis.py` only evaluates an already-materialised point-in-time crowding event stream. It builds
  no orders, connects to no venue, and never treats either leg as a universal crypto price.
  [ADR-0033](../../adr/0033-governed-crypto-crowding-research-and-sandbox-basis.md).
