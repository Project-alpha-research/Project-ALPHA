---
owner: data layer
sources:
  - packages/alpha-data/src/alpha_data/universe.py
  - packages/alpha-data/src/alpha_data/pipeline.py
  - packages/alpha-data/src/alpha_data/snapshot.py
  - packages/alpha-data/src/alpha_data/adapters/**
  - apps/alpha-cli/src/alpha_cli/providers.py
  - tests/unit/test_snapshot.py
  - tests/unit/test_ingest_pipeline.py
  - tests/bias_guards/test_universe_survivorship.py
---

# Data layer invariants: universes, receipts, snapshots and adapters

## Universe membership

- A universe is a list of `alpha_core.UniverseMembership` intervals: `effective_from` inclusive,
  `effective_to` exclusive, optional `delisting_return`. It is stored wholesale as `universe/<name>.json`.
- The only sanctioned read is `alpha_core.members_as_of(memberships, when)`: it keeps names that later left
  and hides future additions. Never filter by current constituents. Enforced by
  `tests/bias_guards/test_universe_survivorship.py`, whose survivors-only leaky twin must fail.
- A symbol that later stopped trading stays readable as of dates it traded (`tests/bias_guards/test_survivorship.py`).
- `parse_universe_csv` fails loud on missing columns, an invalid row, or no rows.

## Vendor receipts and promotion

[ADR-0017](../../adr/0017-authoritative-daily-data-and-broker-paper-boundary.md). Path for every receipt-backed pull:
provider → immutable receipt → candidate → quality gate → canonical Parquet → snapshot.

- `stage_and_promote` refuses a `FetchResult` without identity, receipt and raw response, or whose symbol or
  row/action counts disagree with the receipt. The receipt's response hash and length must match the raw bytes.
- A candidate is quarantined, never promoted, on any of: duplicate timestamps; non-numeric, non-finite or
  non-positive prices; inconsistent OHLC; negative volume; a provider other than the configured authority;
  exchange-calendar gaps (stock/ETF); a stored session missing from the new pull; conflicting corporate actions
  (same type and ex-date); or a cross-source close difference above the threshold (default 1%, skipped on
  action dates). Enforced by `tests/unit/test_ingest_pipeline.py`.
- Corrections stay visible: the quality report lists changed timestamps with old and new row hashes.
- Only `promote_quarantined(..., approve_differences=True)` promotes a quarantined receipt — an explicit,
  owner-reviewed repair. It re-verifies the stored receipt bytes and candidate identity first.
- Promotion writes an immutable pre-promotion backup and a fail-closed marker before touching canonical
  files. An in-process failure restores the exact prior bytes. After a process interruption the marker stays
  and every read of that symbol raises until `rollback_interrupted_promotion(..., acknowledge=True)`.
- Immutable receipt, candidate and quarantine directories may be republished only with identical bytes.
- Provenance v2 embeds `DatasetIdentity` and `FetchReceipt`; three-field legacy provenance stays readable.
  `DatasetIdentity` accepts raw-price datasets at any bar timeframe: [bar timeframes](data-bar-timeframes.md).

## Snapshots

General rule: [research integrity § Immutable, hash-bound artefacts](research-integrity.md#immutable-hash-bound-artefacts).

- `create_snapshot` refuses an existing id, builds in private staging, and publishes with one `os.rename`;
  concurrent writers publish exactly one complete snapshot. Never edit a published snapshot.
- Snapshot ids and manifest paths cannot escape the root: no `/`, `\`, `..` or leading `.` in ids; no
  absolute or parent paths and no symlinks in manifests.
- The copy is bound to the source inodes. If bars, actions or provenance change during the copy, or a
  promotion is pending, creation fails.
- Source relabelling is refused: stored provenance must equal the declared source, adapter and parser
  versions, and a `ccxt:` snapshot requires provenance.
- `verify_snapshot` re-hashes every file against the manifest. `snapshot_manifest_hash` verifies first and
  then hashes the manifest bytes — that digest is what run identity binds.
- Tests: `tests/unit/test_snapshot.py`; promotion/snapshot interplay in `tests/unit/test_ingest_pipeline.py`.

## Adapters and authority

- Tiingo EOD is the authority for stock/ETF daily history. yfinance, Stooq and the interim Alpaca source are
  comparison only and never replace qualified Tiingo history. Alpaca's rules (SIP only, raw bars plus actions,
  split cross-check, byte-exact pages): [ADR-0047](../../adr/0047-alpaca-interim-stock-source.md), `test_alpaca_adapter.py`.
- Adapters return raw prices plus explicit actions. Yahoo serves split-adjusted OHLCV, so
  `parse_yfinance_history` reconstructs raw prices and fails loud if a split's ex-date jump is missing.
- Tiingo parsing rejects naive or out-of-range dates, non-finite or non-positive prices, and adjusted/raw
  ratios that disagree within a row. Transport failures expose only the exception type, with context
  suppressed; the API key travels only in a header. A bounded read keeps its byte ceiling (1 byte to 32 MiB).
  Enforced by `tests/unit/test_tiingo_adapter.py` and `tests/unit/test_tiingo_bounded_fetch.py`.
- Stooq never solves, bypasses or works around its "verify your browser" check: it sends one request under a
  generic client name and fails loud on a challenge page, its per-IP "Access denied" and HTML bodies; HTTP
  errors and interrupted reads (`IncompleteRead`, timeouts, connection errors) become a typed `DataError`.
  No error message points to another source.
- CCXT accepts only `coinbase` and `binance`, returns completed intervals only, never sends `since=0` (Coinbase
  answers it with the latest bars), and keeps venue-qualified `ccxt:<exchange>` provenance byte-compatible.
  It paginates past per-call caps; `fetch(date, date)` delegates to `fetch_timeframe` (daily by default).
- `CCXTAdapter.first_bar` is a daily listing-date probe, never a history read: it checks `load_markets`,
  scans forward from 2009 in page-sized windows, and fails loud on an unknown market, no history, or a bar
  earlier than requested. It stores nothing.
- QuantPad is no longer a provider: its adapter and archive code were removed on 2026-11-14
  ([ADR-0018 note](../../adr/0018-quantpad-external-research-data-boundary.md#owner-supersession--2026-11-14)).
  Datasets registered earlier from a QuantPad receipt stay readable and research-only, and the web app
  still files old QuantPad runs under equities (`alpha_web._runs._EQUITY_SOURCES`).

## Adding an adapter

1. Implement the `DataAdapter` protocol (`packages/alpha-data/src/alpha_data/adapters/base.py`) in
   `adapters/<name>_adapter.py`.
2. Register the provider in `apps/alpha-cli/src/alpha_cli/providers.py`: `provider_definitions` and
   `historical_adapter_factories` (`data_cmds._ADAPTERS` reads the factories). Test:
   `tests/unit/test_provider_registry.py`.
3. Write receipts as [Adapters and authority](#adapters-and-authority) and
   [Vendor receipts and promotion](#vendor-receipts-and-promotion) say.
4. Add a future-poison bias guard as a new file under `tests/bias_guards/`. That path is guarded: the
   adapter's order must name the file, with the owner's yes.
5. Add a row to [free sources](data-free-sources.md) and a capability entry to `docs/roadmap/capabilities.toml`.
