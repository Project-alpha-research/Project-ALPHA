---
owner: command line trial ledger read model
sources:
  - apps/alpha-cli/src/alpha_cli/spine/trial_record.py
  - apps/alpha-cli/src/alpha_cli/spine/deflation.py
  - apps/alpha-cli/src/alpha_cli/spine/ledger.py
  - tests/smoke/test_family_deflation_smoke.py
  - tests/unit/test_spine_deflation.py
---

# Trial counting invariants

## Rule-test counting

- Rule-test deflation reads only the spine ledger, never `sources.toml` or RD-Agent. Reader version 1
  counts prior `spine:<rule>` trials excluding repeats and errors, plus this run, scored sensitivity
  variants and all unknown spine rows. It is raised to the wider count of same-asset tests of any
  rule, this run and its variants when that is larger.
  A run with `--no-diagnose` has no variants and no wider count. Its deflated Sharpe counts only the
  family's prior trials, this run and the unknown spine rows.
  The test key is (spec hash, symbol, data window start and end as used, bar size, store, `idea_id`:
  spec hash plus the exact bars and dividends used), one definition (`make_test_key`, `trial_record.py`)
  for repeat labelling, the family count and the same-asset count. Another store, a price revision or
  another adjustment basis is a new key. Costs are in the spec hash; seed and `--quick` change no
  out-of-sample return. It never includes the code fingerprint: a re-run after a code change is the
  same test. Trials of
  one key count once, keeping the earliest; a run repeating an earlier test is not counted again
  (`this_run` 0) and its own Sharpe replaces the earlier one. A longer data window is a new key, by
  design. Rows without a spec hash or symbol cannot be matched and each count. `append_trial` labels a
  new row `repeat` when an earlier non-error row has its key (or its run id; an error row never
  matches) and adds `repeat_of`, the first such `run_id`; old rows are never rewritten, so every dedupe happens on read.
  An exact repeat of a rule test (`executed: false`, the stored run served) writes no row at all, so no count moves; a
  repeat after a code change ran the engine again and writes its labelled row.
  The wider count is of distinct keys: `same_asset_tests` (counted) and `same_asset_repeats` (rows not
  counted: key-equal, or key-less and labelled repeat) in `trials.family`. `total_trials` is the ledger row number
  (audit sequence, no statistic reads it).
- One headline count of tries (`spine/tries.py`): the distinct tests on an asset, exactly the rows `same_asset_tests`
  counts (`distinct_asset_tests`). `alpha test`, `alpha results`, `ledger summary`, `ledger families` and `ledger tries
  <ASSET>` print it; row counts stay in the JSON only. The summary's `by_kind` and `by_family` add up to it.
  The deflated Sharpe of one reading with diagnostics counts at least this: the larger of its family's tests on any asset and the
  tries on the asset, plus its nearby settings; `alpha test` prints that count and its parts under the headline.

## Deflated Sharpe inputs

- `trial_dsr` uses exactly the verdict's inputs below, so for a rule test with diagnostics it equals
  the verdict's `dsr`. The public expected-maximum and PSR functions compute the probability.
  Diagnostics and `spine.deflation` store the count, components, ledger rows and reader version;
  `family_trials` cites the recorded count. Missing ledgers count zero; unreadable ones fail with
  `LEDGER_UNREADABLE`, never a one-trial fallback. No diagnostics means `spine.deflation` is null.
- The verdict's `dsr` takes its variance from counted family Sharpes of the run's bar size only
  (daily on either calendar; another bar size's per-bar Sharpe is on another scale, so it counts in
  N but not in the variance) and this run's own OOS Sharpe, with N at least the family count.
  Sensitivity variants count in N but stay out of the variance: they are full-sample figures of
  neighbouring settings, another basis and strongly correlated, and would narrow the spread.
  Below 5 comparable trials (distinct same-bar-size family tests with a Sharpe, this run included)
  the variance is the larger of the sample variance and the sampling variance of this run's
  per-bar Sharpe (the PSR's non-normal standard error, squared); from 5 the sample variance stands.
  `trial_basis` says in plain words when the count is the wider same-asset count of any
  rule, how many repeats were not counted and when the spread was floored. `dsr` also records
  `family_id`, `prior_sharpes`, `family_count`, `comparable_trials`, `repeats`, `spread_floored`
  and `deflation_rule` (`family-dedup-floor-2`, not part of the run id). A rule test reads the
  ledger once for both the verdict and diagnostics; an unreadable ledger stops `alpha validate`
  with `LEDGER_UNREADABLE` and its next step.
  `alpha validate` recognises existing spine families by registered rule strategy; other runs state
  `no ledger family: counted as one trial`. Re-running an existing run id reuses the family inputs
  in its manifest, never today's grown ledger. No ledger history or immutable run is rewritten.
- `alpha results show` adds the recorded count and live `family_counts` rows, outcomes and reader
  trials from the spine-only snapshot. Older runs have a null recorded count and an explicit reason.
## Screen tries

- `alpha scan hypotheses` appends one `screen_trial` row per evaluated hypothesis (signal at one horizon) and asset (`_screen_trials.py`), through
  `append_trial`. The row has no Sharpe, so it never enters a spread. The spec hash is the hypothesis, the data id the frozen snapshot or manifests.
  Same key as a rule test: the same screen on the same data counts once (label `repeat`). The rows are written before the result is stored
  or shown. A failed screen appends nothing. `scan replay` appends only tries not yet in the ledger (a screen stored before screens counted).
  The same-asset count counts these rows by kind; the family count does not (`spine-screen`). The screen output says how many tries it added.
- A toolbox settings check (`parameters.one_at_a_time`, `neighbour_stability`, `worst_neighbour`, `plateau`) appends one
  `screen_trial` row per other setting, before it runs, with the fields `tool` and `of_run`; the spec hash is the idea spec and run
  spec. A re-run already in the ledger, from any check, is not appended again. The control checks (delays, skips, costs, start
  date, inversion, price noise) append nothing. Rows that controls wrote before 2026-11-23 stay; they are not migrated.
