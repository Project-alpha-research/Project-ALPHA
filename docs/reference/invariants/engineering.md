---
owner: engineering standards
sources:
  - pyproject.toml
  - .semgrep/alpha.yml
  - scripts/gate.py
  - scripts/gate_components.py
  - apps/alpha-cli/src/alpha_cli/research_cmds.py
  - apps/alpha-cli/src/alpha_cli/_structural_digest.py
---

# Engineering rules

Project-wide coding rules. Area files add their own detail and link here. The research rules
(point-in-time, fills, immutability, owner authority) are in
[research integrity](research-integrity.md).

## Project scope

- ALPHA is private, single-owner research software: Python 3.12, managed with uv (`uv sync --locked`). It is
  never hosted or distributed; the web app binds loopback only. Running it: [README](../../../README.md).

## Import layers

- The packages form a layered import graph (a DAG): a package may import only the layers below it.
  The picture and the rule are in [ARCHITECTURE § 2](../../ARCHITECTURE.md#2-the-layered-dag).
  [ADR-0001](../../adr/0001-strict-layered-dag.md)
- `alpha_core` imports nothing internal. `alpha_data` and `alpha_patterns` import only core.
  `alpha_strategies` imports core and patterns. `alpha_validation`, `alpha_research` and
  `alpha_forecast` import only core. `alpha_backtest` imports core and data. `alpha_study` imports
  core, data, patterns and research. `alpha_cli` may import all of them.
- `alpha_web` and `alpha_mcp` sit on top; nothing imports them, and they import only `alpha_core`
  and public `alpha_cli` seams. Only `alpha_cli` may import `alpha_forecast`.
- The contracts are the `[tool.importlinter]` section of `pyproject.toml`; check with
  `uv run lint-imports`. Never add an `ignore_imports` exception without an ADR (the one existing
  exception, the owner-auth seam, is ADR-0030).
  A "forbidden" contract keeps the kept features (final check, `alpha test`, `alpha setup`, the ledger, jobs) off the old
  research-case modules, so those can be deleted without touching them.
- Workers (`workers/*`) are separate uv projects; no root package imports them.

## Subprocess boundary

- `alpha_cli` is the only place that composes the engine, the validation gauntlet, Nautilus, Qlib
  and Kronos. The web app and MCP server run the `alpha` command as a subprocess for actions and
  engine-backed projections; they never run that machinery in-process.
  [ADR-0002](../../adr/0002-cli-sole-composer-subprocess-surfaces.md)
- Reads and the job-lease reservation run in-process. For them, the web app and MCP server import
  named light `alpha_cli` modules: for example `run_store`, `run_projection`,
  `artifact_contract`, `catalog`, `durable_lease` and `job_capacity`. These imports never run an
  action and never load the engine.
- Engine imports inside `alpha_cli` are lazy, so light commands stay light.

## Strict typing

- `mypy --strict` covers `packages`, `apps`, `tests` and the harness scripts. Only the overrides in
  `pyproject.toml` (Nautilus, scipy, quantstats, STUMPY, statsmodels, ruptures, vendored Kronos) are exempt.
- statsmodels and ruptures ship no stubs; the owner decided on 2026-11-17 to use them as untyped
  libraries through the same `ignore_missing_imports` override as scipy, not with inline ignores.
- A `type: ignore` must name its error code (semgrep rule `alpha-type-ignore-without-code`).

## Polars by default

- Polars is the dataframe library. pandas is allowed only at three edges: the yfinance adapter,
  the tear-sheet renderer and the Kronos facade (semgrep rule
  `alpha-pandas-outside-sanctioned-edges`).
- numpy and scipy are sanctioned in the validation and research numeric code; deterministic
  Matplotlib rendering is sanctioned in `alpha_research`.

## Errors

- No bare `except`, no `except: pass`, no swallowed errors (semgrep rule `alpha-except-pass`).
  Raise or propagate typed `AlphaError` subclasses with context.
- A test that cannot run is reported `UNVERIFIED:` with the reason; failing output is quoted
  exactly, never paraphrased into a pass.
- Retry only inside a budget that already exists, then fail loud. Example: control-store WAL negotiation
  retries `SQLITE_BUSY` only within the connection's `busy_timeout` (`control_store.py::_enable_wal`).
  Never add a retry loop that hides a failure or extends a budget.

## Lint rules

- A handler names the error it expects (ruff `BLE001`). A blind `except Exception` needs a
  `# noqa: BLE001` with a reason. The recorded list (noqa comments and `per-file-ignores`) may only shrink.

## Hash-bound source bytes

- Every file in `packages/alpha-research/src`, four CLI modules (`research_intake.py`,
  `research_runtime.py`, `research_crypto_data.py`, `research_crypto_runtime.py`) and the root
  `uv.lock` feed the research implementation hash, computed by
  `apps/alpha-cli/src/alpha_cli/research_cmds.py::_implementation_hashes` and checked against
  owner-approved research contracts. The fixed and daily rule lanes bind the rdagent worker files
  and `DAILY_GUARD_FILES` the same way (`_native_rule_environment.py::rule_implementation_fingerprints`);
  which files the daily lane must bind is tested ([ADR-0048](../../adr/0048-daily-rule-lane-binding-and-named-months.md)).
- Approvals bind code structure ([ADR-0045](../../adr/0045-approvals-bind-code-structure.md),
  `apps/alpha-cli/src/alpha_cli/_structural_digest.py`): an approval made since ADR-0045 (scheme 2)
  survives comments, blank lines, formatting and unread docstrings, and is invalidated by any change
  to what the code does. Lock files and non-Python files stay bound by bytes, as does a Python file
  that reads source, line numbers or frames.
- An approval made before ADR-0045 (scheme 1) stays bound to exact bytes until the owner re-approves.
  So while such an approval may be live, make no cosmetic edits in those files; change them only when
  the behaviour must change, and say in the pull request that approvals will need renewing. Never
  edit `_structural_digest.py` casually: any edit to it invalidates every scheme-2 approval, so a
  change it only in a pull request that the owner has approved.
- Run identity also fingerprints source bytes (`apps/alpha-cli/src/alpha_cli/_identity.py`), so
  edits to engine, strategy and CLI code change run ids. Details: `cli-runs.md` and `cli-native.md`
  in this folder.

## Quant tier

- `packages/alpha-validation/src` and `packages/alpha-research/src` are the quant tier, plus any
  `packages/*/src` file whose name matches a statistic (`dsr`, `pbo`, `bootstrap`, `cpcv`, ...;
  `scripts/gate.py::matches_quant`).
- A pull request that changes a quant source module makes CI also run the slow oracles. The
  mutation gate runs in the weekly sweep and in the local `backend` run, not on a pull request
  (owner decision, 2026-11-22): each module needs a kill-rate of at least 0.90, or its recorded
  floor in `.claude/mutation-baseline.json`.
- Growth of `# noqa` or `type: ignore` in quant modules is blocked by `gate.py lint-harness`
  against `.claude/harness-baseline.json`.
- Float-literal equality is banned in quant code (semgrep rule `alpha-float-literal-equality`).
- The `quant-verifier` and `reviewer` agents report on the pull request and are advisory.

## Reproducible code

- No wall-clock reads in `packages/` (semgrep rule `alpha-wall-clock-in-packages`); network
  adapters stamp fetch receipts by design. Timestamps belong to the CLI and control plane.
- No unseeded random number generators (`alpha-unseeded-rng`) and no negative `shift` in packages
  (`alpha-negative-shift`, it reads the future).
- Semgrep runs fail-closed at a pinned version: `uv run python scripts/gate.py semgrep`.

## One home per helper

- A shared helper has one module. Canonical JSON (sorted keys, compact separators) lives in
  `packages/alpha-core/src/alpha_core/fingerprint.py`. A new copy in `packages`, `apps` or
  `scripts` fails semgrep rule `alpha-one-home-canonical-json`.
- Hashing a whole file lives in the same module (`sha256_file`, 1 MiB chunks). A new whole-file
  read, `hashlib.file_digest` or chunk loop in `packages`, `apps` or `scripts` fails semgrep rule
  `alpha-one-home-file-hash`. Hashing bytes already in memory is not a copy.
- The files that held a copy when a rule was added are recorded lines in `.semgrep/alpha.yml`,
  between the rule's `one-home exclusions` markers. The list may only shrink.
- To remove a copy, delete the copy and its exclusion line in one pull request. A listed file that
  holds no copy fails. Enforced by `tests/unit/test_semgrep_one_home.py`.

## Code size

- No product source file (`packages`, `apps`, `workers`, `tools`, `scripts`; tests are not
  measured) over 1,500 lines, and no function over 150 lines (`def` line to last line), so an
  agent can hold any file or function in its head.
- The files and functions over a cap on 2026-11-14 are the entries in `.claude/code-size-baseline.json`.
  Each entry caps its code at its size on that date. Each entry is a ceiling: code may shrink below it
  with no edit. A sweep change lowers or removes entries later (owner decision, 2026-11-22). Code that
  grows past its entry fails. An entry added or raised since `origin/main` fails; split the
  code instead. Same-name definitions
  (a property setter) are measured separately as `name#2`. Enforced by `tests/unit/test_code_size.py`.

## Working style

- Think before coding: state assumptions, surface trade-offs and competing readings, push back when a
  simpler way exists, and stop to ask when unclear.
- Simplicity first: the minimum code that solves the problem; no unrequested features, configurability,
  single-use abstractions or handling for impossible cases.
- Surgical changes: touch only what the task needs; match the existing style; do not reformat or "improve"
  nearby code. Remove only the orphans your change created; mention other dead code, do not delete it.
- Goal-driven: define how success is checked (usually a failing test first), then make it pass. For
  multi-step work state a short plan with a check per step.
- One agent mutates the working tree per slice; others read or review.
- Evidence before claims: say a check passes only after running it on this tree and reading its result;
  an agent's report of success is checked against the diff before it is repeated.
- How a change is built and landed: [the build team](../project/components/delivery-and-agent-tooling.md).

## Checks and commits

- Loop: edit, then `uv run python scripts/gate.py check` (ruff, import contracts, mypy,
  the tests mapped from changed files, then context coupling), then commit, push, open a draft pull request.
- CI on the pull request is the merge gate. The full suite runs in the merge queue and nightly,
  not again on a push to main. The orchestrating session merges on green
  (merge commits only; owner's delegation, 2026-11-14). A commit needs only a
  `type(scope): summary` message. Model review is advisory.
  [ADR-0039](../../adr/0039-ci-is-the-merge-gate.md)
- One CI job locally: `uv run python scripts/gate.py component NAME` (`backend` is the whole
  backend; CI runs it as `backend-static`, `backend-tests --shard I/6` and `backend-quant`;
  also `frontend`, `frontend-full`, `literature`, `qlib`, `afml`). Every check: [checks](../checks.md).
- Step by step, with focused checks and owned test processes: [development loop](../../operations/development-loop.md).
- CI passing changes no application authority: owner actions, approvals and promotion are unchanged by it.
- A check result holds only for the exact tree and environment it ran on, with its command, exit and scope.
  A linked test, a result from another tree or one reported by someone else is not a pass here.
- Retire local code that duplicates an upstream capability only after a recorded value-level comparison,
  dependency review, and a tested migration and backout; until then keep the old route.
