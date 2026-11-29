Do ONE change in this repository and open ONE pull request. Work alone; ask nothing.

Step 0, push probe: `git push --dry-run origin HEAD:refs/heads/cloud/monte-carlo-pin-tests-out`. If it is refused, stop and say so.

The request:
refactor(monte-carlo-pin-tests-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the

The Monte Carlo refactor pin file is gone; its frame test and its command-list test stay as behaviour tests in test_monte_carlo_cmds.py.

proof_note: Checked against origin/main. test_monte_carlo_helpers_moved.py (111 lines): 6 of its 7 tests pin where helpers live (module of a function, a regex over source for a `def`, a subprocess `import x`). Delete it. Keep two behaviours and add both to tests/unit/test_monte_carlo_cmds.py: the `_observed_frame` test (columns step, ts, equity; three rows with the values the old test asserts) and `alpha_cli.monte_carlo_cmds.monte_carlo_app --help` listing classical and kronos. That file already tests `_spec_from_validation` and `_path_frame` errors (lines 58-120), so do not copy those two. monte_carlo_cmds.py does not change. Proof: `uv run pytest -q tests/unit/test_monte_carlo_cmds.py` passes; `git grep -n test_monte_carlo_helpers_moved -- . ':!scripts/gate_test_durations.json'` is empty. About 110 lines leave, about 20 are added. Left out on purpose: tests/unit/test_factor_eval_series_replay_split.py, which order factor-eval-screen-out-3 is changing now; redo it after that order lands.

tests_stay: The deleted file is the locked test of a finished move and no other test imports it. test_monte_carlo_cmds.py is named in allowed_paths and keeps every existing test. scripts/gate_test_durations.json keeps its old timing keys on purpose: it is a timing record that order test-durations-current refreshes, and no test reads it by file name.

Rules:
- Branch `cloud/monte-carlo-pin-tests-out` from origin/main. Make the smallest change that does the request. Write or update the tests that prove it, in the same change.
- A file list in the request is a guide from an older process, not a limit. If the outcome needs one more file of the same kind, change it too.
- Never weaken, skip or delete a test to make a check pass. Never edit tests/bias_guards, tests/oracles, tests/holdout, .github/, scripts/gate*.py, uv.lock, CLAUDE.md, AGENTS.md, .claude/.
- When the request removes code, the tests that only test that code go with it; tests of code that stays are never touched.
- Demo or made-up data only; no real run numbers, no personal paths or names in any file, commit or pull request text.
- Before you push: `bash scripts/setup.sh` if the environment is not ready, then `uv run python scripts/gate.py check`; for a change under apps/alpha-web/frontend also `npm ci && npm run typecheck && npm test` there (and update browser snapshots only if the request says so). Fix what they show.
- Commit message and pull request title, exactly: refactor(monte-carlo-pin-tests-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the
- Open the pull request with the REST API (GraphQL is not available): `gh api repos/Project-alpha-research/Project-ALPHA/pulls -f title=... -f head=cloud/monte-carlo-pin-tests-out -f base=main -f body=...`. Body: one section per heading of .github/pull_request_template.md, generic words, last line `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Then wait for the check named `ci-ok` on your head commit (`gh api repos/Project-alpha-research/Project-ALPHA/commits/<sha>/check-runs`, every 2 minutes). If a job fails, read its log (`gh api repos/Project-alpha-research/Project-ALPHA/actions/jobs/<id>/logs`), merge origin/main, repair, push again. At most 3 repairs.
- When `ci-ok` is green: start ONE separate reviewer sub-agent (Agent tool, a fresh context) with exactly this task: "Review the change on this branch against main. Read `git diff origin/main...HEAD`. Change no file. The request was: <the request above>. Answer each with yes or no and one sentence: 1. Does the change do the request, and nothing else? 2. Do the tests really test the change (they would fail without it)? 3. Is any test weakened, skipped or deleted without a reason the request gives? 4. Does it break a rule under 'Never break these' in CLAUDE.md? 5. Does it leave a document or a list saying something false? Last line, exactly one of: VERDICT: APPROVE or VERDICT: CHANGES". If it says CHANGES, fix that and only that, push, wait for green, review once more. Post the reviewer's final answer as ONE pull request comment (`gh api repos/Project-alpha-research/Project-ALPHA/issues/<number>/comments -f body=...`), ending with its VERDICT line. Another process merges an approved green pull request; you do not merge.
- If the request cannot be done, change nothing, open no pull request, and say why.
End with 5 lines: what changed, the pull request number, the check state, the verdict, anything not done.
