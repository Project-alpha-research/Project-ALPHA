import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const MARKER = 'Live job console'
const OPENING = 'Run detail'
const KEPT = 'Strategy Lab / forms'
const srcDir = fileURLToPath(new URL('.', import.meta.url))
const indexPath = fileURLToPath(new URL('./index.css', import.meta.url))
const tailPath = fileURLToPath(new URL('./runDetail.css', import.meta.url))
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

const importsTail = /import\s+['"][^'"]*\/runDetail\.css['"]/

describe('index.css run detail tail stylesheet split', () => {
  it('moves the tail of index.css from the Live job console section on into runDetail.css', () => {
    expect(existsSync(tailPath)).toBe(true)
    const tail = read(tailPath)
    expect(tail.split('\n')[0]).toMatch(/^\/\*.*\*\/$/)
    expect(tail).toContain(MARKER)
    const index = read(indexPath)
    expect(index).not.toContain(MARKER)
    for (const selector of [
      '.console-status',
      '.price-host',
      '.skeleton',
      '.term-tip',
      '.panel-error',
      '.rd-tabs',
      '.explain-card',
    ]) {
      expect(tail).toContain(selector)
      expect(index).not.toContain(selector)
    }
  })

  it('opens runDetail.css with the Run detail and Strategy Lab sections, before Live job console', () => {
    const index = read(indexPath)
    expect(index).not.toContain(OPENING)
    expect(index).not.toContain(KEPT)
    expect(index.trimEnd().endsWith('}')).toBe(true)
    const tail = read(tailPath)
    const lines = tail.split('\n')
    expect(lines[1]).toMatch(/^\/\* =+$/)
    expect(lines[2].trim()).toBe(OPENING)
    const opening = tail.indexOf(OPENING)
    const kept = tail.indexOf(KEPT)
    expect(opening).toBeGreaterThan(0)
    expect(kept).toBeGreaterThan(opening)
    expect(tail.indexOf(MARKER)).toBeGreaterThan(kept)
  })

  it('main.tsx loads runDetail.css directly after index.css', () => {
    const lines = read(mainPath).split('\n').map((line) => line.trim())
    const at = lines.findIndex((line) => /^import ['"]\.\/index\.css['"];?$/.test(line))
    expect(at).toBeGreaterThanOrEqual(0)
    expect(lines[at + 1]).toMatch(/^import ['"]\.\/runDetail\.css['"];?$/)
  })

  it('the e2e harness page loads runDetail.css directly after index.css', () => {
    const lines = read(harnessPath).split('\n').map((line) => line.trim())
    const at = lines.findIndex((line) => /^import ['"]\.\.\/src\/index\.css['"];?$/.test(line))
    expect(at).toBeGreaterThanOrEqual(0)
    expect(lines[at + 1]).toMatch(/^import ['"]\.\.\/src\/runDetail\.css['"];?$/)
  })

  it('index.css keeps the three palette blocks', () => {
    const css = read(indexPath)
    for (const theme of ['light', 'dim', 'dark']) {
      expect(css).toContain(`[data-theme="${theme}"]`)
    }
  })

  it('no component imports runDetail.css', () => {
    const offenders = sourceFiles(srcDir).filter((file) => {
      if (file === mainPath || file.endsWith('runDetail.test.ts')) return false
      return importsTail.test(read(file))
    })
    expect(offenders).toEqual([])
  })
})
