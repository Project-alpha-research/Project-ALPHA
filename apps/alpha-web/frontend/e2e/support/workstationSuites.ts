import { expect, test } from '@playwright/test'
import { HEAVY_LIBRARY_RUN, LIBRARY_RUN } from './recordFixtures'
import { HEAVY_BAR_COUNT, heavyChartBundle } from './chartBundleFixtures'
import {
  backtestLeaf,
  documentTab,
  DOCUMENTS,
  expectReleaseAccessibility,
  openDocument,
  openHeavyPrice,
  openTask,
  preparePage,
  PROJECT_VIEWPORTS,
  switchProfile,
} from './workstationHarness'

export function registerWorkstationTests(): void {
for (const item of DOCUMENTS) {
  test(`${item.title} document renders and clears the accessibility release gate`, async ({
    page,
  }) => {
    await preparePage(page, { candles: { 'XRP/USDT': Array.from({ length: 60 }, (_, index) => ({ t: 1700000000 + index * 86400, o: 100 + index, h: 102 + index, l: 99 + index, c: 101 + index, v: 1000 })) } })
    await openDocument(page, item.title)
    await expect(page.getByText(/panel crashed/i)).toHaveCount(0)
    await expect(page.getByText(/SyntaxError|Unexpected end of JSON/i)).toHaveCount(0)
    if (item.id === 'chart') await expect(page.locator('.count')).toHaveText('60 bars')

    const expectedViewport = PROJECT_VIEWPORTS[test.info().project.name]
    expect(expectedViewport).toBeDefined()
    const viewport = page.viewportSize()
    expect(viewport).toEqual(expectedViewport)
    const shellBounds = await page.locator('.shell').boundingBox()
    expect(shellBounds?.width).toBe(expectedViewport.width)
    expect(shellBounds?.height).toBe(expectedViewport.height)
    // The page itself must never scroll sideways; wide content scrolls inside its own pane.
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      expectedViewport.width,
    )

    await expectReleaseAccessibility(page)
    if (
      test.info().project.name === 'chromium-reference' ||
      test.info().project.name === 'chromium-wide'
    ) {
      await page.evaluate(() => document.fonts.ready)
      try {
        await expect(page.locator('.shell')).toHaveScreenshot(`${item.id}-document.png`, {
          animations: 'disabled',
          caret: 'hide',
          maxDiffPixelRatio: 0.02,
        })
      } catch (error) {
        const layout = await page.evaluate(() => {
          const bounds = (element: Element) => {
            const rect = element.getBoundingClientRect()
            const style = getComputedStyle(element)
            return {
              tag: element.tagName,
              className: typeof element.className === 'string' ? element.className : '',
              left: rect.left,
              top: rect.top,
              width: rect.width,
              height: rect.height,
              clientWidth: (element as HTMLElement).clientWidth,
              clientHeight: (element as HTMLElement).clientHeight,
              cssWidth: style.width,
              cssHeight: style.height,
              overflow: `${style.overflowX}/${style.overflowY}`,
            }
          }
          return {
            viewport: { width: innerWidth, height: innerHeight, devicePixelRatio },
            shell: document.querySelector('.shell') && bounds(document.querySelector('.shell')!),
            priceChartWrap: [...document.querySelectorAll('.price-chart-canvas-wrap')].map(bounds),
            technicalHosts: [...document.querySelectorAll('.technical-host')].map(bounds),
            bokehRoots: [...document.querySelectorAll('.bk-root')].map(bounds),
            canvases: [...document.querySelectorAll('.technical-host canvas')].map(canvas => ({
              ...bounds(canvas),
              bitmapWidth: (canvas as HTMLCanvasElement).width,
              bitmapHeight: (canvas as HTMLCanvasElement).height,
            })),
          }
        })
        throw new Error(`${error instanceof Error ? error.message : String(error)}\nChart screenshot layout: ${JSON.stringify(layout)}`)
      }
    }
  })
}

test('classic menus and document tabs are keyboard operable', async ({ page }) => {
  await preparePage(page)
  const view = page.getByRole('menuitem', { name: 'View', exact: true })
  await view.focus(); await page.keyboard.press('ArrowDown')
  await page.getByRole('menuitem', { name: 'Data & Assets › Price', exact: true }).focus()
  await page.keyboard.press('Enter')
  const chart = page.getByRole('tab', { name: 'Price', exact: true })
  await expect(chart).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('F1')
  await expect(page.getByPlaceholder('Open a document, a run, or a symbol…')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByPlaceholder('Open a document, a run, or a symbol…')).toHaveCount(0)
})

test('the Navigator lists backtests by display name and opens a report document', async ({ page }) => {
  await preparePage(page, { runs: [LIBRARY_RUN] })
  await openTask(page, 'Results', 'Run library')
  const navigator = page.getByRole('tree', { name: 'Navigator' })
  await expect(navigator).toBeVisible()
  await openTask(page, 'Results', 'Run library')
  const leaf = backtestLeaf(page, LIBRARY_RUN.display_name)
  await expect(leaf.locator('.tree-leaf-label')).toHaveText(LIBRARY_RUN.display_name)
  await expect(leaf.locator('.tree-leaf-sub')).toHaveText(LIBRARY_RUN.run_id.slice(0, 8))
  await leaf.click()
  // Opening a run adds a report document keyed by the run and makes it active.
  await expect(documentTab(page, LIBRARY_RUN.display_name)).toHaveAttribute('aria-selected', 'true')
  await expect(page).toHaveURL(new RegExp(`run=${LIBRARY_RUN.run_id}`))
})

test('both profiles filter market tasks without sending a profile', async ({ page }) => {
  await preparePage(page)
  const requests: string[] = []
  page.on('request', request => requests.push(`${request.url()} ${request.postData() ?? ''}`))
  await openTask(page, 'Data & Assets', 'Data downloads')
  await switchProfile(page, 'equities')
  await page.getByRole('menuitem', { name: 'View', exact: true }).click()
  await expect(page.getByRole('menuitem', { name: 'Data & Assets › Funding', exact: true })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('combobox', { name: 'Download asset' })).toHaveValue('SPY')
  await switchProfile(page, 'crypto')
  await page.getByRole('menuitem', { name: 'View', exact: true }).click()
  await expect(page.getByRole('menuitem', { name: 'Data & Assets › Funding', exact: true })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('combobox', { name: 'Download asset' })).toHaveValue('BTC/USDT')
  expect(requests.filter(entry => /profile/i.test(entry))).toEqual([])
})

test('the status bar shows the market, the clock and the hovered bar only', async ({ page }) => {
  await preparePage(page)
  const bar = page.getByRole('contentinfo', { name: 'Status bar' })
  await expect(bar.locator('.status-segment--help')).toHaveText('For Help, press F1')
  await expect(bar.locator('.status-segment--profile')).toHaveText('Market: Crypto')
  await expect(bar.locator('.status-segment--clock')).toHaveText(/\d{1,2} [A-Z][a-z]{2} \d{4}, \d{2}:\d{2} UTC/)
  await expect(bar.locator('.status-segment--ohlc')).toHaveText('O: — H: — L: — C: — V: —')
  await expect(bar.locator('.status-segment--bars')).toHaveText(/\d+ \/ \d+ bars/)
  await expect(bar.locator('.status-segment--ssd, .status-segment--paper, .status-segment--providers')).toHaveCount(0)
})

test('Insert › Indicators draws CLI-computed overlays and chart windows tile', async ({ page }) => {
  const bar = (t: number, c: number) => ({ t, o: c, h: c + 1, l: c - 1, c, v: 1 })
  const overlayQueries: string[] = []
  await preparePage(page, {
    candles: {
      // 25 bars: the stand-in refuses a study longer than the window, exactly like the CLI.
      'XRP/USDT': Array.from({ length: 25 }, (_, i) => bar(1_700_000_000 + i * 86_400, 100 + (i % 7))),
    },
    capturedOverlays: (query) => overlayQueries.push(query),
    // An owner who cleared the default studies template: nothing selected.
    settings: { chartTemplate: 1, overlays: { crypto: { indicators: [], patterns: [] } } },
  })
  await openDocument(page, 'Chart')
  const price = page.getByRole('region', { name: 'Price' })
  await expect(price.locator('.count')).toHaveText('25 bars')
  // Nothing selected: the chart asks the CLI for nothing.
  await expect(price.getByRole('button', { name: 'Indicators…', exact: true })).toBeVisible()
  expect(overlayQueries).toEqual([])
  // Insert › Indicators… opens the dialog; a typo never reaches the CLI.
  await page.getByRole('menuitem', { name: 'Insert', exact: true }).click()
  await page.getByRole('menuitem', { name: 'Indicators…', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Indicators' })
  await dialog.getByLabel('Custom indicator spec').fill('foo:1')
  await dialog.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(dialog.getByRole('alert')).toContainText('unknown indicator "foo"')
  await dialog.getByRole('checkbox', { name: 'SMA 20 sma:20', exact: true }).check()
  await dialog.getByRole('checkbox', { name: /Swing highs/ }).check()
  await dialog.getByRole('button', { name: 'Done', exact: true }).click()
  await expect(dialog).toHaveCount(0)
  // The chart re-requested overlays for exactly that selection and draws what came back.
  await expect(price.getByRole('button', { name: 'Indicators… (2)', exact: true })).toBeVisible()
  await expect(price.locator('.overlay-legend')).toHaveText(
    'OVERLAYS · SMA 20 · 1 swings · computed by alpha chart overlays',
  )
  expect(overlayQueries.at(-1)).toBe('?indicator=sma%3A20&pattern=swings')
  await page.getByRole('button', { name: 'Duplicate panel primary', exact: true }).click()
  await expect(page.locator('.analytical-panel:not([data-panel-id=primary])')).toHaveCount(1)
  await expect(page.getByRole('region', { name: 'Price' })).toHaveCount(2)
})

test('Market Watch reads red/green and never invents a price', async ({ page }) => {
  const bar = (t: number, c: number) => ({ t, o: c, h: c, l: c, c, v: 1 })
  await preparePage(page, {
    candles: { 'BTC/USDT': [bar(1_700_000_000, 100), bar(1_700_086_400, 110)], 'ETH/USDT': [bar(1_700_000_000, 50), bar(1_700_086_400, 45)] },
  })
  await openTask(page, 'Data & Assets', 'Price')
  const table = page.getByRole('table', { name: 'Market Watch' })
  // One row per stored pair on one venue, using its exact symbol and last bar date.
  const btc = table.getByRole('row').filter({ hasText: 'BTC/USDT' })
  await expect(btc.getByRole('cell').nth(1)).toHaveText('Binance')
  await expect(btc.getByRole('cell').nth(3)).toHaveText('+10.00%')
  await expect(btc.getByRole('cell').nth(4)).toHaveAttribute('title', 'last stored bar 2023-11-15')
  await expect(btc).toHaveClass(/tone-up/)
  await expect(btc).toHaveClass(/stale/)
  const eth = table.getByRole('row').filter({ hasText: 'ETH/USDT' })
  await expect(eth.getByRole('cell').nth(3)).toHaveText('-10.00%')
  await expect(eth).toHaveClass(/tone-down/)
  const sol = table.getByRole('row').filter({ hasText: 'SOL/USDT' })
  await expect(sol).toHaveCount(0)
  // Details lists every stored quote of the selected base asset with its venue.
  await btc.getByRole('button', { name: 'BTC/USDT' }).click()
  await page.getByRole('tab', { name: 'Details', exact: true }).click()
  const related = page.getByRole('table', { name: 'Stored quotes for the selected asset' })
  await expect(related.getByRole('row').filter({ hasText: 'BTC/USDT' }).getByRole('cell').nth(1)).toHaveText('Binance')
  await page.getByRole('tab', { name: 'Symbols', exact: true }).click()
  // The add row opens the Data Manager on its symbol field.
  await table.getByRole('button', { name: '+ click to add…' }).click()
  await expect(page.locator('#data-manager-symbol')).toBeFocused()
})

test('Market Watch Live is opt-in, quotes each pair from its own venue, and falls back honestly', async ({ page }) => {
  const bar = (t: number, c: number) => ({ t, o: c, h: c, l: c, c, v: 1 })
  const tickerRequests: string[] = []
  page.on('request', (request) => {
    if (request.url().includes('/api/data/ticker')) tickerRequests.push(request.url())
  })
  await preparePage(page, {
    candles: { 'BTC/USDT': [bar(1_700_000_000, 100), bar(1_700_086_400, 110)], 'ETH/USDT': [bar(1_700_000_000, 50), bar(1_700_086_400, 45)] },
    tickers: { 'BTC/USDT@binance': { last: 112.5, ts: '2026-09-03T14:02:11+00:00' } },
  })
  await openTask(page, 'Data & Assets', 'Price')
  const table = page.getByRole('table', { name: 'Market Watch' })
  const btc = table.getByRole('row').filter({ hasText: 'BTC/USDT' })
  await expect(btc.getByRole('cell').nth(4)).toHaveAttribute('title', 'last stored bar 2023-11-15')
  expect(tickerRequests).toEqual([])
  await page.getByRole('checkbox', { name: 'Live' }).check()
  await expect(btc.getByRole('cell').nth(2)).toHaveText('112.5')
  await expect(btc.getByRole('cell').nth(4)).toHaveText('live')
  await expect(btc).not.toHaveClass(/stale/)
  // ETH's venue answered nothing: the stored close and its date stay, dated.
  const eth = table.getByRole('row').filter({ hasText: 'ETH/USDT' })
  await expect(eth.getByRole('cell').nth(2)).toHaveText('45')
  await expect(eth.getByRole('cell').nth(4)).toHaveAttribute('title', 'last stored bar 2023-11-15')
  expect(tickerRequests.every((url) => url.includes('exchange=binance'))).toBe(true)
  expect(tickerRequests.some((url) => url.includes('symbol=BTC%2FUSDT'))).toBe(true)
  await page.getByRole('checkbox', { name: 'Live' }).uncheck()
  await expect(btc.getByRole('cell').nth(4)).toHaveAttribute('title', 'last stored bar 2023-11-15')
})

}

export function registerReferenceTests(): void {
test('@reference-only @perf-budget cold shell and document switch meet workstation latency budgets', async ({ page }) => {
  await preparePage(page)

  const coldShellMs = await page.evaluate(() => performance.now())
  expect(coldShellMs).toBeLessThan(1_500)

  const switchMs = await page.evaluate(async () => {
    const started = performance.now()
    window.location.hash = 'page=data&pane=PriceChart'
    for (let frame = 0; frame < 12; frame += 1) {
      await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()))
      if (document.querySelector('.price-chart-frame, .price-toolbar')) {
        return performance.now() - started
      }
    }
    throw new Error('the Chart document did not render within 12 animation frames')
  })
  expect(switchMs).toBeLessThan(100)
})

test('@reference-only @perf-budget 25k bars and 200 annotations remain interactively responsive', async ({ page }) => {
  test.setTimeout(45_000)
  const bundle = heavyChartBundle()
  await preparePage(page, { chartBundle: bundle, runs: [HEAVY_LIBRARY_RUN] })

  const renderStarted = Date.now()
  await openHeavyPrice(page)

  await expect(page.getByLabel('Price').getByText(`${HEAVY_BAR_COUNT} bars`, { exact: true })).toBeVisible({
    timeout: 12_000,
  })
  const chart = page.locator('.price-chart-canvas-wrap')
  await expect(chart).toBeVisible()
  await page.evaluate(() => new Promise<void>((resolve) => requestAnimationFrame(() => resolve())))
  expect(Date.now() - renderStarted).toBeLessThan(12_000)

  await chart.hover()
  await page.evaluate(() => new Promise<void>((resolve) => requestAnimationFrame(() => resolve())))
  const before = await chart.screenshot()
  const interactionStarted = Date.now()
  await page.mouse.wheel(0, -600)
  await page.evaluate(
    () =>
      new Promise<void>((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
      ),
  )
  const after = await chart.screenshot()

  expect(after.equals(before)).toBe(false)
  expect(Date.now() - interactionStarted).toBeLessThan(2_000)

  const cadence = await chart.evaluate(async (element) => {
    const measure = async (interactive: boolean) => {
      const intervals: number[] = []
      let previous = performance.now()
      for (let frame = 0; frame < 60; frame += 1) {
        await new Promise<void>((resolve) =>
          requestAnimationFrame((timestamp) => {
            intervals.push(timestamp - previous)
            previous = timestamp
            if (interactive) {
              element.dispatchEvent(
                new WheelEvent('wheel', {
                  bubbles: true,
                  cancelable: true,
                  deltaY: frame % 2 ? 24 : -24,
                }),
              )
            }
            resolve()
          }),
        )
      }
      const measured = intervals.slice(1).sort((left, right) => left - right)
      const percentile = (fraction: number): number =>
        measured[Math.min(measured.length - 1, Math.floor(measured.length * fraction))]!
      return {
        medianFrameMs: percentile(0.5),
        p99FrameMs: percentile(0.99),
        overBudgetRatio: measured.filter((interval) => interval > 20).length / measured.length,
      }
    }
    return { baseline: await measure(false), interactive: await measure(true) }
  })
  // A 60 Hz desk has a 16.67 ms frame budget. Headless Chromium on macOS periodically reports
  // 25–27 ms rAF intervals even with no dispatched interaction, so compare chart navigation with
  // an immediately adjacent no-input baseline instead of misclassifying host scheduler jitter.
  expect(cadence.interactive.medianFrameMs).toBeLessThanOrEqual(18)
  expect(cadence.interactive.overBudgetRatio).toBeLessThanOrEqual(
    cadence.baseline.overBudgetRatio + 0.05,
  )
  expect(cadence.interactive.p99FrameMs).toBeLessThanOrEqual(34)
})
}
