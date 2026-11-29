---
owner: command line runs and validation
sources:
  - apps/alpha-cli/src/alpha_cli/toolbox/**/*.py
  - apps/alpha-cli/src/alpha_cli/tool_cmds.py
  - tests/unit/test_toolbox_*.py
---

# Command line toolbox catalogue

## Registered checks

The sixteen entries below are the first batch. Three describe one recorded rule test. `market.attribution` measures exposure against
full-history buy and hold, including eligible cash dividends. `market.vol_regimes` compares calm and turbulent
markets. `market.changepoints` identifies when behaviour shifted. The named set `market-context` runs all three. Five
more read the run's stored walk-forward files instead of replaying it: `performance.downside_ratios` (Sortino, Calmar,
Omega, tail ratio beside the stored Sharpe), `robustness.start_end_dates` (25 windows with moved first and last dates,
against buy and hold), `trades.side_contribution` (long versus short), `trades.concentration` (profit without the best
trades) and `costs.break_even` (cost multiples at zero return and at buy and hold). Their
[card](../../../research/tools/run-level-checks.md) gives the definitions. Seven tests use the same stored history. The
[resampling card](../../../research/tools/resampling-checks.md) and
[Monte Carlo card](../../../research/tools/montecarlo-checks.md) cover Sharpe and compound yearly return intervals,
independent-return drawdowns, and final returns and drops from block-bootstrap and Student-t redraws. The Student-t check
is available to RD-Agent but not in `rdagent-post-judge`. `trades.dependence` tests the order of
closed-trade outcomes. `overfit.deflated_sharpe` reuses the verdict's family correction on the ledger count and prior
comparable Sharpes frozen in the run, and states that count. See the [family counting
card](../../../research/tools/deflated-sharpe-and-trials.md).
`overfit_controls.*` are eleven readings on a finished run's scored returns or trades: probabilistic Sharpe, record length,
Bonferroni haircut, backtest length, best-of-noise Sharpe, deflated probability at a stated try count, t-statistic reference, trade
count, required history, a sequential test and a shrunk Sharpe. `n_trials` 0 uses the count recorded in the manifest.

`context.published_factors` sets a run's complete calendar-month returns beside the stored monthly long-short returns
of published US stock signals (source `osap-portfolios`): a joint reading on seven fixed well-known factors, and a
separate search across all signals marked exploratory. It never gives a pass or fail. It does not apply to assets that
are not US stocks or ETFs by the stored dataset identity. See the
[card](../../../research/tools/published-factors.md).

## Descriptive reference reads

A check that only describes a past result, and is never an input to a strategy, may read reference series for the
test's own period although those series became public later (owner, 2026-11-20). Its result carries the label
`reference-series-known-later` and the sentence "The reference factors were published as a data set after this test's
period. This is a description of the result made later, not something the strategy could have used." Strategy inputs
keep the strict known-at rule. The one read helper is `read_reference_for_period` in `toolbox/reference.py`. It takes
the newest stored vintage and names it, never returns a month at or after the held-back date, and never returns a month
whose end is after the run's last scored date. Only a descriptive hindsight diagnostic may declare the
`reference_factors` input, and the runner labels each of its results. `tests/unit/test_reference_read_structural_guard.py`
fails if any other module imports the helper's module or names the helper, under any alias; `toolbox/inputs.py` may
import only the vintage fingerprint for the cache key.

A descriptive reading that applies only to US stocks and funds decides this from the stored dataset identity. Older
stores record no identity, only the source name. For them `us_asset_class` in `toolbox/run_months.py` infers a
US-listed stock or fund when the source is a stock source (`EQUITY_PROVIDERS`) and every stored bar date is a session
of the US equity calendar (XNYS). The result carries the label `asset-kind-inferred-from-calendar` and the sentence
"This data set does not record what kind of asset it is. It was traded on a US stock exchange calendar, so it is
treated as a US-listed stock or fund." The fund caution is always printed for it. A crypto source is not applicable;
anything else is "cannot tell". The ticker text is never read. The entry's version is part of the result's key.

Each stored file's hash is part of the result's key, and a value that cannot be measured is "unavailable" with a
reason. Commands: `alpha tool list` (filter by `--for <run>`, `--search`, `--family`, `--kind`), `describe`, `run`,
`run-set` and `history`. The CLI takes a rule-test run id or a model run id (`alpha ml run`); a model run refuses a check that needs one rule's bars
or settings (`NOT_FOR_A_MODEL_RUN`). It refuses the owner's confirmation run (`CONFIRMATION_RUN`): tools never read it again.
The toolbox uses the [shared reserved
date](../project/reserved-period.md). Results are stored under the data directory's `diagnostics/<run>/`. See the
capability on `uv run python scripts/status.py`.

## Not built and outstanding

**Not built from this batch:**
- `trades.win_rate_interval`: Wilson bounds accept win and trade counts. No public validation function computes the
  comparison rate from average realized gains and losses. The barrier break-even rate uses a fixed target and stop. It
  answers a different question.
- `resampling.bar_permutation`: the run stores the observed and null scores, but the public permutation test needs
  OHLC bars and a callable that re-scores the strategy on each new permutation. There is no public validation function
  to rank the stored scores alone.
- `resampling.regime_paths`: the classical command labels calm and stormy bars from the market's closes. A check on
  stored equity gets no market series, and a factor replay has none. Labels from the strategy's own return swings
  would mostly mark in-market versus flat bars, not market regimes. It waits for an input that joins stored equity
  with the run's market closes.

The RD-Agent checks replace no existing command, card or verdict. Later one-in-one-out candidates are the interval
lines in `alpha report`, the IID drawdown summary in `alpha monte-carlo classical`, the runs z-score shown by `alpha
figures render` and the family DSR reported by `alpha results cite`. Each command also serves other uses.

**Other work outstanding:** letting the agent name checks in its proposal before judging, showing checks in the
proposal discussion, and more input adapters. Other gaps include a Workstation and MCP listing, a generated catalogue, counting sweep variants in
deflation, a budget for agent-selected checks, exporting causal tools as factor inputs, and remaining first-batch
entries; and the growth plan. The 480-entry
catalogue is the backlog but is not in the repository; its counts of covered entries are out of date. Random-exit
control remains among its highest-value gaps.
