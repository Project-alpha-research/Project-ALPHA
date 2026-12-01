# ADR-0057: New import contracts record the old edges, and the lists only shrink

**Status:** Accepted
**Date:** 2026-12-01
**Deciders:** the owner (approval of 2026-11-28, question prompt, answer "Yes, all 13 steps"); built and reviewed by AI agents

## Context

The standards plan of 2026-11-28 adds stricter import-linter 2.17 contracts in small steps:
`acyclic_siblings` (no import cycles between sibling modules of a package), `private_modules` and
`layers`. Old code can break a new contract on the day it is added. When the `acyclic_siblings`
contract was added, 64 imports broke cycles: 56 in `alpha_cli`, 3 in `alpha_cli.spine`, 1 in
`alpha_cli.toolbox`, 1 in `alpha_data.options` and 3 in `alpha_web`.

The rule for the forbidden contracts is: never add an `ignore_imports` exception without an ADR.
One ADR per old edge would mean dozens of ADRs that each say the same thing.

## Decision

1. When an `acyclic_siblings`, `private_modules` or `layers` contract is added, every import that
   breaks it on that day is written in the contract's `ignore_imports`: one line per concrete
   import, `importer.module -> imported.module` with full dotted names, never a wildcard, sorted
   by importer.
2. The lists only shrink. import-linter reports an `ignore_imports` line that matches no import as
   an error, so the change that removes an import also removes its line. Nobody adds a line.
3. The forbidden contracts keep their rule: a new `ignore_imports` exception needs its own ADR.

## Options considered

| Option | Verdict |
|---|---|
| Break every old cycle before adding the contract | Rejected: dozens of source changes in one step |
| Wildcard ignore lines per package | Rejected: a wildcard also hides new edges |
| One ADR per old edge | Rejected: dozens of records with no new reasoning |

## Consequences

- A new cycle, private import or layer breach fails `lint-imports` at once.
- The recorded lists are the to-do list for untangling the old edges.
- The rule is in [engineering § Import layers](../reference/invariants/engineering.md#import-layers).
