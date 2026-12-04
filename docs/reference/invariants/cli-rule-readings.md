---
owner: command line runs and validation
sources:
  - apps/alpha-cli/src/alpha_cli/spine/reading.py
  - apps/alpha-cli/src/alpha_cli/spine/reading_read.py
  - apps/alpha-cli/src/alpha_cli/spine/run.py
  - apps/alpha-cli/src/alpha_cli/spine/owner_rule.py
  - apps/alpha-cli/src/alpha_cli/spine/owner_reading.py
  - apps/alpha-cli/src/alpha_cli/spine/owner_variants.py
  - apps/alpha-cli/src/alpha_cli/spine/diagnose.py
  - tests/unit/test_owner_counts.py
  - tests/unit/test_owner_variants.py
  - apps/alpha-cli/src/alpha_cli/test_cmds.py
  - apps/alpha-cli/src/alpha_cli/results_cmds.py
  - apps/alpha-cli/src/alpha_cli/report_cmds.py
  - apps/alpha-cli/src/alpha_cli/spine/report_readings.py
  - tests/unit/test_report_readings.py
  - apps/alpha-cli/src/alpha_cli/next_cmds.py
  - tests/unit/test_reading_rule.py
  - apps/alpha-cli/src/alpha_cli/spine/trial_record.py
  - apps/alpha-cli/src/alpha_cli/spine/setup_reading.py
  - apps/alpha-cli/src/alpha_cli/ledger_cmds.py
  - tests/unit/test_reading_ledger_setup.py
  - apps/alpha-cli/src/alpha_cli/backtest_cmds.py
  - apps/alpha-cli/src/alpha_cli/backtest_cross_sectional_cmds.py
  - apps/alpha-cli/src/alpha_cli/optim_cmds.py
  - apps/alpha-web/frontend/src/explain/gates.ts
---

# Command line rule-test readings invariants

What must not break when changing the reading of a rule test. Owner decision 2026-11-19: results are readings in context, not
grades. The stored run files are in [command line runs](cli-runs.md#stored-facts-and-diagnostics).
This page owns the roots `alpha test`, `alpha backtest`, `alpha optim`, `alpha report` and `alpha next`.

## Rule-test readings

- A new run manifest stores `reading` (`AlphaReadingV1`, `spine/reading.py`) beside the old `verdict`.
  The reading only arranges numbers the gauntlet stored. It computes no statistic and changes no id, trial count or threshold.
- Parts: `checks` (sound, fault or not-checked), `measures`, `evidence` (word and reasons), `aim`, `counts`, `sentence`.
- Four evidence words. Their one home is `WORDS` in `spine/reading.py`; the list below is that text, and
  `tests/unit/test_reading_rule.py` fails when the two differ. The precedence is the list order from the bottom up:
  `too little to read` wins, then `not clear of chance`, then `some evidence`; `clear of chance` needs every check.
  - `too little to read`: Under 30 closed trades or under 100 out-of-sample observations, or either count was not stored. This word wins over every other.
  - `not clear of chance`: The Sharpe is not above 0, its interval includes 0, random data did as well as the rule in more than 5%
    of draws, or the deflated Sharpe after counting trials is under 0.95. A missing interval, null test or deflated Sharpe reads
    the same way.
  - `some evidence`: The Sharpe interval is above 0, every null test holds and deflated Sharpe is at least 0.95, but
    cross-validation, a plausibility caution or a plausibility check that did not run, or trials not counted from a ledger family
    hold back the top word.
  - `clear of chance`: Every check holds after counting all trials: each null test at 0.95, the 95% Sharpe interval above 0,
    deflated Sharpe at least 0.95 with the trials counted from the ledger family, cross-validated mean Sharpe above 0, and the
    plausibility check ran and raised nothing.
- Only the deflated Sharpe counts trials, not the bootstrap interval or the null tests. So no positive word is printed when the
  trial-corrected figure is under its line or missing, and a missing number never makes a word stronger.
- The aim today is buy-and-hold over the same scored days, on the run's price basis, with no costs. The relation uses the strategy's
  stored 95% bootstrap Sharpe interval: an aim below it reads `above the aim`, above it `below the aim`, inside it
  `within the uncertainty of the aim`. The benchmark's own uncertainty is not included, and the basis line says so. With no
  same-days benchmark or no stored interval there is no aim row.
- A statistic that could not be computed, a look-ahead flag in the audit, or a failed data check is a fault:
  "Fault: ... Fix this first. No reading." Fact checks stay hard. One exception: a scored span with 0 trades and a volatility
  of exactly 0 is an outcome, not a fault. It reads "The rule made no trades from <first> to <last>; nothing can be concluded
  from this period." with `too little to read`, and the numbers check is `not-checked`.
- A manifest without `reading` gets one derived from its stored numbers. A ledger row with only a letter reads
  "graded C under the old rules". Owner rule-test text never prints a letter grade, "supported", "rejected", "pass", "fail" or "profit".
- The screen text reworks the stored sentence into plain words (`plain`, `relation_text`) and drops the stored count words: one
  paragraph states the counts. After it comes one sentence, "What decided it: ...", built only from the stored reading
  (`deciding_sentence`). A forecast or Monte Carlo run decides nothing: it is a description. Stored words stay unchanged.
- `--json` keeps `verdict` and adds `reading`, with its `costs` lines ([cost classes](cli-cost-classes.md)).
- A run id hashes every `alpha_cli` source byte, so any edit moves it, and the rows before the held-back boundary. It never hashes a later row,
  their count, a data-health verdict or a whole-file fingerprint. `tests/unit/test_reading_rule.py` holds that input fixed: the reading moves no id.

## Ledger words

- A new rule-test row adds `evidence` (the reading's word, or `fault`) and `aim_relation` (or null) to every field it had.
  An error row carries both as null. The letter stays in `verdict`; machines still read it. No stored row is rewritten.
- On read, `TrialRecord.outcome` is the owner word: the row's `evidence`; for an old row with only a letter,
  "graded <letter> under the old rules". `machine_outcome` keeps the old four-way word and `raw_status` the letter, in `--json` only.
  `alpha ledger` text never prints the letter. `--outcome` still accepts the old machine words.
- Counting reads none of this. `counts_for_deflation`, the labels `repeat` and `error`, `make_test_key`, `row_test_key`, the
  same-asset count and `n_trials_used` never read an outcome word. `tests/unit/test_reading_ledger_setup.py` pins equal
  results with and without the new fields.
- A setup row reads the same way: its `evidence` word, or its old word mapped to the evidence word it came from, with the note
  "recorded under the old wording". The reader accepts all three old and three new words.
  `alpha setup show <id> [<id> ...] [--json]` is the one read of it, any number of ids in one call (the ledger is read once): `readings`,
  one per id with evidence word, `old_wording`, and the family (place, count, adjusted figure). The web relays one call per find
  and keeps no copy. An unknown or badly shaped id fails the call with `UNKNOWN_SETUP_OUTCOME`. With no ledger file the family
  count and place are null (not recorded); an empty ledger counts 0.
- RD-Agent rows keep their old words for now, and the proposer's ledger text is byte-identical (a test pins it).
- `--outcome` matches an evidence word or an old word, as its help says.

## Opening a stored run

- `StoredRuns(home).open(run_id)` (`alpha diagnose`, `alpha results show`): exact id; first manifest in `RUN_DIRS`,
  `setup-studies`, `setup-trades`, `setups`.
- `fact` and `flags` (`alpha results cite`, `check`, `compare`) and `correlate` use `open(ref, prefix=True)`: one
  unique hex prefix over the same folders without `setups`. `cite` itself takes an exact id.
- Fingerprints: schema 3 by artifact contract; study/trade by `files`; find or schema none/1/2 unchecked; others
  unreadable. The manifest has none.
- Check before parse, once per run per command, never across commands (cost accepted 2026-12-04).
- `checked`, `older run: no file fingerprints`, `setup find: no file fingerprints`; changed is `STORED_FILES_CHANGED`
  (no reading), under a test id `stored files changed`.
- `alpha results` and `alpha next` use `listed(run_id)`, which never raises: a failed run's row says `stored files
  changed` or `stored run unreadable`, with null JSON `reading` (`alpha results` adds `reasons.reading`).
- Reads of a run the command just wrote bypass it.

See also: [cli-rule-report.md](cli-rule-report.md), [idea file](cli-idea-file.md)
