---
owner: documentation set
sources:
  - scripts/harness_awareness.py
  - scripts/roadmap_index.py
  - tests/unit/test_repo_awareness_drift.py
  - tests/unit/test_roadmap_index.py
---

# Documentation decision record and roadmap invariants

## Decision records

- ADRs are `docs/adr/NNNN-<slug>.md`, zero-padded and sequential; a number is never reused. Add the new
  record to the index table in `docs/adr/README.md`. If another branch merges first and takes the number, renumber
  yours before it merges (ADR-0045 was 0044 until then) and fix every reference.
- Decision text is not rewritten. A superseded ADR keeps its number; add a dated status note and a forward
  link to its replacement.
- Status is one of `Proposed`, `Accepted`, `Superseded`. Keep the Status/Date/Deciders header and the
  `Context`, `Decision` and `Consequences` sections, and cite precise `file:symbol` or test anchors.
- Every ADR file is linked from the index table in `docs/adr/README.md`, its one listing. Enforced by
  `tests/unit/test_repo_awareness_drift.py` through `scripts/harness_awareness.py::adr_drift`.
- When the owner says something directional, a decision entry (date, decision, reason, what it changes) lands
  in [the newest decisions volume](../project/owner-decisions-6.md) in the same pull request as the work it
  changes, or in a documentation pull request the same day; an idea considered but not decided goes in
  [ideas and things considered](../project/ideas-and-considered.md).

## Roadmap index

- `docs/roadmap/README.md` is three lines of routing, written by hand. The index of backlog items and
  refactors is not stored: print it with `uv run python scripts/roadmap_index.py`
  (`tests/unit/test_roadmap_index.py` checks the generator and the item templates).
- A wanted feature with no plan is `docs/roadmap/backlog/<slug>.md` with `**Status:**` `Idea` or `Scoped` and
  `**Rough size:**` `S`, `M`, `L` or `XL` within its first 8 lines. Remove it when the work lands.
- A backlog note also has `## Problem / why`, `## What "done" looks like` and `## Dependencies`.
  Every `alpha` command is named by a capability, and every component page has a `- **Plan:**` line
  linking the roadmap; `tests/unit/test_filesystem_completeness.py` enforces both.
- Health-plan items not yet done are listed once, in `docs/roadmap/health-plan.md`.
- A staged refactor is `docs/roadmap/refactors/<slug>.md` with `**Risk:**` `L`, `M` or `H` within its first
  8 lines. Copy an existing file's template.
