---
owner: file system routing
sources:
  - CONTEXT.md
  - "*/*/CONTEXT.md"
---

# Common tasks: what to read first

Find your task in the table. Read only the named sections, top to bottom. Then open the code.
A row with an empty Task cell belongs to the task above it. Each link names a file and a section.
For any other task, use the routing table in the root [`CONTEXT.md`](../../../CONTEXT.md).

## Tasks

| Task | Read (file and section) | Then |
|---|---|---|
| Add an `alpha` command | [alpha-cli README.md § Code map][c1] | |
| | [invariants README.md § Command line][c3]: the owning `cli-*.md` page | |
| | [alpha-cli README.md § Change loop][c2] | Test it through the real command; claim it in [capabilities.toml][c4] (read its header comment only) |
| Change how a run result is stored | [cli-runs.md § Artifacts and run directories][r1], [§ Run identity][r2] | |
| | [research-integrity.md § Immutable, hash-bound artefacts][r3] | |
| | [ARCHITECTURE.md § Runtime data-directory layout][r4] | Never rewrite an old run |
| | [web-api-reads.md § Reads and writes][r5] | |
| | [mcp.md § Allowed alpha_cli imports][r6] | Keep a reader for every stored format (`run_projection.py`, `artifact_contract.py`) |
| Change a Workstation screen | [alpha-web README.md § Code map][w5] | |
| | [web-frontend.md § Adding a panel][w1], [web-api.md § Adding a route][w2] | |
| | [web-run-detail-binding.md § Run detail binding][w3] | Only for run detail, journey or Setup Lab panels |
| | [alpha-web README.md § Change loop][w4] | Run the change loop; never commit the static bundle |
| Change a statistic (quant tier) | [engineering.md § Quant tier][q1], [§ Hash-bound source bytes][q2] | |
| | [validation.md § Oracles and tolerances][q3] | Oracle first; no cosmetic edits |
| The reserved period | [reserved-period.md § Where the code defines the date][p1] | |
| | [reserved-period.md § What locks it, what labels it, what holds nothing back][p2] | |
| | [§ The owner's confirmation][p3] | Only the owner moves the date; the holdout (`tests/holdout/`, `alpha backtest holdout`) is a different thing |
| RD-Agent | [rdagent.md § Boundary and authority][d1], [§ Factor loop and judging][d2] | |
| | [cli-native.md § Starting a factor loop][d3] | |
| | [cli-trial-count.md § Screen tries][d4] | Count every try |
| Remove or shelve a part | [overview.md § Before you recommend removing anything][x1] | |
| | The part's page in [overview.md § Components][x2]: § Why it exists, § Never | Ask the owner; do not decide |
| | [alpha-cli README.md § Remove a module][x3] | Remove every name in the same change |
| Build and land a change | [delivery-and-agent-tooling.md § What is real today][b1] | |
| | [engineering.md § Working style][b2], [§ Checks and commits][b3] | `uv run python scripts/gate.py check` |
| | [refactors README.md § Rules for every refactor change][b4] | A refactor step: [§ How to find your next step][b5] |

## Where each link goes

[c1]: ../../../apps/alpha-cli/README.md#code-map
[c2]: ../../../apps/alpha-cli/README.md#change-loop
[c3]: ../invariants/README.md#command-line
[c4]: ../../roadmap/capabilities.toml
[r1]: ../invariants/cli-runs.md#artifacts-and-run-directories
[r2]: ../invariants/cli-runs.md#run-identity
[r3]: ../invariants/research-integrity.md#immutable-hash-bound-artefacts
[r4]: ../../ARCHITECTURE.md#runtime-data-directory-layout
[r5]: ../invariants/web-api-reads.md#reads-and-writes
[r6]: ../invariants/mcp.md#allowed-alpha_cli-imports
[w5]: ../../../apps/alpha-web/README.md#code-map
[w1]: ../invariants/web-frontend.md#adding-a-panel
[w2]: ../invariants/web-api.md#adding-a-route
[w3]: ../invariants/web-run-detail-binding.md#run-detail-binding
[w4]: ../../../apps/alpha-web/README.md#change-loop
[q1]: ../invariants/engineering.md#quant-tier
[q2]: ../invariants/engineering.md#hash-bound-source-bytes
[q3]: ../invariants/validation.md#oracles-and-tolerances
[p1]: reserved-period.md#where-the-code-defines-the-date
[p2]: reserved-period.md#what-locks-it-what-labels-it-what-holds-nothing-back
[p3]: reserved-period.md#the-owners-confirmation
[d1]: ../invariants/rdagent.md#boundary-and-authority
[d2]: ../invariants/rdagent.md#factor-loop-and-judging
[d3]: ../invariants/cli-native.md#starting-a-factor-loop
[d4]: ../invariants/cli-trial-count.md#screen-tries
[x1]: overview.md#before-you-recommend-removing-anything
[x2]: overview.md#components
[x3]: ../../../apps/alpha-cli/README.md#remove-a-module
[b1]: components/delivery-and-agent-tooling.md#what-is-real-today
[b2]: ../invariants/engineering.md#working-style
[b3]: ../invariants/engineering.md#checks-and-commits
[b4]: ../../roadmap/refactors/README.md#rules-for-every-refactor-change
[b5]: ../../roadmap/refactors/README.md#how-to-find-your-next-step
