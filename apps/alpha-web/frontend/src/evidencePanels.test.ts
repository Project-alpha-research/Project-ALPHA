import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const MARKER = 'Hover and selection tint the row with --accent-soft'
const srcDir = fileURLToPath(new URL('.', import.meta.url))
const indexPath = fileURLToPath(new URL('./index.css', import.meta.url))
const panelsPath = fileURLToPath(new URL('./evidencePanels.css', import.meta.url))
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

const importsPanels = /import\s+['"][^'"]*evidencePanels\.css['"]/

describe('evidence panels stylesheet split', () => {
  it('moves the evidence panels block out of index.css into evidencePanels.css', () => {
    expect(existsSync(panelsPath)).toBe(true)
    const panels = read(panelsPath)
    expect(panels.trimStart().startsWith('/*')).toBe(true)
    expect(panels).toContain(MARKER)
    const index = read(indexPath)
    expect(index).not.toContain(MARKER)
    for (const selector of ['.trace-inspector', '.kronos-main-grid', '.trade-row', '.risk-provenance']) {
      expect(panels).toContain(selector)
      expect(index).not.toContain(selector)
    }
  })

  it('keeps the 1280px and 900px evidence rules inside evidencePanels.css', () => {
    const panels = read(panelsPath)
    expect(panels).toContain('@media (max-width: 1280px)')
    expect(panels).toContain('@media (max-width: 900px)')
  })

  it('main.tsx loads evidencePanels.css directly after index.css, runDetail.css, runDetailTabs.css and workstationDesks.css', () => {
    const lines = read(mainPath).split('\n').map((line) => line.trim())
    const at = lines.findIndex((line) => /^import ['"]\.\/index\.css['"];?$/.test(line))
    expect(at).toBeGreaterThanOrEqual(0)
    expect(lines[at + 1]).toMatch(/^import ['"]\.\/runDetail\.css['"];?$/)
    expect(lines[at + 2]).toMatch(/^import ['"]\.\/runDetailTabs\.css['"];?$/)
    expect(lines[at + 3]).toMatch(/^import ['"]\.\/workstationDesks\.css['"];?$/)
    expect(lines[at + 4]).toMatch(/^import ['"]\.\/evidencePanels\.css['"];?$/)
  })

  it('the e2e harness page loads evidencePanels.css directly after index.css, runDetail.css, runDetailTabs.css and workstationDesks.css', () => {
    const lines = read(harnessPath).split('\n').map((line) => line.trim())
    const at = lines.findIndex((line) => /^import ['"]\.\.\/src\/index\.css['"];?$/.test(line))
    expect(at).toBeGreaterThanOrEqual(0)
    expect(lines[at + 1]).toMatch(/^import ['"]\.\.\/src\/runDetail\.css['"];?$/)
    expect(lines[at + 2]).toMatch(/^import ['"]\.\.\/src\/runDetailTabs\.css['"];?$/)
    expect(lines[at + 3]).toMatch(/^import ['"]\.\.\/src\/workstationDesks\.css['"];?$/)
    expect(lines[at + 4]).toMatch(/^import ['"]\.\.\/src\/evidencePanels\.css['"];?$/)
  })

  it('index.css keeps the three palette blocks', () => {
    const css = read(indexPath)
    for (const theme of ['light', 'dim', 'dark']) {
      expect(css).toContain(`[data-theme="${theme}"]`)
    }
  })

  it('no component imports evidencePanels.css', () => {
    const offenders = sourceFiles(srcDir).filter((file) => {
      if (file === mainPath || file.endsWith('evidencePanels.test.ts')) return false
      return importsPanels.test(read(file))
    })
    expect(offenders).toEqual([])
  })
})
