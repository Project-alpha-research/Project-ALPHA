# ALPHA quant workstation

This is the React Workstation. FastAPI serves it. Actions and engine-backed reads go through the
public `alpha` CLI. Start the integrated application from the repository root:

```bash
uv run alpha-web
```

Open **http://localhost:8801**. This is the origin for local action confirmation.

## Where the code lives

All paths are under `src/`.

- `shell/`: the window frame, document tabs, docks and the chart workspace.
- `panels/`: one module per page or dock panel, with pure `*Model.ts` helpers and their tests.
- `components/`: shared parts, such as charts (`technical/`), tables and dialogs.
- `api/`: the API client. `generated.ts` is generated from `openapi.json` by `npm run generate:api`.
  Do not edit it by hand.
- `theme/`: theme state and the theme switch. `theme.generated.css` holds the generated theme tokens.
- Stylesheets: `index.css`, `terminalShell.css`, `workflow.css` and `fonts.css`.

## Development and checks

From this directory:

```bash
npm ci
npm run lint -- --deny-warnings
npm run test:coverage
npm run generate:api
npm run build
npm run test:e2e
```

`npm run build` writes the production bundle to `../src/alpha_web/static/app`. It is build output and
is not committed. Verify UI changes in the integrated application. `npm run dev` serves assets only;
it has no API proxy. `npm run test:e2e` builds, then runs the browser lanes. The ordinary lane starts
its own real backend on port 8802. CI runs the frontend component;
`uv run python scripts/gate.py component frontend` runs the same check. See the
[development loop](../../../docs/operations/development-loop.md) for evidence paths and focused commands.

**Document screenshots keep one baseline per platform** (owner decision 2026-10-07): `*-darwin.png`
for macOS and `*-linux.png` for CI's Linux runners, both at the same 2% pixel tolerance. Re-take
Linux baselines in the `mcr.microsoft.com/playwright:v<version>-noble` container
(`--platform linux/amd64`) against a locally started backend, never by copying macOS images.

**Performance budgets are an opt-in lane** (owner decision 2026-10-05). The four `@perf-budget`
browser specs measure the host machine's frame timing, so the gate and CI skip them. Run them on an
idle reference machine with `ALPHA_PERF_BUDGETS=1 npx playwright test --project chromium-reference-only`;
the budgets themselves are unchanged.

## Rules

- [Workstation frontend](../../../docs/reference/invariants/web-frontend.md): shell, data views, themes, build and tests.
- [Charts](../../../docs/reference/invariants/web-frontend-charts.md): chart renderers, UTC and exact exports.
- [Run detail](../../../docs/reference/invariants/web-run-detail.md): run binding, readings and recorded fields.
