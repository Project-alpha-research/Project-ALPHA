---
owner: backtest engine
sources:
  - packages/alpha-backtest/src/alpha_backtest/portfolio_replay.py
  - tests/unit/test_portfolio_replay_engine.py
---

# Backtest multi-asset replay invariants

What must hold in the multi-asset weight replay of `alpha_backtest`. The rest of the backtest rules
live in [backtest.md](backtest.md).

## Multi-asset replay

- `run_weight_replay` keeps one cash ledger across symbols; per-symbol engines cannot reconcile a rotating
  cross-sectional book. [ADR-0016](../../adr/0016-isolated-qlib-worker.md).
- Inputs: at least 2 symbols with at least 3 bars each on one aligned daily session grid. Each target
  cross-section covers the full universe, sums to one, has weights in [0, 1], shares one origin and fold,
  executes on the session after its origin, and has `available_at = origin + 23h`.
- Quantities are fixed at the decision close; the next open sets only the price. Sells run before buys; a
  cash shortfall scales all buys pro rata (`PARTIALLY_FILLED`), never borrowing or dropping a symbol.
- Long-only: a short raises. The replay must end flat with every target reconciled to one following open.
  `fee_bps` and `slippage_bps` are finite and in [0, 10000). `tests/unit/test_portfolio_replay_engine.py`,
  `tests/bias_guards/test_ml_replay_future_poison.py`.
