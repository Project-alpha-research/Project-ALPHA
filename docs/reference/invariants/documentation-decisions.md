---
owner: documentation set
sources:
  - scripts/harness_awareness.py
  - tests/unit/test_repo_awareness_drift.py
---

# Documentation decision record invariants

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
