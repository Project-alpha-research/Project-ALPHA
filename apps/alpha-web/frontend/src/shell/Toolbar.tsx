// Chart controls (spec 2026-09-01 §4.2 item 3; artboard 1-Terminal): chart-type, crosshair, grid and
// zoom glyphs that drive the price chart through `chartControls`, and the workspace-mode attribute.


import { useEffect } from 'react'

import { setChartControls, useChartControls, zoomStep, type ChartType, type ChartControls as Controls } from '../context/chartControls'
import { useLinked } from '../context/linked'
import { useSettings, workspaceModeFor } from '../state/settings'
import { Icon, type IconName } from './icons'

const CHART_TYPES: { id: ChartType; icon: IconName; label: string }[] = [
  { id: 'bars', icon: 'bars', label: 'OHLC bars' },
  { id: 'candles', icon: 'candles', label: 'Candlesticks' },
  { id: 'line', icon: 'line', label: 'Line (closes)' },
]

export function ChartControls({ value, onChange, market = true, disabled = false }: { value?: Controls; onChange?: (patch: Partial<Controls>) => void; market?: boolean; disabled?: boolean } = {}) {
  const shared = useChartControls()
  const controls = value ?? shared
  const update = onChange ?? setChartControls
  return (
    <div className="toolbar-group" role="group" aria-label="Chart">
      {CHART_TYPES.map((item) => (
        <button
          key={item.id}
          disabled={disabled || !market}
          type="button"
          className={`btn glyph${controls.type === item.id ? ' active' : ''}`}
          aria-label={item.label}
          aria-pressed={controls.type === item.id}
          title={item.label}
          onClick={() => update({ type: item.id })}
        >
          <Icon name={item.icon} />
        </button>
      ))}
      <span className="toolbar-sep" />
      <button
        type="button"
        disabled={disabled}
        className={`btn glyph${controls.crosshair ? ' active' : ''}`}
        aria-label="Crosshair"
        aria-pressed={controls.crosshair}
        title="Crosshair"
        onClick={() => update({ crosshair: !controls.crosshair })}
      >
        <Icon name="crosshair" />
      </button>
      <button
        type="button"
        disabled={disabled}
        className={`btn glyph${controls.grid ? ' active' : ''}`}
        aria-label="Grid"
        aria-pressed={controls.grid}
        title="Grid"
        onClick={() => update({ grid: !controls.grid })}
      >
        <Icon name="grid" />
      </button>
      <button
        type="button"
        className="btn glyph"
        disabled={disabled}
        aria-label="Zoom in"
        title="Zoom in"
        onClick={() => update({ zoom: zoomStep(controls.zoom, 1) })}
      >
        <Icon name="zoom-in" />
      </button>
      <button
        type="button"
        className="btn glyph"
        disabled={disabled}
        aria-label="Zoom out"
        title="Zoom out"
        onClick={() => update({ zoom: zoomStep(controls.zoom, -1) })}
      >
        <Icon name="zoom-out" />
      </button>
    </div>
  )
}

/** Mirrors the detail mode onto the document so `.advanced-only` rules can read it. */
export function WorkspaceModeAttribute() {
  const linked = useLinked()
  const settings = useSettings()
  const mode = workspaceModeFor(settings, linked.projectId)
  useEffect(() => {
    document.documentElement.setAttribute('data-workspace-mode', mode)
  }, [mode])
  return null
}
