---
owner: command line native upstream loops
sources:
  - apps/alpha-cli/src/alpha_cli/_native_*.py
  - apps/alpha-cli/src/alpha_cli/rdagent_cmds.py
  - apps/alpha-cli/src/alpha_cli/rdagent_run_*.py
  - tests/unit/test_rdagent_run_command.py
  - tests/unit/test_native_*.py
  - tests/unit/test_daily_rule_*.py
---

# Command line native invariants

What must not break when changing the native upstream lanes: the synthetic native fixture supervisor, the pinned
RD-Agent loop child (`workers/rdagent`), synthetic and costed rule studies, the registered daily rule route, the stock
RDLoop diagnostics and the synthetic Qlib-to-Nautilus pipeline. Every rule here is taken from the code, and the
project-wide rule is [research integrity § Models and isolated workers](research-integrity.md#models-and-isolated-workers).

## Starting a factor loop

- `alpha rdagent run` only builds the argument list `factor_loop_launch.py` already accepts and starts that launcher as a
  child. It sets no prompt, memory, threshold, cap or rule, and no retry. Each launcher option has one config key of
  the same name; a key left out puts nothing on the line, so the launcher's default applies.
  `tests/unit/test_rdagent_run_command.py` checks every launcher option has a key, rebuilds the owner's launch element
  by element, and parses the list with the launcher's own parser.
- Every path key has a default (`rdagent_defaults.py`); `alpha rdagent init` writes them to `<data folder>/rdagent.toml` and a run
  reads that file when it exists, else uses the defaults. A missing path gives one sentence naming the setting and the fix.
- The dry run prints a limit only when the config passes it on; otherwise it says the launcher or gateway sets it.
- The config holds only the key file's path. The path goes to the child in an environment variable, never in the command
  text; the command never reads, prints or stores the file. `alpha rdagent status` only reads the run folder.

## Model replay bench

- `alpha rdagent bench plan|run|report` (`rdagent_bench_*.py`) replays stored prompts on candidate models. It takes no ledger or
  memory path and writes only to its own store, which must be under the data home and outside git. It is a measurement,
  not a research trial.
- `plan` refuses over 60 calls or 10 USD per run, or 50 USD per month, and writes nothing. `run` keeps stored outputs, so it resumes.
  Month spend is one ledger, `<data_dir>/rdagent-bench/spend.jsonl`, whatever the store. Before each call, the spend so far plus
  that call's estimate must stay within both caps, so a model that writes more than the recorded counts stops the run. A call
  without token counts is charged its estimate. A gateway address must be `http` on `127.0.0.1`, `localhost` or `::1`.
  Tests use the fake client (`--fixture`); no test calls a model. Real calls go through one local gateway per model,
  each with its own token in `ALPHA_BENCH_TOKEN_<MODEL>`.
- A gateway may retry a failed provider request without showing it. The bench counts each call as `--gateway-retries` + 1 attempts, in cost and in calls.
- A store keeps one run budget, whatever a rerun selects, and one run at a time may use it (a lock); a second is refused.
- `report` shows readings, never a winner. A missing cost, latency or provider is shown with its reason. The family check runs
  the worker's `idea_families.py` in a child process. The prefix check is named as not run.
- Recording prompts (`log_content`) and stage labels live in the worker's gateway and launcher, not here.

## Synthetic only

- Engineering approval of a synthetic rule never establishes market evidence (`_native_rule_protocol.py`). Real
  discovery through this lane is blocked before any data is read.
- `ml_native_plan.py` and `ml_refit.py` produce inert diagnostics or metadata with no
  admission, registration or fit authority.

## Daily rule contracts

- The daily rule lane is retired. `alpha research run pilot` refuses a daily contract before any effect
  (`research_cmds.py::_validate_registered_d0_contract`).
- Daily rule contracts require exactly five variant exposures (three D0, two execution), five loop steps, and zero model
  calls, tokens and tool calls (`_native_daily_rule_protocol.validate_daily_contract`).

## Approval fingerprints

- No rule approval binds an `alpha_cli` file. The daily approval binding (`DAILY_GUARD_FILES`,
  `rule_implementation_fingerprints`) is gone; the ADRs that made it are history
  ([ADR-0045](../../adr/0045-approvals-bind-code-structure.md),
  [ADR-0048](../../adr/0048-daily-rule-lane-binding-and-named-months.md)).
- `measure_rule_environment` (`_native_rule_environment.py`) measures the two qualified rule runtimes;
  `scripts/setup_rdagent.sh` and `scripts/cloud_setup.sh` call it.
- A rule contract (daily or synthetic) runs only with the owner's review plus one consumed local-confirmation receipt
  for that exact contract and actor (`_native_rule_protocol.require_rule_confirmation`). Only the Workstation's local
  confirmation creates that receipt, so a bare `alpha research approve exploration` of a rule contract is refused
  before any review or phase change (`ControlStore.review_research_contract`); the owner approves it in the Workstation.
- Symlinked runtime roots, metadata or packages, and stray bytecode in the runtime, fail closed.
- The measured runtime also pins the root `uv.lock` and the source bytes of the packages in its profile; changing
  either fails the measurement.

## Process ownership

- Stale-heartbeat reconciliation skips jobs with a native claim: lease age proves no process ended, so capacity and the
  reservation stay held until the owner records cleanup.

## Results and inspection

- Never start a replacement job, borrow a reservation or reset counters from inspection output; reconcile through the
  original owner process. Cross-owner restart continuation does not exist.
