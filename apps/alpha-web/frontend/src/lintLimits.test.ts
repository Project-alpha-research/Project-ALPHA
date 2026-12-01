// The size and complexity limits in .oxlintrc.json, run through the installed oxlint binary.
// Every hit that existed when the limits came in is switched off by one per-file override;
// the last test keeps that list exact, so a file that was fixed must leave it.

import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterAll, describe, expect, it } from 'vitest'

const FRONTEND = fileURLToPath(new URL('..', import.meta.url))
const CONFIG_PATH = join(FRONTEND, '.oxlintrc.json')
const OXLINT = join(FRONTEND, 'node_modules', '.bin', 'oxlint')

interface Override {
  files: string[]
  rules: Record<string, unknown>
}
interface LintConfig {
  plugins: string[]
  rules: Record<string, unknown>
  overrides?: Override[]
}
interface Diagnostic {
  code: string
  filename: string
}

const config = JSON.parse(readFileSync(CONFIG_PATH, 'utf8')) as LintConfig
// Outside the repository, so no override's file glob can match a fixture.
const scratch = mkdtempSync(join(tmpdir(), 'lint-limits-'))
afterAll(() => rmSync(scratch, { recursive: true, force: true }))

// oxlint names a rule "plugin(rule)" in its output; the config names it "plugin/rule".
function ruleName(code: string): string {
  return /\(([^)]+)\)$/.exec(code)?.[1] ?? code
}

function lint(configPath: string, paths: string[]): { status: number | null; diagnostics: Diagnostic[] } {
  const run = spawnSync(OXLINT, ['-c', configPath, '--deny-warnings', '-f', 'json', ...paths], {
    cwd: FRONTEND,
    encoding: 'utf8',
  })
  expect(run.error).toBeUndefined()
  const report = JSON.parse(run.stdout) as { diagnostics: Diagnostic[] }
  return { status: run.status, diagnostics: report.diagnostics }
}

function lintFixture(name: string, source: string): { status: number | null; rules: string[] } {
  const path = join(scratch, name)
  writeFileSync(path, source)
  const { status, diagnostics } = lint(CONFIG_PATH, [path])
  return { status, rules: diagnostics.map((d) => ruleName(d.code)) }
}

const lines = (count: number, line: (i: number) => string): string =>
  Array.from({ length: count }, (_, i) => line(i)).join('\n')

describe('frontend lint limits', () => {
  it('holds the strict limits as errors', () => {
    expect(config.plugins).toEqual(expect.arrayContaining(['react', 'typescript', 'oxc', 'import']))
    expect(config.rules['max-lines']).toEqual(['error', { max: 800 }])
    expect(config.rules['max-lines-per-function']).toEqual(['error', { max: 80 }])
    expect(config.rules.complexity).toEqual(['error', { max: 15 }])
    expect(config.rules['max-params']).toEqual(['error', { max: 8 }])
    expect(config.rules['max-depth']).toEqual(['error', { max: 4 }])
    expect(config.rules['import/no-cycle']).toBe('error')
    expect(config.rules['typescript/no-explicit-any']).toBe('error')
  })

  it.each([
    [
      'max-lines-per-function',
      'long.ts',
      `export function long(x: number): number {\n${lines(90, (i) => `  x = x + ${i}`)}\n  return x\n}\n`,
    ],
    [
      'complexity',
      'branchy.ts',
      `export function branchy(x: number): number {\n${lines(16, (i) => `  if (x === ${i}) return ${i}`)}\n  return -1\n}\n`,
    ],
    [
      'max-params',
      'params.ts',
      `export function params(${lines(9, (i) => `p${i}: number`).replaceAll('\n', ', ')}): number {\n  return p0 + p8\n}\n`,
    ],
    ['max-lines', 'big.ts', `${lines(801, (i) => `export const v${i} = ${i}`)}\n`],
  ])('fails on %s', (rule, name, source) => {
    const { status, rules } = lintFixture(name, source)
    expect(status).not.toBe(0)
    expect(rules).toContain(rule)
  })

  it('passes a small clean file', () => {
    const { status, rules } = lintFixture('clean.ts', 'export const add = (a: number, b: number): number => a + b\n')
    expect(rules).toEqual([])
    expect(status).toBe(0)
  })

  it('passes the real tree with warnings denied', () => {
    const { status, diagnostics } = lint(CONFIG_PATH, [])
    expect(diagnostics).toEqual([])
    expect(status).toBe(0)
  })

  it('lists exactly the hits that the overrides switch off', () => {
    const overrides = config.overrides ?? []
    const listed = overrides.flatMap((override) => {
      const rules = Object.entries(override.rules)
      expect(rules).toHaveLength(1)
      const [rule, severity] = rules[0]
      expect(severity).toBe('off')
      expect(override.files).toEqual([...override.files].sort())
      return override.files.map((file) => `${file} ${rule.split('/').pop()}`)
    })
    const bare = join(scratch, 'no-overrides.json')
    writeFileSync(bare, JSON.stringify({ ...config, overrides: [] }))
    const found = lint(bare, []).diagnostics.map((d) => `${d.filename} ${ruleName(d.code)}`)
    expect(new Set(found).size).toBeGreaterThan(0)
    expect([...new Set(found)].sort()).toEqual([...listed].sort())
  })
})
