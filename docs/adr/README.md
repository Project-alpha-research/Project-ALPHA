# Architecture Decision Records

This folder records the **load-bearing decisions** behind Project ALPHA's architecture — the ones with real alternatives that were considered and rejected. The stable map (layers, folders, surfaces and data folders) lives in [`../ARCHITECTURE.md`](../ARCHITECTURE.md); each record below captures the *why* and the trade-offs for one decision, anchored to the code that implements it.

## Index

| Number | Title | Status | Date |
|---|---|---|---|
| [0001](0001-strict-layered-dag.md) | Strict layered DAG enforced by import-linter | Accepted | 2026-06-26 |
| [0002](0002-cli-sole-composer-subprocess-surfaces.md) | `alpha_cli` is the sole composer; surfaces subprocess the CLI | Accepted | 2026-06-26 |
| [0003](0003-t+1-fill-encoding.md) | t+1 fills via a dual-event feed encoding | Accepted | 2026-06-26 |
| [0004](0004-two-clock-corporate-actions.md) | Two-clock corporate actions (knowledge time vs ex-date) | Accepted | 2026-06-26 |
| [0005](0005-point-in-time-firewall.md) | A single point-in-time `as_of` firewall | Accepted | 2026-06-26 |
| [0006](0006-two-tier-null-model.md) | Two-tier null model (returns-level + full-engine) | Accepted | 2026-06-26 |
| [0007](0007-deterministic-run-id-and-seeds.md) | Historical v1/v2 content IDs + positional child seeds | Superseded for v3 by 0013 | 2026-06-26 |
| [0008](0008-vendored-kronos-and-alpha-forecast-layer.md) | Vendored Kronos model behind a layer-1 `alpha_forecast` facade | Accepted | 2026-07-04 |
| [0009](0009-forecast-leakage-and-tier2-cost-policy.md) | Pretrain-leakage policy + cache-first engine integration | Accepted | 2026-07-04 |
| [0010](0010-local-kronos-weights-offline-policy.md) | Local Kronos weights + code-wired offline loading policy | Accepted | 2026-07-18 |
| [0011](0011-evidence-gated-external-integrations.md) | Evidence-gated adoption of external integrations | Accepted; item 5 amended by 0052 | 2026-07-19 |
| [0012](0012-operational-paper-sessions.md) | Operational paper sessions remain separate from deterministic research runs | Accepted | 2026-07-19 |
| [0013](0013-run-identity-v3-and-causal-artifacts.md) | Version run identity and publish causal artifact contracts | Accepted | 2026-07-19 |
| [0014](0014-cli-owned-development-control-plane.md) | Keep development lifecycle state in a CLI-owned control plane | Accepted | 2026-07-19 |
| [0015](0015-evidence-ledger-not-agent-memory.md) | Store cited evidence revisions, not an agent truth database | Accepted | 2026-07-19 |
| [0016](0016-isolated-qlib-worker.md) | Isolate Qlib behind immutable JSON/Parquet exchange contracts | Accepted; feature layer delegated to upstream by 0042 | 2026-07-19 |
| [0017](0017-authoritative-daily-data-and-broker-paper-boundary.md) | Qualify authoritative daily data before releasing broker-paper intents | Accepted; interim Alpaca source on the Dell by 0047 | 2026-08-03 |
| [0018](0018-quantpad-external-research-data-boundary.md) | Split QuantPad discovery from bulk research-data access | Superseded 2026-11-14 (QuantPad code removed) | 2026-08-04 |
| [0019](0019-governed-research-cases-before-strategy-development.md) | Govern finite research cases before strategy development | Superseded 2026-12-02 (research cases removed) | 2026-08-06 |
| [0020](0020-intraday-event-research-is-not-daily-validation-evidence.md) | Keep intraday event research outside daily validation and paper evidence | Accepted | 2026-08-06 |
| [0021](0021-research-workstation-read-plane-and-command-center.md) | Research workstation read plane and the Research Command Center desk | Accepted | 2026-08-07 |
| [0022](0022-codex-collaboration-surface.md) | Codex collaboration surface — context packets, protocol library, AI boundary | Accepted | 2026-08-07 |
| [0023](0023-research-dataset-registration-and-quantpad-lane.md) | Research dataset registration and the QuantPad qualification lane | Accepted; QuantPad lane superseded 2026-11-14 | 2026-08-07 |
| [0024](0024-literature-acquisition-worker-and-claim-model.md) | Lawful literature acquisition worker and the claim-level evidence model | Accepted | 2026-08-07 |
| [0025](0025-empirical-d1-research-runner-admission.md) | Empirical D1 research-runner admission | Accepted | 2026-08-07 |
| [0026](0026-d2-confirmation-readiness-gate-promotion-override.md) | D2 confirmation authority, readiness gate, promotion packet, exploratory override | Accepted | 2026-08-07 |
| [0027](0027-tiered-research-readiness-semantics.md) | Tiered research readiness is Python-authoritative and non-numeric | Superseded 2026-12-02 (research cases removed) | 2026-08-11 |
| [0028](0028-governed-market-state-and-model-candidates.md) | Govern market state, calibrated Kronos, and Qlib rank ensembles as separate candidates | Accepted | 2026-08-11 |
| [0029](0029-four-family-monte-carlo-validation.md) | Require four-family Monte Carlo path-risk validation | Accepted | 2026-08-12 |
| [0030](0030-touch-id-owner-presence-for-research-actions.md) | Require fresh Touch ID for Workstation research authority | Partially superseded by 0038 | 2026-08-13 |
| [0031](0031-provider-readiness-and-paper-acceptance-v2.md) | Separate provider checks, paper acceptance, and IBKR what-if previews | Accepted | 2026-08-13 |
| [0032](0032-governed-crypto-data-house.md) | Govern crypto data by dataset family | Accepted; storage reserve made owner-settable by 0043; snapshot members defined by 0046 | 2026-08-14 |
| [0033](0033-governed-crypto-crowding-research-and-sandbox-basis.md) | Govern crypto crowding research separately from sandbox basis development | Accepted | 2026-08-15 |
| [0034](0034-agent-operating-system-v2.md) | Agent operating system v2 — owner-token authorization, oracle test tiers, second-model review seam | Accepted; engineering ceremony superseded by 0037, local stamps by 0039, hidden suite by 0041; superseded in part by 0056 | 2026-08-19 |
| [0035](0035-generic-study-composition-and-external-capability-adapters.md) | Govern generic study composition as a projection layer | Accepted; RD-Agent row superseded by 0044, 0049 | 2026-08-21 |
| [0036](0036-defillama-tvl-supplemental-research-family.md) | Add DefiLlama chain TVL as a supplemental crypto research family | Accepted | 2026-09-14 |
| [0037](0037-agent-neutral-research-engineering.md) | Agent-neutral engineering, shared component gates and reproducible research | Accepted; local stamps superseded by 0039, Atlas views by 0040, hidden suite by 0041; superseded in part by 0056 | 2026-09-16 |
| [0038](0038-local-confirmation-and-terminal-archive-charts.md) | Local action confirmation and terminal archive charts | Accepted; owner tokens superseded 2026-11-23 (removed) | 2026-09-30 |
| [0039](0039-ci-is-the-merge-gate.md) | CI on the pull request is the merge gate; local commits need only a well-formed message | Accepted | 2026-11-13 |
| [0040](0040-one-file-system-atlas-retired.md) | One file system; the Atlas graph, viewer and gate component are retired | Accepted | 2026-11-13 |
| [0041](0041-no-hidden-test-suite.md) | No hidden test suite; the seed tests are visible acceptance tests | Accepted | 2026-11-13 |
| [0042](0042-qlib-worker-delegates-data-layer-to-upstream.md) | The Qlib worker delegates its data layer to upstream Qlib (opt-in Alpha158 feature recipe v3; v1 stays default) | Accepted | 2026-11-14 |
| [0043](0043-storage-reserve-is-owner-set.md) | Storage reserve is an owner-set value; the default stays 100 GB / 15% | Accepted | 2026-11-14 |
| [0044](0044-rdagent-model-gateway.md) | RD-Agent reaches its models through a local ALPHA gateway; Codex first | Accepted | 2026-11-14 |
| [0045](0045-approvals-bind-code-structure.md) | Research approvals bind what the code does, not its exact bytes (structural digest as scheme 2; byte-bound scheme-1 approvals keep verifying) | Accepted; daily-rule bound set extended by 0048 | 2026-11-14 |
| [0046](0046-crypto-snapshot-members-are-content-addressed.md) | A crypto snapshot member is its content; equal recaptures count as one, any difference fails loud | Accepted; daily query over many members by 0048 | 2026-11-14 |
| [0047](0047-alpaca-interim-stock-source.md) | Alpaca's free plan is an interim, not-yet-confirmed stock source (SIP feed, raw prices plus actions, split cross-check; never replaces Tiingo) | Accepted | 2026-11-14 |
| [0048](0048-daily-rule-lane-binding-and-named-months.md) | Daily-rule approvals bind every module the lane runs through; the daily price query reads named months | Accepted | 2026-11-14 |
| [0049](0049-alpha-judges-rdagent-factors.md) | ALPHA, not RD-Agent's built-in Qlib backtest, judges RD-Agent's factors (ALPHA classes through RD-Agent's settings; reserved 2024+ window) | Accepted; amended by 0050 | 2026-11-14 |
| [0050](0050-swing-clocks-in-the-factor-judge.md) | The factor judge tests every idea at daily, weekly and monthly holding; only a swing pass is a candidate | Accepted | 2026-11-15 |
| [0051](0051-glue-rules-for-outside-projects.md) | Glue rules for outside projects: how a library or engine is chosen, pinned and joined; a register of every one used or judged | Accepted; rules 2 and 11 amended by 0052 | 2026-11-15 |
| [0052](0052-licence-is-not-a-criterion.md) | Licence is never a criterion for an outside project (owner decision 2026-11-16) | Accepted | 2026-11-16 |
| [0053](0053-one-trial-ledger-read-model.md) | One trial ledger, read as one model | Accepted. Facts corrected 2026-12-04; the decision is unchanged | 2026-11-16 |
| [0054](0054-afml-worker.md) | A pinned AFML worker runs RiskLabAI and quantowl side by side; they must agree; ALPHA's high/low barrier convention is the headline | Accepted | 2026-11-16 |
| [0055](0055-spread-check-family-brief-and-universe-file.md) | The factor judge checks that the top third beats the bottom third before the replay; the proposer sees idea families; the universe is a file; model calls have a time limit | Accepted | 2026-11-16 |
| [0056](0056-the-build-team-replaces-the-delivery-pipeline.md) | The build team replaces the Software Team and the delivery pipeline | Accepted; superseded in part by 0059 | 2026-11-24 |
| [0057](0057-import-contracts-record-old-edges.md) | New import contracts record the old edges one import per line, and the lists only shrink | Accepted | 2026-12-01 |
| [0058](0058-alpha-cli-folders.md) | `alpha_cli` is grouped into folders by domain: target folders, public seams, pinned files and move rules | Proposed | 2026-12-03 |
| [0059](0059-the-build-line-v3.md) | The build line v3 | Accepted | 2026-12-03 |

## Conventions

- **Numbering:** zero-padded, sequential, never reused. A superseded ADR keeps its number and links forward to the one that replaces it.
- **Status:** one of `Proposed` · `Accepted` · `Superseded`. Accepted records capture approved
  load-bearing decisions; implementation status is reported separately in the generated
  [`STATUS.md`](../../STATUS.md).
- **Structure:** Every record keeps the Status/Date/Deciders header plus explicit `Context`,
  `Decision`, and `Consequences` sections. Options and trade-offs must be recorded in proportion to
  the decision: concise bullets are acceptable for a narrow choice; a comparison table or separate
  trade-off section is preferred when several viable options need dimension-by-dimension analysis.
  Implementation-backed records cite the most precise practical `file:symbol` or test anchors so
  the decision can be checked against the code.
- **Deciders:** the AI agents that build and operate the platform (per [`CLAUDE.md`](../../CLAUDE.md)); there is no separate human sign-off step.

## Candidate future ADRs

Decisions that are real but currently documented inline in [`engineering.md`](../reference/invariants/engineering.md) rather than as standalone records — promote to an ADR here if deeper rationale is later wanted:

- **Polars as the default dataframe** (pandas confined to the yfinance adapter/parser, tear-sheet rendering edge, and Kronos facade — see ADR-0008).
