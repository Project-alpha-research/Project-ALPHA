import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page, type Route } from '@playwright/test'
import type { components } from '../../src/api/generated'
import { studySeries } from './technicalFixture'
import {
  CRYPTO_ASSET_MASTER_ID,
  CRYPTO_COINGECKO_MANIFEST_ID,
  CRYPTO_COVERAGE,
  CRYPTO_OPTION_MANIFEST_ID,
  CRYPTO_POOL_MANIFEST_ID,
  CRYPTO_SNAPSHOT_ID,
  CRYPTO_SOLANA_POOL_MANIFEST_ID,
  FIGURE_ITEM,
  FIGURE_META,
  FIGURE_SVG,
  HEAVY_RUN_ID,
  LIBRARY_RUN,
  WATERMARKED_RUN_DETAIL,
  WATERMARKED_RUN_ID,
  WATERMARKED_RUN_ITEM,
} from './recordFixtures'

/** A CLI refusal the API relays as 400 with its message (e.g. a study longer than the window). */
class Refusal { readonly detail: string; constructor(detail: string) { this.detail = detail } }

// The market-neutral documents every profile can open (shell/documents.ts), reached from the
// View menu, the Navigator or the toolbar rather than from a fixed tab strip.
export const DOCUMENTS = [
  { title: 'Chart', id: 'chart' },
  { title: 'Strategy Performance Report', id: 'report' },
  { title: 'Compare', id: 'compare' },
  { title: 'Forecast', id: 'forecast' },
  { title: 'Jobs', id: 'jobs' },
] as const

/** Open a workflow task and wait until its task tab is active. */
export async function openDocument(page: Page, title: string): Promise<void> {
  const routes: Record<string, [string, string]> = {
    'Chart': ['Data & Assets', 'Price'], 'Research': ['Research', 'Research Case'],
    'Strategy Performance Report': ['Results', 'Report'],
    'Compare': ['Results', 'Compare'], 'Forecast': ['Results', 'Forecast'], 'Machine learning': ['Results', 'ML lab'],
    'Jobs': ['Operations', 'Jobs'],
    'Funding': ['Data & Assets', 'Funding'],
    'Corporate actions': ['Data & Assets', 'Data downloads'],
  }
  const [section, task] = routes[title]
  await page.getByRole('menuitem', { name: 'View', exact: true }).click()
  await page.getByRole('menuitem', { name: `${section} › ${task}`, exact: true }).click()
  await expect(page.locator('.document-tabs').getByRole('tab', { name: task === 'Report' ? /^Report(?: ·|$)/ : task, exact: true })).toHaveAttribute('aria-selected', 'true')

}

export function documentTab(page: Page, title: string) {
  const titles: Record<string, string> = { Research: 'Research Case', Chart: 'Price', Jobs: 'Jobs' }
  return page.locator('.document-tabs').getByRole('tab', { name: titles[title] ?? /^Report(?: ·|$)/, exact: true })
}

/** The Navigator leaf for a backtest, by its server display name. */
export function backtestLeaf(page: Page, displayName: string) {
  return page.getByRole('tree', { name: 'Navigator' }).locator('.tree-leaf').filter({ hasText: displayName })
}

export async function switchProfile(page: Page, profile: 'crypto' | 'equities'): Promise<void> {
  await page.getByLabel('Market profile').selectOption(profile)
  await expect(page.locator('html')).toHaveAttribute('data-profile', profile)
}

const EMPTY_PAGE = { items: [], limit: 50, offset: 0, has_more: false }
export const PROJECT_VIEWPORTS: Record<string, { width: number; height: number }> = {
  'chromium-minimum': { width: 1280, height: 720 },
  'chromium-reference': { width: 1585, height: 991 },
  'chromium-wide': { width: 1920, height: 1080 },
}

export const HEAVY_BAR_COUNT = 25_000
const HEAVY_ANNOTATION_COUNT = 200
const HEAVY_START_TS = Date.UTC(1957, 0, 1) / 1_000

export function heavyChartBundle(): unknown {
  const bars = Array.from({ length: HEAVY_BAR_COUNT }, (_, index) => {
    const baseline = 100 + index * 0.002 + Math.sin(index / 17)
    const open = baseline + Math.sin(index / 5) * 0.12
    const close = baseline + Math.cos(index / 7) * 0.12
    return {
      t: HEAVY_START_TS + index * 86_400,
      o: open,
      h: Math.max(open, close) + 0.3,
      l: Math.min(open, close) - 0.3,
      c: close,
      v: 1_000_000 + (index % 97) * 10_000,
    }
  })
  const annotations = Array.from({ length: HEAVY_ANNOTATION_COUNT }, (_, index) => {
    const barIndex = Math.floor((index * (HEAVY_BAR_COUNT - 2)) / (HEAVY_ANNOTATION_COUNT - 1))
    return {
      annotation_id: index + 1,
      decision_sequence_id: null,
      kind: index % 5 === 0 ? 'zone' : 'line',
      label: `LEVEL ${String(index + 1).padStart(3, '0')}`,
      unit: 'price',
      reason: 'deterministic performance fixture',
      anchors: [
        { anchor_index: 0, ts: bars[barIndex]!.t, value: bars[barIndex]!.c },
        { anchor_index: 1, ts: bars[barIndex + 1]!.t, value: bars[barIndex + 1]!.c },
      ],
    }
  })
  return {
    run_id: HEAVY_RUN_ID,
    trace_status: 'available',
    bars_status: 'available',
    provenance: {
      command: 'backtest_run',
      symbol: 'SPY',
      symbols: null,
      snapshot_id: 'performance-fixture',
      snapshot_hash: 'a'.repeat(64),
      timezone: 'UTC',
      price_unit: 'native_quote',
      artifact_contract_version: 3,
      as_of: bars.at(-1)!.t,
      artifact_sha256: {},
    },
    bars,
    equity: { ts: [], equity: [], drawdown: [] },
    trades: [],
    trace: [],
    decisions: [],
    orders: [],
    fills: [],
    indicators: [],
    annotations,
    folds: [],
    forecast: null,
    truncated: {
      bars: false,
      equity: false,
      trades: false,
      trace: false,
      indicators: false,
      annotations: false,
    },
  }
}

export const CAUSAL_START_TS = Date.UTC(2025, 0, 1) / 1_000
export const CAUSAL_TRADES = [
  {
    instrument_id: 'AAPL.SIM',
    side: 'BUY',
    quantity: 10,
    entry_price: 192.25,
    exit_price: 201.5,
    entry_ts: new Date((CAUSAL_START_TS + 92 * 86_400) * 1_000).toISOString(),
    exit_ts: new Date((CAUSAL_START_TS + 100 * 86_400) * 1_000).toISOString(),
    realized_pnl: 92.5,
    realized_return: 0.048114,
  },
]

function traceEvent(sequenceId: number, ts: number): Record<string, unknown> {
  return {
    sequence_id: sequenceId,
    event_type: 'decision',
    ts,
    parent_sequence_id: null,
    instrument_id: 'AAPL.SIM',
    side: 'BUY',
    quantity: 10,
    filled_quantity: null,
    price: null,
    status: null,
    signal: 1,
    decision_reason: `causal decision ${sequenceId}`,
    entry_ts: null,
    exit_ts: null,
    entry_price: null,
    exit_price: null,
    realized_pnl: null,
    realized_return: null,
  }
}

export function causalChartBundle(traceAvailable = true): unknown {
  const bars = Array.from({ length: 205 }, (_, index) => ({
    t: CAUSAL_START_TS + index * 86_400,
    o: 100 + index,
    h: 102 + index,
    l: 99 + index,
    c: 101 + index,
    v: 1_000 + index,
  }))
  const decisions = Array.from({ length: 90 }, (_, index) =>
    traceEvent(index + 1, bars[index]!.t + 23 * 60 * 60),
  )
  const trade = {
    ...traceEvent(91, bars[100]!.t),
    event_type: 'trade',
    status: 'CLOSED',
    signal: null,
    decision_reason: null,
    price: 201.5,
    entry_ts: bars[92]!.t,
    exit_ts: bars[100]!.t,
    entry_price: 192.25,
    exit_price: 201.5,
    realized_pnl: 92.5,
    realized_return: 0.048114,
  }
  const trace = traceAvailable ? [...decisions, trade] : []
  return {
    run_id: HEAVY_RUN_ID,
    trace_status: traceAvailable ? 'available' : 'trace_unavailable',
    bars_status: 'available',
    provenance: {
      command: 'backtest_run',
      symbol: 'AAPL',
      symbols: null,
      snapshot_id: 'causal-fixture',
      snapshot_hash: 'f'.repeat(64),
      timezone: 'UTC',
      price_unit: 'native_quote',
      artifact_contract_version: traceAvailable ? 3 : null,
      as_of: bars.at(-1)!.t,
      artifact_sha256: {},
    },
    bars,
    equity: { ts: [], equity: [], drawdown: [] },
    trades: traceAvailable ? [{ ...CAUSAL_TRADES[0], entry_ts: bars[92]!.t, exit_ts: bars[100]!.t }] : [],
    trace,
    decisions: traceAvailable ? decisions : [],
    orders: [],
    fills: [],
    indicators: [],
    annotations: [],
    folds: [],
    forecast: null,
    truncated: {
      bars: true,
      equity: false,
      trades: false,
      trace: traceAvailable,
      indicators: false,
      annotations: false,
    },
  }
}

export function denseCausalChartBundle(): unknown {
  const bundle = causalChartBundle() as Record<string, unknown>
  const bars = bundle.bars as Array<{ t: number }>
  const decisions = Array.from({ length: 90 }, (_, index) =>
    traceEvent(index * 2 + 1, bars[index]!.t + 23 * 60 * 60),
  )
  const fills = decisions.map((decision, index) => ({
    ...decision,
    sequence_id: index * 2 + 2,
    event_type: 'fill',
    ts: bars[index + 1]!.t,
    filled_quantity: 10,
    price: 101 + index,
    status: 'FILLED',
    signal: null,
    decision_reason: null,
  }))
  return {
    ...bundle,
    trace: decisions.flatMap((decision, index) => [decision, fills[index]]),
    decisions,
    fills,
    trades: [],
  }
}

const EMPTY_NATIVE_TEARSHEET = {
  available: false,
  calendar_returns: [],
  yearly_returns: [],
  histogram: [],
  qq: [],
  rolling: [],
  exposure_turnover: [],
  benchmark: [],
  trade_statistics: [],
  exposure_available: false,
  turnover_available: false,
  benchmark_available: false,
  trade_statistics_available: false,
  provenance: {
    run_id: HEAVY_RUN_ID,
    metric_namespace: 'alpha_validation',
    artifact_contract_version: 3,
    artifact_sha256: {},
  },
  bounds: {
    point_limit: 2_000,
    qq: { original: 0, returned: 0, truncated: false, sampling: 'all' },
    rolling: { original: 0, returned: 0, truncated: false, sampling: 'all' },
    exposure_turnover: { original: 0, returned: 0, truncated: false, sampling: 'all' },
    benchmark: { original: 0, returned: 0, truncated: false, sampling: 'all' },
  },
}

// R6h (spec §15): an `open` research-required gate disables strategy-creation and
// optimisation affordances on the Develop desk with the reason and a link to the case;
// grandfathered (`not_required`) projects and non-research contexts stay fully enabled.
interface MockOptions {
  initialSymbol?: string | null
  /** Persisted `alpha.settings` written before the app boots (e.g. `{ chartStyle: 'default' }`). */
  settings?: Record<string, unknown>
  chartBundle?: unknown
  trades?: unknown[]
  jobs?: unknown[]
  researchGateOverride?: boolean
  /** Opt-in so the screenshot baselines keep an empty, deterministic Library rail. */
  runs?: unknown[]
  /** Extra GET fixtures keyed by pathname, served before the built-in table. */
  extraGet?: Record<string, unknown>
  /** Sees every POST (pathname, body); a non-undefined return is served as the 200 JSON reply. */
  capturedPost?: (pathname: string, body: Record<string, unknown>) => unknown
  /** Opt-in: LIBRARY_RUN carries one drawable figure (catalogue, metadata and an SVG image). */
  figureCatalogue?: boolean
  /** Opt-in daily bars per symbol for the candles projection (Market Watch, Chart). */
  candles?: Record<string, components['schemas']['Candle'][]>
  /** Saved rule sets served by GET /api/rules. */
  rules?: components['schemas']['RuleSummary'][]
  /** Receives the query string of every `/api/overlays/{symbol}` request the chart makes. */
  capturedOverlays?: (query: string) => void
  /** Opt-in public tickers keyed `SYMBOL@exchange`; a missing key answers 422 like the CLI. */
  tickers?: Record<string, { last: number; ts: string }>
  /** Opt-in: the bulk-data volume is not mounted. */
  storageUnmounted?: boolean
}

export async function openHeavyPrice(page: Page): Promise<void> {
  await openTask(page, 'Results', 'Run library')
  await backtestLeaf(page, 'causal-fixture').click()
  await openDocument(page, 'Chart')
}

function responseFor(route: Route, options: MockOptions): unknown {
  const url = new URL(route.request().url())
  if (options.extraGet && route.request().method() === 'GET' && url.pathname in options.extraGet) {
    return options.extraGet[url.pathname]
  }
  if (options.capturedPost && route.request().method() === 'POST') {
    const served = options.capturedPost(url.pathname, (route.request().postDataJSON() ?? {}) as Record<string, unknown>)
    if (served !== undefined) return served
  }
  if (url.pathname === '/api/crypto-data/catalog') {
    return {
      families: [
        { family: 'asset_metadata', provider: 'coingecko', role: 'primary_acquisition' },
        { family: 'funding', provider: 'bybit', role: 'primary_acquisition' },
        { family: 'instrument_catalog', provider: 'bybit', role: 'primary_acquisition' },
        { family: 'derivative_bars', provider: 'bybit', role: 'primary_acquisition' },
        { family: 'derivative_trades', provider: 'bybit', role: 'primary_acquisition' },
        { family: 'derivative_book_snapshots', provider: 'bybit', role: 'primary_acquisition' },
        { family: 'option_quotes', provider: 'bybit', role: 'primary_acquisition' },
        { family: 'comparison_bars', provider: 'ccxt:coinbase', role: 'diagnostic_comparison' },
      ],
      automatic_fallback: false,
      execution_authority: false,
      next_action: 'Check storage before estimating or acquiring data.',
    } satisfies components['schemas']['CryptoCatalogResponse']
  }
  if (url.pathname === '/api/crypto-data/capabilities') {
    return {
      items: [
        {
          schema_version: 1,
          provider: 'bybit',
          family: 'funding',
          authentication: 'none',
          earliest: '2026-06-01T00:00:00+00:00',
          latest: '2026-08-14T00:00:00+00:00',
          frequencies: ['funding_interval'],
          limits: ['bybit_page_200'],
          verification_state: 'receipt_verified',
          qualification_state: 'qualified',
        },
        {
          schema_version: 1,
          provider: 'bybit',
          family: 'option_quotes',
          authentication: 'none',
          earliest: '2026-08-14T00:00:00+00:00',
          latest: '2026-08-14T00:00:00+00:00',
          frequencies: ['point_in_time_chain'],
          limits: ['hourly_all_supported_underlyings'],
          verification_state: 'receipt_verified',
          qualification_state: 'qualified',
        },
      ],
      count: 2,
      receipt_verified_count: 2,
      qualified_count: 2,
      provider_probe_performed: false,
      automatic_fallback: false,
      execution_authority: false,
      canonical_next_action: 'Inspect qualified coverage and freeze an exact snapshot.',
    } satisfies components['schemas']['CryptoCapabilitiesResponse']
  }
  if (url.pathname === '/api/crypto-data/asset-masters' && route.request().method() === 'GET') {
    return {
      items: [
        {
          asset_master_version: 'reviewed-native-v1',
          identity_count: 2,
          contract_identity_count: 0,
          builtin: true,
          state: 'verified',
        },
        {
          asset_master_version: CRYPTO_ASSET_MASTER_ID,
          identity_count: 3,
          contract_identity_count: 1,
          builtin: false,
          state: 'verified',
        },
      ],
      count: 2,
      ticker_join_allowed: false,
      next_action: 'Build an exact contract identity map.',
    } satisfies components['schemas']['CryptoAssetMasterListResponse']
  }
  if (url.pathname === '/api/crypto-data/asset-masters' && route.request().method() === 'POST') {
    expect(route.request().postDataJSON()).toEqual({
      coingecko_manifest_id: CRYPTO_COINGECKO_MANIFEST_ID,
      geckoterminal_manifest_ids: [
        CRYPTO_POOL_MANIFEST_ID,
        CRYPTO_SOLANA_POOL_MANIFEST_ID,
      ],
    })
    return {
      asset_master_version: CRYPTO_ASSET_MASTER_ID,
      identity_count: 3,
      contract_identity_count: 1,
      source_manifest_ids: [
        CRYPTO_COINGECKO_MANIFEST_ID,
        CRYPTO_POOL_MANIFEST_ID,
        CRYPTO_SOLANA_POOL_MANIFEST_ID,
      ],
      ticker_join_allowed: false,
      state: 'frozen',
      next_action: 'Use this exact asset-master version when freezing a snapshot.',
    } satisfies components['schemas']['CryptoAssetMasterResponse']
  }
  if (url.pathname === `/api/crypto-data/asset-masters/${CRYPTO_ASSET_MASTER_ID}/verify`) {
    return {
      asset_master_version: CRYPTO_ASSET_MASTER_ID,
      identity_count: 3,
      contract_identity_count: 1,
      source_manifest_ids: null,
      ticker_join_allowed: false,
      state: 'verified',
      next_action: 'Freeze a snapshot bound to this exact asset-master version.',
    } satisfies components['schemas']['CryptoAssetMasterResponse']
  }
  if (url.pathname === '/api/crypto-data/storage') {
    if (options.storageUnmounted) {
      return {
        verification: 'metadata_only',
        state: 'blocked',
        blocker: 'bulk_volume_not_mounted',
        bulk_root_label: 'crypto-data',
        manifest_count: 0,
        next_action: 'Reconnect the bulk-data volume.',
        free_bytes: null,
        total_bytes: null,
        reserve_fraction: 0.15,
        minimum_free_bytes: 100_000_000_000,
        cache_bytes: 0,
      } satisfies components['schemas']['CryptoStorageResponse']
    }
    return {
      verification: 'metadata_only',
      state: 'ready',
      blocker: null,
      bulk_root_label: 'crypto-data',
      manifest_count: 6,
      next_action: 'Estimate one bounded dataset acquisition.',
      free_bytes: 1_800_000_000_000,
      total_bytes: 2_000_000_000_000,
      reserve_fraction: 0.15,
      minimum_free_bytes: 100_000_000_000,
      cache_bytes: 25_000_000,
    } satisfies components['schemas']['CryptoStorageResponse']
  }
  if (url.pathname === '/api/crypto-data/storage/inventory') {
    return {
      manifest_count: 6, snapshot_count: 1,
      counts_by_kind: { raw: 3, normalized: 3 },
      bytes_by_kind: { raw: 10_000_000, normalized: 20_000_000 },
      cache_bytes: 25_000_000, staging_count: 0,
      private_paths_exposed: false,
      next_action: 'Run storage-verify before relying on frozen snapshots.',
    } satisfies components['schemas']['CryptoStorageInventoryResponse']
  }
  if (url.pathname === '/api/crypto-data/storage/verify') {
    return {
      state: 'verified', manifest_count: 6, snapshot_count: 1,
      research_eligible_snapshot_count: 1, asset_master_count: 1, cache_bytes: 25_000_000,
      private_paths_exposed: false, next_action: 'Continue.',
    } satisfies components['schemas']['CryptoStorageVerifyResponse']
  }
  if (url.pathname === '/api/crypto-data/storage/cache/clean') {
    return {
      state: 'cleaned', removed_bytes: 25_000_000,
      immutable_artifacts_removed: 0, private_paths_exposed: false,
      next_action: 'Run storage-inventory to confirm current capacity.',
    } satisfies components['schemas']['CryptoCacheCleanResponse']
  }
  if (url.pathname === '/api/crypto-data/coverage') return CRYPTO_COVERAGE
  if (url.pathname === '/api/crypto-data/features' && route.request().method() === 'GET') {
    return {
      items: [], count: 0, research_authority: false, execution_authority: false,
      next_action: 'Create only a feature supported by exact qualified inputs.',
    } satisfies components['schemas']['CryptoFeatureListResponse']
  }
  if (url.pathname === '/api/crypto-data/features' && route.request().method() === 'POST') {
    return {
      manifest_id: '0'.repeat(64), feature_id: 'a'.repeat(64), feature_name: 'funding',
      method_version: 'crypto-features-v1', available_at: '2026-08-15T00:00:00Z',
      row_count: 200, artifact_sha256: 'b'.repeat(64), input_count: 1, state: 'frozen',
      research_authority: false, execution_authority: false,
      next_action: 'Bind this feature beside its exact frozen crypto snapshot.',
    } satisfies components['schemas']['CryptoFeatureResponse']
  }
  if (url.pathname === '/api/crypto-data/estimate') {
    return {
      family: 'option_quotes',
      provider: 'bybit',
      instruments: 1,
      days: 30,
      frequency: '1h',
      estimated_rows: 720,
      estimated_bytes: 345_600,
      bounded: true,
      estimate_only: true,
      next_action: 'Verify storage, then start one bounded acquisition.',
    } satisfies components['schemas']['CryptoEstimateResponse']
  }
  if (url.pathname === '/api/crypto-data/acquisitions') {
    return { job_id: 'crypto-job-1', status: 'running', session_id: null }
  }
  if (url.pathname === '/api/crypto-data/snapshots') {
    return {
      snapshot_id: CRYPTO_SNAPSHOT_ID,
      member_count: 1,
      families: ['option_quotes'],
      providers: ['bybit'],
      asset_master_version: CRYPTO_ASSET_MASTER_ID,
      state: 'frozen',
      next_action: 'Verify the snapshot for the exact research purpose.',
      execution_authority: false,
    } satisfies components['schemas']['CryptoSnapshotCreateResponse']
  }
  if (url.pathname === `/api/crypto-data/snapshots/${CRYPTO_SNAPSHOT_ID}/verify`) {
    return {
      snapshot_id: CRYPTO_SNAPSHOT_ID,
      eligible: true,
      purpose: 'research',
      qualified_families: ['option_quotes'],
      supplemental_families: [],
      blockers: [],
      next_action: 'Bind this snapshot to the exact research proposal.',
      execution_authority: false,
    } satisfies components['schemas']['CryptoSnapshotVerifyResponse']
  }
  if (url.pathname === `/api/crypto-data/quality/${CRYPTO_OPTION_MANIFEST_ID}`) {
    return {
      manifest_id: CRYPTO_OPTION_MANIFEST_ID,
      dataset: {
        provider: 'bybit', venue: 'bybit', market_type: 'option', family: 'option_quotes',
        instrument: 'BTC', base_asset: 'BTC', quote_asset: 'USDT',
        frequency: 'point_in_time_chain', units: 'provider_native',
        timestamp_convention: 'provider_event_utc',
      },
      quality: {
        schema_version: 1, dataset_sha256: 'b'.repeat(64),
        method_version: 'crypto-quality-v1', state: 'qualified', failures: [], warnings: [],
        observed_start: '2026-08-15T00:00:00Z', observed_end: '2026-08-15T00:00:00Z',
        row_count: 582, correction_lineage: [],
      },
      next_action: 'Select this dataset for a frozen snapshot.',
    } satisfies components['schemas']['CryptoQualityResponse']
  }
  if (/^\/api\/runs\/[a-f0-9]{16}\/equity$/.test(url.pathname)) return { ts: [], equity: [], drawdown: [] }
  if (/^\/api\/runs\/[a-f0-9]{16}\/series$/.test(url.pathname)) {
    const run_id = url.pathname.split('/')[3]
    return {
      run_id, ts: [], equity: [], drawdown: [], benchmark: null, exposure: null, trades: [],
      bands: { tradable: null, scored: null, folds: [] }, price: null,
      bounds: { points: { original: 0, returned: 0, truncated: false, sampling: 'all' }, trades: { original: 0, returned: 0, truncated: false, cap: 2000 } },
      provenance: { artifact_sha256: {} },
    }
  }
  if (options.chartBundle && url.pathname === `/api/runs/${HEAVY_RUN_ID}/chart-bundle`) {
    return options.chartBundle
  }
  if (options.chartBundle && url.pathname === `/api/runs/${HEAVY_RUN_ID}/figures`) {
    return { run_id: HEAVY_RUN_ID, kind: 'runs', figures: [] }
  }
  if (options.chartBundle && url.pathname === `/api/runs/${HEAVY_RUN_ID}`) {
    return {
      run_id: HEAVY_RUN_ID,
      kind: 'runs',
      mtime: 0,
      manifest: { command: 'backtest_run', symbol: 'SPY', schema_version: 3 },
      has_equity: false,
      has_trades: Boolean(options.trades?.length),
      has_tearsheet: false,
      has_forecast: false,
      has_nulls: false,
      has_trials: false,
      has_forecast_paths: false,
      has_propfirm_paths: false,
      has_origins: false,
      research_gate_watermark: null,
    }
  }
  if (options.chartBundle && url.pathname === `/api/runs/${HEAVY_RUN_ID}/native-tearsheet`) {
    return EMPTY_NATIVE_TEARSHEET
  }
  if (options.chartBundle && url.pathname === `/api/runs/${HEAVY_RUN_ID}/trades`) {
    return options.trades ?? []
  }
  if (options.researchGateOverride && url.pathname === `/api/runs/${WATERMARKED_RUN_ID}`) {
    return WATERMARKED_RUN_DETAIL
  }
  if (
    options.researchGateOverride
    && url.pathname === `/api/runs/${WATERMARKED_RUN_ID}/figures`
  ) {
    return { run_id: WATERMARKED_RUN_ID, kind: 'portfolio', figures: [] }
  }
  if (
    options.researchGateOverride
    && url.pathname === `/api/runs/${WATERMARKED_RUN_ID}/native-tearsheet`
  ) {
    return EMPTY_NATIVE_TEARSHEET
  }
  if (options.researchGateOverride && url.pathname === '/api/risk/scenario') {
    return {
      run_id: WATERMARKED_RUN_ID,
      confidence: 0.95,
      scenarios: [],
      provenance: {
        source_run_id: WATERMARKED_RUN_ID,
        source_command: 'backtest_portfolio',
        source_artifact: 'equity_curve.parquet',
        source_artifact_sha256: 'f'.repeat(64),
        snapshot_id: null,
        snapshot_hash: null,
        research_cutoff: null,
        as_of: null,
        timezone: 'UTC',
        derived_projection: true,
      },
    }
  }
  if (options.researchGateOverride && url.pathname === '/api/runs') {
    return { items: [WATERMARKED_RUN_ITEM], total: 1 }
  }
  if (url.pathname === '/api/runs') {
    const items = options.runs ?? []
    return { items, total: items.length }
  }
  if (url.pathname === `/api/runs/${LIBRARY_RUN.run_id}`) {
    return {
      run_id: LIBRARY_RUN.run_id,
      kind: 'runs',
      mtime: LIBRARY_RUN.mtime,
      display_name: LIBRARY_RUN.display_name,
      market: LIBRARY_RUN.market,
      manifest: { command: 'backtest_run', symbol: 'SPY', schema_version: 3 },
      has_equity: false,
      has_trades: false,
      has_tearsheet: false,
      has_forecast: false,
      has_nulls: false,
      has_trials: false,
      has_forecast_paths: false,
      has_propfirm_paths: false,
      has_origins: false,
    }
  }
  if (url.pathname === `/api/runs/${LIBRARY_RUN.run_id}/figures`) {
    return {
      run_id: LIBRARY_RUN.run_id,
      kind: 'runs',
      renderer_version: 1,
      items: options.figureCatalogue ? [FIGURE_ITEM] : [],
    }
  }
  if (url.pathname === `/api/runs/${LIBRARY_RUN.run_id}/figures/${FIGURE_ITEM.figure_id}`) {
    const variant = url.searchParams.get('variant') === 'annotated' ? 'annotated' : 'plain'
    return { ...FIGURE_META, variant }
  }
  if (url.pathname === '/api/chart-datasets') return { datasets: [], authority: 'none', state: 'unavailable' }
  if (url.pathname === '/api/symbols') return { symbols: Object.keys(options.candles ?? {}) }
  if (url.pathname === '/api/data/ticker') {
    const symbol = url.searchParams.get('symbol') ?? ''
    const exchange = url.searchParams.get('exchange') ?? ''
    const quote = options.tickers?.[`${symbol}@${exchange}`]
    if (!quote) return undefined
    return { symbol, exchange, last: quote.last, ts: quote.ts }
  }
  if (url.pathname.startsWith('/api/candles/')) {
    const symbol = decodeURIComponent(url.pathname.slice('/api/candles/'.length))
    const bars = options.candles?.[symbol]
    if (!bars) return undefined
    return {
      symbol,
      snapshot_id: null,
      bars,
            provenance: {
        symbol,
        source: 'ccxt:binance',
        timeframe: '1D',
        snapshot_id: null,
        receipt_id: null,
        knowledge_cutoff: null,
        quality_status: 'qualified',
      },
    }
  }
  if (url.pathname.startsWith('/api/overlays/')) {
    // A deterministic stand-in for `alpha chart overlays`: one line per requested indicator with
    // the first bar as warm-up, one confirmed swing low when swings are asked for.
    const symbol = decodeURIComponent(url.pathname.slice('/api/overlays/'.length))
    const bars = options.candles?.[symbol]
    if (!bars) return undefined
    options.capturedOverlays?.(url.search)
    const t = bars.map((row) => row.t)
    const indicators = []
    for (const id of url.searchParams.getAll('indicator')) {
      const result = studySeries(id, bars)
      if ('refusal' in result) return new Refusal(result.refusal)
      indicators.push(...result.series)
    }
    const annotations = url.searchParams.getAll('pattern').includes('swings')
      ? [
          {
            annotation_id: 1,
            decision_sequence_id: null,
            kind: 'marker',
            label: 'Swing low',
            unit: 'price',
            reason: 'fractal L=5; knowable from bar 1',
            anchors: [{ anchor_index: 0, ts: t[0], value: bars[0].l }],
          },
        ]
      : []
    return {
      symbol,
      snapshot_id: null,
      authority: 'none',
      provenance: {
        source: 'ccxt:binance',
        venue: 'binance',
        timeframe: '1D',
        snapshot_id: null,
        provenance_sha256: null,
        receipt_id: null,
        knowledge_cutoff: null,
        quality_status: 'qualified',
      },
      t,
      indicators,
      annotations,
    }
  }
  if (url.pathname === '/api/rules' && route.request().method() === 'GET') {
    return { rules: options.rules ?? [], authority: 'none' }
  }
  if (url.pathname === '/api/strategies' || url.pathname === '/api/commands') return []
  if (url.pathname === '/api/providers') return []
  if (url.pathname === '/api/recent-runs') return { total: 0, items: [] }
  if (url.pathname === '/api/ideas') return { cards: [], total: 0, truncated: false }
  if (url.pathname === '/api/market/overview') return { store: '1D', available_stores: ['1D'], bar_unit: 'day', window: 90, limit: 15, assets_in_store: 0, assets_scanned: 0, scan_cap: 200, bars_cap: 400, eligible_assets: 0, data_to: null, assets: [], too_few_bars: [], unreadable: [], generated_at: '2026-11-19T10:00:00+00:00' }
  if (url.pathname === '/api/follow/today') return { as_of: '2026-11-20T01:00:00+00:00', paper: true, followed: 0, behind: 0, markets: [], groups: [], rows: [], notice: 'Paper only. Forward use; not research. Not advice.' }
  if (url.pathname === '/api/jobs') return options.jobs ?? []
  if (url.pathname === '/api/ml/experiments') return EMPTY_PAGE
  if (url.pathname === '/api/ml/experiments/preflight') {
    return {
      schema_version: 1,
      experiment_id: null,
      snapshot_id: null,
      universe_count: 0,
      aligned_sessions: 0,
      active_job_id: null,
      ready: false,
      checks: [
        {
          check_id: 'experiment',
          state: 'blocked',
          message: 'No current immutable experiment is selected.',
          recovery_action: 'Create or select an experiment in Development Center.',
        },
      ],
    }
  }
  if (url.pathname === '/api/ml/capabilities') {
    return { schema_version: 1, qlib_version: '0.9.7', backends: [
      { name: 'lightgbm', status: 'available', reason: null, versions: { pyqlib: '0.9.7' } },
      { name: 'linear', status: 'available', reason: null, versions: { pyqlib: '0.9.7' } },
      { name: 'double_ensemble', status: 'available', reason: null, versions: { pyqlib: '0.9.7' } },
      { name: 'catboost', status: 'missing_dependency', reason: 'catboost is not installed', versions: {} },
      { name: 'xgboost', status: 'incompatible_dependency', reason: 'unsupported xgboost version', versions: {} },
    ] }
  }
  if (url.pathname === '/api/ml/status') {
    return {
      available: true,
      worker_ready: true,
      active_job_id: null,
      concurrency_limit: 1,
      min_symbols: 20,
      min_aligned_sessions: 756,
      isolation: 'separate locked worker',
      message: null,
    }
  }
  throw new Error(`unmocked API request: ${route.request().method()} ${url.pathname}`)
}

export async function preparePage(page: Page, options: MockOptions = {}): Promise<void> {
  await page.addInitScript(([initialSymbol, settings]: [string | null, Record<string, unknown> | null]) => {
    localStorage.clear()
    localStorage.setItem('alpha.workflow.context', JSON.stringify({ symbol: initialSymbol }))
    // The fixtures are crypto pairs: start on the Crypto market unless a test chooses another.
    localStorage.setItem('alpha.settings', JSON.stringify({ profile: 'crypto', ...(settings ?? {}), profileChosen: true }))

    class DeterministicEventSource extends EventTarget {
      static readonly CONNECTING = 0
      static readonly OPEN = 1
      static readonly CLOSED = 2
      readonly CONNECTING = 0
      readonly OPEN = 1
      readonly CLOSED = 2
      readonly url: string
      readonly withCredentials = false
      readyState = DeterministicEventSource.OPEN
      onopen: ((event: Event) => void) | null = null
      onmessage: ((event: MessageEvent) => void) | null = null
      onerror: ((event: Event) => void) | null = null

      constructor(url: string | URL) {
        super()
        this.url = String(url)
        // Tests push server events through this handle (`window.__alphaStream`).
        ;(window as unknown as { __alphaStream: EventTarget }).__alphaStream = this
        queueMicrotask(() => {
          this.dispatchEvent(new MessageEvent('snapshot', { data: '{"jobs_running":0}' }))
        })
      }

      close(): void {
        this.readyState = DeterministicEventSource.CLOSED
      }
    }

    Object.defineProperty(window, 'EventSource', {
      configurable: true,
      value: DeterministicEventSource,
    })

    class DeterministicAssertionResponse {
      readonly authenticatorData = new Uint8Array([1, 2, 3]).buffer
      readonly clientDataJSON = new Uint8Array([4, 5, 6]).buffer
      readonly signature = new Uint8Array([7, 8, 9]).buffer
      readonly userHandle = null
    }

    class DeterministicPublicKeyCredential {
      readonly id = 'test-owner-credential'
      readonly type = 'public-key'
      readonly rawId = new Uint8Array([10, 11, 12]).buffer
      readonly authenticatorAttachment = 'platform'
      readonly response = new DeterministicAssertionResponse()
      getClientExtensionResults(): AuthenticationExtensionsClientOutputs {
        return {}
      }
    }

    Object.defineProperty(window, 'AuthenticatorAssertionResponse', {
      configurable: true,
      value: DeterministicAssertionResponse,
    })
    Object.defineProperty(window, 'PublicKeyCredential', {
      configurable: true,
      value: DeterministicPublicKeyCredential,
    })
    Object.defineProperty(navigator, 'credentials', {
      configurable: true,
      value: {
        get: async () => new DeterministicPublicKeyCredential(),
      },
    })
  }, [options.initialSymbol === undefined ? 'XRP/USDT' : options.initialSymbol, options.settings ?? null] as [string | null, Record<string, unknown> | null])

  await page.route('**/*', async (route) => {
    const url = new URL(route.request().url())
    if (!['127.0.0.1', 'localhost'].includes(url.hostname)) {
      await route.abort('blockedbyclient')
      return
    }
    await route.continue()
  })
  await page.route('**/api/**', async (route) => {
    const url = new URL(route.request().url())
    if (url.pathname.endsWith(`/figures/${FIGURE_ITEM.figure_id}/image`)) {
      await route.fulfill({
        status: 200,
        contentType: url.searchParams.get('fmt') === 'png' ? 'image/png' : 'image/svg+xml',
        body: FIGURE_SVG,
      })
      return
    }
    const body = responseFor(route, options)
    if (body instanceof Refusal) {
      await route.fulfill({ status: 400, contentType: 'application/json', body: JSON.stringify({ schema_version: 1, code: 'bad_request', message: `Invalid value: ${body.detail}`, recovery_action: 'Review the request and try again.', field_errors: [], request_id: 'test' }) })
      return
    }
    await route.fulfill({
      status: body === undefined ? 404 : 200,
      contentType: 'application/json',
      body: JSON.stringify(body === undefined ? { detail: `No test fixture for ${url.pathname}` } : body),
    })
  })

  await page.goto('/#page=overview')
  await expect(page.getByRole('region', { name: 'Recent tests', exact: true })).toBeVisible()
}

export async function expectReleaseAccessibility(page: Page): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22a', 'wcag22aa'])
    .analyze()
  const blocking = results.violations.filter(
    (violation) => violation.impact === 'serious' || violation.impact === 'critical',
  )
  expect(blocking, JSON.stringify(blocking, null, 2)).toEqual([])
}

export function registerLifecycleTests(): void {
test('a store change outside the browser refreshes the panel watching its area', async ({ page }) => {
  await preparePage(page, {
    jobs: [
      {
        job_id: 'job-pull-1',
        run_type: null,
        command: 'data pull XRP/USDT --source ccxt --exchange binance --start 2019-01-01',
        command_path: 'data pull',
        kind: 'data',
        status: 'done',
        created_at: Date.now() / 1_000 - 60,
        finished_at: Date.now() / 1_000 - 52,
        elapsed_seconds: 8,
        current_step: 'complete',
        progress_mode: 'exact',
        progress_fraction: 1,
        eta_seconds: null,
        eta_sample_count: 0,
        run_id: null,
        session_id: null,
        returncode: 0,
        n_lines: 3,
      },
      {
        job_id: 'job-bt-1',
        run_type: 'runs',
        command: 'backtest run SPY --strategy ma_crossover',
        command_path: 'backtest run',
        kind: 'backtest',
        status: 'done',
        created_at: Date.now() / 1_000 - 30,
        finished_at: Date.now() / 1_000 - 20,
        elapsed_seconds: 10,
        current_step: 'complete',
        progress_mode: 'exact',
        progress_fraction: 1,
        eta_seconds: null,
        eta_sample_count: 0,
        run_id: 'abcdefabcdefabcd',
        session_id: null,
        returncode: 0,
        n_lines: 3,
      },
    ],
  })
  await openDocument(page, 'Jobs')
  // Data pulls is the jobs table filtered to data work.
  await openTask(page, 'Operations', 'Data jobs')
  await expect(page.getByRole('row').filter({ hasText: 'data pull XRP/USDT' })).toHaveCount(1)
  await expect(page.getByRole('row').filter({ hasText: 'backtest run SPY' })).toHaveCount(0)
})

test('Data Manager Snapshots tab lists snapshots and Verify runs a data job', async ({ page }) => {
  const posts: Array<{ path: string; body: Record<string, unknown> }> = []
  await preparePage(page, {
    extraGet: {
      '/api/data/snapshots': {
        snapshots: [
          {
            snapshot_id: 'snap1',
            created_at: '2026-01-01T00:00:00+00:00',
            source: 'tiingo',
            adapter_version: '1',
            parser_version: '1',
            symbols: ['AAPL'],
            manifest_sha256: 'a'.repeat(64),
          },
        ],
      },
    },
    capturedPost: (path, body) => {
      posts.push({ path, body })
      if (path === '/api/jobs') return { job_id: 'job-verify-1', status: 'running' }
      return undefined
    },
  })
  await openTask(page, 'Data & Assets', 'Data downloads')
  const dock = page.locator('.workflow-panel')
  await dock.getByRole('tablist', { name: 'Data Manager sections' }).getByRole('tab', { name: 'Snapshots' }).click()
  const row = page.getByRole('table', { name: 'Snapshots' }).getByRole('row').filter({ hasText: 'snap1' })
  await expect(row).toContainText('tiingo')
  await row.getByRole('button', { name: 'Verify' }).click()
  await expect(page.getByText(/verify snap1 started as job job-verify-1/)).toBeVisible()
  expect(posts).toEqual([{ path: '/api/jobs', body: { command: 'data', args: 'verify snap1' } }])
})

}

/** Open the Settings page (display preferences) from the View menu. */
export async function openSettings(page: Page): Promise<void> {
  await page.getByRole('menuitem', { name: 'View', exact: true }).click()
  await page.getByRole('menuitem', { name: 'Settings', exact: true }).click()
  await expect(page.getByLabel('Explanations', { exact: true })).toBeVisible()
}

export async function openTask(page: Page, section: string, task: string): Promise<void> {
  await page.getByRole('menuitem', { name: 'View', exact: true }).click()
  await page.getByRole('menuitem', { name: `${section} › ${task}`, exact: true }).click()
}

export async function openDeskTool(page: Page, name: string): Promise<void> {
  const options = page.locator('details').filter({ has: page.locator('summary').filter({ hasText: /^Docks$/ }) })
  if (await options.getAttribute('open') === null) await page.getByText('Docks', { exact: true }).click()
  await page.getByRole('button', { name, exact: true }).click()
  await page.getByText('Docks', { exact: true }).click()
}
