import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const MARKER = 'Workstation v4 — the figure report'
const srcDir = fileURLToPath(new URL('.', import.meta.url))
const indexPath = fileURLToPath(new URL('./index.css', import.meta.url))
const reportPath = fileURLToPath(new URL('./figureReport.css', import.meta.url))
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

const importsReport = /import\s+['"][^'"]*figureReport\.css['"]/

describe('figure report stylesheet split', () => {
  it('moves the figure report block out of index.css into figureReport.css', () => {
    expect(existsSync(reportPath)).toBe(true)
    const report = read(reportPath)
    expect(report.trimStart().startsWith('/*')).toBe(true)
    expect(report).toContain(MARKER)
    expect(read(indexPath)).not.toContain(MARKER)
  })

  it('keeps the 900px figure rule inside figureReport.css', () => {
    const report = read(reportPath)
    expect(report).toContain('@media (max-width: 900px)')
    expect(report).toContain('.figure-rail')
  })

  it('main.tsx loads figureReport.css directly after evidencePanels.css, which follows index.css, runDetail.css, runDetailTabs.css and workstationDesks.css', () => {
    const lines = read(mainPath).split('\n').map((line) => line.trim())
    const at = lines.findIndex((line) => /^import ['"]\.\/index\.css['"];?$/.test(line))
    expect(at).toBeGreaterThanOrEqual(0)
    expect(lines[at + 1]).toMatch(/^import ['"]\.\/runDetail\.css['"];?$/)
    expect(lines[at + 2]).toMatch(/^import ['"]\.\/runDetailTabs\.css['"];?$/)
    expect(lines[at + 3]).toMatch(/^import ['"]\.\/workstationDesks\.css['"];?$/)
    expect(lines[at + 4]).toMatch(/^import ['"]\.\/evidencePanels\.css['"];?$/)
    expect(lines[at + 5]).toMatch(/^import ['"]\.\/figureReport\.css['"];?$/)
  })

  it('the e2e harness page loads figureReport.css too', () => {
    const harness = read(harnessPath)
    expect(harness).toMatch(/import ['"]\.\.\/src\/index\.css['"]/)
    expect(harness).toMatch(/import ['"]\.\.\/src\/figureReport\.css['"]/)
  })

  it('index.css keeps the three palette blocks', () => {
    const css = read(indexPath)
    for (const theme of ['light', 'dim', 'dark']) {
      expect(css).toContain(`[data-theme="${theme}"]`)
    }
  })

  it('no component imports figureReport.css', () => {
    const offenders = sourceFiles(srcDir).filter((file) => {
      if (file === mainPath || file.endsWith('figureReport.test.ts')) return false
      return importsReport.test(read(file))
    })
    expect(offenders).toEqual([])
  })
})
