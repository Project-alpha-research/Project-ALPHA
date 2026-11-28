// Artifacts tab: full reproducibility — every knob that produced this run, the exact re-run
// command, and the embedded quantstats tear sheet.

import { api } from '../../api/client'
import type { ValidateManifest } from '../../explain/types'
import { Section } from './common'
import { asStr } from './commonUtils'

// The seed the run recorded, or null when the manifest has no finite integer seed.
function recordedSeed(m: ValidateManifest): number | null {
  const seed = (m.metadata ?? {}).seed
  return typeof seed === 'number' && Number.isInteger(seed) ? seed : null
}

function reproCommand(m: ValidateManifest, kind: string, runId: string): string {
  const md = m.metadata ?? {}
  const seed = recordedSeed(m)
  const symbol = asStr(md.symbol)
  const strategy = asStr(md.strategy_name)
  if (kind === 'runs' && symbol) {
    const params = Array.isArray(md.strategy_params)
      ? (md.strategy_params as [string, unknown][]).map(([k, v]) => `--param ${k}=${v}`).join(' ')
      : ''
    return `alpha validate ${symbol}${strategy ? ` --strategy ${strategy}` : ''}${params ? ` ${params}` : ''}${seed === null ? '' : ` --seed ${seed}`}`
  }
  return `alpha report ${runId}`
}

export function Artifacts({
  manifest,
  kind,
  runId,
  hasTearsheet,
}: {
  manifest: ValidateManifest
  kind: string
  runId: string
  hasTearsheet: boolean
}) {
  const md = manifest.metadata ?? {}
  const entries = Object.entries(md).filter(([, v]) => v !== null && typeof v !== 'object')
  const seed = recordedSeed(manifest)

  return (
    <>
      <Section title="Reproduce">
        <div className="repro mono">{reproCommand(manifest, kind, runId)}</div>
        {seed === null ? (
          <p className="muted">
            Seed not recorded. A re-run of this command may not match this run exactly: its
            stochastic gates can give different numbers.
          </p>
        ) : (
          <p className="muted">
            Every stochastic gate derives its seed from the master seed via SeedSequence spawning —
            the same command reproduces this manifest byte-for-byte.
          </p>
        )}
      </Section>
      {entries.length ? (
        <Section title="Run metadata">
          <div className="meta-grid">
            {entries.map(([k, v]) => (
              <div className="meta-item" key={k}>
                <span className="eyebrow">{k}</span>
                <span className="mono">{String(v)}</span>
              </div>
            ))}
          </div>
        </Section>
      ) : null}
      {hasTearsheet ? (
        <Section title="QuantStats audit export" right={<span className="muted">external report · metric definitions may differ</span>}>
          <iframe className="tearsheet" src={api.tearsheetUrl(runId)} title="QuantStats audit export" />
        </Section>
      ) : null}
    </>
  )
}
