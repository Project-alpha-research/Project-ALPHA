---
owner: command line native upstream loops
sources:
  - apps/alpha-cli/src/alpha_cli/rdagent_cmds.py
  - apps/alpha-cli/src/alpha_cli/rdagent_run_*.py
  - apps/alpha-cli/src/alpha_cli/rdagent_bench_*.py
  - tests/unit/test_rdagent_run_command.py
---

# Command line native invariants

What must not break when starting the pinned RD-Agent loop child (`workers/rdagent`) from the command line and when
replaying stored prompts on candidate models. Every rule here is taken from the code, and the project-wide rule is
[research integrity § Models and isolated workers](research-integrity.md#models-and-isolated-workers).
This page owns the root `alpha rdagent`.

## Starting a factor loop

- `alpha rdagent run` only builds the argument list `factor_loop_launch.py` already accepts and starts that launcher as a
  child. It sets no prompt, memory, threshold, cap or rule, and no retry. Each launcher option has one config key of
  the same name; a key left out puts nothing on the line, so the launcher's default applies.
  `tests/unit/test_rdagent_run_command.py` checks every launcher option has a key, rebuilds the owner's launch element
  by element, and parses the list with the launcher's own parser.
- Every path key has a default (`rdagent_defaults.py`); `alpha rdagent init` writes them to `<data folder>/rdagent.toml` and a run
  reads that file when it exists, else uses the defaults. A missing path gives one sentence naming the setting and the fix.
  The `trial_ledger` default is the RD-Agent file `alpha ledger` reads without `<home>/ledger/sources.toml`
  ([sources](cli-trial-ledger.md#sources-and-snapshots)).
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
