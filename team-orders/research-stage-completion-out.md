Do ONE change in this repository and open ONE pull request. Work alone; ask nothing.

Step 0, push probe: `git push --dry-run origin HEAD:refs/heads/cloud/research-stage-completion-out`. If it is refused, stop and say so.

The request:
refactor(research-stage-completion-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the

_research_cmd_parts.py hands about 405 lines of D0/D1/D2 completion bookkeeping to research_stage_completion.py, behaviour unchanged

proof_note: Goal: move the stage-completion bookkeeping out of apps/alpha-cli/src/alpha_cli/_research_cmd_parts.py into a new module, apps/alpha-cli/src/alpha_cli/research_stage_completion.py.

Move these names unchanged, in their current order:
- constant _D1_NEXT_ACTION_AFTER (lines 110-113)
- constant _D2_NEXT_ACTION_AFTER (line 201)
- _recover_completed_d1, _recover_completed_d2, _recover_completed_d0 (lines 569-762)
- _record_completed_d1, _record_completed_d2, _record_completed_d0 (lines 765-967)
Expected move: about 405 lines. The old file ends near 700 lines.

Shared helpers stay in _research_cmd_parts.py: _post_d0_route and _manifest_artifact_sha256. The new module imports them from alpha_cli._research_cmd_parts. _research_cmd_parts.py must NOT import the new module, so there is no import cycle. _D2_NEXT_ACTION_DURING stays, because _start_research_stage_job uses it.

The new module needs these imports: json, Mapping, Path, Any, cast, emit as _emit from alpha_cli._cli_json, ControlStore from alpha_cli.control_store, D1_ANALYSES_ARTIFACT and D1_EVIDENCE_ARTIFACT from alpha_cli.research_d1, D2_EVIDENCE_ARTIFACT from alpha_cli.research_d2, DataError from alpha_core. Give it a one-line module docstring. In the old file, remove the imports that are no longer used (D1_ANALYSES_ARTIFACT, D1_EVIDENCE_ARTIFACT, D2_EVIDENCE_ARTIFACT, Path). Ruff must be clean.

Importers (git grep at origin/main): only apps/alpha-cli/src/alpha_cli/research_cmds.py, lines 23-95. Change its import blocks for _D1_NEXT_ACTION_AFTER, _D2_NEXT_ACTION_AFTER, _record_completed_d0/d1/d2 and _recover_completed_d0/d1/d2 to import from alpha_cli.research_stage_completion. Keep the existing import style. No test imports or patches these names. tests/unit/test_research_control_store.py has its own local helper called _record_completed_d0. It is not related, so do not touch it.

Other updates in the same PR:
- pyproject.toml, import-linter contract "kept features stand off the old research-case machinery": add "alpha_cli.research_stage_completion" to forbidden_modules, next to alpha_cli._research_cmd_parts.
- .claude/code-size-baseline.json has no entry for this file and needs no change. Do not add an entry for the new module.
- docs/reference/invariants/cli-research.md already covers research_*.py by its glob. Line 18 says shared helpers are in _research_cmd_parts.py. Add that completion bookkeeping is in research_stage_completion.py.

Tests that prove behaviour is unchanged: tests/integration/test_research_cli.py, tests/integration/test_research_cmds_golden.py, tests/integration/test_research_crypto_runtime.py, tests/unit/test_research_control_store.py, tests/unit/test_native_rule_portable_admission.py, tests/unit/test_daily_native_cli.py. Also run lint-imports and semgrep. No new canonical-json call moves, so .semgrep/alpha.yml needs no change.

Do NOT change: any function body, signature, string, next-action text, error message, or the order of store calls. Do not change other functions in _research_cmd_parts.py.

Pure move: no behaviour change, no re-export shim.

Rules:
- Branch `cloud/research-stage-completion-out` from origin/main. Make the smallest change that does the request. Write or update the tests that prove it, in the same change.
- A file list in the request is a guide from an older process, not a limit. If the outcome needs one more file of the same kind, change it too.
- Never weaken, skip or delete a test to make a check pass. Never edit tests/bias_guards, tests/oracles, tests/holdout, .github/, scripts/gate*.py, uv.lock, CLAUDE.md, AGENTS.md, .claude/ (one exception: you may LOWER or remove entries in .claude/code-size-baseline.json when a file gets smaller; never raise one).
- When the request removes code, the tests that only test that code go with it; tests of code that stays are never touched.
- Demo or made-up data only; no real run numbers, no personal paths or names in any file, commit or pull request text.
- Before you push: `bash scripts/setup.sh` if the environment is not ready, then `uv run python scripts/gate.py check`; for a change under apps/alpha-web/frontend also `npm ci && npm run typecheck && npm test` there (and update browser snapshots only if the request says so). Fix what they show.
- Commit message and pull request title, exactly: refactor(research-stage-completion-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the
- Open the pull request with the REST API (GraphQL is not available): `gh api repos/Project-alpha-research/Project-ALPHA/pulls -f title=... -f head=cloud/research-stage-completion-out -f base=main -f body=...`. Body: one section per heading of .github/pull_request_template.md, generic words, last line `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Then wait for the check named `ci-ok` on your head commit (`gh api repos/Project-alpha-research/Project-ALPHA/commits/<sha>/check-runs`, every 2 minutes). If a job fails, read its log (`gh api repos/Project-alpha-research/Project-ALPHA/actions/jobs/<id>/logs`), merge origin/main, repair, push again. At most 3 repairs.
- When `ci-ok` is green: start ONE separate reviewer sub-agent (Agent tool, a fresh context) with exactly this task: "Review the change on this branch against main. Read `git diff origin/main...HEAD`. Change no file. The request was: <the request above>. Answer each with yes or no and one sentence: 1. Does the change do the request, and nothing else? 2. Do the tests really test the change (they would fail without it)? 3. Is any test weakened, skipped or deleted without a reason the request gives? 4. Does it break a rule under 'Never break these' in CLAUDE.md? 5. Does it leave a document or a list saying something false? Last line, exactly one of: VERDICT: APPROVE or VERDICT: CHANGES". If it says CHANGES, fix that and only that, push, wait for green, review once more. Post the reviewer's final answer as ONE pull request comment (`gh api repos/Project-alpha-research/Project-ALPHA/issues/<number>/comments -f body=...`), ending with its VERDICT line. Another process merges an approved green pull request; you do not merge.
- If the request cannot be done, change nothing, open no pull request, and say why.
End with 5 lines: what changed, the pull request number, the check state, the verdict, anything not done.
