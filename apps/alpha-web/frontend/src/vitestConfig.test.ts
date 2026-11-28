/// <reference types="node" />
import { existsSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const configUrl = new URL('../vitest.config.ts', import.meta.url)
const config = readFileSync(configUrl, 'utf8')
const frontend = new URL('../', import.meta.url)

function coverageIncludes(): string[] {
  const block = config.match(/coverage:\s*\{[\s\S]*?include:\s*\[([\s\S]*?)\]/)?.[1]
  expect(block).toBeDefined()
  return [...block!.matchAll(/'(src\/[^']+)'/g)].map(m => m[1])
}

describe('vitest coverage list', () => {
  it('names only files that exist', () => {
    const entries = coverageIncludes()
    expect(entries.length).toBeGreaterThan(0)
    const missing = entries
      .filter(entry => !entry.includes('*'))
      .filter(entry => !existsSync(fileURLToPath(new URL(entry, frontend))))
    expect(missing).toEqual([])
  })
})
