---
owner: web frontend
sources:
  - apps/alpha-web/frontend/src/panels/**
  - apps/alpha-web/frontend/e2e/**
---

# Web run detail invariants

The run detail chart, reading and gates rules. How the run detail, RD-Agent journey and Setup Lab panels bind to the selected run is in
[web-run-detail-binding.md](web-run-detail-binding.md#run-detail-binding). The other frontend rules are in [web-frontend.md](web-frontend.md).

## Interactive rule-test chart

- The rule-test Summary opens with the interactive stack (`components/tearsheet/TearSheetStack.tsx`, [rule](web-frontend-charts.md#charts)). The
  stored matplotlib figures stay below it, and their strip reads “Saved image”. Loading, error and a missing price each say so in words.
  Covered by `components/tearsheet/tearSheetModel.test.ts` and `e2e/rule-test-summary.spec.ts`.
- An owner-rule run (`rule.kind = "owner"`) opens the rule-test Summary and the Gates tab with its rule in one plain sentence, its family
  (`owner:<12 hex>`) and each label with a one-line meaning (`RuleWords.tsx`, one label table in `ruleTestModel.ts`). The backend builds the
  sentence from the stored `spine.rule.spec` only (`_owner_rule_words.py`); an operand it does not know shows its stored text with "not yet
  described". A run with no stored rule reads "the rule was not stored with this run". The three old kinds keep their wording.
  Covered by `tests/unit/test_web_owner_rule_words.py` and `e2e/owner-rule-words.spec.ts`.

## Reading block

- The rule-test Summary and Setup Lab show a reading block, never a letter grade, "supported", "rejected" or
  "inconclusive" (`components/ReadingBlock.tsx`, `panels/readingModel.ts`).
- Order: fact checks, the stored sentence, evidence strength (a four-step scale in neutral tokens, the current step
  named and marked, the `because` facts), against the aim (relation words and a range picture of the 95% interval
  with the aim as a tick), measures, counts, footer.
- A fault replaces the block: "Fault: ... Fix this first. No reading." Its numbers sit behind a closed disclosure.
- Each measure has a plain-words hint, and the default aim line is two short sentences. The audit rows read sound, flag or
  not checked. The run list and the Summary "Reading" row show the stored word, else the old grade, muted.
- A run with no reading and an old letter says "graded <letter> under the old rules", muted.
- The reading comes from the checks request, as the CLI states it. The browser derives nothing.
- Tool results show a declared or exploratory chip and the CLI's count line.
- Setup Lab shows the evidence word and scale, the stored sentence and "Setup study K of N recorded for this idea".
  Old records add "(old wording)". The old outcome word is hidden.
- Covered by `ReadingBlock.test.tsx`, `readingScan.test.tsx` and `e2e/reading-block.spec.ts`.

## Readings in the remaining places

- No screen shows a letter grade, a PASS or FAIL result, "passed", "verdict" or a good or bad colour for a run. The JSON fields `verdict`,
  `passed` and `overall` stay for machines. The words come from `panels/readingModel.ts`: `runWord`, `manifestWord`, `toastDetail`, `paletteHint`.
  The browser re-derives no word.
- A run in a list shows its evidence word, else "graded X under the old rules", muted: the Navigator run list
  (`navigatorModel.ts`: the word after the short id, no result column), toasts, the command palette.
- Summary has a "Reading" row and no "Passed" row. The edge review has a "Reading" row and no verdict or gate-result row. A Monte
  Carlo run adds one row per family: stored percentiles in words, no letter and no stage word.
- Gates tab (`explain/gates.ts`, `Gates.tsx`, `ExplainCard`): each check is a FACT (walk-forward: the icon and "computed", "fault"
  or "not checked", with the hint "computed means the check could run; it does not say the result is good") or a STAT (the numbers
  and the plain comparison, such as "the interval includes zero" or "random data did as well in 3.0% of draws"). A STAT card adds
  one muted line: "The level used by the old grade: X". A STAT with no input reads "not computed: <reason>" and no old level. Each
  card puts one plain sentence first, then the numbers, then a closed "How this check works" disclosure that holds the method and
  the long reading. No card is coloured good or bad. The one classification is in [command line readings](cli-rule-
  readings.md#report-cite-and-the-gates).
- The Stress test tab shows scenario numbers; its terms in `explain/glossary.ts` carry no grade bands. The glossary lists the old
  grade as "retired".
- Covered by `readingEverywhere.test.tsx` (words and a lone letter, old and new style) and `e2e/readings-everywhere.spec.ts` (light, dim, dark).
- The old grade display code and its `--verdict-*` tokens are deleted.

## Gates check charts

- Each Gates card also shows one small chart of that run's own recorded data, between the plain sentence and the numbers
  (`rundetail/walkForwardModel.ts`, `checkChartModel.ts`, `nullChartModel.ts`, `WalkForward.tsx`, `CheckCharts.tsx`, `NullChart.tsx`).
  The browser draws; it computes nothing. Walk-forward: the price carries the meaning. One shaded band per fold's tested period
  (`folds[].test_*_ts`), two alternating tints, a divider between folds, and the fold's out-of-sample Sharpe in the band when it
  fits (else on hover or focus). Price before the first band is unshaded, "before the first test". Under the price is a staircase,
  one row per fold: that fold's own warm-up (hatched) then its tested part. With more than 8 folds it shows the first 3 and last
  2 rows, "… N folds in total" and a "show all folds" button; the bands stay for all folds. The hatch reads "warm-up: rules fixed,
  nothing re-tuned" for `oos_semantics` `fixed_rule_evaluation_no_refit` (with the sentence "The rules never change in this test"),
  "rules tuned here" for `fold_by_fold_refit`, else "training window". A fold whose own training dates run past its tested start
  shows a labelled "tuned and tested periods overlap" mark. Axes: three price ticks, year ticks, both end dates.
  Price is `GET /api/candles` for the run's symbol from its first date to its last recorded date, or its `research_cutoff` when
  that is earlier: nothing after the run's window or inside the held-back period is asked for (`useCheckChartData.test.ts`,
  `tests/integration/test_web_api_candles.py`). The legend says the bars are those stored now; the run's own bars are not saved.
  With no stored bars the bands and staircase still draw and the note reads "price not available: no stored bars for <symbol>".
  Null: per tier from `GET /api/runs/{id}/nulls`, plain tier name first, the recorded Sharpe marked, the recorded p-value as the
  share. A tier with 20 or more draws is a histogram; with fewer it is one tick per draw and says "only N random series: a rough
  picture". Tiers share one size, at most 160 px tall. Bootstrap: zero, the interval bar and the point. Deflated Sharpe: two bars
  on one scale, both "per trading period"; the yearly figure in brackets only when the run recorded `periods_per_year` (times the
  square root of it), and the line "The deflated Sharpe (x) is a probability from 0 to 1, not a Sharpe ratio." Cross-validation:
  the recorded mean and spread ("mean ± one standard deviation") only; per-split Sharpes are not stored. Missing or non-finite
  input reads "Chart not available: <what is not recorded>"; a read that fails or takes over 20 s reads as missing, never
  "Loading chart…" for ever. Each chart has an `aria-label` with the same facts. Covered by `walkForwardModel.test.ts`,
  `checkChartModel.test.ts`, `nullChartModel.test.ts`, `CheckCharts.test.tsx` and `e2e/check-charts.spec.ts`.

See also: [web-run-detail-binding.md](web-run-detail-binding.md)
