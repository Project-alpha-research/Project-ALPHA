import { createElement, type ComponentType } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import * as artifactsModule from './Artifacts'

type AnyProps = Record<string, unknown>

function pickComponent(): ComponentType<AnyProps> {
  const mod = artifactsModule as unknown as Record<string, unknown>
  const candidate = mod.Artifacts ?? mod.default
  if (typeof candidate === 'function') return candidate as ComponentType<AnyProps>
  const found = Object.values(mod).find((value) => typeof value === 'function')
  if (!found) throw new Error('Artifacts.tsx exports no component')
  return found as ComponentType<AnyProps>
}

function manifestWith(metadata: Record<string, unknown>): Record<string, unknown> {
  return {
    run_id: 'run-abc',
    command: 'validate SPY',
    symbol: 'SPY',
    strategy: 'ma_cross',
    metadata: { symbol: 'SPY', strategy: 'ma_cross', ...metadata },
    artifacts: [],
    files: [],
  }
}

function renderReproduce(metadata: Record<string, unknown>): string {
  const Component = pickComponent()
  const props: AnyProps = { manifest: manifestWith(metadata), kind: 'runs', runId: 'run-abc' }
  return renderToStaticMarkup(createElement(Component, props))
}

describe('Artifacts Reproduce box', () => {
  it('a recorded seed is shown in the reproduce command with the byte-for-byte sentence', () => {
    const html = renderReproduce({ seed: 11 })
    expect(html).toContain('Reproduce')
    expect(html).toContain('alpha validate')
    expect(html).toContain('--seed 11')
    expect(html).toContain('byte-for-byte')
  })

  it('a manifest without a seed says the seed was not recorded and claims no byte-for-byte match', () => {
    const html = renderReproduce({})
    expect(html).toContain('Reproduce')
    expect(html).toContain('alpha validate')
    expect(html).toContain('Seed not recorded')
    expect(html).not.toContain('--seed')
    expect(html).not.toContain('byte-for-byte')
  })

  it('a seed that is not a finite integer is treated as not recorded', () => {
    const html = renderReproduce({ seed: 'abc' })
    expect(html).toContain('Seed not recorded')
    expect(html).not.toContain('--seed')
    expect(html).not.toContain('byte-for-byte')
  })
})
