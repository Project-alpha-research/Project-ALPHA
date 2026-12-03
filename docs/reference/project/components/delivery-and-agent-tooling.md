---
owner: project layer
sources:
  - scripts/gate.py
  - .github/workflows/ci.yml
  - .github/workflows/release.yml
  - scripts/update.sh
---

# The build team

The build team replaces the Software Team (October 2026) and the five-stage delivery pipeline (November 2026). Both are retired; their history is in git.

## Why it exists

The owner is not a coder. A third of merged changes had been repairs, and `main` was red six times in one day. Prose rules did not hold. Code now holds them
([decision](../owner-decisions-6.md#2026-11-24-the-build-team-replaces-the-software-team-and-the-delivery-pipeline),
[ADR-0056](../../../adr/0056-the-build-team-replaces-the-delivery-pipeline.md)).
Its purpose: keep every change small, checked and recorded.

## Its job in the research loop

None directly. It protects the loop: the gate, the guards and the oracles stop a change that would break point-in-time reads or the try count.

## Intended design

The build team lives in a separate private repository, `alpha-factory`. The product never imports it. The line, in order
([ADR-0059](../../../adr/0059-the-build-line-v3.md)):

1. An order is a GitHub issue labelled `order`.
2. A builder (Claude Code through OpenHands) builds in an isolated work copy with no network and runs
   `uv run python scripts/gate.py check`.
3. GitHub's required check `ci-ok` runs.
4. A separate reviewer session ends with `VERDICT: APPROVE` or `VERDICT: CHANGES`.
5. A change to a protected path waits until the chat reads it.
6. The merge queue runs the full suite and merges.
7. The release workflow tags `main`.
8. `alpha home update` installs a tag, checks it and returns to the last good version by itself.

| Role | Job |
|---|---|
| Chat | turns the owner's wish into orders, reads protected changes, records lessons |
| Builder | writes the change and its tests in the work copy |
| Reviewer | a separate session; its verdict gates the merge queue |

## What is real today

Stays in this product: `scripts/gate.py check` (the one check); the hooks (chat sessions only: the builder loads no project settings);
`.github/pull_request_template.md` (the line fills its headings); CI and the merge queue; `scripts/update.sh`. The map tools `scripts/fs*.py` stay too.
Ledgers kept: `docs/roadmap/capabilities.toml` (one entry per feature) and link-checked routing.
Orders are issues in the build team's repository, not task folders.
Pages are kept true by the names test and the context coupling step of `gate.py check`
([documentation § Document lifecycle](../../invariants/documentation.md#document-lifecycle)); nothing is stamped.

Rules for any agent that works in this repository directly:

- One outcome per change.
- At most about 400 product lines.
- Never edit a protected path without the owner's yes; the line holds such a change until the chat reads it.
- The pull request goes through the merge queue. No direct push to `main`.

The weekly health check is a scheduled task, "ALPHA weekly health check" (Mondays 13:23 Australia/Brisbane, on the Dell). It opens small clean-up pull
requests and never merges ([decision](../owner-decisions-2.md#2026-11-14-a-weekly-automatic-health-check)).

## Where it lives

- **Workspaces:** `scripts`, `tests`, `docs`
- **Capabilities:** none
- Code: `scripts/` (gate, file-system tools, update), `tests/`, `.claude/`, `.github/`.
- Decision records: [ADR-0039](../../../adr/0039-ci-is-the-merge-gate.md), [ADR-0040](../../../adr/0040-one-file-system-atlas-retired.md),
  [ADR-0041](../../../adr/0041-no-hidden-test-suite.md), [ADR-0056](../../../adr/0056-the-build-team-replaces-the-delivery-pipeline.md),
  [ADR-0059](../../../adr/0059-the-build-line-v3.md).
- How to change it: [scripts/CONTEXT.md](../../../../scripts/CONTEXT.md), [tests/CONTEXT.md](../../../../tests/CONTEXT.md),
  [docs/CONTEXT.md](../../../CONTEXT.md).
- **Plan:** [stage 12](../../../roadmap/production-scope-3.md#12-health-and-hygiene) of the checklist; [health plan](../../../roadmap/health-plan.md).

## Decisions and open questions

- Decisions: [by topic](../decisions-by-topic.md#how-work-is-done), from the [owner decisions log](../owner-decisions.md).

## Never

- Never weaken bias guards, oracles or the guarded holdout path to make a change pass.
- Never copy a fact into a second file; link to its one home.
- The rules: [engineering](../../invariants/engineering.md), [testing](../../invariants/testing.md),
  [documentation](../../invariants/documentation.md).
