# Generalise D0 screening to every registered producer (Phase E)

**Status:** Idea
**Rough size:** M

## Problem / why

Edge-first Phase C deferred generalising D0 to any registered EventTableV1/FactorObservationTableV1
producer to a "Phase E": D0 acceptance is a per-operator runtime, and a new alpha_study contract
needs an ADR under ADR-0035. Both table contracts have since been deleted with the research-case code.

## What "done" looks like

Any registered study producer can enter D0 screening through one admitted contract, with an ADR
under ADR-0035 and per-operator acceptance evidence.

## Dependencies

ADR under ADR-0035; W13 composition work.

## Sources

- [Edge-first Phase C plan, out of scope](https://github.com/tradingsystem1880-eng/Project-ALPHA/blob/pre-thin-2026-11-14/docs/work/archive/2026-09/2026-09-11-edge-first-phase-c-screening-lane.md)
- [ADR-0035](../../adr/0035-generic-study-composition-and-external-capability-adapters.md)
