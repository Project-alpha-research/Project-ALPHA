// Browser entry point: loads the style sheets and settings, then mounts the Workstation app.
import './fonts.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { App } from './App'
import './theme.generated.css'
import './index.css'
import './runDetail.css'
import './runDetailTabs.css'
import './workstationDesks.css'
import './evidencePanels.css'
import './figureReport.css'
import './terminalShell.css'
import './workflow.css'
import { initSettings } from './state/settings'

initSettings()

const root = document.getElementById('root')
if (!root) throw new Error('missing #root')
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
