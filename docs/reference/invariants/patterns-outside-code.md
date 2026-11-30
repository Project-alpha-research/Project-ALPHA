---
owner: pattern geometry layer
sources:
  - packages/alpha-patterns/src/alpha_patterns/lookalike.py
  - packages/alpha-patterns/src/alpha_patterns/cmma.py
  - packages/alpha-patterns/src/alpha_patterns/hawkes.py
  - tests/bias_guards/test_lookalike_future_poison.py
  - tests/unit/test_lookalike.py
  - apps/alpha-cli/src/alpha_cli/*lookalike*.py
---

# Pattern lookalikes and ported code invariants

## Lookalikes and novelty

`lookalike.py` is the STUMPY adapter (glue rules: [ADR-0051](../../adr/0051-glue-rules-for-outside-projects.md)).

- Both functions cut the series at their as-of bar before STUMPY sees it. `find_lookalikes` searches only
  `close[:query_start]`, so a match can overlap neither the query nor anything after it; matches are at
  least `exclusion >= window` bars apart. "What happened next" uses only bars up to the query's last bar.
- The threshold is the caller's fixed `max_distance`, recorded in the result. `stumpy.match` is never called:
  its default threshold comes from the whole distance profile and lets later bars change earlier matches.
  Distances come from `stumpy.mass`; flat candidate windows are skipped and counted. "Flat" is a high-low range
  within `NEAR_CONSTANT_RELATIVE` (1e-9) of the window's largest price, passed to STUMPY as its
  `*_subseq_isconstant` array: STUMPY's exact-zero test lets one-ulp jitter rescale to a perfect match.
  Outcome windows that reach the query's own bars are counted (`outcomes_into_query`) and labelled.
- `novelty_score` uses STUMPY's left matrix profile (`stump(...).left_I_`, exclusion zone `ceil(window/4)`)
  and recomputes each left distance from the z-normalised windows; parity with `stumpy.stumpi(...).left_P_`
  is pinned in `tests/unit/test_lookalike.py`. The percentile ranks the latest score against earlier scored
  windows after a declared warm-up (default five windows).
- Outcome summaries (`describe_outcomes`) are descriptive and withheld below `MIN_MATCHES_FOR_SUMMARY` (5).
- The commands (`apps/alpha-cli/src/alpha_cli/lookalike_cmds.py`): `lookalike` searches before the latest
  `--last` bars with `--max-distance` or the declared default (shape correlation 0.80, turned into a
  distance from the window length alone; the basis is stored beside it). Result folders are keyed by the
  settings and the bars' source fingerprint and never rewritten. Every output carries `N=`,
  "descriptive, not a forecast" and a multiple-looks label. Each folder (`lookalike/<id>/`, `unusual/<id>/`)
  holds `figure.png`, `figure_annotated.png`, then `result.json` with spine-shaped facts. The research read
  ends at the held-back boundary, not today. A lookalike run appends an exploratory
  `AlphaTrialV1` row (`rule = "lookalike"`, `run_id` null, no Sharpe, so it never enters a deflated Sharpe);
  `unusual` shows no outcome and records no trial. `lookalike --today` is forward use
  (`follow_lookalike.py`): it reads the newest bars, writes nothing and counts no try.
- Enforced by `tests/bias_guards/test_lookalike_future_poison.py`: poisoning or cutting every bar after the
  as-of bar leaves matches, outcomes and novelty unchanged; each novelty score equals the score computed with
  as-of at its own last bar; a whole-series search and a two-sided profile (the leaky twins) are caught.

## Ports and provenance

- Code ported from neurotrader888 records its provenance in
  `docs/governance/2026-09-12-neurotrader888-provenance.md` and in the module docstring.
- An upstream repository without a licence is never copied: re-implement from the published formula only
  and say so in the docstring (`cmma.py`).
- A deliberate deviation from upstream is stated in the docstring, not left implicit — e.g. `hawkes.py`
  skips bar 0 instead of upstream's negative-index wrap to the series' last bar, a look-ahead artefact.
