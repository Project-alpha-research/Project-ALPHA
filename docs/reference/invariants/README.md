---
owner: invariants router
sources:
  - tests/unit/test_filesystem_contract.py
---
# Invariants: which file to load
| file | owns | load when |
|---|---|---|
| [research-integrity.md](research-integrity.md) | project-wide honesty rules: point-in-time, fills, authority | any change to research, data or results |
| [engineering.md](engineering.md), [testing.md](testing.md) | coding rules; test layout, markers, tiers, sweeps | writing code; adding or moving tests |
| [documentation.md](documentation.md), [documentation-decisions.md](documentation-decisions.md) | docs/ rules; ADRs, roadmap | changing a document; an ADR |
| [core.md](core.md), [core-corporate-actions.md](core-corporate-actions.md), [core-settings.md](core-settings.md) | alpha_core rules | editing alpha-core |
| [data.md](data.md), [data-ingest.md](data-ingest.md) | alpha_data: storage, universes, receipts, snapshots, adapters | editing alpha-data |
| [data-freeze-before-replace.md](data-freeze-before-replace.md) | alpha_data: pull freeze | editing alpha-data |
| [data-crypto.md](data-crypto.md) | alpha_data crypto: storage, identity, offline Bybit context | editing crypto storage or identity |
| [data-context.md](data-context.md), [data-derived.md](data-derived.md), [data-osap.md](data-osap.md) | macro, SEC, derivatives; derived; OSAP | context data |
| [data-options.md](data-options.md), [data-options-iv.md](data-options-iv.md), [data-options-tree.md](data-options-tree.md) | options; IV; CRR tree | options |
| [data-free-sources.md](data-free-sources.md) | free data limits | free sources |
| [data-bar-timeframes.md](data-bar-timeframes.md), [data-calendar.md](data-calendar.md) | bars of any timeframe; calendar range | touching bar timeframes |
| [crypto-providers.md](crypto-providers.md) | crypto provider modules and coverage profiles | editing crypto providers |
| [patterns.md](patterns.md), [patterns-outside-code.md](patterns-outside-code.md) | alpha_patterns: pattern geometry, indicators | editing alpha-patterns |
| [strategies.md](strategies.md), [strategies-rules-replay.md](strategies-rules-replay.md) | signals, sizing; rule specs, replay | editing alpha-strategies |
| [backtest.md](backtest.md), [backtest-replay.md](backtest-replay.md) | alpha_backtest: harness, fees, results; weight replay | editing alpha-backtest |
| [validation.md](validation.md), [validation-factor-statistics.md](validation-factor-statistics.md) | alpha_validation rules | editing alpha-validation |
| [forecast.md](forecast.md) | alpha_forecast: Kronos facade, quantile signal | editing alpha-forecast |
| [research.md](research.md), [study.md](study.md) | alpha_research: phase primitives; alpha_study: contracts, authority | editing either |
| [mcp.md](mcp.md) | alpha-mcp tools and their limits | editing the MCP server |
| [web-api.md](web-api.md) | Workstation backend: CLI relay, JSON, SSE | editing alpha_web routes |
| [web-api-reads.md](web-api-reads.md) | what the backend reads, writes and relays | changing what a route reads or writes |
| [web-frontend.md](web-frontend.md), [web-frontend-build.md](web-frontend-build.md) | Workstation app; bundle build | browser app; bundle |
| [web-frontend-charts.md](web-frontend-charts.md), [web-frontend-ideas.md](web-frontend-ideas.md) | charts, exports; Ideas | charts; Ideas page |
| [web-run-detail.md](web-run-detail.md), [web-run-detail-binding.md](web-run-detail-binding.md) | readings; binding, RD-Agent fields | run detail panels |
| [workers.md](workers.md) | shared rules; Qlib, literature, AFML workers | editing anything under workers/ |
| [rdagent.md](rdagent.md), [rdagent-gateway.md](rdagent-gateway.md) | RD-Agent worker; its model gateway | editing workers/rdagent/; the gateway |

## Command line
| file | owns | load when |
|---|---|---|
| [cli-runs.md](cli-runs.md), [cli-figures.md](cli-figures.md), [cli-nightly.md](cli-nightly.md) | runs; figures; nightly | `validate`, `figures`, `nightly` |
| [cli-setups.md](cli-setups.md), [cli-setups-context.md](cli-setups-context.md) | `alpha setup`; a spec's `[context]` | `alpha setup` |
| [cli-research.md](cli-research.md), [cli-idea-file.md](cli-idea-file.md) | removed-lane modules; `alpha idea file` | `research_*`, `alpha idea file` |
| [cli-control-store.md](cli-control-store.md) | the data home's SQLite file, jobs, leases, reserved-period slots | `home_db.py`, jobs, leases, confirmations |
| [cli-trial-ledger.md](cli-trial-ledger.md), [cli-trial-count.md](cli-trial-count.md) | one trial ledger; counting tries | `alpha ledger` |
| [cli-toolbox.md](cli-toolbox.md), [cli-checks.md](cli-checks.md) | adding a check, honesty; registered checks | `alpha tool` |
| [cli-investigation-tools.md](cli-investigation-tools.md), [cli-rule-report.md](cli-rule-report.md) | follow-ups; owner rules, recheck, report | a rule test |
| [cli-rule-readings.md](cli-rule-readings.md), [cli-stored-runs.md](cli-stored-runs.md) | readings; opening a stored run | `alpha test` text, a stored run |
| [cli-results-check.md](cli-results-check.md), [cli-results-correlate.md](cli-results-correlate.md) | checks; correlations | `alpha results` |
| [cli-cost-classes.md](cli-cost-classes.md), [cli-rule-context-gate.md](cli-rule-context-gate.md) | costs by class; context gate | costs line, `--plan` |
| [cli-crypto-data.md](cli-crypto-data.md) | `alpha data`, crypto data house | `alpha data`, `alpha crypto-data` |
| [cli-ml.md](cli-ml.md) | Qlib exchange, Kronos composition | `alpha ml`, `alpha forecast` |
| [cli-native.md](cli-native.md) | starting the RD-Agent loop, model replay bench | `alpha rdagent run`, `alpha rdagent bench` |
| [cli-follow.md](cli-follow.md), [cli-follow-writes.md](cli-follow-writes.md), [cli-follow-checks.md](cli-follow-checks.md) | follow journal | `alpha follow` |
| [cli-ledger-words.md](cli-ledger-words.md), [cli-honesty-selftest.md](cli-honesty-selftest.md) | ledger words; honesty | ledger words, `alpha partner` |
| [cli-assistant.md](cli-assistant.md) | advisory assistant, Codex investigations | `alpha assistant`, investigations |
