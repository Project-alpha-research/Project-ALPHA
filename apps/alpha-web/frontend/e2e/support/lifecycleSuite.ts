import { expect, test } from '@playwright/test'
import { openDocument, openTask, preparePage } from './workstationHarness'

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
