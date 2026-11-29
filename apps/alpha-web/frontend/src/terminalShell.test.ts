import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const MARKER = 'Terminal shell (spec 2026-09-01 §4.2)'
const srcDir = fileURLToPath(new URL('.', import.meta.url))
const indexPath = fileURLToPath(new URL('./index.css', import.meta.url))
const shellPath = fileURLToPath(new URL('./terminalShell.css', import.meta.url))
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

const importsShell = /import\s+['"][^'"]*terminalShell\.css['"]/

describe('terminal shell stylesheet split', () => {
  it('moves the terminal shell block out of index.css into terminalShell.css', () => {
    expect(existsSync(shellPath)).toBe(true)
    const shell = read(shellPath)
    expect(shell.trimStart().startsWith('/*')).toBe(true)
    expect(shell).toContain(MARKER)
    expect(read(indexPath)).not.toContain(MARKER)
  })

  it('main.tsx loads terminalShell.css directly after figureReport.css, which follows index.css, runDetail.css, runDetailTabs.css, workstationDesks.css and evidencePanels.css', () => {
    const lines = read(mainPath).split('\n').map((line) => line.trim())
    const at = lines.findIndex((line) => /^import ['"]\.\/figureReport\.css['"];?$/.test(line))
    expect(at).toBeGreaterThanOrEqual(5)
    expect(lines[at - 5]).toMatch(/^import ['"]\.\/index\.css['"];?$/)
    expect(lines[at - 4]).toMatch(/^import ['"]\.\/runDetail\.css['"];?$/)
    expect(lines[at - 3]).toMatch(/^import ['"]\.\/runDetailTabs\.css['"];?$/)
    expect(lines[at - 2]).toMatch(/^import ['"]\.\/workstationDesks\.css['"];?$/)
    expect(lines[at - 1]).toMatch(/^import ['"]\.\/evidencePanels\.css['"];?$/)
    expect(lines[at + 1]).toMatch(/^import ['"]\.\/terminalShell\.css['"];?$/)
  })

  it('the e2e harness page loads terminalShell.css too', () => {
    const harness = read(harnessPath)
    expect(harness).toMatch(/import ['"]\.\.\/src\/index\.css['"]/)
    expect(harness).toMatch(/import ['"]\.\.\/src\/terminalShell\.css['"]/)
  })

  it('index.css keeps the three palette blocks', () => {
    const css = read(indexPath)
    for (const theme of ['light', 'dim', 'dark']) {
      expect(css).toContain(`[data-theme="${theme}"]`)
    }
  })

  it('no component imports terminalShell.css', () => {
    const offenders = sourceFiles(srcDir).filter((file) => {
      if (file === mainPath || file.endsWith('terminalShell.test.ts')) return false
      return importsShell.test(read(file))
    })
    expect(offenders).toEqual([])
  })
})
