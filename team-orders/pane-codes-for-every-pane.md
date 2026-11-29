Do ONE change in this repository and open ONE pull request. Work alone; ask nothing.

Step 0, push probe: `git push --dry-run origin HEAD:refs/heads/cloud/pane-codes-for-every-pane`. If it is refused, stop and say so.

The request:
feat(pane-codes-for-every-pane): Search and the terminal show a short plain code for every screen, never the upper-cased component name such as RDAGENTPANEL.

Search and the terminal show a short plain code for every screen, never the upper-cased component name such as RDAGENTPANEL.

proof_note: Verified on origin/main 3857eb4c: shell/terminalModel.ts CODES names 8 panes; the panes in workflowPages that fall to `pane.name.toUpperCase()` are MarketOverview, FollowToday, RdAgentPanel, SetupLabPanel, RunDetail, CompareRuns, KronosStudio and DataPulls (the entry `JobMonitor: 'JOBS'` is live: JobMonitor is the pane of the Jobs document in shell/documents.ts line 96, so it stays). The ctrl+K palette shows `{item.code}` beside each title (components/CommandPalette.tsx:124), so the owner reads RDAGENTPANEL. Change: give each of those eight panes a short code in the style of the others (for example MARKET, TODAY, RDAGENT, SETUPS, REPORT, COMPARE, FORECAST, DATAJOBS; pick words that match the pane titles in workflowModel.ts and documents.ts), keep `JobMonitor: 'JOBS'` and every other code as they are. Keep codes unique and keep the typed-name lookups working: resolveFunction still finds a screen by code, pane name or title, and still rejects 'FUNDING', 'Literature' and 'alpha research approve'. Behaviour test (terminalModel.test.ts): for both profiles no entry's code equals its pane name upper-cased unless that name is a single short word of at most 8 letters that is also its title, and codes stay unique.

tests_stay: terminalModel.test.ts is in allowed_paths; its asserts (unique codes, code lookup round trip, 'FUNDING' and 'Literature' stay unknown) keep holding and gain one case.

Rules:
- Branch `cloud/pane-codes-for-every-pane` from origin/main. Make the smallest change that does the request. Write or update the tests that prove it, in the same change.
- A file list in the request is a guide from an older process, not a limit. If the outcome needs one more file of the same kind, change it too.
- Never weaken, skip or delete a test to make a check pass. Never edit tests/bias_guards, tests/oracles, tests/holdout, .github/, scripts/gate*.py, uv.lock, CLAUDE.md, AGENTS.md, .claude/.
- When the request removes code, the tests that only test that code go with it; tests of code that stays are never touched.
- Demo or made-up data only; no real run numbers, no personal paths or names in any file, commit or pull request text.
- Before you push: `bash scripts/setup.sh` if the environment is not ready, then `uv run python scripts/gate.py check`; for a change under apps/alpha-web/frontend also `npm ci && npm run typecheck && npm test` there (and update browser snapshots only if the request says so). Fix what they show.
- Commit message and pull request title, exactly: feat(pane-codes-for-every-pane): Search and the terminal show a short plain code for every screen, never the upper-cased component name such as RDAGENTPANEL.
- Open the pull request with the REST API (GraphQL is not available): `gh api repos/Project-alpha-research/Project-ALPHA/pulls -f title=... -f head=cloud/pane-codes-for-every-pane -f base=main -f body=...`. Body: one section per heading of .github/pull_request_template.md, generic words, last line `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Then wait for the check named `ci-ok` on your head commit (`gh api repos/Project-alpha-research/Project-ALPHA/commits/<sha>/check-runs`, every 2 minutes). If a job fails, read its log (`gh api repos/Project-alpha-research/Project-ALPHA/actions/jobs/<id>/logs`), merge origin/main, repair, push again. At most 3 repairs.
- When `ci-ok` is green: start ONE separate reviewer sub-agent (Agent tool, a fresh context) with exactly this task: "Review the change on this branch against main. Read `git diff origin/main...HEAD`. Change no file. The request was: <the request above>. Answer each with yes or no and one sentence: 1. Does the change do the request, and nothing else? 2. Do the tests really test the change (they would fail without it)? 3. Is any test weakened, skipped or deleted without a reason the request gives? 4. Does it break a rule under 'Never break these' in CLAUDE.md? 5. Does it leave a document or a list saying something false? Last line, exactly one of: VERDICT: APPROVE or VERDICT: CHANGES". If it says CHANGES, fix that and only that, push, wait for green, review once more. Post the reviewer's final answer as ONE pull request comment (`gh api repos/Project-alpha-research/Project-ALPHA/issues/<number>/comments -f body=...`), ending with its VERDICT line. Another process merges an approved green pull request; you do not merge.
- If the request cannot be done, change nothing, open no pull request, and say why.
End with 5 lines: what changed, the pull request number, the check state, the verdict, anything not done.
