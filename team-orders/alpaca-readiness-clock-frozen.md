Do ONE change in this repository and open ONE pull request. Work alone; ask nothing.

Step 0, push probe: `git push --dry-run origin HEAD:refs/heads/cloud/alpaca-readiness-clock-frozen`. If it is refused, stop and say so.

The request:
refactor(alpaca-readiness-clock-frozen): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the

The Alpaca readiness test reads a frozen clock, so it cannot fail when New York midnight passes between the check and the assertion.

proof_note: Checked against origin/main: test_alpaca_readiness_fetches_spy_etf_and_classifies_failures (line 165) runs provider_readiness.run_explicit_check, whose _alpaca_check sets `end = datetime.now(ZoneInfo('America/New_York')).date() - timedelta(days=1)` (provider_readiness.py line 213), then the test computes the same expression with its own datetime.now (line 173) and asserts equality. If New York midnight falls between the two calls the assertion fails. Fix in the test only: freeze the clock the module reads. In the test, define `class _Frozen(datetime)` with a classmethod `now(cls, tz=None)` returning the file's NOW constant (2024-05-01 12:00 UTC) converted with astimezone(tz) when tz is given, and `monkeypatch.setattr(provider_readiness, 'datetime', _Frozen)`. Assert `end == date(2024, 4, 30)` (NOW in New York is 2024-05-01 08:00, minus one day). The failure-classification loop below it is unchanged. Proof: `uv run pytest -q tests/integration/test_data_alpaca_cli.py tests/integration/test_provider_cli.py tests/unit/test_provider_cmds.py` passes; the test no longer calls datetime.now. Do not change provider_readiness.py.

tests_stay: Only this test changes; it is named in allowed_paths. The two other provider tests that import provider_readiness do not read the clock and stay unchanged.

Rules:
- Branch `cloud/alpaca-readiness-clock-frozen` from origin/main. Make the smallest change that does the request. Write or update the tests that prove it, in the same change.
- A file list in the request is a guide from an older process, not a limit. If the outcome needs one more file of the same kind, change it too.
- Never weaken, skip or delete a test to make a check pass. Never edit tests/bias_guards, tests/oracles, tests/holdout, .github/, scripts/gate*.py, uv.lock, CLAUDE.md, AGENTS.md, .claude/.
- When the request removes code, the tests that only test that code go with it; tests of code that stays are never touched.
- Demo or made-up data only; no real run numbers, no personal paths or names in any file, commit or pull request text.
- Before you push: `bash scripts/setup.sh` if the environment is not ready, then `uv run python scripts/gate.py check`; for a change under apps/alpha-web/frontend also `npm ci && npm run typecheck && npm test` there (and update browser snapshots only if the request says so). Fix what they show.
- Commit message and pull request title, exactly: refactor(alpaca-readiness-clock-frozen): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the
- Open the pull request with the REST API (GraphQL is not available): `gh api repos/Project-alpha-research/Project-ALPHA/pulls -f title=... -f head=cloud/alpaca-readiness-clock-frozen -f base=main -f body=...`. Body: one section per heading of .github/pull_request_template.md, generic words, last line `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Then wait for the check named `ci-ok` on your head commit (`gh api repos/Project-alpha-research/Project-ALPHA/commits/<sha>/check-runs`, every 2 minutes). If a job fails, read its log (`gh api repos/Project-alpha-research/Project-ALPHA/actions/jobs/<id>/logs`), merge origin/main, repair, push again. At most 3 repairs.
- When `ci-ok` is green: start ONE separate reviewer sub-agent (Agent tool, a fresh context) with exactly this task: "Review the change on this branch against main. Read `git diff origin/main...HEAD`. Change no file. The request was: <the request above>. Answer each with yes or no and one sentence: 1. Does the change do the request, and nothing else? 2. Do the tests really test the change (they would fail without it)? 3. Is any test weakened, skipped or deleted without a reason the request gives? 4. Does it break a rule under 'Never break these' in CLAUDE.md? 5. Does it leave a document or a list saying something false? Last line, exactly one of: VERDICT: APPROVE or VERDICT: CHANGES". If it says CHANGES, fix that and only that, push, wait for green, review once more. Post the reviewer's final answer as ONE pull request comment (`gh api repos/Project-alpha-research/Project-ALPHA/issues/<number>/comments -f body=...`), ending with its VERDICT line. Another process merges an approved green pull request; you do not merge.
- If the request cannot be done, change nothing, open no pull request, and say why.
End with 5 lines: what changed, the pull request number, the check state, the verdict, anything not done.
