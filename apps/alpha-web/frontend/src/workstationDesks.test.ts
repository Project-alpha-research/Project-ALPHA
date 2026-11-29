import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const MARKER = 'Workstation v3: dense command bar, curated desks, native artifact surfaces'
const srcDir = fileURLToPath(new URL('.', import.meta.url))
const indexPath = fileURLToPath(new URL('./index.css', import.meta.url))
const desksPath = fileURLToPath(new URL('./workstationDesks.css', import.meta.url))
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

const importsDesks = /import\s+['"][^'"]*workstationDesks\.css['"]/

describe('workstation desks stylesheet split', () => {
  it('moves the Workstation v3 desks block out of index.css into workstationDesks.css', () => {
    expect(existsSync(desksPath)).toBe(true)
    const desks = read(desksPath)
    expect(desks.split('\n')[0]).toMatch(/^\/\*.*\*\/$/)
    expect(desks).toContain(MARKER)
    const index = read(indexPath)
    expect(index).not.toContain(MARKER)
    for (const selector of [
      '.workbench-notice',
      '.price-evidence-layout',
      '.chart-crosshair-readout',
      '.trace-strip',
      '.trace-seq',
    ]) {
      expect(desks).toContain(selector)
      expect(index).not.toContain(selector)
    }
  })

  it('main.tsx loads workstationDesks.css directly after index.css, runDetail.css and runDetailTabs.css', () => {
    const lines = read(mainPath).split('\n').map((line) => line.trim())
    const at = lines.findIndex((line) => /^import ['"]\.\/index\.css['"];?$/.test(line))
    expect(at).toBeGreaterThanOrEqual(0)
    expect(lines[at + 1]).toMatch(/^import ['"]\.\/runDetail\.css['"];?$/)
    expect(lines[at + 2]).toMatch(/^import ['"]\.\/runDetailTabs\.css['"];?$/)
    expect(lines[at + 3]).toMatch(/^import ['"]\.\/workstationDesks\.css['"];?$/)
  })

  it('the e2e harness page loads workstationDesks.css directly after index.css, runDetail.css and runDetailTabs.css', () => {
    const lines = read(harnessPath).split('\n').map((line) => line.trim())
    const at = lines.findIndex((line) => /^import ['"]\.\.\/src\/index\.css['"];?$/.test(line))
    expect(at).toBeGreaterThanOrEqual(0)
    expect(lines[at + 1]).toMatch(/^import ['"]\.\.\/src\/runDetail\.css['"];?$/)
    expect(lines[at + 2]).toMatch(/^import ['"]\.\.\/src\/runDetailTabs\.css['"];?$/)
    expect(lines[at + 3]).toMatch(/^import ['"]\.\.\/src\/workstationDesks\.css['"];?$/)
  })

  it('index.css keeps the three palette blocks', () => {
    const css = read(indexPath)
    for (const theme of ['light', 'dim', 'dark']) {
      expect(css).toContain(`[data-theme="${theme}"]`)
    }
  })

  it('no component imports workstationDesks.css', () => {
    const offenders = sourceFiles(srcDir).filter((file) => {
      if (file === mainPath || file.endsWith('workstationDesks.test.ts')) return false
      return importsDesks.test(read(file))
    })
    expect(offenders).toEqual([])
  })
})
