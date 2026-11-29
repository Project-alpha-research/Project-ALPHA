Do ONE change in this repository and open ONE pull request. Work alone; ask nothing.

Step 0, push probe: `git push --dry-run origin HEAD:refs/heads/cloud/compare-runs-index-failure-shown`. If it is refused, stop and say so.

The request:
feat(compare-runs-index-failure-shown): The Compare runs screen says why its list of runs is empty when the server cannot read the run index, instead of showing an empty picker.

The Compare runs screen says why its list of runs is empty when the server cannot read the run index, instead of showing an empty picker.

proof_note: Verified on origin/main 3857eb4c: CompareRuns.tsx useRunIndex ends its read with `.catch(() => undefined)`, so a failed GET /api/runs leaves an empty run list and the owner sees a picker with no runs and no reason. Change: keep the error from the read, and show `plainError(cause, 'the stored runs')` (import it from recentTestsModel.ts, or move nothing) in a `role="alert"` line above the picker; the compare call keeps its own error line. Pattern to copy: RecentTests.tsx (error state with plainError from recentTestsModel.ts, `role="alert"`). The existing panels have no component test with effects (vitest runs in node), so put the state-to-text decision in a pure function of the panel's model file and test that; render the sentence in the panel. Behaviour test (vitest, compareRunsModel.test.ts): the pure function returns the plain sentence for an Error with a server message and the 'server did not answer' sentence for a 'Failed to fetch' error.

tests_stay: compareRunsModel.test.ts is in allowed_paths and gains cases; no other test names CompareRuns.tsx (git grep).

Rules:
- Branch `cloud/compare-runs-index-failure-shown` from origin/main. Make the smallest change that does the request. Write or update the tests that prove it, in the same change.
- A file list in the request is a guide from an older process, not a limit. If the outcome needs one more file of the same kind, change it too.
- Never weaken, skip or delete a test to make a check pass. Never edit tests/bias_guards, tests/oracles, tests/holdout, .github/, scripts/gate*.py, uv.lock, CLAUDE.md, AGENTS.md, .claude/.
- When the request removes code, the tests that only test that code go with it; tests of code that stays are never touched.
- Demo or made-up data only; no real run numbers, no personal paths or names in any file, commit or pull request text.
- Before you push: `bash scripts/setup.sh` if the environment is not ready, then `uv run python scripts/gate.py check`; for a change under apps/alpha-web/frontend also `npm ci && npm run typecheck && npm test` there (and update browser snapshots only if the request says so). Fix what they show.
- Commit message and pull request title, exactly: feat(compare-runs-index-failure-shown): The Compare runs screen says why its list of runs is empty when the server cannot read the run index, instead of showing an empty picker.
- Open the pull request with the REST API (GraphQL is not available): `gh api repos/Project-alpha-research/Project-ALPHA/pulls -f title=... -f head=cloud/compare-runs-index-failure-shown -f base=main -f body=...`. Body: one section per heading of .github/pull_request_template.md, generic words, last line `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Then wait for the check named `ci-ok` on your head commit (`gh api repos/Project-alpha-research/Project-ALPHA/commits/<sha>/check-runs`, every 2 minutes). If a job fails, read its log (`gh api repos/Project-alpha-research/Project-ALPHA/actions/jobs/<id>/logs`), merge origin/main, repair, push again. At most 3 repairs.
- When `ci-ok` is green: start ONE separate reviewer sub-agent (Agent tool, a fresh context) with exactly this task: "Review the change on this branch against main. Read `git diff origin/main...HEAD`. Change no file. The request was: <the request above>. Answer each with yes or no and one sentence: 1. Does the change do the request, and nothing else? 2. Do the tests really test the change (they would fail without it)? 3. Is any test weakened, skipped or deleted without a reason the request gives? 4. Does it break a rule under 'Never break these' in CLAUDE.md? 5. Does it leave a document or a list saying something false? Last line, exactly one of: VERDICT: APPROVE or VERDICT: CHANGES". If it says CHANGES, fix that and only that, push, wait for green, review once more. Post the reviewer's final answer as ONE pull request comment (`gh api repos/Project-alpha-research/Project-ALPHA/issues/<number>/comments -f body=...`), ending with its VERDICT line. Another process merges an approved green pull request; you do not merge.
- If the request cannot be done, change nothing, open no pull request, and say why.
End with 5 lines: what changed, the pull request number, the check state, the verdict, anything not done.
