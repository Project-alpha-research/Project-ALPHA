Do ONE change in this repository and open ONE pull request. Work alone; ask nothing.

Step 0, push probe: `git push --dry-run origin HEAD:refs/heads/cloud/gateway-chat-backends-out`. If it is refused, stop and say so.

The request:
refactor(gateway-chat-backends-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the

workers/rdagent/model_gateway.py hands about 250 lines of chat backends to workers/rdagent/gateway_chat.py, behaviour unchanged

proof_note: Move these names unchanged from workers/rdagent/model_gateway.py to a new file workers/rdagent/gateway_chat.py: GATEWAY_DISABLED_FEATURES (lines 57-79), ChatResult, ChatBackend, FakeChat, sanitise and CodexChat (lines 319-544). That is about 250 lines.

The new module loads its siblings the same way gateway_embeddings.py and model_gateway.py do:
- Under TYPE_CHECKING, it imports Settings from .model_gateway.
- At runtime, it uses importlib with the __package__ check to import gateway_embeddings.
- At the top, it binds GatewayError = embeddings_impl.GatewayError and digest = embeddings_impl.digest, so the moved bodies stay byte-identical.
- It needs json, os, re, signal, subprocess, tempfile, threading, dataclass, Path and typing (TYPE_CHECKING, Any, Protocol).

In model_gateway.py:
- Add chat_impl with the same importlib pattern.
- Gateway.__init__ uses chat_impl.CodexChat and chat_impl.FakeChat.
- The Gateway annotations use chat_impl.ChatBackend.
- ApiChat (which stays) uses chat_impl.ChatResult in its return annotation and in its two ChatResult(...) calls.
- Remove the imports that are no longer used: subprocess, re and Protocol. tempfile, signal and threading are still used, so keep them.
- Leave no alias of a moved name.

Point every importer at the new module:
- workers/rdagent/gateway_usage.py:10 (TYPE_CHECKING): from .gateway_chat import ChatResult.
- tests/unit/test_rdagent_discussion.py:309-310: gw.ChatBackend and gw.ChatResult become gateway_chat.* (from workers.rdagent import gateway_chat).
- tests/unit/test_rdagent_embedding_cap.py:59, 60, 246, 247, 263, 267, and tests/unit/test_rdagent_gateway_usage.py:110, 112: gw.ChatResult becomes gateway_chat.ChatResult.
- tests/unit/test_rdagent_model_gateway.py:20 (TYPE_CHECKING): import ChatResult from workers.rdagent.gateway_chat. Lines 490, 513 and 653: mod.ChatResult and mod.CodexChat become mod.chat_impl.ChatResult and mod.chat_impl.CodexChat.
- tests/unit/test_rdagent_research_memory.py:304: gateway.FakeChat() becomes gateway.chat_impl.FakeChat().
- Re-run git grep for each moved name across apps, packages, workers, tests and scripts. Fix any other hit.

Tests that prove no change: tests/unit/test_rdagent_model_gateway.py, test_rdagent_discussion.py, test_rdagent_embedding_cap.py, test_rdagent_gateway_usage.py, test_rdagent_research_memory.py and tests/smoke/test_rdagent_model_gateway_smoke.py.

Must NOT change:
- the codex command line, the disabled-feature list, the redaction rules or any string.
- model_gateway.py stays the script entry point, and its docstring stays as the argparse help.

Add one line for gateway_chat.py to docs/reference/invariants/rdagent.md beside the gateway_embeddings.py line (line 61). .claude/code-size-baseline.json has no entry for this file, so it needs no change. After this order, model_gateway.py is about 1077 lines, so it still needs a follow-up order in the chain.

Pure move: no behaviour change, no re-export shim.

Rules:
- Branch `cloud/gateway-chat-backends-out` from origin/main. Make the smallest change that does the request. Write or update the tests that prove it, in the same change.
- A file list in the request is a guide from an older process, not a limit. If the outcome needs one more file of the same kind, change it too.
- Never weaken, skip or delete a test to make a check pass. Never edit tests/bias_guards, tests/oracles, tests/holdout, .github/, scripts/gate*.py, uv.lock, CLAUDE.md, AGENTS.md, .claude/ (one exception: you may LOWER or remove entries in .claude/code-size-baseline.json when a file gets smaller; never raise one).
- When the request removes code, the tests that only test that code go with it; tests of code that stays are never touched.
- Demo or made-up data only; no real run numbers, no personal paths or names in any file, commit or pull request text.
- Before you push: `bash scripts/setup.sh` if the environment is not ready, then `uv run python scripts/gate.py check`; for a change under apps/alpha-web/frontend also `npm ci && npm run typecheck && npm test` there (and update browser snapshots only if the request says so). Fix what they show.
- Commit message and pull request title, exactly: refactor(gateway-chat-backends-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the
- Open the pull request with the REST API (GraphQL is not available): `gh api repos/Project-alpha-research/Project-ALPHA/pulls -f title=... -f head=cloud/gateway-chat-backends-out -f base=main -f body=...`. Body: one section per heading of .github/pull_request_template.md, generic words, last line `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Then wait for the check named `ci-ok` on your head commit (`gh api repos/Project-alpha-research/Project-ALPHA/commits/<sha>/check-runs`, every 2 minutes). If a job fails, read its log (`gh api repos/Project-alpha-research/Project-ALPHA/actions/jobs/<id>/logs`), merge origin/main, repair, push again. At most 3 repairs.
- When `ci-ok` is green: start ONE separate reviewer sub-agent (Agent tool, a fresh context) with exactly this task: "Review the change on this branch against main. Read `git diff origin/main...HEAD`. Change no file. The request was: <the request above>. Answer each with yes or no and one sentence: 1. Does the change do the request, and nothing else? 2. Do the tests really test the change (they would fail without it)? 3. Is any test weakened, skipped or deleted without a reason the request gives? 4. Does it break a rule under 'Never break these' in CLAUDE.md? 5. Does it leave a document or a list saying something false? Last line, exactly one of: VERDICT: APPROVE or VERDICT: CHANGES". If it says CHANGES, fix that and only that, push, wait for green, review once more. Post the reviewer's final answer as ONE pull request comment (`gh api repos/Project-alpha-research/Project-ALPHA/issues/<number>/comments -f body=...`), ending with its VERDICT line. Another process merges an approved green pull request; you do not merge.
- If the request cannot be done, change nothing, open no pull request, and say why.
End with 5 lines: what changed, the pull request number, the check state, the verdict, anything not done.
