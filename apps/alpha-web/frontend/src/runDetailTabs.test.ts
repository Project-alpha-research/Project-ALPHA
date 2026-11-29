import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const MARKER = 'Shell v2: status states, SYM/ASOF controls, toasts, activity feed, jobs'
const KEPT = 'Run Detail v2: tabs, explain cards, medallions, gate viz, suggestions'
const srcDir = fileURLToPath(new URL('.', import.meta.url))
const indexPath = fileURLToPath(new URL('./index.css', import.meta.url))
const tailPath = fileURLToPath(new URL('./runDetailTabs.css', import.meta.url))
const runDetailPath = fileURLToPath(new URL('./runDetail.css', import.meta.url))
const mainPath = fileURLToPath(new URL('./main.tsx', import.meta.url))
const harnessPath = fileURLToPath(
  new URL('../e2e/riskMetricBasisHarness.tsx', import.meta.url),
)

function read(path: string): string {
  return readFileSync(path, 'utf8')
}

function sourceFiles(dir: string): string[] {
  const found: string[] = []
  for (const name of readdirSync(dir)) {
    const full = join(dir, name)
    if (statSync(full).isDirectory()) {
      found.push(...sourceFiles(full))
    } else if (/\.(ts|tsx)$/.test(name)) {
      found.push(full)
    }
  }
  return found
}

const importsTail = /import\s+['"][^'"]*runDetailTabs\.css['"]/

describe('index.css tail stylesheet split', () => {
  it('moves the tail of index.css from the Shell v2 section on into runDetailTabs.css', () => {
    expect(existsSync(tailPath)).toBe(true)
    const tail = read(tailPath)
    expect(tail.split('\n')[0]).toMatch(/^\/\*.*\*\/$/)
    expect(tail).toContain(MARKER)
    const index = read(indexPath)
    expect(index).not.toContain(MARKER)
    for (const selector of [
      '.toasts',
      '.job-progress-track',
      '.jobs-table',
      '.toolbar-search',
      '.provider-card',
      '.sandbox-banner',
      '.paper-blotter-scroll',
    ]) {
      expect(tail).toContain(selector)
      expect(index).not.toContain(selector)
    }
  })

  it('keeps the Run Detail v2 section ending runDetail.css, the file loaded just before runDetailTabs.css', () => {
    const runDetail = read(runDetailPath)
    expect(runDetail).toContain(KEPT)
    expect(runDetail.trimEnd().endsWith('}')).toBe(true)
    expect(read(indexPath)).not.toContain(KEPT)
    expect(read(tailPath)).not.toContain(KEPT)
  })

  it('main.tsx loads runDetailTabs.css directly after index.css and runDetail.css', () => {
    const lines = read(mainPath).split('\n').map((line) => line.trim())
    const at = lines.findIndex((line) => /^import ['"]\.\/index\.css['"];?$/.test(line))
    expect(at).toBeGreaterThanOrEqual(0)
    expect(lines[at + 1]).toMatch(/^import ['"]\.\/runDetail\.css['"];?$/)
    expect(lines[at + 2]).toMatch(/^import ['"]\.\/runDetailTabs\.css['"];?$/)
  })

  it('the e2e harness page loads runDetailTabs.css directly after index.css and runDetail.css', () => {
    const lines = read(harnessPath).split('\n').map((line) => line.trim())
    const at = lines.findIndex((line) => /^import ['"]\.\.\/src\/index\.css['"];?$/.test(line))
    expect(at).toBeGreaterThanOrEqual(0)
    expect(lines[at + 1]).toMatch(/^import ['"]\.\.\/src\/runDetail\.css['"];?$/)
    expect(lines[at + 2]).toMatch(/^import ['"]\.\.\/src\/runDetailTabs\.css['"];?$/)
  })

  it('index.css keeps the three palette blocks', () => {
    const css = read(indexPath)
    for (const theme of ['light', 'dim', 'dark']) {
      expect(css).toContain(`[data-theme="${theme}"]`)
    }
  })

  it('no component imports runDetailTabs.css', () => {
    const offenders = sourceFiles(srcDir).filter((file) => {
      if (file === mainPath || file.endsWith('runDetailTabs.test.ts')) return false
      return importsTail.test(read(file))
    })
    expect(offenders).toEqual([])
  })
})
