# Dependency and License Matrix — Post-v2, Workstation v3, and Research Scientist Tracks

- **Reviewed:** 2026-08-14
- **Scope:** direct Python runtime dependencies, isolated workers, vendored code, external services,
  and upstream projects considered by the post-v2, Workstation v3, and Research Scientist decisions
- **Status:** engineering inventory; not legal advice

## Permanent Private Local-Use Scope

The Project ALPHA repository has **no root `LICENSE`, `LICENSE.txt`, `COPYING`, or declared
`project.license` metadata**. Licenses attached to third-party dependencies or the vendored Kronos
subtree do not license ALPHA's original code.

The owner has fixed ALPHA's scope as private, single-owner software used only on the owner's local
device. It will not be sold, published, shared, hosted, or used by others. A root project license,
SBOM release bundle, and distribution legal review are therefore not project requirements.

This does not erase third-party obligations. Keep dependency notices, provider/service terms,
credential rules, and data-retention restrictions intact for local use. If the owner ever changes
the private/local-only scope, stop and reopen the exact distribution and notice review before any
source, wheel, artifact, data, or hosted surface is shared.

## Current Direct Python Runtime Dependencies

Versions are the environment resolved from `uv.lock` on the review date. The manifests may declare
ranges except where a compatibility pin is explicitly required. "Post-v2 action" describes this
track; it is not a legal conclusion.

| Dependency | Resolved | License signal reviewed | Role/boundary | Post-v2 action |
|---|---:|---|---|---|
| pydantic | 2.13.4 | MIT | domain/API validation | retain |
| pydantic-settings | 2.14.1 | MIT | typed local configuration | retain |
| ccxt | 4.5.58 | [MIT](https://github.com/ccxt/ccxt/blob/master/LICENSE.txt) | historical crypto adapter only | retain; add validated Coinbase/Binance option |
| pandas | 2.3.3 | BSD-3-Clause | three sanctioned vendor/library edges | retain constrained edge |
| polars | 1.41.2 | MIT | default dataframe/store/artifacts | retain |
| yfinance | 1.4.1 | [Apache-2.0](https://github.com/ranaroussi/yfinance/blob/main/LICENSE.txt) | historical equity vendor edge | retain |
| nautilus-trader `[ib,docker]` | 1.228.0 | [LGPL-3.0](https://github.com/nautechsystems/nautilus_trader/blob/develop/LICENSE) | authoritative engine; reviewed Binance/Sandbox and native IBKR Paper factories | pin exactly `1.228.0`; upgrade only after compatibility and paper-boundary review |
| exchange-calendars | 4.13.2 | Apache-2.0 package metadata | authoritative session/DST scheduling and daily completeness checks | exact pin; calendar-version changes require data/scheduler regression review |
| numpy | 2.4.6 | BSD-3-Clause plus bundled notices | validation/forecast numerics | retain; preserve Qlib RL incompatibility gate |
| scipy | 1.17.1 | BSD-3-Clause | validation/options numerics | retain |
| torch | 2.12.1 | BSD-3-Clause | Kronos internals only | retain CPU-index policy |
| einops | 0.8.2 | MIT | Kronos internals | retain |
| huggingface-hub | 1.22.0 | Apache-2.0 | local/offline Kronos weight resolution | retain ADR-0010 policy |
| safetensors | 0.8.0 | Apache-2.0 | Kronos weight loading | retain |
| tqdm | 4.68.2 | MPL-2.0 and MIT metadata | Kronos progress dependency | retain; preserve notices on distribution |
| finnhub-python | — | Apache-2.0 metadata | removed 2026-09-10 with `alpha_screener` (edge-first audit F6) | removed |
| quantstats-lumi | 1.1.5 | Apache-2.0 metadata | tear-sheet pandas edge | retain |
| matplotlib | 3.11.0 | PSF-style license plus bundled asset notices | deterministic tear-sheet, research-chart, and Workstation figure rendering | retain; release must include relevant notices, **including the bundled DejaVu fonts whose glyph outlines are now embedded in emitted SVGs** (see below) |
| typer | 0.26.7 | MIT | authoritative CLI | retain |
| mcp | 1.28.0 | MIT metadata | stdio conversational surface | retain |
| fastapi | 0.138.0 | MIT | Workstation JSON backend | retain |
| uvicorn | 0.49.0 | BSD-3-Clause | loopback server | retain |
| sse-starlette | 3.4.5 | BSD-3-Clause | Workstation streams | retain |
| anyio | 4.14.0 | MIT | async web support | retain |
| webauthn | — | BSD-3-Clause package metadata | removed 2026-11-30 with `alpha_cli/owner_auth.py` | removed |

### IB/Docker extra and external-service review

Enabling Nautilus's pinned `ib` and `docker` extras adds `docker==7.2.0` (Apache-2.0),
`defusedxml==0.7.1` (PSF), `protobuf==5.29.5` (BSD-3-Clause), and
`nautilus-ibapi==10.45.1`. The installed `nautilus-ibapi` metadata identifies the **IB API
Non-Commercial License or IB API Commercial License**. This is not treated as an open-source grant;
the private local operator must retain the required entitlement. Distribution and hosted use are
outside ALPHA's scope.

Tiingo is an external commercial data service, not code licensed by this repository. The approved
scope is private single-operator research/paper use under the owner's Tiingo plan; raw/canonical data
and charts are not redistributed or exposed publicly. IBKR account, exchange subscriptions, and API
permissions are also owner-provided service prerequisites.

QuantPad is also an external commercial data service. The approved present scope is its OAuth MCP
interface for bounded discovery/previews and its official REST/Python interface for private
historical research. No QuantPad package is yet a root runtime dependency, and its output is not a
canonical or paper-authoritative source. The public product material demonstrates API-to-Parquet
bulk workflows, while the service license separately restricts bulk export/retention without express
permission; permanent archives, post-subscription retention, redistribution, and commercial/public
use therefore remain blocked on written permission.

### Crypto data-house service review (ADR-0032)

The crypto subsystem adds no vendor SDK. Thin first-party HTTP/archive adapters preserve exact
provider bytes and record the service/access tier in every receipt. The approved scope is private,
single-owner, local research; no raw or derived dataset is redistributed or hosted.

| Service | Approved family | Access and retention boundary | Correction/removal path |
|---|---|---|---|
| Binance public data | Native CEX spot, USD-M, and COIN-M market history | Public archives/REST only; verify published checksums; retain locally for private research; attribution and upstream archive identity stay in receipts | New or revised archive creates a new receipt; unexplained byte drift quarantines; explicit inventory removal tombstones affected snapshots |
| Bybit public V5 | Advanced derivatives and options | Public REST/WebSocket only; no account/key; bounded history and chain snapshots; provider-native values are not rewritten | New catalog/history bytes create new receipts; delisted instruments retain lifecycle; takedown/terms change disables fetch then tombstones dependent blobs |
| CoinGecko Demo | Asset identity and broad market reference | Demo key from macOS Keychain into one bounded process; plan quotas apply; metadata/reference cannot satisfy execution-price evidence | Version identities/migrations; remove cached responses on provider request while retaining non-reconstructive hashes/lineage |
| GeckoTerminal | DEX pools, liquidity, pool OHLCV, and bounded transactions | Keyless public API within its rate limit; tracked/case-bound pools only; pool manipulation and thin liquidity remain explicit warnings | Pool/token migrations append lineage; corrected responses are new receipts; removal invalidates dependent qualifications |
| Coin Metrics Community | Frozen metric catalog plus reviewed on-chain/network metrics | Community API only; a qualified point-in-time catalog is required before scheduling its exact advertised metrics; private non-commercial research; retain attribution and do not assume broader paid-data rights | Catalog/metric changes create new immutable receipts; removed metrics stop acquisition and dependent snapshots become unavailable |
| DefiLlama | Chain TVL (`defi_tvl`, supplemental research only; ADR-0036) | Keyless public API, one bounded request per chain-day series; free for non-commercial use with attribution recorded in every receipt; raw bytes retained locally for private research only | Terms change or removal request disables acquisition, then the inventory operation tombstones dependent snapshots; the derived `defi_tvl_residual` keeps input lineage |
| Coinbase through CCXT | Independent market-data comparison | Existing public CCXT adapter and venue-qualified snapshots; comparison only | Existing V1 bytes remain immutable; new comparison observations cannot replace primary-provider evidence |

Provider terms, access tiers, quotas, attribution, and retention rights can change independently of
code. A successful network check proves only the named capability at its timestamp. Before any
distribution, hosted use, paid tier, full-market tick mirror, or use beyond private local research,
repeat the exact provider terms and data-rights review.

### Fonts embedded in emitted figures (2026-08-07)

The Workstation figure engine renders with `svg.fonttype="path"`, which converts every glyph to
an outline rather than referencing a font by name. That is a determinism requirement — a named
font resolves differently on each machine — but it changes the licence surface: Matplotlib's
bundled **DejaVu Sans** and **DejaVu Sans Mono** outlines are now present in the bytes of every
SVG the platform emits, not merely in a build input. DejaVu is distributed under the Bitstream
Vera / DejaVu licence, which permits embedding and redistribution of the glyph shapes and is
not copyleft, so no new restriction attaches to run artifacts. Two obligations follow and are
recorded here rather than discovered at release: the DejaVu and Bitstream Vera notices must ship
with any distribution that includes rendered figures, and the licence forbids selling the fonts
themselves in isolation — extracting the embedded outlines back into a font file is out of
scope for this project and must not be done.

Substituting Inter or JetBrains Mono into figures, so they match the SPA's typography, is
deferred. Both are SIL OFL 1.1 with reserved font names; embedding outlines is permitted, but
the OFL's naming and bundling clauses need their own row here before it happens.

The initial Research Scientist slice adds no academic-search package or service client. The
first-party `alpha-research` wheel uses the root's already-sanctioned Matplotlib/NumPy/SciPy stack and
adds no new third-party runtime dependency. Proposed source interfaces—OpenAlex, Semantic Scholar,
Crossref, Unpaywall, arXiv, SSRN, NBER, RePEc, and direct publisher/repository pages—remain external
metadata/document services. Gate 2 includes fail-closed URL/DNS/MIME/size/receipt validation
primitives but performs no network request or document retention. Before network automation, the
exact API terms, attribution, rate limits, metadata/full-text rights, caching, retention,
retraction/version semantics, and redistribution boundary must be recorded. Google Scholar remains
manual/browser-assisted verification and may not be scraped.

The IB Gateway container image is not pinned in source. Operations must provide an independently
dependency-reviewed `registry/image@sha256:<digest>`; mutable tags are rejected by code. The image's
software/license/notice inventory and credentials delivery (Docker secrets or OS-keychain wrapper)
must be reviewed before use. A digest proves identity, not licensing or trust.

The vendored `alpha_forecast._vendor.kronos` source is pinned upstream code under MIT terms and is
kept behind the `alpha_forecast` facade. Its license/notices must stay with any permitted
distribution.

This table intentionally does not claim to be a software-bill-of-materials. `uv.lock` and
`apps/alpha-web/frontend/package-lock.json` are the complete resolution inputs; a distributable
release needs an automated exact-version/transitive notice report.

## Frontend Test-only Dependencies

These packages are development/release gates and are not analytical or production runtime
authorities. Their exact transitive resolution remains pinned by the frontend lockfile.

| Dependency | Exact pin | License signal reviewed | Boundary role |
|---|---:|---|---|
| @playwright/test | 1.61.1 | Apache-2.0 | Chromium desk, responsive, keyboard, and visual-structure release tests |
| @axe-core/playwright | 4.12.1 | MPL-2.0 | WCAG A/AA serious/critical accessibility assertions inside Playwright |
| axe-core | 4.12.1 | MPL-2.0 | transitive accessibility rule engine used only by the browser test gate |
| Playwright-managed Chromium | resolved by `@playwright/test` 1.61.1 | Chromium BSD-style license plus bundled third-party notices; exact downloaded bundle requires release-time notice collection | Test-only local/CI browser; never shipped in the ALPHA wheel or used as an analytical runtime |

## Considered Upstream Projects

| Project | License reviewed | Capability overlap/gap | Disposition for this track |
|---|---|---|---|
| NautilusTrader | [LGPL-3.0](https://github.com/nautechsystems/nautilus_trader/blob/develop/LICENSE) | Already supplies engine, Binance data, Sandbox execution, and native IBKR Paper clients | **Adopted already**; exact compatibility pin, no replacement; IB extra terms reviewed separately above |
| Tiingo EOD | Commercial service/data terms | Missing authoritative long-history stock/ETF daily-data receipt source | **Adopted for private EOD ingestion only**; credentials stay server-side and redistribution is prohibited |
| QuantPad MCP + REST/Python data | Commercial service/data terms | Broad historical futures/equity/options bars, ticks, L1, and short-window L2 research | **Adopted as external research access only**; MCP for bounded discovery, API/SDK for bulk; no canonical/paper authority pending adapter and written retention evidence |
| IBKR Paper / IB Gateway | Commercial broker/API terms; exact image inventory varies by chosen digest | Missing stock/ETF broker-paper connectivity and reconciliation path | **Adopted paper-only through Nautilus**; loopback/4002/DU account, dual flags, digest review, no live route |
| Massive / Databento | Commercial services | Larger/intraday universes and funded research-grade futures history | Deferred until a measured capacity/research requirement and fresh evidence/license review |
| QuantConnect LEAN / MetaTrader | Engine/terminal overlap | Would duplicate Nautilus authority or add terminal-process coupling | Not adopted in this milestone |
| OpenBB | [AGPL-3.0](https://github.com/OpenBB-finance/OpenBB/blob/develop/LICENSE) | Provider federation pattern; ALPHA already has data/CLI/UI authorities | Architecture reference only; no code/runtime dependency |
| Qlib | [MIT](https://github.com/microsoft/qlib/blob/main/LICENSE); [official dependency manifest](https://github.com/microsoft/qlib/blob/main/pyproject.toml) | Cross-sectional ML workflow/recorder gap; broad stack conflicts with the root NumPy/pandas boundary | **Approved only as the ADR-0016 isolated worker**; immutable snapshot/folds in, timestamped OOS JSON/Parquet out; never a root dependency or analytical authority |
| FinancePy | [GPL-3.0](https://github.com/domokane/FinancePy/blob/master/LICENSE) | Broader derivatives products not presently required | Deferred product-specific external worker + fresh legal review |
| TradingAgents | [Apache-2.0](https://github.com/TauricResearch/TradingAgents/blob/main/LICENSE) | AI research overlay; ALPHA already has MCP/research desk | Research-only candidate; no execution authority or runtime dependency |
| QuantDinger | License and branding terms vary by reviewed subtree and must be re-verified from an exact revision | Durable-job/capability patterns and factor diagnostics, but also a separate broker/web stack | Architecture reference only; no code, service, broker, UI, or runtime dependency |
| Vibe-Trading | [MIT](https://github.com/HKUDS/Vibe-Trading/blob/main/LICENSE) plus repository notice obligations | Hypothesis/evidence workflow and source-search patterns; validation shortcuts do not meet ALPHA gates | Architecture reference only; no agent runtime, generated-code execution, or validation authority |
| AI-Trader | No repository-wide license grant verified for the reviewed source; re-verify exact revision | Networked signal/paper challenge patterns rather than governed strategy research | Conceptual caution only; no code or runtime adoption |
| atlas-gic | [MIT](https://github.com/chrisworsey55/atlas-gic/blob/main/LICENSE) | Autoresearch keep/revert framing, but released framework omits ALPHA-grade causal validation | Architecture reference only; no code or claimed results adopted |
| Karpathy autoresearch | Exact revision/license must be re-verified before reuse | Small frozen harness, one mutable target, fixed budget, and keep/reject log | Pattern adopted in the spec; no code or runtime dependency |
| Hermes agent/self-evolution variants | Exact product/revision/license not selected | General agent runtime and self-modification overlap with Codex/MCP and increases authority risk | Not adopted; proposal-only sandbox requires a measured gap and separate ADR |
| Scholarly metadata/document services | Service-specific terms; exact Gate 2 review pending | Literature discovery, DOI/version/retraction metadata, and lawful full-text resolution | Validation primitives only; no automated client, request, download, or retained corpus |
| TensorTrade | [Apache-2.0](https://github.com/tensortrade-org/tensortrade/blob/master/LICENSE) | RL experiments; not an execution/validation authority | Isolated research candidate only; separate spec/environment |
| Alpaca Python SDK | [Apache-2.0](https://github.com/alpacahq/alpaca-py/blob/master/LICENSE) | Broker/data provider not needed for Binance sandbox scope | Not adopted; evidence gate if a broker-specific use case appears |
| Vollib | License must be re-verified from the exact package/source revision before use | Potential options parity oracle; no current capability gap | Not adopted; parity-only proposal requires its own evidence/test plan |
| Twelve Data SDK | License and service terms must be re-verified before use | Additional keyed data coverage not needed now | Not adopted |
| neurotrader888 repositories (TechnicalAnalysisAutomation, mcpt, market-structure, TrendLineAutomation, TrendlineBreakoutMetaLabel, VolatilityHawkes, VSAIndicator, RSI-PCA, TradeDependenceRunsTest, TimeSeriesReversibility, TimeSeriesVisibilityGraphs, PermutationEntropy, TVLIndicator) | [MIT](https://github.com/neurotrader888/TechnicalAnalysisAutomation/blob/main/LICENSE) per repository plus owner-recorded author approval (2026-09-12); IntramarketDifference has no licence | Pattern geometry, market-structure, volatility/volume indicators, complexity measures, permutation tests, PIP mining; upstream is pandas/matplotlib teaching code without tests | **Ported, never vendored** per `2026-09-12-neurotrader888-provenance.md`; no runtime dependency (pyclustering/ts2vg/networkx/pandas_ta/sklearn replaced by numpy); the unlicensed repository is re-implemented from its published formula only |

Process isolation is a risk-control and replaceability technique, not a declaration that a license
has no effect. Any future AGPL/GPL/LGPL integration still requires review of the exact use,
modifications, linking/deployment model, notices, and distribution behavior.

## Workstation v3 dependency decision

The integrated Workstation uses the purpose-built six-screen shell and server-rendered analytical
figures. The hardening program removed unused Dockview and uPlot runtime dependencies, reducing the
frontend license and attack surface while retaining Lightweight Charts and TanStack for the bounded
interactive views. Security-only transitive updates moved MIT-licensed `js-yaml` to 4.3.1 and
`nanoid` to 3.3.18; `npm audit --audit-level=high` reports zero vulnerabilities. Root Polars,
Nautilus, QuantStats-Lumi, and the vendored Kronos facade remain unchanged.

Qlib is the one approved external capability addition. Its separately generated
`workers/qlib/uv.lock` is the exact resolution input for that optional process and must be reviewed
independently before distribution. The root `pyproject.toml` and `uv.lock` must remain free of Qlib,
LightGBM, MLflow, and worker-only transitive dependencies. ALPHA exchanges only validated
JSON/Parquet and never imports/deserializes the worker runtime or its model objects.

The implemented worker's direct runtime pins are:

| Worker dependency | Exact pin | License signal reviewed | Boundary role |
|---|---:|---|---|
| pyqlib | release/package `0.9.7` | MIT; notice copied to `workers/qlib/THIRD_PARTY_NOTICES.md` | fold orchestration, feature/model workflow, diagnostic recorder concepts |
| lightgbm | release/package `4.6.0` | MIT; notice copied to `workers/qlib/THIRD_PARTY_NOTICES.md` | CPU cross-sectional starter model |
| numpy | 2.2.6 | BSD-3-Clause plus bundled notices | worker-local numeric arrays; deliberately distinct from the root resolution |
| pandas | 2.3.3 | BSD-3-Clause | Qlib-compatible worker dataframe boundary |
| polars | 1.41.2 | MIT | deterministic JSON/Parquet exchange validation and publication |

The worker gate runs its own locked sync, Ruff, strict mypy, and pytest job. Distribution still
requires a generated complete transitive notice bundle; the two copied direct notices are not a
complete SBOM.

Implementation checkpoint: `workers/qlib/uv.lock` resolves both exact release pins and currently
hashes to `6616ac9c86600794d15416ca010a9f9e073ea7a100e9322b31b7a8dcb5659713`. Any worker-lock change
must update this reviewed hash and rerun the isolated gate. The removal path is bounded and recorded
in `workers/qlib/README.md`: delete the isolated project, remove root `alpha ml` projections, and
delete worker exchange/control links; no root package dependency or historical run rewrite is
required.

Optuna, DuckDB, ECharts, skfolio, LEAN, TradingAgents, QuantDinger, Vibe-Trading, AI-Trader,
atlas-gic, Hermes, FinRL, and RD-Agent are not adopted as ALPHA runtimes. The initial Research
Scientist slice adds repository-authored skills, the first-party `alpha-research` workspace wheel,
CLI-owned control/intake/dossier modules, and a pure frontend projection; it adds no third-party
package or source-service client beyond the already-reviewed Matplotlib/NumPy/SciPy resolution. Any
executable upstream adoption requires a new concrete capability gap and a separate ADR-0011
acceptance record.

## Required Review on Change

Update this matrix and the [risk register](2026-07-19-post-v2-risk-register.md) when any of these
occurs:

- a direct or vendored dependency is added, removed, relicensed, or materially upgraded;
- NautilusTrader moves off `1.228.0`;
- a deferred upstream candidate becomes executable in the ALPHA runtime;
- an academic metadata/full-text client, retained source corpus, or external agent runtime is added;
- the Workstation binds beyond loopback or becomes multi-user/hosted;
- the owner proposes publication, sale, distribution, hosting, or access by another person; or
- the owner otherwise changes the permanent private/local-only scope.

## Literature acquisition worker (`workers/literature`, ADR-0024)

The isolated literature worker has one runtime dependency: `pypdf==6.14.2` (BSD-3-Clause)
for bounded PDF text extraction. Discovery, transport, validation, hashing, and XML/JSON parsing
remain stdlib-only; arXiv XML refuses DOCTYPE/ENTITY markup. Its dev group pins the same
ruff/mypy/pytest tools already reviewed for the Qlib worker.
`workers/literature/uv.lock` is the exact resolution input for that optional process. Network
access is limited to the ADR-0024 approved metadata services (OpenAlex, Crossref, Unpaywall,
arXiv) and open-access/owner-provided documents; every stored object carries an
`UNTRUSTED_SOURCE` receipt and grants no license or redistribution right beyond the source's
own terms.

## Native upstream planning review — 2026-11-06

Evaluate the requested personal noncommercial research use, rather than rejecting a candidate
solely because it lacks commercial rights. This is a source/license screen, not adoption or
permission to redistribute, host, trade, acquire data or call a paid model. Check the exact
chosen code revision, transitive dependencies, optional extras, model weights and provider/data
terms separately; personal use does not automatically satisfy all of them. Preserve notices.

The following primary-source license texts were inspected on 2026-11-06. Links to moving
branches are discovery references, not pins or verification of a future installed artifact.
Implementation must retain the exact revision/license hash and any required entitlement before
use. Existing manifest pins stay unchanged.

| Candidate | Inspected code-license signal | Planning disposition and remaining review |
|---|---|---|
| [Qlib](https://github.com/microsoft/qlib/blob/main/LICENSE) | MIT | Prefer native workflows in the isolated worker; current manifest pins pyqlib 0.9.7. Recheck the selected release and full dependency closure before migration. |
| [RD-Agent](https://github.com/microsoft/RD-Agent/blob/main/LICENSE) | MIT | Prefer native loops; existing fixture source pin is `484776c211e4fbbeef03e0ec00d6bbee7362a4f4`. A separately installed CLI is not that fixture or a configured backend. Model/service/data terms and explicit spend limits remain separate. |
| [NautilusTrader](https://github.com/nautechsystems/nautilus_trader/blob/develop/LICENSE) | LGPL-3.0 | Already adopted at 1.228.0. Reuse native engine primitives; retain notices and review exact optional adapter/broker terms. Noncommercial broker entitlements are assessed for the actual personal use, not rejected solely for lacking commercial rights. |
| [CCXT](https://github.com/ccxt/ccxt/blob/master/LICENSE.txt) | MIT | Existing adapter first; exchange terms, rate limits, rights and family authority remain separate. |
| [QuantStats-Lumi](https://github.com/Lumiwealth/quantstats_lumi/blob/main/LICENSE.txt) | Apache-2.0 | Existing rendering edge first; preserve required notices and validate units/ledger/deterministic reporting before expansion. |
| [arch](https://github.com/bashtage/arch/blob/main/LICENSE.md) | Permissive source/binary redistribution text with notice and no-endorsement conditions | Optional bounded statistical trial only; select a pin and primitive, review dependencies, and test semantic equivalence before replacing any ALPHA statistic. |
| [Docling](https://github.com/docling-project/docling/blob/main/LICENSE) | MIT for the inspected code | Optional extraction trial only; independently review selected weights/assets and document rights, provenance, page spans and extraction accuracy. |
| [skfolio](https://github.com/skfolio/skfolio/blob/main/LICENSE) | BSD-3-Clause | Optional portfolio trial only; review solver/dependency terms, chronology, constraints, costs and incremental value on a declared experiment. |

No dependency is installed, upgraded or removed by this review. See the
[native reuse crosswalk](https://github.com/tradingsystem1880-eng/Project-ALPHA/blob/pre-thin-2026-11-14/docs/archive/2026-11-context-maps/alpha-quant-platform.md#native-upstream-first--2026-11-06)
for retained ALPHA controls and NOT RUN parity/migration requirements. Historical inventory rows
retain their original as-of status; this appendix does not refresh unrelated service approvals.

Additional proposed lanes are statsmodels HAC/regression covariance, ruptures, STUMPY, fredapi,
NeuralForecast/MLForecast, PaperQA2/GROBID, sdmx1 and selective PyAlex reuse. Their official
source links and bounded purposes are in the
[optional-candidate crosswalk](https://github.com/tradingsystem1880-eng/Project-ALPHA/blob/pre-thin-2026-11-14/docs/archive/2026-11-context-maps/alpha-quant-platform.md#further-optional-research-candidates).
No exact revision or complete license/dependency/weights/service review is claimed for those
lanes here; those checks are required at selection before execution or replacement. Existing
installation or transitive presence must be inventoried rather than assumed absent. The earlier
initial-slice RD-Agent non-adoption paragraph is historical: current native fixtures and the
prospective native-first direction do not amount to production application acceptance.
