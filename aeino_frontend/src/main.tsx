import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import './shared/i18n'
import App from './App'

// Inject admin-configurable theme CSS after Vite's bundle CSS so our :root
// overrides win the cascade.  Fallback defaults are in index.css for FOUC
// prevention while this link resolves.
const _themeLink = document.createElement('link')
_themeLink.rel = 'stylesheet'
_themeLink.href = '/api/theme.css'
document.head.appendChild(_themeLink)

const root = document.getElementById('root')
if (!root) throw new Error('#root not found')

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
