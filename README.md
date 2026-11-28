# Project ALPHA

**Status:** what works today: `uv run python scripts/status.py` · [what the codes mean](docs/reference/glossary.md)

ALPHA is a research workstation for one person, a retail swing trader. It helps you ask
whether a trading idea is real, or just luck in a chart. You give it an idea, it tests the idea on
data with costs included, and it keeps an honest record of everything it tried.

**ALPHA is a research system. It does not promise profits and it has not found an edge.** Every
result it shows is exploratory until it has been confirmed on real data and by you. It trades no
real money: there is no live-trading route and no broker connection.

![The ALPHA Workstation overview: five areas (data, research, strategies and tests, results, operations) and a research backlog](docs/assets/workstation/overview.png)

*The Workstation home screen, shown with made-up demo data.*

## What it does

1. **Keeps data honest.** Prices are stored with where they came from, and every read is
   "as it was known at that date", so a test cannot peek at the future.
2. **Tests a trading rule in one step.** `alpha test` runs a simple rule on several assets, adds
   realistic costs, and records the attempt. A rule decides at the close of one day and trades at the
   open of the next.
3. **Checks its own result.** Every rule test gets an automatic second look (`alpha diagnose`):
   does the opposite trade make money too, how much of the in-sample result survives walk-forward
   testing, and is the profit just a few lucky trades?
4. **Counts every attempt.** One trial ledger records each idea tried, by hand or by an AI loop.
   The deflated Sharpe ratio (a score that is discounted for how many things you tried) counts the
   whole family of related ideas, so trying twenty variants makes a good number harder to earn.
5. **Reads results back.** `alpha results` quotes stored numbers exactly, and checks a written
   answer against the records, so a summary cannot drift from the facts.
6. **Adds outside context.** Macro series (FRED), company filings (SEC EDGAR) and crypto funding
   rates and open interest (Binance, Bybit) can be stored "as first published", so they are usable
   without hindsight.
7. **Runs an AI factor search.** RD-Agent, an open-source research agent, proposes and codes
   market signals ("factors") and ALPHA judges them. See [the RD-Agent loop](#the-rd-agent-factor-loop).
8. **Keeps its own documents from going stale.** Each reference page names the code it describes
   in its front matter `sources:` list. On every change, `scripts/gate_select.py` runs the file
   system tests: links resolve, routing rows name real files and sections, and pages stay small.
   See [the document lifecycle](docs/reference/invariants/documentation.md#document-lifecycle).

## What a result looks like

ALPHA draws every result as an annotated chart: the key points are marked on the chart, and a
"How to read this chart" box says in plain words what the chart can and cannot tell you. The five
pictures below are drawn by the product's own chart code from **made-up demo data**
(`uv run python scripts/readme_figures.py`). They show how a result is presented, not how any
strategy performs.

![Price with a fast and a slow average, buy and sell marks, and shaded periods when the rule held a position](docs/assets/readme/result-price-trades.png)

*A rule test on the price chart: where the rule bought and sold, and when it held a position. Demo data.*

![Growth of capital against its running peak, with the drawdown below and the worst drawdown marked](docs/assets/readme/result-equity-drawdown.png)

*Equity and drawdown: how capital grew, how far it fell below its peak, and for how long. Demo data.*

![Three histograms of results from randomised price paths, with the observed result as a red line](docs/assets/readme/result-against-random.png)

*Luck or edge: the red line is the tested result, the grey bars are results from price paths with
no edge. Demo data.*

![Sixteen faint lines, one per occurrence of a chart setup, with their average against a band from random dates](docs/assets/readme/result-event-study.png)

*A chart setup study (Setup Lab): what happened after each occurrence, against random dates. Demo data.*

![Bars for the bottom, middle and top third of coins ranked by an RD-Agent factor, and the same split year by year](docs/assets/readme/result-rdagent-quick-test.png)

*The quick test of an RD-Agent factor: did the top third beat the bottom third, and in how many
years. Demo data.*

## What works today

The honest scoreboard is `uv run python scripts/status.py`, made on demand from [`docs/roadmap/capabilities.toml`](docs/roadmap/capabilities.toml).

## How to see it

Install and start the Workstation (needs Python 3.12, [`uv`](https://docs.astral.sh/uv/) and
Node.js):

```bash
bash scripts/setup.sh          # one command; safe to repeat
python3 scripts/gate.py doctor # says in plain English what is still missing
uv run alpha-web               # then open http://localhost:8801
```

The screen binds to your own computer only. A fresh install has no market data and no results,
so it starts empty. The pictures below use **made-up demo bars** (random prices created by a
script), so they show how the screens look, not how any strategy performs.

![A price chart with moving averages, RSI and MACD, drawn from made-up demo prices](docs/assets/workstation/chart.png)

*Price chart with indicators computed by ALPHA. Demo data.*

![A recorded rule test: what was tested, the audit checks, and how the result changes if costs or settings change](docs/assets/workstation/rule-test-result.png)

*A recorded rule test: what was tested, the audit checks (pass or flag), and a table of "what if
things were slightly different". Demo data. The strong-looking numbers come from made-up prices
that happen to trend; they are not evidence of anything.*

![A diagnostic chart comparing the observed result with many random no-edge price paths](docs/assets/workstation/rule-test-diagnostics.png)

*A diagnostic: the yellow line is the rule's result, the grey bars are results from random paths
with no edge. Demo data.*

![A backtest report with an equity curve and drawdown for a made-up run](docs/assets/workstation/run-report.png)

*A recorded backtest, with equity and drawdown. Demo data.*

![The Data downloads screen listing a frozen, verifiable snapshot of stored prices](docs/assets/workstation/data.png)

*Data area: a frozen snapshot of stored prices that can be verified later. Demo data.*

![A research case listing the questions to answer before an idea can be tested](docs/assets/workstation/research-case.png)

*A research case: the idea is written down, and the open questions are listed before any test
runs. Demo case.*

![The RD-Agent panel: a run list, how many ideas passed each check, recorded caps and a factor marked as a candidate](docs/assets/workstation/rdagent-panel.png)

*The RD-Agent panel is read-only and shows what a run recorded. Made-up demo data: these are not real runs.*

## How to run it

All commands run from the repository root. The full list is
`uv run python scripts/commands_reference.py` (made on demand), or ask `uv run alpha --help`.

```bash
uv run alpha info                                   # what is installed and where data lives
uv run alpha test spec.toml --quick                 # test a rule; see research/PLAYBOOK.md
uv run alpha diagnose <run_id>                      # the automatic second look
uv run alpha results                                # list rule tests; `results show <id>` for one
uv run alpha ledger summary                         # every trial recorded so far
uv run alpha idea new "Does X predict Y?"           # write an idea card; runs nothing
```

A rule-test spec is a short file: a list of assets and a rule (`ma_cross`, `breakout` or `tsmom`)
with its settings. [The research playbook](research/PLAYBOOK.md) explains how any idea is tested.
Downloading real data needs the steps and keys in the
[operations runbook](docs/operations/README.md); keep credentials out of Git.

## The RD-Agent factor loop

RD-Agent proposes market factors, writes their code and runs them; ALPHA then judges each factor
instead of trusting RD-Agent's own backtest. The judge:

- handles delisted coins, missing days, and tickers that were re-used or re-denominated, using a
  list of such breaks that you declare;
- ranks factors on a screen, then checks that the top third of coins beat the bottom third;
- tests for look-ahead (a factor that peeks at the future is thrown out) and checks each factor at
  daily, weekly and monthly holding periods, so a result that only appears at one speed is flagged;
- counts every factor in the trial ledger and the deflated Sharpe;
- enforces spending caps on model calls (optional paid embeddings are off unless you turn them on).

Status: **Partial**. No factor it proposed has become a candidate. It
starts with `uv run alpha rdagent run`, and `uv run alpha rdagent status` says where a run is and
what to type next. It is not yet supervised as a background job. Start at [RD-Agent in ALPHA](docs/roadmap/rd-agent-in-alpha.md) and the
[worker guide](workers/rdagent/README.md).

## Where things live

| Folder | What is in it |
| --- | --- |
| `apps/alpha-cli` | the `alpha` command line; the one engine everything else calls |
| `apps/alpha-web` | the Workstation (a local web app) and its API |
| `apps/alpha-mcp` | lets an AI assistant use ALPHA's tools |
| `packages/` | data store, strategies, backtests, statistics, research records |
| `workers/` | separate environments for Qlib, RD-Agent, literature search and textbook methods |
| `research/` | the playbook and the tool cards for testing an idea |
| `docs/` | reference pages, decisions, runbooks and the [roadmap](docs/roadmap/README.md) |
| `scripts/` | the checks and tools: `gate.py`, `fs.py`, generators |
| `tests/` | unit, integration, end-to-end and honesty tests |

Start with [`CONTEXT.md`](CONTEXT.md): it routes any task to the folder that owns it. To find a
document, run `uv run python scripts/fs.py search "words"`; pages are checked by a weekly
sweep. See the [architecture](docs/ARCHITECTURE.md) and the
[purpose of each part](docs/reference/project/overview.md).

## Implemented scope and limits

- Results are **exploratory until confirmed** on real data and approved by you. A good-looking
  backtest is not an edge, and a passing software test is not a profitable strategy.
- Almost everything has only been run on made-up data. Real-data runs are mostly still to be
  confirmed on the owner's own machine.
- **No live-capital route exists.**
- Only the owner can approve a result or a trading step; screens, AI output and passing checks
  confer no approval. See [research integrity](docs/reference/invariants/research-integrity.md).
- Private, local, single-owner use. The repository has no declared project licence; see the
  [dependency and licence matrix](docs/governance/2026-07-19-dependency-license-matrix.md).

## For people changing the code

Rules and the loop for a change are in [AGENTS.md](AGENTS.md) and the
[development loop](docs/operations/development-loop.md). Run the fast check with
`uv run python scripts/gate.py check`; CI on the pull request is the merge gate. Frontend work:
[frontend guide](apps/alpha-web/frontend/README.md). Update this README in a pull request
whenever it would otherwise mislead a reader.
