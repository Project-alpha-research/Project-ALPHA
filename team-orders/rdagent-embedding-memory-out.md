Do ONE change in this repository and open ONE pull request. Work alone; ask nothing.

Step 0, push probe: `git push --dry-run origin HEAD:refs/heads/cloud/rdagent-embedding-memory-out`. If it is refused, stop and say so.

The request:
refactor(rdagent-embedding-memory-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the

research_memory.py hands about 283 lines of embedding sidecar code to workers/rdagent/embedding_memory.py, behaviour unchanged

proof_note: Goal: move the embedding sidecar code out of workers/rdagent/research_memory.py into a new module workers/rdagent/embedding_memory.py. This is step 1 of a chain. research_memory.py is 1229 lines and ends at about 946 lines. A follow-up order (the memory view, _knowledge_view to main, lines 724-945) must bring it under 800.

Move these, unchanged and in this order (lines 946-1226, before the __main__ block): class MemoryEmbeddingError, def _gateway_embeddings, def gateway_embedding, def gateway_embedding_batch, class EmbeddingMemory (all methods). About 283 lines.

New module header: a one-line docstring, from __future__ import annotations, and the stdlib imports it uses (hashlib, importlib, json, os, sys, tempfile, Callable, Path, Any, TYPE_CHECKING). Copy the TYPE_CHECKING / importlib block (lines 23-31) that research_memory.py uses to load research_memory_store (package mode and script mode). Then bind _lock = store._lock and _json = store._json. Import nothing from research_memory.

Importers to change:
- workers/rdagent/alpha_factor_coder.py lines 46 and 49: from .embedding_memory / from embedding_memory import EmbeddingMemory, gateway_embedding.
- tests/unit/test_rdagent_coder_memory.py: add from workers.rdagent import embedding_memory. Every memory.EmbeddingMemory, memory.MemoryEmbeddingError and memory.gateway_embedding becomes embedding_memory.X. This includes the exec namespace at line 549. The monkeypatch.setattr targets at lines 76, 78, 99, 100, 116 and 117 must patch embedding_memory. The subprocess script at line 301 becomes from embedding_memory import EmbeddingMemory. memory.WORKER stays.
- tests/unit/test_rdagent_provider_embeddings.py lines 175, 222 and 425: from workers.rdagent.embedding_memory import EmbeddingMemory.
- research_memory.py still uses hashlib, tempfile, os, json, Callable, _lock and _json. Expect no unused imports. Remove only what ruff flags. Keep all store aliases.
- workers/rdagent/README.md line 97: add embedding_memory.py to the module list.

Tests that prove no change: tests/unit/test_rdagent_coder_memory.py, test_rdagent_provider_embeddings.py, test_rdagent_research_memory.py, test_rdagent_research_memory_store.py, test_web_rdagent.py.

Must NOT change: any string, error code, schema name (AlphaEmbeddingMemoryV1), file name (knowledge-vectors.json), comment or docstring; the gateway request; the batch logic; the `embed is gateway_embedding` identity check. .claude/code-size-baseline.json has no research_memory entry at origin/main. If one exists when you build, lower it.

Pure move: no behaviour change, no re-export shim.

Rules:
- Branch `cloud/rdagent-embedding-memory-out` from origin/main. Make the smallest change that does the request. Write or update the tests that prove it, in the same change.
- A file list in the request is a guide from an older process, not a limit. If the outcome needs one more file of the same kind, change it too.
- Never weaken, skip or delete a test to make a check pass. Never edit tests/bias_guards, tests/oracles, tests/holdout, .github/, scripts/gate*.py, uv.lock, CLAUDE.md, AGENTS.md, .claude/ (one exception: you may LOWER or remove entries in .claude/code-size-baseline.json when a file gets smaller; never raise one).
- When the request removes code, the tests that only test that code go with it; tests of code that stays are never touched.
- Demo or made-up data only; no real run numbers, no personal paths or names in any file, commit or pull request text.
- Before you push: `bash scripts/setup.sh` if the environment is not ready, then `uv run python scripts/gate.py check`; for a change under apps/alpha-web/frontend also `npm ci && npm run typecheck && npm test` there (and update browser snapshots only if the request says so). Fix what they show.
- Commit message and pull request title, exactly: refactor(rdagent-embedding-memory-out): index.css hands its tail block, about 130 lines from the 'Workstation v4 — the figure report' section on, to src/figureReport.css, with the cascade order and the
- Open the pull request with the REST API (GraphQL is not available): `gh api repos/Project-alpha-research/Project-ALPHA/pulls -f title=... -f head=cloud/rdagent-embedding-memory-out -f base=main -f body=...`. Body: one section per heading of .github/pull_request_template.md, generic words, last line `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- Then wait for the check named `ci-ok` on your head commit (`gh api repos/Project-alpha-research/Project-ALPHA/commits/<sha>/check-runs`, every 2 minutes). If a job fails, read its log (`gh api repos/Project-alpha-research/Project-ALPHA/actions/jobs/<id>/logs`), merge origin/main, repair, push again. At most 3 repairs.
- When `ci-ok` is green: start ONE separate reviewer sub-agent (Agent tool, a fresh context) with exactly this task: "Review the change on this branch against main. Read `git diff origin/main...HEAD`. Change no file. The request was: <the request above>. Answer each with yes or no and one sentence: 1. Does the change do the request, and nothing else? 2. Do the tests really test the change (they would fail without it)? 3. Is any test weakened, skipped or deleted without a reason the request gives? 4. Does it break a rule under 'Never break these' in CLAUDE.md? 5. Does it leave a document or a list saying something false? Last line, exactly one of: VERDICT: APPROVE or VERDICT: CHANGES". If it says CHANGES, fix that and only that, push, wait for green, review once more. Post the reviewer's final answer as ONE pull request comment (`gh api repos/Project-alpha-research/Project-ALPHA/issues/<number>/comments -f body=...`), ending with its VERDICT line. Another process merges an approved green pull request; you do not merge.
- If the request cannot be done, change nothing, open no pull request, and say why.
End with 5 lines: what changed, the pull request number, the check state, the verdict, anything not done.
