---
owner: command line runs and validation
sources:
  - apps/alpha-cli/src/alpha_cli/spine/trial_record.py
  - apps/alpha-cli/src/alpha_cli/spine/setup_reading.py
  - apps/alpha-cli/src/alpha_cli/ledger_cmds.py
  - tests/unit/test_reading_ledger_setup.py
---

# Command line ledger words invariants

What must not break when changing the words a ledger row stores and prints. The reading they come from:
[rule-test readings](cli-rule-readings.md#rule-test-readings).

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
