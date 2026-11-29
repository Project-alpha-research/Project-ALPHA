import { expect, test, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import {
  CRYPTO_SNAPSHOT_ID,
  HEAVY_LIBRARY_RUN,
  LIBRARY_RUN,
  RESEARCH_GATE_WATERMARK,
  WATERMARKED_RUN_ITEM,
} from './recordFixtures'
import {
  CAUSAL_START_TS,
  CAUSAL_TRADES,
  causalChartBundle,
  denseCausalChartBundle,
} from './chartBundleFixtures'
import {
  backtestLeaf,
  DOCUMENTS,
  expectReleaseAccessibility,
  openDocument,
  openHeavyPrice,
  openSettings,
  openTask,
  preparePage,
} from './workstationHarness'

export async function cryptoDataCenterJourney(page: Page): Promise<void> {
  await preparePage(page)

  await openDocument(page, 'Funding')
  const center = page.getByRole('region', { name: 'Crypto Data Center' })
  await expect(center.getByText('Select qualified datasets for one exact frozen snapshot.')).toBeVisible()
  await center.getByRole('tab', { name: 'Assets & Contracts', exact: true }).click()
  await expect(center.getByLabel('Dataset family')).toHaveValue('asset_metadata')
  await expect(center.getByLabel('Instrument')).toHaveValue('all')
  await center.getByRole('button', { name: 'Build from latest qualified catalogs', exact: true }).click()
  await expect(center.getByText('FROZEN · 1 contract mappings', { exact: true })).toBeVisible()
  await center.getByRole('button', { name: 'Verify identity map', exact: true }).click()
  await expect(center.getByText('VERIFIED · 1 contract mappings', { exact: true })).toBeVisible()
  await center.getByRole('tab', { name: 'CEX History', exact: true }).click()
  await center.getByLabel('Dataset family').selectOption('comparison_bars')
  await expect(center.getByLabel('Instrument')).toHaveValue('BTC/USD')
  await expect(center.getByLabel('Quote asset')).toHaveValue('USD')
  await expect(center.getByLabel('Market')).toHaveValue('spot')
  await expect(center.getByLabel('Frequency')).toHaveValue('1d')
  await expect(center.getByLabel('Start UTC')).toBeVisible()
  await center.getByRole('tab', { name: 'Derivatives & Funding', exact: true }).click()
  await center.getByLabel('Dataset family').selectOption('derivative_book_snapshots')
  await expect(center.getByLabel('Market').getByRole('option', { name: 'option' })).toHaveCount(1)
  await expect(center.getByLabel('Start UTC')).toHaveCount(0)
  await center.getByLabel('Dataset family').selectOption('instrument_catalog')
  await expect(center.getByLabel('Market').getByRole('option', { name: 'option' })).toHaveCount(1)
  await center.getByRole('tab', { name: 'Options & Volatility', exact: true }).click()
  await expect(center.getByLabel('Market')).toHaveValue('option')
  await expect(center.getByLabel('Market').getByRole('option')).toHaveCount(1)
  await expect(center.getByText('RECEIPT VERIFIED', { exact: true })).toBeVisible()
  await expect(center.getByLabel('Provider dataset capability')).toContainText(
    'Stored coverage: 2026-08-14T00:00:00+00:00',
  )
  await expect(center.getByText('option quotes · bybit/bybit').first()).toBeVisible()
  await expect(center.getByText('QUARANTINED', { exact: true })).toBeVisible()

  await center.getByRole('button', { name: 'Estimate storage', exact: true }).click()
  await expect(center.getByText(/720 rows · about/)).toBeVisible()
  await center.getByLabel('Frequency').selectOption('5m')
  await expect(center.getByText(/720 rows · about/)).toHaveCount(0)

  await center.getByRole('button', { name: 'Acquire & qualify', exact: true }).click()
  await expect(center.getByText(/Fetching one bounded provider response/)).toBeVisible()
  await expect(center.getByText(/normalized_manifest_id/)).toHaveCount(0)

  await center.getByLabel('Select qualified option_quotes BTC USDT').check()
  await expect(center.getByText('Freeze the 1 selected qualified dataset into a snapshot.')).toBeVisible()
  await center.getByRole('button', { name: 'Freeze selected snapshot', exact: true }).click()
  await expect(center.getByText('Frozen · 1 members', { exact: true })).toBeVisible()
  await center.getByRole('button', { name: 'Verify for research', exact: true }).click()
  await expect(center.getByText('ELIGIBLE', { exact: true })).toBeVisible()
  await expect(center.getByText(new RegExp(CRYPTO_SNAPSHOT_ID))).toBeHidden()

  const qualifiedOption = center.locator('.crypto-dataset').filter({ hasText: 'USDT' }).first()
  await qualifiedOption.getByRole('button', { name: 'Quality', exact: true }).click()
  await expect(center.getByText(/Mechanical quality · BTC · option quotes/)).toBeVisible()
  await center.getByRole('tab', { name: 'Derivatives & Funding', exact: true }).click()
  await center.getByLabel('Select qualified funding BTCUSDT USDT').check()
  await center.getByRole('tab', { name: 'Coverage & Quality', exact: true }).click()
  await expect(center.getByText('EXACT INPUTS READY', { exact: true })).toBeVisible()
  await center.getByRole('button', { name: 'Freeze selected feature', exact: true }).click()
  await expect(center.getByText('FROZEN AND VERIFIED · funding', { exact: true })).toBeVisible()

  await center.getByRole('tab', { name: 'Storage & Jobs', exact: true }).click()
  await expect(center.getByText('READY', { exact: true })).toBeVisible()
  await expect(center.getByText('1.8 TB free of 2.0 TB')).toBeVisible()
  await expect(center.getByText(/\/Volumes\//)).toHaveCount(0)
  await center.getByRole('button', { name: 'Inspect storage inventory', exact: true }).click()
  await expect(center.getByText(/6 manifests · 1 snapshots · 0 staged downloads/)).toBeVisible()
  await center.getByRole('button', { name: 'Verify all immutable data', exact: true }).click()
  await expect(center.getByText(/6 manifests and 1 snapshots re-hashed/)).toBeVisible()
  await center.getByRole('button', { name: 'Review cache cleanup', exact: true }).click()
  await expect(center.getByText('CONFIRM CACHE CLEANUP', { exact: true })).toBeVisible()
  await center.getByRole('button', { name: 'Confirm clean removable cache', exact: true }).click()
  await expect(center.getByText('CACHE CLEANED', { exact: true })).toBeVisible()
  await expect(center.getByText(/immutable artifacts removed: 0/)).toBeVisible()

  const overflow = await page.locator('.research-data-explorer').evaluate(
    (element) => element.scrollWidth - element.clientWidth,
  )
  expect(overflow).toBe(0)
  await expectReleaseAccessibility(page)
}

export function registerWorkstationFeatureTests(): void {
test('running jobs expose exact runtime, bounded ETA, progress, and live output', async ({ page }) => {
  await preparePage(page, {
    jobs: [
      {
        job_id: 'job-progress-fixture',
        command: 'forecast eval AMZN --horizon 21',
        command_path: 'forecast eval',
        kind: 'forecast',
        status: 'running',
        created_at: Date.now() / 1_000 - 120,
        finished_at: null,
        elapsed_seconds: 120,
        current_step: 'Evaluating rolling forecast origin 8 of 20',
        progress_mode: 'estimated',
        progress_fraction: 0.4,
        eta_seconds: 180,
        eta_sample_count: 3,
        run_id: null,
        session_id: null,
        returncode: null,
        n_lines: 14,
      },
    ],
  })
  // Jobs sit in the Toolbox under every document; its tab expands the collapsed strip.
  await openDocument(page, 'Jobs')

  const row = page.getByRole('row').filter({ hasText: 'forecast eval AMZN' })
  const cells = row.getByRole('cell')
  await expect(cells.nth(3)).toHaveText(/2m 0\ds/) // Elapsed
  await expect(cells.nth(4)).toHaveText('~3 min') // ETA
  await expect(cells.nth(6)).toHaveText('Evaluating rolling forecast origin 8 of 20') // Now
  const progress = page.getByRole('progressbar', { name: 'Job forecast eval progress' })
  await expect(progress).toHaveAttribute('aria-valuenow', /4\d/)
  await page.getByRole('button', { name: 'live log' }).click()
  await expect(page.getByText(/Waiting for process output/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'hide log' })).toBeVisible()
  await expectReleaseAccessibility(page)
})

test('a failed job row shows the CLI error message, never a box border', async ({ page }) => {
  const message = 'No data for XRP/USDT on binance before 2018-05-04 (first listed). Start there? (--start 2018-05-04)'
  await preparePage(page, {
    jobs: [
      {
        job_id: 'job-failed-fixture',
        command: 'data pull XRP/USDT --source ccxt --exchange binance --start 2015-01-01 --end 2026-06-30',
        command_path: 'data pull',
        kind: null,
        status: 'failed',
        created_at: Date.now() / 1_000 - 30,
        finished_at: Date.now() / 1_000 - 20,
        elapsed_seconds: 10,
        current_step: message,
        progress_mode: 'terminal',
        progress_fraction: null,
        eta_seconds: null,
        eta_sample_count: 0,
        run_id: null,
        session_id: null,
        returncode: 2,
        n_lines: 3,
      },
    ],
  })
  await openDocument(page, 'Jobs')
  const row = page.getByRole('row').filter({ hasText: 'data pull XRP/USDT' })
  await expect(row.getByRole('cell').nth(6)).toHaveText(message)
  await expect(page.getByTitle(message)).toBeVisible()
  await expect(page.getByText(/[─│╭╮╰╯]/)).toHaveCount(0)
  await expectReleaseAccessibility(page)
})

test('causal chart paginates evidence, selects an event, and exports exact OHLCV', async ({ page }) => {
  await preparePage(page, {
    chartBundle: causalChartBundle(),
    trades: CAUSAL_TRADES,
    runs: [HEAVY_LIBRARY_RUN],
  })
  await openHeavyPrice(page)

  await expect(page.getByLabel('Price').getByText('205 bars', { exact: true })).toBeVisible()
  await expect(page.locator('.status-segment--bars')).toHaveText('205 / 205 bars')
  await expect(page.getByText(/1–80 \/ 91 RETURNED EVENTS/)).toBeVisible()
  await expect(page.getByText(/BACKEND PROJECTION TRUNCATED · MORE TRACE EVENTS EXIST/)).toBeVisible()
  await page.getByRole('button', { name: 'Next trace page' }).click()
  await expect(page.getByText(/81–91 \/ 91 RETURNED EVENTS/)).toBeVisible()

  // Selecting a trace event names it and draws its holding period on the chart. The
  // two-way link to the trade blotter is not asserted here: the blotter now lives inside
  // Run Detail on the Results screen, so the two are never on screen together.
  await page.locator('button.trace-event').filter({ hasText: '0091' }).click()
  await expect(page.getByText('trade · #91', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Previous trace page' }).click()
  await page.locator('button.trace-event').first().click()
  await expect(page.getByText('trade · #91', { exact: true })).toHaveCount(0)

  await page.getByText(/OHLCV TABLE AND EXACT CSV/i).click()
  await expect(page.getByText(/1–100 \/ 205 RETURNED BARS/)).toBeVisible()
  await page.getByRole('button', { name: 'Next OHLCV page' }).click()
  await expect(page.getByText(/101–200 \/ 205 RETURNED BARS/)).toBeVisible()

  const downloadEvent = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download exact returned OHLCV CSV' }).click()
  const download = await downloadEvent
  const downloadPath = await download.path()
  expect(downloadPath).not.toBeNull()
  const csv = await readFile(downloadPath!, 'utf8')
  const lines = csv.trimEnd().split('\n')
  expect(lines).toHaveLength(206)
  expect(lines[0]).toBe('timestamp_utc,open,high,low,close,volume')
  expect(lines[1]).toBe('2025-01-01T00:00:00.000Z,100,102,99,101,1000')
  expect(lines.at(-1)).toBe(
    `${new Date((CAUSAL_START_TS + 204 * 86_400) * 1_000).toISOString()},304,306,303,305,1204`,
  )
  await expectReleaseAccessibility(page)
})

test('dense causal chart layers cap visuals without hiding returned evidence', async ({ page }) => {
  await preparePage(page, { chartBundle: denseCausalChartBundle(), runs: [HEAVY_LIBRARY_RUN] })
  await openHeavyPrice(page)

  const executions = page.getByRole('button', { name: 'executions', exact: true })
  const decisions = page.getByRole('button', { name: 'decisions', exact: true })
  const all = page.getByRole('button', { name: 'all', exact: true })
  await expect(executions).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByText('90/180 markers shown', { exact: true })).toBeVisible()
  await decisions.click()
  await expect(decisions).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByText('90/180 markers shown', { exact: true })).toBeVisible()
  await all.click()
  await expect(all).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByText('140/180 markers shown', { exact: true })).toBeVisible()
  await expect(page.getByText(/1–80 \/ 180 RETURNED EVENTS/)).toBeVisible()
})

test('a figure maximises into a dialog with Save PNG, Save SVG, Copy and Esc', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        write: async () => {
          ;(window as unknown as { __copied: boolean }).__copied = true
        },
      },
    })
  })
  await preparePage(page, { runs: [LIBRARY_RUN], figureCatalogue: true })
  // Terse mode: the prose must still be in the DOM, only hidden from sight.
  await openSettings(page)
  await page.getByLabel('Explanations', { exact: true }).selectOption('terse')
  await openTask(page, 'Results', 'Run library')
  await backtestLeaf(page, LIBRARY_RUN.display_name).click()
  await page.getByRole('button', { name: 'Ratios & performance' }).click()
  const card = page.locator('.figure-card')
  await expect(card).toHaveCount(1)
  await expect(card.locator('.figure-explain')).toHaveClass(/sr-only/)
  await expect(card.locator('.figure-explain')).toContainText('In-sample only.')

  const expand = card.getByRole('button', { name: 'Open full screen' })
  await expand.click()
  const dialog = page.getByRole('dialog', { name: 'Equity curve' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('link', { name: 'Save PNG' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(dialog.getByRole('link', { name: 'Save SVG' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(dialog.getByRole('button', { name: 'Copy' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(dialog.getByRole('button', { name: 'Close' })).toBeFocused()
  await page.keyboard.press('Tab')
  // Artboard 3: zoom follows Close; out/fit are disabled until zoomed, so the trap skips them.
  await expect(dialog.getByRole('button', { name: 'Zoom in' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(dialog.getByRole('link', { name: 'Save PNG' })).toBeFocused()
  await expect(dialog).toContainText('(maximised)')
  await expect(dialog).toContainText(`Esc restores · run ${LIBRARY_RUN.run_id.slice(0, 8)} · UTC`)
  await expect(dialog.getByRole('link', { name: 'Save PNG' })).toHaveAttribute(
    'download',
    'abcdef01-equity_curve.png',
  )
  await dialog.getByRole('button', { name: 'Copy' }).click()
  await expect(dialog.getByRole('button', { name: 'Copied' })).toBeVisible()
  expect(await page.evaluate(() => (window as unknown as { __copied?: boolean }).__copied)).toBe(true)
  await expectReleaseAccessibility(page)

  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog', { name: 'Equity curve' })).toHaveCount(0)
  await expect(expand).toBeFocused()

  // Double-clicking the image is the mouse route; Close is the other way out.
  await card.locator('.figure-image').dblclick()
  await expect(page.getByRole('dialog', { name: 'Equity curve' })).toBeVisible()
  await page.getByRole('button', { name: 'Close', exact: true }).click()
  await expect(page.getByRole('dialog', { name: 'Equity curve' })).toHaveCount(0)
  await expect(expand).toBeFocused()
})

test('a figure card shows the plain chart, a toggle for the annotated chart and the long explanation on white', async ({ page }) => {
  await preparePage(page, { runs: [LIBRARY_RUN], figureCatalogue: true })
  await openTask(page, 'Results', 'Run library')
  await backtestLeaf(page, LIBRARY_RUN.display_name).click()
  await page.getByRole('button', { name: 'Ratios & performance' }).click()
  const card = page.locator('.figure-card')
  await expect(card).toHaveCount(1)
  const image = card.locator('.figure-image')
  await expect(image).toHaveAttribute('src', /variant=plain/)
  await expect(card.getByRole('complementary', { name: 'How to read this chart' })).toContainText(
    'The horizontal axis is the date.',
  )
  await expect(card.locator('.figure-surface')).toHaveCSS('background-color', 'rgb(255, 255, 255)')
  await card.getByRole('button', { name: 'Show annotated' }).click()
  await expect(image).toHaveAttribute('src', /variant=annotated/)
  await expect(card.getByRole('button', { name: 'Show plain chart' })).toHaveAttribute('aria-pressed', 'true')
  await card.getByRole('button', { name: 'Show plain chart' }).click()
  await expect(image).toHaveAttribute('src', /variant=plain/)
})

test('Phase 3 acceptance: terminal chrome on every document, no hazard stripe, figures maximise, runs read like a trader', async ({ page }) => {
  await preparePage(page, { runs: [LIBRARY_RUN], figureCatalogue: true })
  for (const item of DOCUMENTS) {
    await openDocument(page, item.title)
    await expect(page.getByRole('menubar', { name: 'Terminal menu' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Symbol, venue and timeframe' })).toBeVisible()
    await expect(item.id === 'chart' ? page.locator('.analytical-workspace') : page.locator('.workflow-panel')).toHaveCount(1)
    await expect(page.locator('.menubar')).toHaveCount(1)
  }
  // The run leaf reads strategy · D1 · symbol · dates, with the id only as a mono sub-line.
  await openTask(page, 'Results', 'Run library')
  const row = backtestLeaf(page, LIBRARY_RUN.display_name)
  await expect(row.locator('.tree-leaf-label')).toHaveText(LIBRARY_RUN.display_name)
  expect(LIBRARY_RUN.display_name).toMatch(/^ma_crossover D1 — SPY · \d{4}-\d{2}-\d{2} → \d{4}-\d{2}-\d{2} · run [0-9a-f]{8}$/)
  // Every figure card opens the overlay.
  await row.click()
  await page.getByRole('button', { name: 'Ratios & performance' }).click()
  const cards = page.locator('.figure-card')
  await expect(cards).toHaveCount(1)
  for (let index = 0; index < (await cards.count()); index += 1) {
    await cards.nth(index).getByRole('button', { name: 'Open full screen' }).click()
    await expect(page.getByRole('dialog', { name: 'Equity curve' })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog', { name: 'Equity curve' })).toHaveCount(0)
  }
  await expectReleaseAccessibility(page)
})

test('the run report is a tree with a summary table and one watermark chip', async ({ page }) => {
  await preparePage(page, { researchGateOverride: true })
  await openTask(page, 'Results', 'Run library')
  await backtestLeaf(page, WATERMARKED_RUN_ITEM.display_name).click()
  const tree = page.getByRole('tree', { name: 'Report sections' })
  await expect(tree).toBeVisible()
  await expect(tree.locator(':scope > li')).toHaveCount(5)
  await expect(page.getByRole('table').filter({ hasText: 'Summary — what this run recorded' })).toBeVisible()
  await expect(page.locator('.run-outcome-summary')).toHaveCount(0)
  await expect(page.locator('.rg-watermark-banner')).toHaveCount(0)
  await expect(page.getByRole('tab', { name: 'Stress test' })).toHaveCount(0)
  await expect(page.locator('.rg-watermark-chip')).toHaveText(RESEARCH_GATE_WATERMARK)
  await expectReleaseAccessibility(page)
})

test('the working documents carry no sandbox banner', async ({ page }) => {
  await preparePage(page)
  for (const title of ['Jobs']) {
    await openDocument(page, title)
    await expect(page.locator('.sandbox-banner')).toHaveCount(0)
  }
})

}
