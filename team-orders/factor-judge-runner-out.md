Do ONE change in this repository and open ONE pull request. Work alone; ask nothing.

Step 0, push probe: `git push --dry-run origin HEAD:refs/heads/cloud/factor-judge-runner-out`. If it is refused, stop and say so.

The request:
refactor(factor-judge-runner-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the

alpha_factor_judge.py hands about 290 lines to alpha_factor_runner.py (AlphaFactorRunner and its code and verdict records), behaviour unchanged

proof_note: Order 1 of a chain. Move from workers/rdagent/alpha_factor_judge.py to the new file workers/rdagent/alpha_factor_runner.py, unchanged and in the same order: LEGACY_KEYS and VIEWER_KEYS with their comment lines, record_coder_verdicts, _record_coder_verdicts, record_code, and class AlphaFactorRunner. Only the runner uses these names. That is about 295 lines. The judge then has about 990 lines. A later order in this chain must bring it under 800.

The new module imports hashlib, json, os, re, subprocess, sys, Path, Any, pandas as pd, Developer, FactorEmptyError, demote_in_file (alpha_factor_coder), check_prefix_invariance (alpha_factor_data) and family_definitions (alpha_factor_judge). family_definitions stays in the judge. The judge must not import the runner, so no cycle forms. Remove from the judge only the imports it no longer uses: Developer, demote_in_file and check_prefix_invariance. Keep the others. The judge still uses hashlib, subprocess, re, sys, pd, FactorEmptyError and current_universe.

Point every user at the new module:
- workers/rdagent/factor_loop_launch.py: QLIB_FACTOR_RUNNER becomes "alpha_factor_runner.AlphaFactorRunner".
- tests/unit/test_rdagent_factor_launch.py line 108: assert the new string.
- tests/unit/test_rdagent_provider_failures.py line 754: from alpha_factor_runner import AlphaFactorRunner.
- tests/unit/test_rdagent_factor_judge.py: in the subprocess script of test_upstream_imports_and_feedback_authority, take AlphaFactorRunner from alpha_factor_runner. judge_parts must parse alpha_factor_judge.py and then alpha_factor_runner.py, and pick nodes from both. Keep its selection rule as it is.
- tests/unit/_rdagent_support.py judge_namespace: exec the nodes of alpha_factor_judge.py and then the nodes of alpha_factor_runner.py into the same namespace.
- tests/unit/test_web_rdagent.py line 344: parse alpha_factor_runner.py to find AlphaFactorRunner.
- workers/rdagent/research_memory.py judge_sha256: add "alpha_factor_runner.py" to names, so the judge hash still covers the moved code.
- Docs: name the new file in workers/rdagent/README.md (line 96), in docs/reference/invariants/rdagent.md (lines 78 and 167) and in the sources list of workers/rdagent/judge-rules.md.

Tests that prove no change: tests/unit/test_rdagent_factor_judge.py, test_rdagent_discussion.py, test_rdagent_provider_failures.py, test_web_rdagent.py, test_rdagent_factor_launch.py, test_rdagent_families.py, test_rdagent_research_memory.py and test_rdagent_identity_breaks.py.

Do not change the strings, statuses, failure reasons, record schemas or file names that the runner writes. .claude/code-size-baseline.json has no entry for this file, so leave it as it is. Do not edit workers/rdagent/CLAUDE.md.

Pure move: no behaviour change, no re-export shim.

Rules:
- Branch `cloud/factor-judge-runner-out` from origin/main. Make the smallest change that does the request. Write or update the tests that prove it, in the same change.
- A file list in the request is a guide from an older process, not a limit. If the outcome needs one more file of the same kind, change it too.
- Never weaken, skip or delete a test to make a check pass. Never edit tests/bias_guards, tests/oracles, tests/holdout, .github/, scripts/gate*.py, uv.lock, CLAUDE.md, AGENTS.md, .claude/ (one exception: you may LOWER or remove entries in .claude/code-size-baseline.json when a file gets smaller; never raise one).
- When the request removes code, the tests that only test that code go with it; tests of code that stays are never touched.
- Demo or made-up data only; no real run numbers, no personal paths or names in any file, commit or pull request text.
- Before you push: `bash scripts/setup.sh` if the environment is not ready, then `uv run python scripts/gate.py check`; for a change under apps/alpha-web/frontend also `npm ci && npm run typecheck && npm test` there (and update browser snapshots only if the request says so). Fix what they show.
- Commit message and pull request title, exactly: refactor(factor-judge-runner-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the
- Open the pull request with the REST API (GraphQL is not available): `gh api repos/Project-alpha-research/Project-ALPHA/pulls -f title=... -f head=cloud/factor-judge-runner-out -f base=main -f body=...`. Body: one section per heading of .github/pull_request_template.md, generic words, last line `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Then wait for the check named `ci-ok` on your head commit (`gh api repos/Project-alpha-research/Project-ALPHA/commits/<sha>/check-runs`, every 2 minutes). If a job fails, read its log (`gh api repos/Project-alpha-research/Project-ALPHA/actions/jobs/<id>/logs`), merge origin/main, repair, push again. At most 3 repairs.
- When `ci-ok` is green: start ONE separate reviewer sub-agent (Agent tool, a fresh context) with exactly this task: "Review the change on this branch against main. Read `git diff origin/main...HEAD`. Change no file. The request was: <the request above>. Answer each with yes or no and one sentence: 1. Does the change do the request, and nothing else? 2. Do the tests really test the change (they would fail without it)? 3. Is any test weakened, skipped or deleted without a reason the request gives? 4. Does it break a rule under 'Never break these' in CLAUDE.md? 5. Does it leave a document or a list saying something false? Last line, exactly one of: VERDICT: APPROVE or VERDICT: CHANGES". If it says CHANGES, fix that and only that, push, wait for green, review once more. Post the reviewer's final answer as ONE pull request comment (`gh api repos/Project-alpha-research/Project-ALPHA/issues/<number>/comments -f body=...`), ending with its VERDICT line. Another process merges an approved green pull request; you do not merge.
- If the request cannot be done, change nothing, open no pull request, and say why.
End with 5 lines: what changed, the pull request number, the check state, the verdict, anything not done.
