---
owner: web workstation
sources:
  - apps/alpha-web/src/alpha_web/*.py
  - apps/alpha-web/src/alpha_web/api/**
  - apps/alpha-web/frontend/index.html
  - apps/alpha-web/frontend/src/**
  - apps/alpha-web/frontend/package.json
---

# alpha-web: code map and change loop

Where things are in the Workstation, and how a change to it is checked. The routing page is [CONTEXT.md](CONTEXT.md).

## Code map

The ALPHA Workstation: a local FastAPI backend (JSON and server-sent events) in
`apps/alpha-web/src/alpha_web/` and a React single-page app in `apps/alpha-web/frontend/`. It sits
on top of the import graph (import-linter contracts "alpha_web imports only public platform
surfaces" and "alpha_web sits atop the DAG"). It runs `alpha` as a subprocess for every action.
Reads and the job-lease reservation run in-process: they import named light `alpha_cli` modules
(`run_store`, `run_projection`, `artifact_contract`, `figure_cache`, `catalog`, `durable_lease`,
`job_capacity`, `spine.reading`, `ml_contract`, `ml_split`, `assistant_contracts`). These imports
never run an action and never load the engine. It never runs the engine and grants no authority.
See [engineering § Subprocess boundary](../../docs/reference/invariants/engineering.md#subprocess-boundary).

- Module list, made from the code: `uv run python scripts/fs.py map apps/alpha-web [--find WORDS]` (backend and frontend).
- Backend code: `apps/alpha-web/src/alpha_web/` (routes in `api/`; copy a sibling such as `api/ml.py` with its adapter
  `_ml.py`; response models are one module per area in `api/models/`, not one big file). Frontend: `frontend/src/` (`panels/`, `shell/`,
  `components/`, `api/`). The built bundle `src/alpha_web/static/app` is
  build output, not committed; `npm ci && npm run build` writes it, and must run before serving or building the wheel. Never edit it by hand.
- Backend tests: `tests/unit/test_web_*.py`, `tests/integration/test_web_api_*.py`,
  `tests/integration/test_openapi_safe_routes.py`. Frontend unit tests sit next to the code as
  `frontend/src/**/*.test.{ts,tsx}` (vitest, Node, no jsdom); browser tests in `frontend/e2e/` (Playwright).
- RD-Agent's read-only panel is `panels/RdAgentPanel.tsx`, registered in `shell/documents.ts`,
  `profiles.ts` and `workflowModel.ts`; the registry supplies View and the command palette.
  Run and step times use `util/formatTime.ts` (UTC text, original ISO on hover).
  The run reader and its journey/PNG routes share the read-only router in `api/rdagent.py`.
  `panels/RdAgentJourney.tsx` renders the selected idea's seven stored steps and wraps code excerpts.
  The run summary shows recorded values. Unit tests sit beside both panels.
  The browser interaction spec is `e2e/rdagent-journey.spec.ts`.
  Field sources and limits: [API](../../docs/reference/invariants/web-api-reads.md#reads-and-writes),
  [journey view](../../docs/reference/invariants/web-run-detail-binding.md#run-detail-binding).
- The rule-test Summary uses `panels/ruleTestModel.ts` and `panels/rundetail/RuleTestReport.tsx`. Its "Checks run on this test" section reads `GET /api/runs/{id}/checks` (`_checks.py`, which relays `alpha results show`).
- The owner-rule sentence, family and labels (`panels/rundetail/RuleWords.tsx`, backend `_owner_rule_words.py`) show on the rule-test Summary and Gates. Browser spec: `e2e/owner-rule-words.spec.ts`.
- The rule-test report opens with the interactive stack `components/tearsheet/TearSheetStack.tsx` (pure model `tearSheetModel.ts`, BokehJS mount `tearSheetPlot.ts`).
  It reads `GET /api/runs/{id}/series` (`_run_series.py`, `api/models/series.py`). Browser spec: `e2e/rule-test-summary.spec.ts`.
- The reading block (`components/ReadingBlock.tsx`, model `panels/readingModel.ts`) is used by `RuleTestReport.tsx` and `SetupLabPanel.tsx`. The rule-test reading
  and the declared or exploratory word come with `GET /api/runs/{id}/checks` (`_checks.py`); Setup Lab's come from `alpha setup show` (`_setup_runs.py`). Browser spec: `e2e/reading-block.spec.ts`.
- The other places that show a run's reading (Navigator run list `panels/navigatorModel.ts`, toasts, command palette, Gates tab
  `explain/gates.ts`, Summary and edge review rows) use the helpers in `panels/readingModel.ts`. Rules: [readings in the remaining places](../../docs/reference/invariants/web-run-detail.md#readings-in-the-remaining-places). Specs: `panels/readingEverywhere.test.tsx`, `e2e/readings-everywhere.spec.ts`.
- The Gates tab charts (`panels/rundetail/WalkForward.tsx`, `CheckCharts.tsx`, `NullChart.tsx`; pure models `walkForwardModel.ts`, `checkChartModel.ts`, `nullChartModel.ts`; reads in `useCheckChartData.ts`) use `GET /api/candles` and `GET /api/runs/{id}/nulls`, no new route. Browser spec: `e2e/check-charts.spec.ts`.
- The Market screen (Data & Assets › Market) is `panels/MarketOverview.tsx` with pure helpers in `panels/marketModel.ts`. It reads `GET /api/market/overview`
  (`api/market.py`, `api/models/market.py`), which relays `alpha data market-overview` (`apps/alpha-cli/src/alpha_cli/market_overview_cmds.py`). Browser spec: `e2e/market-overview.spec.ts`. At start-up the server fills the cache for the default view in a background task (`market.warm`), so the first open is fast; a failed warm-up logs one line.
  Rules: [Market data views](../../docs/reference/invariants/web-frontend.md#market-data-views), [reads](../../docs/reference/invariants/web-api-reads.md#market-overview-read).
- The Today screen (Research › Today) is `panels/FollowToday.tsx` with helpers in `panels/followTodayModel.ts`. It reads `GET /api/follow/today` and
  `GET /api/follow/{id}` (`api/follow.py`, `api/models/follow.py`), which relay `alpha follow today|show`. Browser spec: `e2e/follow-today.spec.ts`.
  Rules: [Today screen](../../docs/reference/invariants/web-frontend.md#today-screen), [reads](../../docs/reference/invariants/web-api-reads.md#follow-today-read).
- The Machine learning screen (Research › Machine learning) is `panels/MachineLearning.tsx` with helpers in `panels/mlRunsModel.ts`. It reads `GET /api/ml-runs` (`api/ml_runs.py`, `_ml_runs.py`, `api/models/ml_runs.py`) and `GET /api/runs/{id}/equity`. Tests: `mlRunsModel.test.ts`, `tests/unit/test_web_ml_runs.py`.
- The Ideas page (View → Research → Ideas) is `panels/idea/IdeaWorkspace.tsx` (sections in `IdeaSections.tsx`, run charts and checks in `IdeaRunPanels.tsx`, pure helpers in `ideaModel.ts`). It reads `GET /api/ideas` and `GET /api/ideas/{card}` (`api/ideas.py`, `api/models/ideas.py`), which relay `alpha idea list|file`. Browser spec: `e2e/idea-workspace.spec.ts`.
  Rules: [Ideas page](../../docs/reference/invariants/web-frontend-ideas.md#ideas-page), [reads](../../docs/reference/invariants/web-api-reads.md#ideas-read).
- Setup Lab ([component page](../../docs/reference/project/components/setup-lab.md); Research → Setup Lab), Kronos Studio (View → Forecast): [fields](../../docs/reference/invariants/web-api-reads.md#reads-and-writes).
- The recent-tests table (Overview, and Results › All tests) is `panels/RecentTests.tsx` with pure helpers in `panels/recentTestsModel.ts`. It reads
  `GET /api/recent-runs` (`api/recent_runs.py`, `_recent_runs.py`, `api/models/recent_runs.py`). Tests: `recentTestsModel.test.ts`,
  `tests/unit/test_web_recent_runs.py`.
- The server runs `alpha` through its own interpreter (`_catalog.alpha_executable`), never through PATH.
- Tests: a backend test for every route (including the CLI-failure path), a vitest model test for
  new panel logic, and a browser spec when a page's behaviour changes.

## Change loop

- After a backend route change, from the repository root:
  1. `uv run python scripts/generate_web_openapi.py` (rewrites `frontend/openapi.json`);
  2. `uv run python scripts/check_openapi_operations.py --write` (operation classification and
     `docs/governance/capability-authority-matrix.md`);
  3. `uv run python scripts/gate.py check`.
- Frontend loop, in `apps/alpha-web/frontend`: `npm ci`; `npm run generate:api`;
  `npm run lint -- --deny-warnings`; `npm run build` (also rebuilds the served bundle);
  `npm run test:coverage`; browser lanes `npm run test:e2e:built`. Commit `src/api/generated.ts`
  with the source. For appearance changes, follow the [theme contract](../../docs/reference/invariants/web-frontend.md#workstation-themes-and-readability).
- CI runs the whole loop as `uv run python scripts/gate.py component frontend`; it fails if the
  generated client differs from what is committed.
- Regenerated `frontend/openapi.json`, `src/api/generated.ts`, the static bundle, rebuilt locally (git-ignored), and the governance
  classification, as above.

## Also read
| Read | Section | When |
|---|---|---|
| `uv run python scripts/commands_reference.py` | — | finding the `alpha` command a route should call |
| [Setup Lab](../../docs/reference/project/components/setup-lab.md) | To change this screen | any Setup Lab screen work: files, loop, tests, screenshots |
| [frontend README](frontend/README.md) | — | taking or checking screenshots of any other screen (2% tolerance, Linux container, test backend port 8802) |
