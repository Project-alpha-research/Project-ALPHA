---
owner: command line runs and validation
sources:
  - apps/alpha-cli/src/alpha_cli/toolbox/**/*.py
  - apps/alpha-cli/src/alpha_cli/tool_cmds.py
  - apps/alpha-cli/src/alpha_cli/_rdagent_checks.py
  - tests/unit/test_toolbox_*.py
---

# Command line toolbox

Rules for the toolbox catalogue behind `alpha tool`: which checks are registered, how to add one and the honesty rules
for runs. The rules for follow-up tools on one rule test are in [cli-investigation-tools.md](cli-investigation-
tools.md). Why the toolbox exists: [toolbox](../project/components/toolbox.md).

## Adding a check

1. Write a `ToolSpec` (`toolbox/contract.py`) in a module under `toolbox/families/`. The id prefix is the family; the modules are
   the `*.py` files and the splits `*_a.py`, `*_b.py` ... (a module holds at most 300 lines).
2. Add it to the explicit tuple `SPECS` in `toolbox/registry.py`. Nothing is found automatically. The first sixteen
   registered ids: `market.attribution`, `market.vol_regimes`, `market.changepoints`, `performance.downside_ratios`,
   `robustness.start_end_dates`, `trades.side_contribution`, `trades.concentration`, `costs.break_even`,
   `resampling.sharpe_interval`, `resampling.return_interval`, `resampling.drawdown_distribution`,
   `trades.dependence`, `overfit.deflated_sharpe`, `resampling.block_bootstrap_paths`, `resampling.student_t_paths`, `context.published_factors`.
   Later batches add the rest of the catalogue (112 ids at the last check; `uv run alpha tool list` is the list). Each batch has one
   card under `research/tools/`: [overfit controls](../../../research/tools/toolbox-overfit-controls.md),
   [parameter robustness](../../../research/tools/toolbox-parameter-robustness.md),
   [cost realism](../../../research/tools/toolbox-cost-realism.md),
   [performance statistics](../../../research/tools/toolbox-performance-stats.md),
   [regimes](../../../research/tools/toolbox-regimes.md), [more resampling](../../../research/tools/toolbox-resampling-more.md),
   [risk and sizing](../../../research/tools/toolbox-risk-sizing.md) and [time series](../../../research/tools/toolbox-timeseries.md).
   Named sets and their execution order live in `toolbox/sets.py`.
3. The entry declares its id, version, question, kind, required inputs (`needs`), settings, outputs (key, label, unit,
   gloss), reading, caveats, cost class, seeded or not, time safety, look class, a poison test when time order
   matters, and `reference`: the test that checks its numbers.
4. The contract refuses: an id that is not lower-case `family.name`; a reading that names something that is not an
   output; a `search` look without an evaluation count; an ordered input without a poison test; repeated output or
   setting names; a gate that is not in the frozen list (empty).
5. Add the reference test under `tests/unit/test_toolbox_*.py` with a known answer. Call `alpha_validation` or a
   library for the statistics.
6. If the entry replaces an old command and card, delete them in the same pull request.

## Honesty rules

For RD-Agent, every idea with a shown trading replay and recorded evidence gets the set `rdagent-post-judge`, pass or
fail: `resampling.sharpe_interval` then `resampling.block_bootstrap_paths`, default settings, seed 0. Ideas stopped
earlier get no checks. The series is the verdict's own: the lead clock's daily after-cost return of the top third
above the average of all coins, read from the hash-verified replay. Five honesty rules hold: (1) the set is declared
in `toolbox/sets.py` before any result; (2) every attempt is logged in the run's `checks/ledger/trials.jsonl`; (3) the
checks add zero deflation trials and zero factor-ledger rows; (4) they cannot change a verdict; (5) every input ends
before the reserved date, else the check is refused. Outputs live in `checks/diagnostics/<target>/`. Readings reach
the agent's feedback and journey step 7 as information, not a target. The JSON `basis` field still names rule-test
equity; the `excess-over-equal-weight-basket` label marks the factor series.

## Checks that re-run the engine

A check that declares the input `run_rerun` gets the run's bars and dividends, its idea spec and its run spec
(`inputs.load_rerun`). They are read as `alpha test` reads them, at `reserve.CUTOFF`, up to the run's last bar. If they do not give
the run's stored data fingerprint, the check refuses (`RUN_DATA_CHANGED`). The data fingerprint is part of the result's key.
The `parameters.*` checks (`toolbox/families/parameter_robustness*.py`) re-run through the diagnostic pass's own engine path
(`price_noise.engine_runs`, `run_full_backtest`). Variants come from `diagnose.variant_specs` and `owner_variants`. A delayed entry, a
delayed exit or a skipped entry wraps the built strategy's own signal causally (`parameter_robustness_signals.py`).
A try is another setting of the rule; a control is the same rule and settings on changed data or execution. Unlike the
honesty rule (3) above, the four settings checks (`one_at_a_time`, `neighbour_stability`, `worst_neighbour`, `plateau`) add tries:
before it runs, each re-run is appended to the one trial ledger as a `screen_trial` row
([trial ledger](cli-trial-count.md#screen-tries)), and a re-run already there adds nothing. The other seven are controls, as in
the diagnostic pass: they write no ledger row, and each says a control is not a way to pick a better variant. Each output says
how many engine runs it made and whether they were tries or controls. A run with fewer than 10 closed trades is too little to
read: nothing is run. The checks say in advance how many engine runs they make, and print a progress line at least every 10 seconds. See the
[card](../../../research/tools/toolbox-parameter-robustness.md).

## Finding checks and recording the plan

`alpha tool find "<plain words>"` ranks checks by plain token overlap with each entry's `answers`, `situations` and
name, plus a small synonym table (`toolbox/find.py`). It uses no model and no network. Each hit shows what it answers,
its cost, the command to run it and the named set that holds it. `alpha tool situations` lists situation to checks,
cheapest first; the same table is pasted into [research/tools/toolbox-by-situation.md](../../../research/tools/toolbox-by-situation.md)
and a test keeps it equal to the registry. The closed list of situations lives only in `toolbox/situations.py`.

A check gives a reading in context, never a pass or fail, and any check may run at any time, also on one part of an idea.
Nothing gates a result. The guard against result-shopping is the record and the counts.

`alpha tool declare <run_id> --set <name> | --tools a,b,c [--why "..."]` appends one line with the time to
`ledger/declarations/<run_id>.jsonl`, before results. The runner is the one place a result is written. It marks the result
`declared` if a declaration naming the check (or its set) is older than the write, else `exploratory`. The word is in the
result's `labels`. `alpha tool results <run_id>` and `alpha results show` print it with the counts:
"N checks run on this result: D declared, E exploratory". Results stored before this change count as exploratory.
The `rdagent-post-judge` set runs by a fixed rule in code, so that code writes its declaration (`why`: "fixed set run by rule")
before the checks run: its results are `declared`. A stored result keeps the label it was written with; a later declaration
does not relabel it. Equal times count as exploratory. `alpha tool find` points "out of sample" to `alpha test` and "data doubt"
to `alpha data health`, because no toolbox check answers them yet.
Exploratory is a label, not an error, and no statistic, seed or result value depends on it.

See also: [cli-checks.md](cli-checks.md)
