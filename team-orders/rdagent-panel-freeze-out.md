Do ONE change in this repository and open ONE pull request. Work alone; ask nothing.

Step 0, push probe: `git push --dry-run origin HEAD:refs/heads/cloud/rdagent-panel-freeze-out`. If it is refused, stop and say so.

The request:
refactor(rdagent-panel-freeze-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the

_rdagent_judge.py hands about 195 lines of panel freeze and funding code to _rdagent_freeze.py, behaviour unchanged

proof_note: Move these names unchanged from apps/alpha-cli/src/alpha_cli/_rdagent_judge.py to the new file apps/alpha-cli/src/alpha_cli/_rdagent_freeze.py: _alpaca_viability, FUNDING_EXCLUSIONS, FUNDING_COLUMNS, _panel_funding, _funding_receipt, freeze. This is the block from 'def _alpaca_viability' to the end of 'freeze' (lines 246-441, about 196 lines). The judge ends near 660 lines.

These stay in the judge: sha, canonical, exclusive, outside_git, plain_name, PRICE_COLUMNS, PANEL_COLUMNS, _days, validate_panel, matrix, lineage, screen, spread and all constants. The new module imports PANEL_COLUMNS, _days, canonical, exclusive, sha and validate_panel from alpha_cli._rdagent_judge. The judge must NOT import _rdagent_freeze (one-way). The new module takes identity, universes, configured_crypto_bulk_store and daily_funding_with_sources; remove them from the judge (nothing left uses them). Keep membership, io, json, date and RESERVED_DAY in the judge. The new module also imports io, json, date, Path, Any, polars, membership, RESERVED_DAY and DataError.

Importers:
- rdagent_factor_eval.py: delete the 'freeze as freeze' import from _rdagent_judge; add 'from alpha_cli._rdagent_freeze import freeze'. In the fingerprint sum add Path(__file__).with_name("_rdagent_freeze.py").read_bytes() after the _rdagent_judge.py line.
- pyproject.toml: add "alpha_cli._rdagent_freeze" next to "alpha_cli._rdagent_judge" in the contract 'toolbox, figures, core and store modules import no command file directly'.
Tests (import the new module as freezer):
- test_rdagent_funding_columns.py: judge._panel_funding (75), judge.freeze (247, 252), monkeypatch.setattr(judge, "configured_crypto_bulk_store") (236) go to freezer. The git-show baseline exec stays.
- test_rdagent_gapped_universe.py: patch.object targets at 362 and 561; judge.freeze at 363, 536, 565, 569.
- test_rdagent_identity_breaks.py: lines 72 and 73.
- test_rdagent_factor_eval.py: _freeze helper patch target (581); ev.freeze stays.
- test_rdagent_judge_replay_module.py: take "freeze" out of the test_judge_keeps_shared_names list (line 94).
Docs: workers/rdagent/judge-rules.md (sources list, lines 20 and 81) and workers/rdagent/README.md:99 name _rdagent_freeze.py for freeze and funding.
Proof: these test files plus test_rdagent_factor_spread.py and test_rdagent_factor_clocks.py pass. Run git grep for each moved name at the end; no code hit outside the new module.
Must NOT change: function bodies, error strings, receipt keys, file names written, or any protected test. No entry in .claude/code-size-baseline.json; leave it.
Pure move: no behaviour change, no re-export shim.

Rules:
- Branch `cloud/rdagent-panel-freeze-out` from origin/main. Make the smallest change that does the request. Write or update the tests that prove it, in the same change.
- A file list in the request is a guide from an older process, not a limit. If the outcome needs one more file of the same kind, change it too.
- Never weaken, skip or delete a test to make a check pass. Never edit tests/bias_guards, tests/oracles, tests/holdout, .github/, scripts/gate*.py, uv.lock, CLAUDE.md, AGENTS.md, .claude/ (one exception: you may LOWER or remove entries in .claude/code-size-baseline.json when a file gets smaller; never raise one).
- When the request removes code, the tests that only test that code go with it; tests of code that stays are never touched.
- Demo or made-up data only; no real run numbers, no personal paths or names in any file, commit or pull request text.
- Before you push: `bash scripts/setup.sh` if the environment is not ready, then `uv run python scripts/gate.py check`; for a change under apps/alpha-web/frontend also `npm ci && npm run typecheck && npm test` there (and update browser snapshots only if the request says so). Fix what they show.
- Commit message and pull request title, exactly: refactor(rdagent-panel-freeze-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the
- Open the pull request with the REST API (GraphQL is not available): `gh api repos/Project-alpha-research/Project-ALPHA/pulls -f title=... -f head=cloud/rdagent-panel-freeze-out -f base=main -f body=...`. Body: one section per heading of .github/pull_request_template.md, generic words, last line `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Then wait for the check named `ci-ok` on your head commit (`gh api repos/Project-alpha-research/Project-ALPHA/commits/<sha>/check-runs`, every 2 minutes). If a job fails, read its log (`gh api repos/Project-alpha-research/Project-ALPHA/actions/jobs/<id>/logs`), merge origin/main, repair, push again. At most 3 repairs.
- When `ci-ok` is green: start ONE separate reviewer sub-agent (Agent tool, a fresh context) with exactly this task: "Review the change on this branch against main. Read `git diff origin/main...HEAD`. Change no file. The request was: <the request above>. Answer each with yes or no and one sentence: 1. Does the change do the request, and nothing else? 2. Do the tests really test the change (they would fail without it)? 3. Is any test weakened, skipped or deleted without a reason the request gives? 4. Does it break a rule under 'Never break these' in CLAUDE.md? 5. Does it leave a document or a list saying something false? Last line, exactly one of: VERDICT: APPROVE or VERDICT: CHANGES". If it says CHANGES, fix that and only that, push, wait for green, review once more. Post the reviewer's final answer as ONE pull request comment (`gh api repos/Project-alpha-research/Project-ALPHA/issues/<number>/comments -f body=...`), ending with its VERDICT line. Another process merges an approved green pull request; you do not merge.
- If the request cannot be done, change nothing, open no pull request, and say why.
End with 5 lines: what changed, the pull request number, the check state, the verdict, anything not done.
