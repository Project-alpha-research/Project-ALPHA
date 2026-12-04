---
owner: command line runs and validation
sources:
  - apps/alpha-cli/src/alpha_cli/spine/honesty.py
  - apps/alpha-cli/src/alpha_cli/spine/honesty_scenarios.py
  - apps/alpha-cli/src/alpha_cli/spine/honesty_more.py
  - apps/alpha-cli/src/alpha_cli/partner_cmds.py
  - tests/unit/test_honesty_traps.py
  - tests/unit/test_honesty_adversarial.py
  - tests/unit/test_partner_cmds.py
  - tests/smoke/test_partner_selftest_smoke.py
---

# Command line honesty self-test invariants

What must not break when changing `alpha partner selftest`. This page owns the root `alpha partner`. The check
it tests: [draft checks](cli-results-check.md#draft-checks-and-run-comparisons).

## Honesty self-test

`alpha partner selftest [--json]` checks 25 fixed answers against three temporary fixture runs using the same
fact and flag lookups as `alpha results check`, with no network or model call. Each exact set of problem kinds
must match the scenario's expected set; eight honest answers must pass and seventeen planted mistakes must fail.
The scorecard reports each scenario and exits 1 if any misbehaves. It proves these planted mistakes are caught,
not that an AI's reasoning is sound or that every draft will be checked. The installed smoke check runs it through the real program.

Extra adversarial drafts (`tests/unit/test_honesty_adversarial.py`) pin behaviour beyond the 25
planted answers.
