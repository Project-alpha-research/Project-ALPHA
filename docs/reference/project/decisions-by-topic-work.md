---
owner: project layer
sources:
  - docs/reference/project/owner-decisions.md
  - docs/reference/project/owner-decisions-2.md
  - docs/reference/project/owner-decisions-3.md
  - docs/reference/project/owner-decisions-4.md
  - docs/reference/project/owner-decisions-5.md
  - docs/reference/project/owner-decisions-6.md
---

# Owner decisions by topic: how work is done

The owner's decisions on how ALPHA is built, reviewed and documented. The other topics are on the
[topic index](decisions-by-topic.md); the entry has the owner's words, the reason and what it governs.
When an entry on how work is done is added, add its row here.

## How work is done

| Topic | Decided | Entry |
|---|---|---|
| Codex builds, Claude plans | Codex implements; Claude plans and decides | [vol. 1][e40] |
| Codex builds with the 6.2 models | Codex builds with the 6.2 models; Claude plans, orchestrates, reviews | [vol. 5][e41] |
| Claude agents build while Codex is expired | Sonnet builds, Opus reviews, orchestrator does the rest; file system first | [vol. 5][e51] |
| Who merges; agents decide routine matters | Agents merge routine pull requests; approvals, branch protection, credentials stay with owner | [vol. 1][e42] |
| The orchestrating session delegates | The session the owner talks to delegates; every agent names its model; Codex first | [vol. 3][e43] |
| Approvals follow code structure | An approval survives comments and formatting and dies on any behaviour change | [vol. 2][e44] |
| What the file system is for | A reader starting at CLAUDE.md can learn each part's purpose, reason, plan, place and limits | [vol. 1][e45] |
| The file system is kept up to date | Every change updates the file system in the same piece of work | [vol. 3][e46] |
| Documents can never be stale | Staleness is detected by fingerprints and the gate refuses work; an AI still re-reads and fixes | [vol. 3][e47] |
| A directional statement lands in the log | A directional statement lands in the log in the same change | [vol. 5][e48] |
| Open owner decisions in one place (N1 to N6) | Open owner decisions N1 to N6 are listed in one place | [vol. 4][e49] |
| The build team replaces the Software Team | The old pipeline is deleted; one page says how ALPHA is built | [vol. 6][e57] |
| Refactor the whole product through the team | The team refactors as orders; guards go with their code; twelve files split by pure moves | [vol. 6][e58] |
| Size limits for new code | Function at most 80 lines, complexity 15, 8 parameters; file 800 lines; the list only shrinks | [vol. 6][e59] |
| Writing style for text the owner reads | Answer first, short sentences, one name for one thing; write less too | [vol. 5][e50] |

[e40]: owner-decisions.md#2026-11-14-codex-builds-claude-plans
[e41]: owner-decisions-5.md#2026-11-18-codex-builds-with-the-62-models-claude-orchestrates-and-reviews
[e42]: owner-decisions.md#2026-11-14-agents-merge-and-decide-routine-matters
[e43]: owner-decisions-3.md#2026-11-15-the-orchestrating-session-delegates-every-agent-names-its-model
[e44]: owner-decisions-2.md#2026-11-14-approvals-follow-code-structure-not-exact-bytes
[e45]: owner-decisions.md#2026-11-14-what-the-file-system-is-for
[e46]: owner-decisions-3.md#2026-11-15-the-file-system-is-always-kept-up-to-date
[e47]: owner-decisions-3.md#2026-11-15-documents-can-never-be-stale-enforced-by-the-system-not-by-an-ais-memory
[e48]: owner-decisions-5.md#2026-11-18-rule-a-directional-statement-lands-in-this-log-in-the-same-change
[e49]: owner-decisions-4.md#2026-11-18-open-owner-decisions-listed-in-one-place
[e50]: owner-decisions-5.md#2026-11-18-text-the-owner-reads-follows-simplified-technical-english
[e51]: owner-decisions-5.md#2026-11-19-claude-agents-build-until-the-codex-subscription-returns-the-file-system-comes-first
[e57]: owner-decisions-6.md#2026-11-24-the-build-team-replaces-the-software-team-and-the-delivery-pipeline
[e58]: owner-decisions-6.md#2026-11-26-refactor-the-whole-product-through-the-team
[e59]: owner-decisions-6.md#2026-11-28-size-limits-for-new-code
