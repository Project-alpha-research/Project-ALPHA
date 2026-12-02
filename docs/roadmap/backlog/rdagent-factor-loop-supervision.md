# RD-Agent factor loop under the command line's job supervisor

**Status:** Scoped
**Rough size:** M

## Problem / why

The ALPHA-judged factor loop ([ADR-0049](../../adr/0049-alpha-judges-rdagent-factors.md)) is
started by `workers/rdagent/factor_loop_launch.py`: one command that verifies the pinned source
and runtime, freezes the panel, starts the model gateway with its call cap, runs the loop in its
own process group with a wall-clock limit, cleans up on cancel and writes a receipt. It is not yet
an `alpha` command: no durable job in `job_store.py`, no budget reservation before launch, no single-owner
lock, no recovery screen. The native job supervisor (`native_supervisor.py`) and the synthetic
launch (`NativeLaunch`) were removed on 2026-11-29, so this work needs a new owner process.

## What "done" looks like

- A typed launch (`FactorLoopLaunch`), with a fixed command built from the
  measured factor runtime profile, the source digest and the frozen panel receipt; accepted only by
  the new owner process.
- A durable job in `job_store.py` (`stage: "rdagent_native"`) with a reservation of model calls and wall
  seconds made before spawn, consumed even when interrupted.
- An `alpha` command reads the run's receipt and `evaluations.jsonl`.
- The gateway's run cap equals the reservation; the launcher's own refusal above 60 calls stays.

## Dependencies

None from the owner for the mechanism. Touches `job_store.py`, which other work may also change;
coordinate first.

## Sources

- [Task record](https://github.com/tradingsystem1880-eng/Project-ALPHA/blob/094ce61213923cf9b74661013703cd6ebad16ecc/docs/work/archive/2026-11/2026-11-14-rdagent-alpha-judged-loop/02-plan.md)
- [Command line native invariants](../../reference/invariants/cli-native.md)
