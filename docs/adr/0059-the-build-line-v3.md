# ADR-0059: The build line v3

**Status:** Accepted
**Date:** 2026-12-03
**Deciders:** the AI agents that build and operate the platform; the owner's yes of 2026-12-03 covers deleting the old team's dead files with the documents that name them

## Context

[ADR-0056](0056-the-build-team-replaces-the-delivery-pipeline.md) described a line of stations: work
order, a check written first and locked, a context pack, a build in a sealed copy, the gate, a review
in a fresh context, the merge queue, a tagged release and `alpha home update`. The line in
`alpha-factory` no longer works that way, and the old team's dead files (`factory.toml`, three agent
files, unused review classes, the context pack) have left this repository.

## Decision

The build team stays a separate private repository, `alpha-factory`; the product never imports it.
Its line, in order:

1. An order is a GitHub issue labelled `order`.
2. A builder (Claude Code through OpenHands) builds in an isolated work copy with no network and runs
   `uv run python scripts/gate.py check`.
3. GitHub's required check `ci-ok` runs.
4. A separate reviewer session ends with `VERDICT: APPROVE` or `VERDICT: CHANGES`.
5. A change to a protected path waits until the chat reads it.
6. The merge queue runs the full suite and merges.
7. The release workflow tags `main`.
8. `alpha home update` installs a tag.

This repository's part is `scripts/gate.py check`, `.github/workflows/ci.yml` (`ci-ok`),
`.github/workflows/release.yml` and `scripts/update.sh`.

Three things judge a change: GitHub's checks, the review and the merge queue. A change to a protected
path also waits for the chat to read it. None of these grants research or owner authority.

## Options considered

| Option | Verdict |
|---|---|
| Rewrite ADR-0056 to match | Rejected: an accepted record's decision text stays as it was |
| Update only the build-team page | Rejected: the record would still name stations and files that are gone |

## Consequences

- On the line, the reviewer's verdict gates the merge queue; [ADR-0039](0039-ci-is-the-merge-gate.md)
  recorded model review as advisory. `ci-ok` stays the one required check.
- The product no longer holds `factory.toml` or reviewer agents in `.claude/agents/`.
- [The build team](../reference/project/components/delivery-and-agent-tooling.md) stays the one home
  for how ALPHA is built.
