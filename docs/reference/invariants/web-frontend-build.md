---
owner: web frontend
sources:
  - apps/alpha-web/frontend/package.json
  - apps/alpha-web/frontend/vite.config.ts
  - apps/alpha-web/frontend/scripts/normalize-build.mjs
  - tests/integration/test_web_spa_assets.py
---

# Web frontend build invariants

How the Workstation's static bundle is built and served, and how its unused files are caught. The rest of the browser app
is in [web frontend](web-frontend.md).

## Built static bundle

- `apps/alpha-web/src/alpha_web/static/app/` is build output and is not committed (git-ignored). Never edit it by hand.
  After a pull that changes `frontend/`, run `npm ci && npm run build` in `apps/alpha-web/frontend` before `alpha-web`.
- `npm run build` writes it (Vite `emptyOutDir`, base `/static/app/`) and `scripts/normalize-build.mjs` normalizes the
  text assets. CI builds it in every job that needs it; the alpha-web wheel ships it (hatch `artifacts`) and
  `scripts/wheel_smoke.py` fails a wheel built without it.
- `vite.config.ts` sets `resolve: { preserveSymlinks: true }`. Each checkout then keeps one identity per dependency
  under its own root, and builds of the same source are byte-identical. Keep one dependency tree and the lockfile;
  never link a second React install.
- Verify UI changes in the integrated app (`uv run alpha-web`). `npm run dev` serves assets only, with no API proxy.
- The API starts without a frontend build. The server mounts `/static` when the asset directory exists at startup.
  If `static/app/index.html` is missing, the SPA entry points answer 503 with a build hint
  (`tests/unit/test_web_port_config.py`); `tests/integration/test_web_spa_assets.py` checks the bundle is built and served.

## Unused frontend files (knip)

- `npm run knip` in `apps/alpha-web/frontend` (knip pinned to an exact version) runs `--include files,dependencies
  --treat-config-hints-as-errors`: a new unused file or dependency fails, with no count cap. Entries that knip's plugins do
  not find are named in `knip.json` `entry` (the two extra Playwright lane configs).
- Each old hit is named in `knip.json` (`ignoreFiles`, `ignoreDependencies`, sorted, no globs). An entry that no
  longer matches is a configuration hint and fails the run, so the lists only shrink. Today: the two
  `@fontsource-variable` fonts, loaded by `url()` in `src/fonts.css`, which knip cannot see.
- Test: `knipCap.test.ts` in the frontend's `src`, in the `frontend` job's unit tests (`npm run test:coverage`).
