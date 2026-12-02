---
owner: project layer
sources:
  - packages/alpha-research/CONTEXT.md
  - packages/alpha-study/CONTEXT.md
  - research/CONTEXT.md
  - docs/reference/invariants/cli-research.md
---

# Research cases and owner approval

Being removed (owner decision 2026-11-23): see [owner-decisions-6.md](../owner-decisions-6.md#2026-11-23-remove-the-old-research-case-machinery-export-first).

A research case is the record of one market question from idea to decision: what will be tested,
on which data, with what budget, what happened, and what the owner decided. Testing an idea needs
no approval; the owner's approval is needed before anything goes to paper or live trading, and in
the older staged lane for each case's contracts and decision ([research routing](../../../../research/CONTEXT.md)).

## Why it exists

Research must come before strategy, and only the owner may decide what is true enough to act on.
With live capital as the end goal, every decision needs a clear, unforgeable record of who
decided, on what evidence ([owner decisions](../owner-decisions.md#2026-11-14-precision-and-live-capital)).

## Its job in the research loop

Steps 1 and 7 of the [research loop](../overview.md#the-research-loop): it captures the question
and its contract at the start, and records the owner's decision at the end. In between it keeps
history split into phases so a result is confirmed on data it was not discovered on: D0 (a
synthetic pilot), D1 (discovery), D2 (one-shot confirmation) and D3 (a final holdout that research
never sees).

## Intended design

- The old control store is gone: jobs now live in `job_store.py` and the data home in `home_db.py`, both owned by the
  [command line](command-line.md); the reserved-period confirmation is `confirm_cmds.py`. Old cases are not read by any code.
- Each owner act needs an explicit local confirmation tied to that exact act
  ([ADR-0038](../../../adr/0038-local-confirmation-and-terminal-archive-charts.md)); no screen,
  agent or model can stand in for the owner. A stand-in user may discuss RD-Agent's ideas, never approve
  ([rule](../owner-decisions-5.md#2026-11-18-stand-in-user-while-ideas-are-throwaway-tests)).
- The phase split is pure, fixed code whose bytes feed approval hashes. The gate packet and the sealed D2
  boundary code are gone.

## What is real today

See the capabilities below on `uv run python scripts/status.py`.

## Where it lives

- **Workspaces:** `packages/alpha-research`, `packages/alpha-study`, `research`
- **Capabilities:** `research-cases`, `quick-screening`
- Code: `packages/alpha-research/src/`, `packages/alpha-study/src/`. The alpha research commands and the
  store that held cases and decisions in `apps/alpha-cli/src/alpha_cli/` are gone.
- Tests: the research tests under `tests/unit/`.
- How a case ran, phase by phase: [research routing](../../research-method.md#the-older-staged-lane)
  and the [research method](../../research-method.md). New ideas go through the playbook instead
  ([AI assistants](ai-assistants.md)).
- How to change it: [packages/alpha-research/CONTEXT.md](../../../../packages/alpha-research/CONTEXT.md),
  [packages/alpha-study/CONTEXT.md](../../../../packages/alpha-study/CONTEXT.md).
- Backlog: [D0 generalisation](../../../roadmap/backlog/d0-generalisation.md).
- Decision records: [ADR-0019](../../../adr/0019-governed-research-cases-before-strategy-development.md),
  [ADR-0026](../../../adr/0026-d2-confirmation-readiness-gate-promotion-override.md),
  [ADR-0027](../../../adr/0027-tiered-research-readiness-semantics.md),
  [ADR-0030](../../../adr/0030-touch-id-owner-presence-for-research-actions.md),
  [ADR-0038](../../../adr/0038-local-confirmation-and-terminal-archive-charts.md).
- **Plan:** [stage 7](../../../roadmap/production-scope-2.md#7-records-and-memory) and the one gate
  in [stage 11](../../../roadmap/production-scope-3.md#11-paper-and-live).

## Decisions and open questions

- [Thin ALPHA](../owner-decisions-2.md#2026-11-14-thin-alpha-dramatically-rd-agent-and-qlib-are-the-proven-core):
  research is free; the owner approves only before a candidate goes to paper or live trading.
- [Approvals follow code structure](../owner-decisions-2.md#2026-11-14-approvals-follow-code-structure-not-exact-bytes)
  and [close the daily-rule binding gap](../owner-decisions-2.md#2026-11-14-close-the-daily-rule-binding-gap).

## Never

- Never infer an approval: not from silence, a past approval, a green check or a model's answer.
- Never add a new route for owner authority, and never reveal the final holdout to research.
- Never make cosmetic edits under `packages/alpha-research/src`; its bytes feed approval hashes.
- The rules: [owner authority](../../invariants/research-integrity.md#owner-authority),
  [research invariants](../../invariants/research.md) and
  [command line research](../../invariants/cli-research.md).
