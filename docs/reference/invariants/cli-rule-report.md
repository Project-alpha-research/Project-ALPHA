---
owner: command line runs and validation
sources:
  - apps/alpha-cli/src/alpha_cli/spine/owner_*.py
  - apps/alpha-cli/src/alpha_cli/spine/run.py
  - apps/alpha-cli/src/alpha_cli/spine/report_readings.py
  - apps/alpha-cli/src/alpha_cli/test_cmds.py
  - apps/alpha-cli/src/alpha_cli/report_cmds.py
  - apps/alpha-cli/src/alpha_cli/results_cmds.py
  - apps/alpha-web/frontend/src/explain/gates.ts
---

# Command line rule-test owner rules, recheck and report invariants

## Owner-rule labels

- An owner rule (`rule.kind = "owner"`, [language](../owner-rule-language.md)) is read like the old kinds: same reading, same words. Its
  ledger `rule` field and family are `owner:<shape12>`. The label `null-closes-for-high-low` says the first random-price null used closes
  for high and low (the rule reads `atr`, `hawkes`, `cmma` or a high or low source). It is a caveat on one null, not a result.
- Every new owner-rule reading adds `count_sentence`: "This rule shape: K tests on this data. All rules on <asset>: M tests. The
  deflated Sharpe uses N = max(K, M)." K and M are `trials.owner_counts` in the diagnostics (the family `n_trials` and the
  same-asset `available_sharpes`); N is `n_trials_used`. Nothing about how N is computed changed. Other rule kinds add nothing.
- `alpha test` also runs parameter variants of an owner rule (`spine/owner_variants.py`): each window and each non-zero constant
  at 0.8 and 1.2 times, windows rounded to whole bars (at least 2, a lag at least 1), equal variants left out, at most 8. Each is a
  full-sample re-run and counts as a try. The reading adds `variant_table` (name, kind, Sharpe, total return, maximum drawdown,
  reasons): readings in run order, no best pick, no verdict. `costs_x2` runs first, as for the old kinds.

## Recheck

- `alpha test <spec> --recheck [--json]` computes each asset again with the current code and data, then compares it with the newest
  stored non-error run of the same test key (`row_test_key`: spec hash, asset, store, data fingerprint, window, bar size) and the
  same engine settings (`--quick`, seed, gauntlet knobs, no-diagnostics). "Recheck" means "computed again and compared with the
  stored result". It is a system check, not a trial and not a new observation.
- It calls the normal `prepare_asset` and `write_run` into a scratch folder that is removed afterwards, also on a crash. It uses
  the stored run id (it seeds the price-noise copies) and the ledger rows before the first row of the stored run, so the trial
  counts are the stored run's. It writes no ledger row, run folder, manifest, figure or lock file. `--check-data` is refused with
  it (a health report is a file). Held-back period, point-in-time reads and data health are as in a normal run.
- Compared: every field of the manifest, the diagnostics and `spec.json`, and every value of every parquet table (trades, folds,
  fills, equity). Left out: the code fingerprints (reported as `code_changed`), the health record and `data-health-*` labels, the held-back
  count, cut-off and label, the `reserved-period-confirmed-in-family` label (it says whether a confirmation existed when the run was made),
  `spine.test_id`, file bytes (`sha256`, `size_bytes`), the HTML report, and the "no macro data" folder name.
  A run stored before 2026-11-22 fingerprinted the whole bar file; `recheck.identity_note` says so, and its numbers are compared, not its identity.
  A field or file on one side only is a difference. Integers, words and labels are equal. Floats are equal within `rel=1e-9, abs=1e-12`
  (another summation order); `bit_identical` says if every float was equal. Two NaN are equal.
- Per asset: `recheck: {compared_with, computed, seconds, match, bit_identical, differences (first 10), code_changed, identity_note}`.
  `code_changed` is true when the stored run's execution fingerprint differs from now; it never excuses a difference. With nothing to compare
  with: `computed: false, match: null`, nothing is computed or created, and `reason` says why (nothing stored; the stored bars changed; only
  other engine settings stored). Exit 0 on a match or nothing to compare; exit 4 on a difference.
- Normal results carry `executed` (`true` if the engine ran this time, `false` if the stored run came back), not in the ledger or any identity hash. `repeat`
  still means the same test by key. `alpha setup study|trade <find_id> --recheck` does the same for the setup tests: summary and every stored table row
  compared; ledger count, health record, health labels and facts left out; `code_changed` is null ("not recorded"). Setup find reports `executed` only.

## Report, cite and the gates

- `alpha report <run>` prints a plain one-screen summary for a gauntlet run: `Reading: <word>.` and one sentence per check (result, random-data check,
  range, luck adjustment, the one count paragraph, splits, costs). It names no letter grade, raw field or `None`. A manifest with a grade but no numbers prints
  `Reading: not recorded.` and its caveat sentence. `alpha diagnose` prints the same style. Manifest and `--json` keep every field.
  It [opens](cli-rule-readings.md#opening-a-stored-run) every stored run kind, setup runs too (a setup run prints the text of
  `alpha results show`). A changed run gives the plain error; an unknown id gives `UNKNOWN_RUN`. `--json` prints the checked
  manifest verbatim.
- A Monte Carlo family prints its stored percentiles and the share of paths below zero: no risk grade, no stage status word.
- `alpha results cite <run> verdict` prints the evidence word, then `(old grade: X)`, on one line. `--json` keeps the letter.
  `cite <run> evidence` gives the word alone (`fault` for a fault; derived for an old run). Both are in `spine/facts.py`.
- A stored basis that says "realized profit" is shown as "realized gain or loss" by `plain_basis`. No stored file is rewritten.
- The gate classes below are the one home. A FACT gate keeps a state word. A STAT gate shows its numbers and the plain comparison,
  then the old level, muted, as "the level used by the old grade". A TASTE level is only a number, against the aim when one exists.

| Gate | Class | `alpha report` line |
|---|---|---|
| `walk_forward_oos` | FACT | sound with the Sharpe (the Workstation says "computed"); fault if it could not be computed; not checked if absent |
| `randomized_price_null` | STAT | share of random runs that did as well, per tier; old level 0.95 |
| `bootstrap_ci` | STAT | the Sharpe interval; it includes zero, is above zero or is below zero |
| `deflated_sharpe` | STAT | the deflated Sharpe and the number of tries counted; old level 0.95 |
| `cpcv_oos` | STAT | mean Sharpe across folds and the share of folds above zero |

- Standard trading terms stay: profit factor (gross gains divided by gross losses), P&L, realized profit, take-profit. The rule is to never promise
  or imply profit. The word scans look for promise phrases (will profit, profitable, make money, guaranteed), not the bare word.
- The drawdown, ruin, Sharpe and sample-size bands of the old grade are TASTE or STAT levels of the grade itself. No screen or line prints them as a result.
- `alpha validate` prints `reading <evidence word>` from the shared reading code, with the OOS Sharpe and the null percentiles.
- `alpha backtest holdout` and `alpha optim grid|mcpt` print no PASS/FAIL. Each old word judged a result against a level (a taste or stat
  level, not a fact about a rule), so the line gives the number, the plain comparison and "The level used by the old grade: X".
  The holdout line compares the Sharpe with `--min-sharpe`; `optim grid` names deflated Sharpe, PBO and SPA levels; `optim mcpt` the
  percentile level. Manifests keep `passed`. A prop-firm challenge is passed or failed by its own rules; "pass probability" stays.
- The Workstation walk-forward card counts windows once, in `foldCounts` (`explain/gates.ts`). With a window that has no Sharpe it says
  "N windows. A were above zero, B were at or below zero, and C had no Sharpe recorded"; the manifest stores no cause per fold, so none is
  stated. The chip reads "A of N (C with no Sharpe)". The CLI prints no walk-forward above-zero count.
- The HTML tear sheet (`alpha_validation/tearsheet.py`) prints each number beside the old grade's level; no overall verdict; A-F headed "Old grade".
