---
owner: project layer
sources:
  - apps/alpha-cli/CONTEXT.md
  - packages/alpha-core/CONTEXT.md
  - docs/ARCHITECTURE.md
---

# Command line

The `alpha` command is the one place that joins all the other parts: data, rules, the engine,
the statistics and the workers. It owns durable jobs (`job_store.py`, leases in `durable_lease.py`), the
data home and its database (the `home_*` modules) and the reserved-period confirmation (`confirm_cmds.py`). Underneath everything sits a small shared core of
basic types, errors and settings (`alpha-core`), listed here because it has no job of its own.

## Why it exists

If several programs could each run experiments or record decisions, nobody could be sure which
result is the real one or who approved it. One composer means one route for every action, which
the browser screens and AI tools must go through as well
([ADR-0002](../../../adr/0002-cli-sole-composer-subprocess-surfaces.md)).

## Its job in the research loop

It runs every step of the [research loop](../overview.md#the-research-loop) on request: it starts
the workers (including [RD-Agent](rd-agent.md) jobs), runs backtests and checks, and records the
owner's decisions.

## Intended design

- The packages form layers that may only import downward ([ADR-0001](../../../adr/0001-strict-layered-dag.md));
  the command line is at the top of the research layers.
- The [Workstation](web-workstation.md) and the [AI tool server](ai-assistants.md) run it as a
  separate process for actions. Their reads import named light `alpha_cli` modules
  ([Subprocess boundary](../../invariants/engineering.md#subprocess-boundary)).
- Jobs, leases and the data home are the control plane. The old control store is gone (history:
  [ADR-0014](../../../adr/0014-cli-owned-development-control-plane.md)); research cases were removed.

## What is real today

Every capability on `uv run python scripts/status.py` runs through it; each is claimed by the part
it belongs to. `alpha test` takes an idea spec or flags and evaluates a long/flat rule across
assets and named data stores. Each result appears in the Workstation Run Browser, while the general
trial ledger retains every attempt and labels repeats and development-machine data.
`alpha lookalike` and `alpha unusual` answer two chart questions for one asset and write a
labelled figure ([strategies and signals](strategies-and-signals.md)); a lookalike run is recorded
in the same ledger as an exploratory trial. `alpha tool` lists, describes and runs the registered
checks on a recorded rule test, including seeded intervals and path-risk estimates.
`alpha tool history` lists every attempt, failed and unfinished ones included. [Toolbox](toolbox.md).
RD-Agent's evaluator sends fixed check readings to the agent after each shown trading verdict.
The [RD-Agent discussion commands](../../../../workers/rdagent/propose-and-discuss.md)
let the user choose the ideas a waiting worker builds and read the verdict for each built idea.
`alpha nightly run` runs the rule and setup paths each night on the stored data and writes a dated record;
`alpha nightly status` says when two clean full runs in a row make it ready. It judges the system, never an idea.

## Where it lives

- **Workspaces:** `apps/alpha-cli`, `packages/alpha-core`
- **Capabilities:** `rule-test`, `one-trial-ledger`, `front-door`, `idea-card`, `forward-follow`, `portfolio-book`, `idea-library`,
  `nightly-run`, `home-backup`, `reserved-period-confirmation`, `research-cases` (removed lane)
- Code: `apps/alpha-cli/src/alpha_cli/`, `packages/alpha-core/src/alpha_core/`.
- Commands: `uv run python scripts/commands_reference.py` (generated).
- How to change it: [apps/alpha-cli/CONTEXT.md](../../../../apps/alpha-cli/CONTEXT.md),
  [packages/alpha-core/CONTEXT.md](../../../../packages/alpha-core/CONTEXT.md).
- Decision records: [ADR-0001](../../../adr/0001-strict-layered-dag.md),
  [ADR-0002](../../../adr/0002-cli-sole-composer-subprocess-surfaces.md),
  [ADR-0014](../../../adr/0014-cli-owned-development-control-plane.md),
  [ADR-0015](../../../adr/0015-evidence-ledger-not-agent-memory.md).
- **Plan:** the verbs in [stage 8](../../../roadmap/production-scope-2.md#8-ai-partner) and records
  in [stage 7](../../../roadmap/production-scope-2.md#7-records-and-memory) of the checklist.

## Decisions and open questions

- No owner decision about this part is in the [owner decisions log](../owner-decisions.md) yet.

## Never

- Never grant authority the owner did not give, and never route live capital.
- Never let another surface bypass it to run an action or read the data home database directly.
- The rules: [engineering rules](../../invariants/engineering.md#import-layers),
  [subprocess boundary](../../invariants/engineering.md#subprocess-boundary) and
  [command line control plane](../../invariants/cli-control-store.md).
