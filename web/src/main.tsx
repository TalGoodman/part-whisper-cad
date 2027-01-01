import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/atkinson-hyperlegible-next/index.css'
import './styles.css'
import { api } from './api/client.ts'
import { firstLanguage, setLanguage } from './i18n/language.ts'
import { SessionContext } from './state/context.ts'
import { Session } from './state/session.ts'
import { App } from './ui/App.tsx'
import { partPicture } from './view3d/pictures.ts'

/** Keeps the part after a reload of this tab. Some browsers forbid it, and then it is just not kept. */
function tabStorage(): Storage | null {
  try {
    return window.sessionStorage
  } catch {
    return null
  }
}

setLanguage(firstLanguage())
const session = new Session(api, { storage: tabStorage(), draw: partPicture })
void session.start()

createRoot(document.getElementById('app')!).render(
  <StrictMode>
    <SessionContext value={session}>
      <App />
    </SessionContext>
  </StrictMode>,
)
