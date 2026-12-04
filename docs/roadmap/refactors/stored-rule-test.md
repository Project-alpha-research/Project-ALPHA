# The stored rule test: one way to open a stored run

**Risk:** M

## Problem Statement

A stored run is the evidence behind every reading the owner sees. Today each command opens a stored
run in its own way, and the commands do not agree.

- Only the machine-readable report checks that the stored files are unchanged. The plain report,
  the results view, the diagnose view and the two run lists show a reading from a run whose files
  changed, with no warning.
- The research-integrity rule already says: re-verify bytes on read. The code breaks that rule.
- The report cannot open a setup study, setup trade or setup find that the results view opens.
- One results view reads the manifest about four times and the diagnostics file about three times.
- The folder rules exist in five versions, and a run folder is passed between functions inside the
  manifest under a hidden key.
- The honesty self-test imports a command file, which three import contracts record as exceptions.
- Tests reach a private function of a command file to see a stored run's labels.

The owner cannot trust that a reading on screen came from the files that were written.

## Solution

One module in the spine opens a stored run by its run id. It finds the run's folder, checks every
file fingerprint, reads the manifest and the diagnostics once, and gives the answers the commands
need. Every view, list, citation and confirmation gets its stored runs from it.

- A view of one run whose files changed shows a plain two-line error and exits 1. No reading is shown.
- A list keeps the row of such a run and shows "stored files changed" in place of its reading.
- A run written before fingerprints existed says "older run: no file fingerprints".
- A setup find, which never stored fingerprints, says "setup find: no file fingerprints".
- The report opens setup studies, setup trades and setup finds, and prints what the results view prints.

## User Stories

1. As the owner, I want `alpha results show` to refuse a run whose stored files changed, so that I never read a reading that the files no longer support.
2. As the owner, I want `alpha report` to refuse a run whose stored files changed, in plain text and in JSON, so that both forms agree.
3. As the owner, I want `alpha diagnose` to refuse a run whose stored files changed, so that the diagnostic pass is never shown from changed files.
4. As the owner, I want the refusal to name the run and the file that differs, so that I know what to restore.
5. As the owner, I want the refusal to tell me the one next step that works, so that I do not re-run a test that would fail the same way.
6. As the owner, I want an older run to say "older run: no file fingerprints", so that I know it was not checked.
7. As the owner, I want a setup find to say "setup find: no file fingerprints", so that the words are true for a run kind that never stored fingerprints.
8. As the owner, I want a checked run to look as it does today, so that the check adds no noise.
9. As the owner, I want `alpha results` to check every run it lists, so that the list is as honest as the one-run views.
10. As the owner, I want a changed run to keep its row in `alpha results`, with "stored files changed" in the reading column,
    so that nothing silently disappears.
11. As the owner, I want `alpha next` to show "stored files changed" as the outcome of a recent rule test whose files changed,
    so that my start screen is honest.
12. As the owner, I want one unreadable run to leave the rest of `alpha results` readable, so that one bad folder does not hide my whole history.
13. As the owner, I want a run that cannot be read at all to show "stored run unreadable" in a list, so that I can tell it apart from a changed one.
14. As the owner, I want `alpha report <setup study id>` to work, so that I can use one command for every stored run.
15. As the owner, I want `alpha report` on a setup run to print exactly what `alpha results show` prints, so that the two never disagree.
16. As the owner, I want `alpha report` on an unknown id to give the same plain error as the results view, so that errors look alike.
17. As the owner, I want `alpha report --json` to stay the stored manifest, verbatim, so that machine readers keep their contract.
18. As the owner, I want a citation, a draft check and a comparison to refuse a changed run, so that a number I quote is from unchanged files.
19. As the owner, I want `alpha confirm` to refuse a changed run before any reserved-period slot is spent, so that a slot is never used on changed evidence.
20. As the owner, I want `alpha test --recheck` to refuse a changed stored run, so that a recheck never compares against changed files.
21. As the owner, I want the idea file to mark a changed run of an idea, so that the idea's page is honest.
22. As the owner, I want a list that checks every run to stay fast enough to use, so that the check does not stop me working.
23. As an AI agent using MCP, I want the results, cite, check and diagnose tools to return the new error with the code
    `STORED_FILES_CHANGED`, so that I can tell the owner what happened.
24. As an AI agent, I want the JSON of `alpha results show` and `alpha diagnose` to carry a `file_check` field, so that I can say whether a run was checked.
25. As an AI agent, I want a changed run's list item to have a null reading and the reason "stored files changed", so that I never quote it.
26. As a builder, I want one module that opens a stored run by id, so that I fix a folder rule or a check once.
27. As a builder, I want the module's answers (reading, symbol, try count, count sentence, labels, facts, flags, audit) on one
    record, so that no command re-reads a run file.
28. As a builder, I want lists to ask one non-raising question per row, so that no list writes its own error handling.
29. As a builder, I want each command to open each run at most once, so that a list does not hash a run twice.
30. As a builder, I want a new command to check again, so that "every time" holds without a cache to forget.
31. As a builder, I want the hidden folder key inside the manifest gone, so that a manifest is only the stored file.
32. As a builder, I want the honesty self-test to use the spine module, so that three import-contract exceptions go.
33. As a builder, I want tests to use the module's interface, not a private function of a command file, so that a move of the command files does not break them.
34. As a builder, I want the fingerprint rule for each run kind in one place, so that a new run kind adds one rule.
35. As a maintainer, I want the module to write no file, so that every view stays read-only.
36. As a maintainer, I want the module to import no command file, so that the planned folder move of the result commands does not touch it.

## Implementation Decisions

The module and its interface:

- The deepened module is `reading_read` in the spine. Today it is a 29-line pass-through. It becomes
  the one place that opens a stored run by its run id.
- One object per command, `StoredRuns`, made from the data home. It is never kept across commands.
  A later web caller makes one per request.
- `open(run_id)` serves one-run views. It returns a `StoredRun` or raises the spine's error type.
  With the prefix flag it resolves a hex prefix of 8 to 16 digits over the citable runs.
- `listed(run_id)` serves list rows. It never raises for one run's fault. It gives the run (or none),
  the problem word (or none), the reading (or none) and the row's word. The word rule: the problem
  first; then the ledger's own word; then the run's reading word; then the old-grade text.
- `fact(ref, citation)` and `flags(ref)` have the exact shapes the draft checker and the comparison
  already take. They replace the two lookups of the results command file.
- `StoredRun` is plain data: run id, folder, manifest (read-only type), diagnostics (none when the run
  has no diagnostics file), summary (setup runs only), the file-check word, and answers made on first
  use: reading, symbol, try-count record, count sentence, labels, facts, flags, audit.
- The labels add "repeat" from the run's first rule-test ledger row. The ledger is read on first use of
  the labels, once per `StoredRuns`, with the strict read-only reader that creates no lock file.
- The reading is the stored one, or one derived from an old run's numbers, for every run that is not a
  setup run. A setup run has none; its summary holds its reading.

Rules behind the interface:

- Folder order: the six run folders in their existing order, then setup studies, setup trades, setup
  finds. The first folder that holds the run's manifest wins. An exact id is 16 lowercase hex digits.
- Fingerprint rule. A manifest of schema version 3 is checked with the existing artifact-contract
  check: every recorded file's size, hash and table shape, the recorded set against the files present,
  the run id and the identity fields. A setup study or trade is checked with its own file record (size
  and hash of its three files). A setup find has no fingerprints. A missing schema version, 1 or 2, is an
  older run. Any other schema version is refused as unreadable.
- Any failure of the check is "stored files changed". The detail is the check's own reason without the
  folder path, for example "artifact diagnostics.json size mismatch".
- The check runs before the diagnostics or summary file is parsed.
- Each `StoredRuns` opens each run at most once, and remembers a failure too.
- Error codes and texts:
  - Unknown run: "Unknown completed run '<id>'." then "Run alpha results --json to list recorded runs."
  - Changed: "Stored files changed in run <id>: <detail>. No reading is shown." then "Do not use this run.
    Restore its folder from a backup (alpha home restore)."
  - Unreadable: today's read-error text, then today's next step.
- List words: "stored files changed" for a failed check; "stored run unreadable" for a run that cannot be
  read; nothing for an id with no stored run.
- File-check words: "checked", "older run: no file fingerprints", "setup find: no file fingerprints".
- Citations resolve a prefix over the citable runs: the six run folders, setup studies and setup trades.
  The metric is checked before the run, as today.
- The facts are built from the documents already read. The facts module gains a function that takes the
  run id, manifest and diagnostics; the existing function that takes a folder stays as a wrapper.
- The setup file check and the setup summary read are split out of the existing setup reader, which keeps
  its behaviour and its error text.
- The spine still reaches the tool registry only through the facts module.
- The module imports no command file, no toolbox module and no figures module. It adds no import-contract
  exception. The move of the two lookups removes three recorded exceptions.

What changes on screen:

- One-run views: the changed-run error (exit 1); the older-run or setup-find line as the first line of
  each block in the results view and diagnose, and after the run line in the report.
- JSON of the results view and diagnose gains `file_check`. The report's JSON stays the verified stored
  manifest, verbatim, with no note.
- Lists: the reading cell "stored files changed" or "stored run unreadable"; in JSON a null reading and
  the reason under `reasons.reading`. A test id in the results view lists a changed asset under "Not
  completed" with the reason "stored files changed".
- The report of a setup run prints the results view's text. An unknown id in the report gives the
  unknown-run error and exits 1 (it was a usage error, exit 2).
- Citations, draft checks, comparisons and correlation refuse a changed run. Confirm refuses it before any slot
  is spent. A recheck gives it as that asset's error before any engine runs, and rechecks the other assets.
  The idea file marks it as a problem.

Order of work: a docs order, then six code orders. The reader arrives with its first caller (diagnose);
each later order moves one group of callers and deletes what it replaces. No re-export is left behind.
Every test that imports or patches a moved name changes in the same order. The chain runs before or after
the planned folder move of the result commands, never at the same time.

## Testing Decisions

- A good test crosses the same seam as a caller: the module's object and its operations, or the command
  through the command-line test runner. It asserts on what a caller sees, never on private helpers.
- Tests write real run folders in a temporary data home. A fingerprinted run is cheap to build: write the
  files, then write the manifest with the existing artifact-contract builder. An older run is a manifest
  without a schema version.
- The changed case appends one space to a fingerprinted file. The expected text is literal.
- A test that changes a stored file to make a recheck differ writes the run's fingerprints again after the change.
  So it still tests the comparison, not the fingerprint check.
- Lists are tested with the changed run in the ledger and an unchanged run beside it.
- A setup study or trade is made by the real setup path, as the existing setup tests do.
- The protected bias guards stay unchanged and must pass: the reserved-confirmation guard and the
  research-cutoff guard cover the confirmation path and the rule-test writer.
- Tests that reach a private function of a command file to read labels or family counts move to the
  module's interface or to the command's JSON.
- Prior art: the existing results-command tests (test ids, unreadable assets, corrupt diagnostics), the
  report-readings tests, the repeat-key tests and the reserved hold-back tests.

## Out of Scope

- A fingerprint for the manifest file itself (the stored reading lives there). A writer change. The owner
  chose on 2026-12-04: a short chain after this one stores it in the run's ledger row and checks it on read.
- The Workstation's own run readers and the MCP run reader; they can adopt the module later. MCP already
  gets the check through the command-line JSON.
- Kind dispatch for stored runs (one adapter per run kind), the reading block on screen, the trial
  ledger's two parsers, and the try count's typed record: later candidates.
- Making the artifact-contract check hash each file once instead of twice.
- A command's reads of the run it has just written or found: the rule-test writer (it already checks a
  found run), its staging-folder read, the summary line of a validation run and the count line of a rule
  test. They would re-hash a run the same command wrote, and the rule-test JSON must keep its bytes.
- The investigation-tool input reader in the toolbox, which sits below the spine.

## Further Notes

- The owner decided the four behaviours on 2026-12-04 and accepted the cost of checking every listed run.
  The check hashes every file of a fingerprinted run, so a list's cost grows with the number of stored
  runs. Each command checks each run once.
- No ADR: the rule already exists (research integrity: re-verify bytes on read), and the change is easy to
  reverse in one module. The cost note lives in the rule-test readings invariants page.
- The same test run again has the same run id and folder, so re-running does not replace a changed run.
  That is why the next step is to restore the folder from a backup.
