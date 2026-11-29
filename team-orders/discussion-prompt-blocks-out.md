Do ONE change in this repository and open ONE pull request. Work alone; ask nothing.

Step 0, push probe: `git push --dry-run origin HEAD:refs/heads/cloud/discussion-prompt-blocks-out`. If it is refused, stop and say so.

The request:
refactor(discussion-prompt-blocks-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the

workers/rdagent/discussion.py hands about 168 lines of prompt text blocks to workers/rdagent/discussion_prompts.py, behaviour unchanged

proof_note: Goal: make workers/rdagent/discussion.py (909 lines) smaller. Move the prompt text blocks to a new module, workers/rdagent/discussion_prompts.py.

Move these unchanged, in their current order (lines 33 to 198 at origin/main, 166 lines): USER_DATA, FAMILY_WORDS, UNKNOWN_TYPE, NAMED_TYPE, family_words, CAUTION, DISCUSSION_INSTRUCTION, choices_block, decision_paths, run_choices, FEEDBACK_INSTRUCTION, feedback_block, note_block. The new module needs only json, re, pathlib.Path and typing.Any.

Keep in discussion.py: summary_fields, USER_TEXT_LIMIT, validate_reply, revision_statements, validate_decision (test_validators_are_the_same_code compares them by AST with apps/alpha-cli/src/alpha_cli/rdagent_discussion.py), and all other code.

discussion.py still uses note_block (revision_data), CAUTION (discuss) and decision_paths (prior_drops). Near the top of discussion.py, add: _prompts = importlib.import_module(f"{__package__}.discussion_prompts" if __package__ else "discussion_prompts"). Use _prompts.X at those call sites. The worker runs both as a package and as top-level files.

Point every user at the new module:
- alpha_factor_judge.py: run_choices (line 909), feedback_block (947) and family_words (1092-1096, 1128) are reached through FamilyGuard.discussion_tools(). Next to it, add a static method discussion_prompts() that uses the same package pattern. Use it at these call sites. Other discussion_tools() uses stay.
- research_memory.py lines 213-216: load discussion_prompts instead of discussion for run_choices. Add "discussion_prompts.py" to the names in judge_sha256. The hash changes once; this is expected.
- tests/unit/test_rdagent_discussion.py: discussion.run_choices, choices_block, USER_DATA, DISCUSSION_INSTRUCTION and FEEDBACK_INSTRUCTION become discussion_prompts.X (from workers.rdagent import discussion_prompts).
- tests/unit/test_rdagent_discussion_commands.py: discussion.CAUTION, family_words, NAMED_TYPE and UNKNOWN_TYPE become discussion_prompts.X. rdagent_discussion.FAMILY_WORDS is CLI code and stays.
- workers/rdagent/README.md "Where things live": name discussion_prompts.py.
- workers/rdagent/propose-and-discuss.md front matter 'sources:': add workers/rdagent/discussion_prompts.py.
At the start, run git grep for each moved name to confirm there is no other user.

Tests that prove no change: test_rdagent_discussion.py, test_rdagent_discussion_commands.py, test_rdagent_support_imports.py, test_rdagent_research_memory*.py, test_rdagent_restore_and_history.py.

Do NOT change: any prompt, instruction or string text; the 4000-character limits; the order of blocks in prompts; FAMILY_WORDS content. Never reduce or reword RD-Agent prompts, reflections, feedback, memory or context. .claude/code-size-baseline.json has no entry for this file; change nothing there.

Pure move: no behaviour change, no re-export shim.

Rules:
- Branch `cloud/discussion-prompt-blocks-out` from origin/main. Make the smallest change that does the request. Write or update the tests that prove it, in the same change.
- A file list in the request is a guide from an older process, not a limit. If the outcome needs one more file of the same kind, change it too.
- Never weaken, skip or delete a test to make a check pass. Never edit tests/bias_guards, tests/oracles, tests/holdout, .github/, scripts/gate*.py, uv.lock, CLAUDE.md, AGENTS.md, .claude/ (one exception: you may LOWER or remove entries in .claude/code-size-baseline.json when a file gets smaller; never raise one).
- When the request removes code, the tests that only test that code go with it; tests of code that stays are never touched.
- Demo or made-up data only; no real run numbers, no personal paths or names in any file, commit or pull request text.
- Before you push: `bash scripts/setup.sh` if the environment is not ready, then `uv run python scripts/gate.py check`; for a change under apps/alpha-web/frontend also `npm ci && npm run typecheck && npm test` there (and update browser snapshots only if the request says so). Fix what they show.
- Commit message and pull request title, exactly: refactor(discussion-prompt-blocks-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the
- Open the pull request with the REST API (GraphQL is not available): `gh api repos/Project-alpha-research/Project-ALPHA/pulls -f title=... -f head=cloud/discussion-prompt-blocks-out -f base=main -f body=...`. Body: one section per heading of .github/pull_request_template.md, generic words, last line `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Then wait for the check named `ci-ok` on your head commit (`gh api repos/Project-alpha-research/Project-ALPHA/commits/<sha>/check-runs`, every 2 minutes). If a job fails, read its log (`gh api repos/Project-alpha-research/Project-ALPHA/actions/jobs/<id>/logs`), merge origin/main, repair, push again. At most 3 repairs.
- When `ci-ok` is green: start ONE separate reviewer sub-agent (Agent tool, a fresh context) with exactly this task: "Review the change on this branch against main. Read `git diff origin/main...HEAD`. Change no file. The request was: <the request above>. Answer each with yes or no and one sentence: 1. Does the change do the request, and nothing else? 2. Do the tests really test the change (they would fail without it)? 3. Is any test weakened, skipped or deleted without a reason the request gives? 4. Does it break a rule under 'Never break these' in CLAUDE.md? 5. Does it leave a document or a list saying something false? Last line, exactly one of: VERDICT: APPROVE or VERDICT: CHANGES". If it says CHANGES, fix that and only that, push, wait for green, review once more. Post the reviewer's final answer as ONE pull request comment (`gh api repos/Project-alpha-research/Project-ALPHA/issues/<number>/comments -f body=...`), ending with its VERDICT line. Another process merges an approved green pull request; you do not merge.
- If the request cannot be done, change nothing, open no pull request, and say why.
End with 5 lines: what changed, the pull request number, the check state, the verdict, anything not done.
