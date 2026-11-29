Do ONE change in this repository and open ONE pull request. Work alone; ask nothing.

Step 0, push probe: `git push --dry-run origin HEAD:refs/heads/cloud/chart-wire-copies-test`. If it is refused, stop and say so.

The request:
refactor(chart-wire-copies-test): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the

A test fails when a chart field of the MCP output types differs in name from the same chart field of the web API models, with no product file changed.

proof_note: Measured on origin/main 3857eb4c: ten MCP chart types have a web twin with the same name minus 'Out' and the same field names today: ChartBarOut/ChartBar (wire key 'l' is a TypedDict key in the MCP file and the alias of field `low` in the web model), ChartTradeOut, ChartTraceEventOut, ChartIndicatorOut, ChartAnnotationAnchorOut, ChartAnnotationOut, ChartFoldOut, ChartProvenanceOut, ChartTruncationOut, ChartBundleOut. New test file only. For each pair compare the set of wire keys: for the TypedDict use typing.get_type_hints keys (or __annotations__); for the pydantic model use, per field in model_fields, serialization_alias or alias or the field name. Equal sets, one parametrized case per pair. Also assert each pair is found (the list of ten is written out in the test, so a rename on one side fails loudly instead of skipping). Do not compare field types or required-ness (not measured). Proof: `uv run pytest -q tests/unit/test_chart_wire_copies.py`.

tests_stay: No existing test changes; no test today compares apps/alpha-mcp/src/alpha_mcp/_types.py with apps/alpha-web/src/alpha_web/api/models/charts.py (git grep on origin/main 3857eb4c).

Rules:
- Branch `cloud/chart-wire-copies-test` from origin/main. Make the smallest change that does the request. Write or update the tests that prove it, in the same change.
- A file list in the request is a guide from an older process, not a limit. If the outcome needs one more file of the same kind, change it too.
- Never weaken, skip or delete a test to make a check pass. Never edit tests/bias_guards, tests/oracles, tests/holdout, .github/, scripts/gate*.py, uv.lock, CLAUDE.md, AGENTS.md, .claude/.
- When the request removes code, the tests that only test that code go with it; tests of code that stays are never touched.
- Demo or made-up data only; no real run numbers, no personal paths or names in any file, commit or pull request text.
- Before you push: `bash scripts/setup.sh` if the environment is not ready, then `uv run python scripts/gate.py check`; for a change under apps/alpha-web/frontend also `npm ci && npm run typecheck && npm test` there (and update browser snapshots only if the request says so). Fix what they show.
- Commit message and pull request title, exactly: refactor(chart-wire-copies-test): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the
- Open the pull request with the REST API (GraphQL is not available): `gh api repos/Project-alpha-research/Project-ALPHA/pulls -f title=... -f head=cloud/chart-wire-copies-test -f base=main -f body=...`. Body: one section per heading of .github/pull_request_template.md, generic words, last line `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Then wait for the check named `ci-ok` on your head commit (`gh api repos/Project-alpha-research/Project-ALPHA/commits/<sha>/check-runs`, every 2 minutes). If a job fails, read its log (`gh api repos/Project-alpha-research/Project-ALPHA/actions/jobs/<id>/logs`), merge origin/main, repair, push again. At most 3 repairs.
- When `ci-ok` is green: start ONE separate reviewer sub-agent (Agent tool, a fresh context) with exactly this task: "Review the change on this branch against main. Read `git diff origin/main...HEAD`. Change no file. The request was: <the request above>. Answer each with yes or no and one sentence: 1. Does the change do the request, and nothing else? 2. Do the tests really test the change (they would fail without it)? 3. Is any test weakened, skipped or deleted without a reason the request gives? 4. Does it break a rule under 'Never break these' in CLAUDE.md? 5. Does it leave a document or a list saying something false? Last line, exactly one of: VERDICT: APPROVE or VERDICT: CHANGES". If it says CHANGES, fix that and only that, push, wait for green, review once more. Post the reviewer's final answer as ONE pull request comment (`gh api repos/Project-alpha-research/Project-ALPHA/issues/<number>/comments -f body=...`), ending with its VERDICT line. Another process merges an approved green pull request; you do not merge.
- If the request cannot be done, change nothing, open no pull request, and say why.
End with 5 lines: what changed, the pull request number, the check state, the verdict, anything not done.
