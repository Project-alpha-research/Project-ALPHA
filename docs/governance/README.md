# Governance

Current governance artifacts for changes that affect dependency adoption, operational safety, or
release posture:

| Document | Purpose | Last reviewed |
|---|---|---|
| [Capability authority matrix](capability-authority-matrix.md) | Canonical surface permissions and authority boundaries; generated from the implemented surfaces | Generated; see source provenance |
| [OpenAPI operation classification](openapi-operation-classification.json) | Generated per-operation modes and authority reasons; checked against OpenAPI | Generated; see source provenance |
| [Dependency/license matrix](2026-07-19-dependency-license-matrix.md) | Root, IB/Docker-extra, service, frontend-test, isolated-worker, and Research Scientist candidate inventory; upstream disposition and distribution gate | 2026-08-06 |
| [Post-v2 + v3 risk register](2026-07-19-post-v2-risk-register.md) | Provider/paper, Workstation v3, and Research Scientist safety, determinism, authority, source, and release risks | 2026-08-07 |
| [neurotrader888 technique provenance](2026-09-12-neurotrader888-provenance.md) | Licence/permission record and upstream-file → ALPHA-module map for the neurotrader888 technique port (MIT + owner-recorded author approval; IntramarketDifference re-implemented) | 2026-09-12 |

Related architecture decisions:

- [ADR-0011: Evidence-gated external integrations](../adr/0011-evidence-gated-external-integrations.md)
- [ADR-0012: Operational paper sessions](../adr/0012-operational-paper-sessions.md)
- [ADR-0017: Authoritative daily data and broker-paper boundary](../adr/0017-authoritative-daily-data-and-broker-paper-boundary.md)
- [ADR-0013: Run identity v3 and causal artifacts](../adr/0013-run-identity-v3-and-causal-artifacts.md)
- [ADR-0014: CLI-owned development control plane](../adr/0014-cli-owned-development-control-plane.md)
- [ADR-0015: Evidence ledger, not agent memory](../adr/0015-evidence-ledger-not-agent-memory.md)
- [ADR-0016: Isolated Qlib worker](../adr/0016-isolated-qlib-worker.md)
- [ADR-0018: QuantPad external research-data boundary](../adr/0018-quantpad-external-research-data-boundary.md)
- [ADR-0019: Governed Research Cases](../adr/0019-governed-research-cases-before-strategy-development.md) (superseded: research cases removed)
- [ADR-0020: Intraday event research is not daily validation evidence](../adr/0020-intraday-event-research-is-not-daily-validation-evidence.md)

Related approved scope:

- [Post-v2 architecture audit](https://github.com/tradingsystem1880-eng/Project-ALPHA/blob/pre-thin-2026-11-14/docs/records/audits/2026-07-19-post-v2-architecture-audit.md)
- [Provider control plane + crypto paper design](https://github.com/tradingsystem1880-eng/Project-ALPHA/blob/pre-thin-2026-11-14/docs/records/specs/2026-07-19-provider-control-plane-crypto-paper-design.md)
- [Daily data + IBKR Paper hardening](https://github.com/tradingsystem1880-eng/Project-ALPHA/blob/pre-thin-2026-11-14/docs/records/specs/2026-08-03-daily-data-ibkr-paper-hardening.md)
- [Workstation v3 shell and causal chart artifacts](https://github.com/tradingsystem1880-eng/Project-ALPHA/blob/pre-thin-2026-11-14/docs/records/specs/2026-07-19-workstation-v3-chart-artifacts-design.md)
- [Workstation v3 development control plane](https://github.com/tradingsystem1880-eng/Project-ALPHA/blob/pre-thin-2026-11-14/docs/records/specs/2026-07-19-workstation-v3-development-control-plane-design.md)
- [Workstation v3 evidence and agent interface](https://github.com/tradingsystem1880-eng/Project-ALPHA/blob/pre-thin-2026-11-14/docs/records/specs/2026-07-19-workstation-v3-evidence-agent-design.md)
- [Workstation v3 isolated Qlib worker](https://github.com/tradingsystem1880-eng/Project-ALPHA/blob/pre-thin-2026-11-14/docs/records/specs/2026-07-19-workstation-v3-qlib-worker-design.md)
- [Research Scientist program](https://github.com/tradingsystem1880-eng/Project-ALPHA/blob/pre-thin-2026-11-14/docs/records/specs/2026-08-06-research-scientist-program-design.md)
