Do ONE change in this repository and open ONE pull request. Work alone; ask nothing.

Step 0, push probe: `git push --dry-run origin HEAD:refs/heads/cloud/qlib-real-diagnostics-out`. If it is refused, stop and say so.

The request:
refactor(qlib-real-diagnostics-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the

real.py hands about 345 lines of OOS diagnostics to alpha_qlib_worker/diagnostics.py, behaviour unchanged

proof_note: File: workers/qlib/src/alpha_qlib_worker/real.py. Target: new module workers/qlib/src/alpha_qlib_worker/diagnostics.py.
Move these unchanged: _finite_float (lines 591-597), _member_signal_summary, _portable_diagnostics, _mean_or_none, _diagnostic_signal_analysis (lines 1004-1341). That is about 345 lines. real.py ends at about 1236 lines. This is order 1 of a chain toward the 800-line target.
Shared helper: _finite_float lives in diagnostics.py after the move. real.py imports _finite_float (still used by _history) and _portable_diagnostics (used by _run_real) from alpha_qlib_worker.diagnostics. diagnostics.py imports what it uses: numpy, polars, pandas, math, cast, Any, Sequence, __version__, PREDICTION_COLUMNS and WorkerRequest from contract, feature_recipe_diagnostics, alpha158_feature_names. diagnostics.py imports nothing from real.py. In real.py, remove the `cast` import (no longer used). All other real.py imports stay in use.
Importers to change: workers/qlib/tests/test_tabular.py imports _diagnostic_signal_analysis from alpha_qlib_worker.real. Change it to import from alpha_qlib_worker.diagnostics. No test patches a moved name.
Source binding (required, so the moved code stays hashed): (1) In real.py source_fingerprint, add "diagnostics.py" to the sources tuple. (2) In apps/alpha-cli/src/alpha_cli/ml_refit.py, add the tuple _SPLIT_WORKER_SOURCES = ("diagnostics.py",). Add it to _worker_source_names after the upstream tier when all of its files are present. A partial tier raises MLContractError, like the other tiers. Both lists must hold the same file set, because refit_harness sends source_fingerprint() as worker_source_sha256. Later split orders add their modules to this tuple. In tests/unit/test_ml_refit.py, update the synthetic names only where a test needs the full inventory.
Size baseline .claude/code-size-baseline.json: lower the real.py entry (1578) to the new line count. Move the real.py::_diagnostic_signal_analysis entry (168) to diagnostics.py::_diagnostic_signal_analysis with the same value.
Proof: uv run --project workers/qlib pytest workers/qlib/tests (test_tabular.py, test_w09_observations.py, test_real_worker.py, test_refit_harness.py) and uv run pytest tests/unit/test_ml_refit.py tests/unit/test_ml_native_plan.py.
Must NOT change: function bodies, strings, diagnostic keys, result.json bytes for the same input.
Pure move: no behaviour change, no re-export shim.

Rules:
- Branch `cloud/qlib-real-diagnostics-out` from origin/main. Make the smallest change that does the request. Write or update the tests that prove it, in the same change.
- A file list in the request is a guide from an older process, not a limit. If the outcome needs one more file of the same kind, change it too.
- Never weaken, skip or delete a test to make a check pass. Never edit tests/bias_guards, tests/oracles, tests/holdout, .github/, scripts/gate*.py, uv.lock, CLAUDE.md, AGENTS.md, .claude/ (one exception: you may LOWER or remove entries in .claude/code-size-baseline.json when a file gets smaller; never raise one).
- When the request removes code, the tests that only test that code go with it; tests of code that stays are never touched.
- Demo or made-up data only; no real run numbers, no personal paths or names in any file, commit or pull request text.
- Before you push: `bash scripts/setup.sh` if the environment is not ready, then `uv run python scripts/gate.py check`; for a change under apps/alpha-web/frontend also `npm ci && npm run typecheck && npm test` there (and update browser snapshots only if the request says so). Fix what they show.
- Commit message and pull request title, exactly: refactor(qlib-real-diagnostics-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the
- Open the pull request with the REST API (GraphQL is not available): `gh api repos/Project-alpha-research/Project-ALPHA/pulls -f title=... -f head=cloud/qlib-real-diagnostics-out -f base=main -f body=...`. Body: one section per heading of .github/pull_request_template.md, generic words, last line `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Then wait for the check named `ci-ok` on your head commit (`gh api repos/Project-alpha-research/Project-ALPHA/commits/<sha>/check-runs`, every 2 minutes). If a job fails, read its log (`gh api repos/Project-alpha-research/Project-ALPHA/actions/jobs/<id>/logs`), merge origin/main, repair, push again. At most 3 repairs.
- When `ci-ok` is green: start ONE separate reviewer sub-agent (Agent tool, a fresh context) with exactly this task: "Review the change on this branch against main. Read `git diff origin/main...HEAD`. Change no file. The request was: <the request above>. Answer each with yes or no and one sentence: 1. Does the change do the request, and nothing else? 2. Do the tests really test the change (they would fail without it)? 3. Is any test weakened, skipped or deleted without a reason the request gives? 4. Does it break a rule under 'Never break these' in CLAUDE.md? 5. Does it leave a document or a list saying something false? Last line, exactly one of: VERDICT: APPROVE or VERDICT: CHANGES". If it says CHANGES, fix that and only that, push, wait for green, review once more. Post the reviewer's final answer as ONE pull request comment (`gh api repos/Project-alpha-research/Project-ALPHA/issues/<number>/comments -f body=...`), ending with its VERDICT line. Another process merges an approved green pull request; you do not merge.
- If the request cannot be done, change nothing, open no pull request, and say why.
End with 5 lines: what changed, the pull request number, the check state, the verdict, anything not done.
