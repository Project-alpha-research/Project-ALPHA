---
owner: project layer
sources:
  - packages/alpha-core/src/alpha_core/reserve.py
  - apps/alpha-cli/src/alpha_cli/spine/reserve.py
  - packages/alpha-data/src/alpha_data/context/daily_funding.py
  - workers/rdagent/alpha_factor_data.py
  - apps/alpha-cli/src/alpha_cli/rdagent_factor_eval.py
  - apps/alpha-cli/src/alpha_cli/_rdagent_judge.py
  - apps/alpha-cli/src/alpha_cli/_rdagent_judge_replay.py
  - apps/alpha-cli/src/alpha_cli/rdagent_rule_family.py
  - apps/alpha-cli/src/alpha_cli/rdagent_journey.py
  - apps/alpha-cli/src/alpha_cli/figures/rdagent_journey_figures.py
  - apps/alpha-cli/src/alpha_cli/_rdagent_checks.py
---

# The reserved period: what locks it out

Part of [the reserved period](reserved-period.md). A new RD-Agent source for these rules goes in this page's
front matter.

### Locks it out: RD-Agent

- RD-Agent factor loop: the worker's prepare step and funding read (`alpha_factor_data.py`) and the daily funding reader refuse rows from the date on.
  The evaluator (`rdagent_factor_eval.py`) refuses a panel receipt or factor values that reach it.
  The judge (`_rdagent_judge.py`, `_rdagent_judge_replay.py`) refuses a panel, replay or lineage matrix that reaches it.
  The loop is never given that data ([rules](../invariants/rdagent.md#factor-loop-and-judging)).
- RD-Agent rule families (`rdagent_rule_family.py`): the run aborts if the loader returns a bar or dividend on or after the date.
- RD-Agent journeys: the figures stop at the date and a record that reaches it is refused (`rdagent_journey.py`, `figures/rdagent_journey_figures.py`).
- RD-Agent post-verdict checks (`_rdagent_checks.py`): a replay with an exit on or after the date is refused (`RESERVED_PERIOD`).

### Locks it out: rule tests and setups

- Rule tests (`alpha test`) and setups (`alpha setup find|study|trade`): every bar and dividend read passes the cut-off 2023-12-31 (`spine/reserve.py`).
  `spine/reserve.py` uses one boundary, core's `RESERVED_INSTANT` (the first instant of the reserved day). A row stamped at or after it is held back.
  A row stamped before it is used once it is known. A daily store read keeps it by its stamp (`CUTOFF`, one microsecond before
  the boundary). An intraday store, archive or crypto read keeps it when its interval closes by the boundary.
  Every command applies this one rule. The count of held-back bars comes from a timestamp-only scan.
  A store with held-back bars gives the label `reserved-period-held-back` and one printed sentence.
  The identity of a test is built only from what it may read: the bars and dividends before the boundary. A later row, the held-back count, the label,
  the cut-off note, a data-health verdict and a fingerprint of the whole bar file never enter the run id, the test key, the family or a setup find id
  (`tests/unit/test_run_identity_held_back.py`). A nightly pull that only adds or revises held-back rows keeps every id, so a repeat stays one repeat.
  The manifest still describes the held-back part (`reserve.held_back_bars`). `alpha test --recheck` leaves that description out of the comparison and
  says in `identity_note` when the stored run used the older whole-file fingerprint rule; it then compares the numbers only. Stored runs are never rewritten.
  Exception: a split or dividend known only from the date on is never applied. A store that ends before 2024 but records such an action
  therefore gives other prices, and a new id, than before. Stores with no such action are byte-identical (the pinned run and find ids hold).
  A cited draft must say "held back" or "reserved period seen" when a cited run carries that label (`alpha results check`).
  Study and trade refuse an older find that used the period (`RESERVED_PERIOD_SEEN`). `alpha tool` reads a held-back run with the run's own cut-off.

### Locks it out: search and score commands

- Search and score commands: `alpha optim` (grid and mcpt), `alpha validate`, `alpha backtest oos`, `run`, `portfolio` and `cross-sectional`,
  `alpha scan run`, `alpha scan hypotheses` (and `replay`), `alpha backtest run --manifest-id`, `alpha rules explain`, `alpha lookalike`, `alpha
  unusual`, `alpha labels barrier` and `alpha propfirm run SYMBOL`. They use the same helper
  (`Hold` in `spine/reserve.py`) and the same cut-off, count, label and sentence as rule tests. The earlier of the cut-off and the user's own
  `--as-of` wins. A run with held-back bars records `reserve` and the label `reserved-period-held-back`, and its `research_cutoff` becomes 2023-12-31.
  A store with no bar from the date on keeps its ids and outputs, except that a split or dividend known only from the date on is never applied.
  In text output the command prints the one sentence; with `--json` the result carries the `reserve` field instead, so the JSON stays one object.
  Older stored runs of these commands are not rewritten and are not relabelled; only rule runs derive `reserved-period-seen`.
  The hypothesis scan holds the period back in both lanes. The scan id and the ledger test keys come from the rows before the date only (`data_hash`), so a
  pull that adds or revises later rows keeps the scan id and counts no new try. The held-back count and label are shown in the result, outside identity.
  Equity bars and the split or dividend known only from the date on are never loaded.
  The crypto lane filters inside the parquet scan, so no row stamped on or after the date reaches Python; the count reads timestamps only.
  It counts every such row (bars, funding, open interest) that the user's cut-off would have admitted, so its record is `held_back_rows` and its
  sentence says "rows (bars, funding and open interest)". Other commands keep `held_back_bars` and the standard sentence. A manifest replay reads
  the whole verified artifact (its hash and overlap checks need every row) but builds no bar that closes after the boundary.
  A replay of an older frozen scan is refused by its code hash, as before. `alpha propfirm run` prints the same sentence
  and records the same `reserve` field. `propfirm` adds it to the run id only when a bar was held back, so other ids stay. `alpha propfirm run --from-run`
  reads only a stored equity curve. `alpha monte-carlo` reads with its source run's cut-off, never later than 2023-12-31: a source run that recorded
  none gets 2023-12-31. `alpha labels weights` and `importance` refuse a stored barrier result that holds a bar or event from the date on
  (`RESERVED_PERIOD_SEEN`) and name `alpha labels barrier` as the next step.
