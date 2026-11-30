---
owner: domain core
sources:
  - packages/alpha-core/src/alpha_core/corporate.py
  - packages/alpha-core/src/alpha_core/universe.py
  - tests/unit/test_corporate_actions.py
  - tests/unit/test_universe_store.py
---

# Core corporate action and membership invariants

What must hold for the corporate-action and universe-membership values in `alpha_core`. The rest of
the core rules live in [core.md](core.md).

## Corporate actions and membership

- `CorporateAction.knowledge_time` is `announce_date`, else `ex_date` with `knowledge_is_estimated = True`.
  Treat the fallback as an estimate, never as a known announcement. `announce_date` after `ex_date` is
  rejected. [research integrity § Corporate actions: two clocks](research-integrity.md#corporate-actions-two-clocks),
  [ADR-0004](../../adr/0004-two-clock-corporate-actions.md).
- `SPLIT` needs a finite `ratio > 0` (new shares over old: a 4-for-1 split is 4.0); `DIVIDEND` needs a
  finite `amount > 0` in cash per share. Enforced by `tests/unit/test_corporate_actions.py`.
- `pay_date` travels on the action; dividend cash lands at `pay_date`, see [backtest § Dividends](backtest.md#dividends).
- `UniverseMembership` is the interval `[effective_from, effective_to)`; `effective_to` is None while the name
  is a member, and `delisting_return` requires `effective_to`. `members_as_of` is the only sanctioned
  membership read. `tests/unit/test_universe_store.py`, `tests/bias_guards/test_universe_survivorship.py`.
